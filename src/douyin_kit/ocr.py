"""
画面文字识别（OCR）。

很多抖音视频的关键信息在**烧录字幕**里，而不是口播里——
教程类（美食/手工）尤其明显：口播只有寥寥几句，步骤全在画面上。

这里用 RapidOCR（onnxruntime，纯 CPU，自带中文模型）识别关键帧，
并做两层过滤，避免把播放器 UI 的噪音当成内容：

  1. **区域过滤**：只取画面中下部的字幕带，排除顶部昵称、右侧点赞/评论按钮；
  2. **内容过滤**：去掉纯数字、纯符号、话题标签和常见按钮文案。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

logger = logging.getLogger("douyin-kit.ocr")

# 字幕位置因视频而异（实测有在画面 24% 处的横屏视频，也有贴底的竖屏视频），
# 所以不按固定区域切，只排除边缘的播放器 UI：
#   顶部 5%：状态栏 / 昵称；底部 5%：进度条；竖屏右侧 15%：点赞/评论按钮
TOP_MARGIN = 0.05
BOTTOM_MARGIN = 0.95
PORTRAIT_RIGHT = 0.85

# 播放器 / 互动区的固定文案，出现即视为 UI 噪音
_UI_WORDS = {
    "关注", "已关注", "点赞", "评论", "分享", "收藏", "展开", "更多",
    "取消", "发送", "说点什么", "善语结善缘", "打开声音", "静音",
    "倍速", "全屏", "清屏", "举报", "不感兴趣", "复制链接",
}

_TAG_RE = re.compile(r"^[#＃@]")


class OcrEngine:
    """对关键帧截图做文字识别，只保留字幕区内容。"""

    def __init__(
        self,
        min_score: float = 0.55,
        keep_ui: bool = False,
    ) -> None:
        self.min_score = min_score
        self.keep_ui = keep_ui
        self._engine = None

    # ── 初始化 ──────────────────────────────────────────────────
    def _ensure(self):
        if self._engine is not None:
            return self._engine
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "未安装 OCR 依赖。请执行：\n"
                "  pip install \"douyin-content-kit[ocr]\""
            ) from exc
        self._engine = RapidOCR()
        return self._engine

    # ── 过滤规则 ────────────────────────────────────────────────
    @staticmethod
    def _is_noise(text: str) -> bool:
        t = text.strip()
        if len(t) < 2:
            return True
        if _TAG_RE.match(t):                      # #话题 / @用户
            return True
        if re.fullmatch(r"[\d\s.,:：%¥￥+\-/]+", t):  # 纯数字/符号（点赞数、时长）
            return True
        if t in _UI_WORDS:
            return True
        # 播放器提示（如「1s后循环播放当前视频」）
        if "循环播放" in t or "后播放" in t:
            return True
        # 抖音常见中英双语字幕：英文那行字小、OCR 质量差，留着只会干扰阅读。
        # 中文内容为主的视频直接丢掉纯英文长行；短词（OK/UP 等）保留。
        cjk = sum(1 for c in t if "\u4e00" <= c <= "\u9fff")
        if cjk == 0 and len(t) > 12:
            return True
        return False

    # ── 识别 ────────────────────────────────────────────────────
    def ocr(self, image_path: str | Path) -> list[str]:
        """返回该帧字幕区内的文字行（已去重、按阅读顺序）。"""
        engine = self._ensure()
        image_path = str(image_path)

        # 用 PIL 读尺寸：OpenCV 的 imread 不支持中文路径，
        # 而抖音下载的目录名/标题经常含中文。
        width = height = None
        try:
            from PIL import Image

            with Image.open(image_path) as im:
                width, height = im.size
        except Exception:  # noqa: BLE001
            pass

        try:
            result, _ = engine(image_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("OCR 失败 %s: %s", Path(image_path).name, exc)
            return []

        if not result:
            return []

        portrait = bool(width and height and (width / height) < 1.0)
        lines: list[str] = []
        for item in result:
            box, text = item[0], item[1]
            try:
                score = float(item[2])
            except (TypeError, ValueError):
                score = 1.0
            if score < self.min_score:
                continue
            if self._is_noise(text):
                continue
            if width and height:
                cx = sum(p[0] for p in box) / len(box) / width
                cy = sum(p[1] for p in box) / len(box) / height
                if cy < TOP_MARGIN or cy > BOTTOM_MARGIN:
                    continue
                if portrait and cx > PORTRAIT_RIGHT:
                    continue
            lines.append(text.strip())

        # 去重但保持顺序
        seen = set()
        out = []
        for t in lines:
            if t not in seen:
                seen.add(t)
                out.append(t)
        return out

    def available(self) -> bool:
        """OCR 依赖是否可用（用于决定是否跳过）。"""
        try:
            import rapidocr_onnxruntime  # noqa: F401
            return True
        except ImportError:
            return False
