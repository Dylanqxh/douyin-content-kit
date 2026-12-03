"""
语音转录模块。

两种后端，可插拔：
  1. local（默认）：faster-whisper，本地离线运行，免费，无需 API Key
  2. api：任意 OpenAI 兼容的 /v1/audio/transcriptions 接口
     （OpenAI、硅基流动、DeepInfra、本地 vLLM 等均可）

为什么默认本地：开源工具要让别人 clone 下来就能跑，
不应该强制依赖某个付费服务或私钥。
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger("douyin-kit.transcribe")


@dataclass
class Segment:
    start: float
    end: float
    text: str

    def as_line(self) -> str:
        return f"[{fmt_ts(self.start)} → {fmt_ts(self.end)}] {self.text}"


def fmt_ts(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    m, s = divmod(seconds, 60)
    h, m = divmod(int(m), 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:05.2f}"
    return f"{m:02d}:{s:05.2f}"


class Transcriber:
    """统一转录入口。"""

    def __init__(
        self,
        backend: str = "local",
        model_size: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        language: str = "zh",
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
        api_model: str = "whisper-1",
        vad_filter: bool = True,
    ) -> None:
        self.backend = backend
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.api_base = (api_base or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.api_model = api_model
        self.vad_filter = vad_filter
        self._model = None

    # ── 本地 faster-whisper ──────────────────────────────────────
    def _ensure_local(self):
        # 模型默认从 HuggingFace 下载，国内直连经常超时；默认切到国内镜像。
        # 海外用户可设置环境变量 HF_ENDPOINT 覆盖。
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        # 若用户开着本地代理（梯子），hf-mirror 的下载请求常被代理返回 502。
        # 把镜像域名加入 NO_PROXY，让它直连，同时不影响其它请求走代理。
        for key in ("NO_PROXY", "no_proxy"):
            parts = [p.strip() for p in os.environ.get(key, "").split(",") if p.strip()]
            for host in ("hf-mirror.com", "huggingface.co"):
                if host not in parts:
                    parts.append(host)
            os.environ[key] = ",".join(parts)

        try:
            from faster_whisper import WhisperModel  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "未安装本地转录依赖。请执行：\n"
                "  pip install \"douyin-content-kit[transcribe]\"\n"
                "或改用 API 后端：--backend api"
            ) from exc
        if self._model is None:
            logger.info(
                "加载 faster-whisper 模型 size=%s device=%s compute=%s（首次会自动下载模型）",
                self.model_size, self.device, self.compute_type,
            )
            self._model = WhisperModel(
                self.model_size, device=self.device, compute_type=self.compute_type
            )
        return self._model

    def _transcribe_local(self, media: Path) -> list[Segment]:
        model = self._ensure_local()
        segments, info = model.transcribe(
            str(media),
            language=self.language,
            vad_filter=self.vad_filter,
            beam_size=5,
        )
        out: list[Segment] = []
        for s in segments:
            text = (s.text or "").strip()
            if text:
                out.append(Segment(float(s.start), float(s.end), text))
        logger.info(
            "转录完成：语言=%s 时长=%.1fs 片段=%d",
            getattr(info, "language", self.language),
            getattr(info, "duration", 0.0),
            len(out),
        )
        return out

    # ── OpenAI 兼容 API ──────────────────────────────────────────
    def _transcribe_api(self, media: Path) -> list[Segment]:
        if not self.api_key:
            raise RuntimeError(
                "API 后端需要 Key：设置环境变量 OPENAI_API_KEY，或传 --api-key"
            )
        try:
            import httpx  # type: ignore
        except ImportError as exc:
            raise RuntimeError("API 后端需要 httpx：pip install httpx") from exc

        url = f"{self.api_base}/audio/transcriptions"
        with media.open("rb") as fh:
            files = {"file": (media.name, fh, "application/octet-stream")}
            data = {
                "model": self.api_model,
                "language": self.language,
                "response_format": "verbose_json",
            }
            with httpx.Client(timeout=600) as client:
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    files=files,
                    data=data,
                )
        resp.raise_for_status()
        payload = resp.json()

        out: list[Segment] = []
        if isinstance(payload.get("segments"), list):
            for s in payload["segments"]:
                text = (s.get("text") or "").strip()
                if text:
                    out.append(Segment(float(s.get("start", 0)), float(s.get("end", 0)), text))
        elif payload.get("text"):
            out.append(Segment(0.0, 0.0, payload["text"].strip()))
        return out

    # ── 公共入口 ────────────────────────────────────────────────
    def transcribe(self, media: str | Path) -> list[Segment]:
        media = Path(media)
        if not media.exists():
            raise FileNotFoundError(media)
        if self.backend == "api":
            return self._transcribe_api(media)
        return self._transcribe_local(media)

    # ── 带诊断的转录 ────────────────────────────────────────────
    @staticmethod
    def has_audio_stream(media: str | Path) -> bool:
        """判断媒体文件是否包含音轨。"""
        try:
            import av  # faster-whisper 的依赖，local 后端下一定存在

            with av.open(str(media)) as container:
                return len(container.streams.audio) > 0
        except Exception:  # noqa: BLE001
            return True  # 无法判断时按「有音轨」处理

    def transcribe_with_diagnosis(self, media: str | Path) -> tuple[list[Segment], str]:
        """转录并给出「结果为空」的原因。

        返回 (segments, note)，note 为空表示正常。
        三种空结果要区分开，否则用户不知道该信谁：
          1. 文件根本没有音轨（图文/默片）
          2. 有音轨但没有人声（纯音乐、环境音）
          3. 有微弱人声被 VAD 滤掉（VAD 误杀）
        """
        media = Path(media)
        segments = self.transcribe(media)
        if segments:
            return segments, ""

        if not self.has_audio_stream(media):
            return [], "视频不含音轨，无可转录内容"

        # 关掉 VAD 再试一次，用来区分「本来就没人声」和「VAD 误杀」
        original = self.vad_filter
        try:
            self.vad_filter = False
            raw = self.transcribe(media)
        finally:
            self.vad_filter = original

        if raw:
            return [], f"检测到音频但未识别出人声（疑似纯音乐/环境音，共 {len(raw)} 段弱信号）"
        return [], "音频中未检测到人声"

    def plain_text(self, segments: list[Segment]) -> str:
        return "\n".join(s.text for s in segments)
