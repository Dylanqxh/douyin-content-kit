"""
视频内容提取模块。

能力：
  - 解析视频页元数据（标题 / 作者 / 时长 / 发布时间 / 互动数据 / 背景音乐）
  - 按时间点精确 seek 并截图（只截视频区域）
  - 抓取媒体流地址并用浏览器会话下载到本地（音频流优先，否则合流 mp4）

设计要点（都是实测踩坑后的结论）：
  1. 抖音视频页会加载两类媒体流：
     - `media-audio-und-mp4a`：独立音频流（体积小，转录用这个）
     - `tos-cn-ve-15`：音视频合流（部分视频没有独立音频流）
  2. 媒体 URL 带签名，会过期，必须「现抓现用」；
  3. 直接拿 URL 给第三方下载器容易被 403，用浏览器上下文请求
     （`context.request.get` + Referer）成功率最高；
  4. headless 模式下播放器不加载媒体流，必须用有头模式（headless=False）。
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import logging
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

from .browser import BrowserManager

logger = logging.getLogger("douyin-kit.video")

VIDEO_URL_TMPL = "https://www.douyin.com/video/{vid}"
_VID_RE = re.compile(r"/video/(\d+)")


class VideoExtractor:
    """基于已登录浏览器的视频内容提取器。"""

    def __init__(self, browser: BrowserManager) -> None:
        self.browser = browser
        self._handlers: list[tuple[str, Callable]] = []

    # ── 内部：事件监听管理 ────────────────────────────────────────
    def _watch(self, event: str, handler: Callable) -> None:
        self.browser.page.on(event, handler)
        self._handlers.append((event, handler))

    def _clear_watchers(self) -> None:
        for event, handler in self._handlers:
            try:
                self.browser.page.remove_listener(event, handler)
            except Exception:
                pass
        self._handlers.clear()

    # ── 解析视频页 ────────────────────────────────────────────────
    async def resolve(self, url: str, wait: float = 9.0) -> dict[str, Any]:
        """打开视频页，返回元数据与可用媒体地址。"""
        self._clear_watchers()
        flows: list[str] = []
        detail: dict[str, Any] = {}

        def on_resp(r):
            u = r.url
            # 不限定具体路径：不同视频可能用 media-audio / ve-15 / media-video 等，
            # 统一收集 douyinvod 域名下的请求，再按类型归类。
            if "douyinvod" in u:
                flows.append(u)

        async def on_detail(r):
            if "/aweme/detail/" in r.url:
                try:
                    detail["d"] = await r.json()
                except Exception:
                    pass

        self._watch("response", on_resp)
        self._watch("response", lambda r: asyncio.create_task(on_detail(r)))

        await self.browser.navigate(url)
        await asyncio.sleep(wait)

        # 部分视频进入页面后不会自动播放，媒体流就不会加载、seek 也无效。
        # 此时主动静音播放一次，再等几秒让流出现。
        if not any("douyinvod" in u for u in flows):
            idx = await self._find_video_index()
            if idx >= 0:
                logger.info("未捕获媒体流，尝试强制播放…")
                await self._ensure_playing(idx)
                await asyncio.sleep(4)

        page_url = self.browser.page.url
        m = _VID_RE.search(page_url)
        vid = m.group(1) if m else ""

        ad = (detail.get("d") or {}).get("aweme_detail") or {}
        stats = ad.get("statistics") or {}
        music = ad.get("music") or {}
        author = ad.get("author") or {}
        ct = ad.get("create_time")
        video_info = ad.get("video") or {}

        # 权威地址：详情接口的 play_addr（一定是当前视频的流）。
        # 不能只依赖网络监听——抖音页面会预加载相邻视频，
        # 连续处理多个视频时会把「上一个视频的流」误认成当前视频（实测串号）。
        play_urls = (video_info.get("play_addr") or {}).get("url_list") or []
        play_url = play_urls[0] if play_urls else None

        # 独立音频流（体积小）只在网络监听里出现，但存在串号风险；
        # 这里保留为兜底，正常优先使用 detail 的合流地址。
        audio_url = next((u for u in reversed(flows) if "media-audio" in u), None)

        merged_url = play_url or next(
            (u for u in reversed(flows) if "/video/tos/" in u),
            None,
        ) or next((u for u in reversed(flows) if "media-video" in u), None)

        return {
            "id": vid,
            "url": page_url,
            "title": (ad.get("desc") or "").strip(),
            "author": author.get("nickname") or "",
            "duration": round((ad.get("duration") or 0) / 1000, 2),
            "create_time": _dt.datetime.fromtimestamp(ct).strftime("%Y-%m-%d %H:%M") if ct else "",
            "digg": stats.get("digg_count"),
            "comment": stats.get("comment_count"),
            "collect": stats.get("collect_count"),
            "share": stats.get("share_count"),
            "music": music.get("title") or "",
            "is_ad": ad.get("is_ads"),
            "audio_url": audio_url,
            "merged_url": merged_url,
            "flows": len(flows),
        }

    # ── 视频播放控制 ─────────────────────────────────────────────
    async def _find_video_index(self) -> int:
        """返回页面上第一个可用的 <video> 索引，找不到返回 -1。"""
        idx = await self.browser.page.evaluate(
            "() => Array.from(document.querySelectorAll('video'))"
            ".findIndex(v => v.readyState >= 2 || (v.duration || 0) > 0)"
        )
        return idx if idx is not None else -1

    async def _ensure_playing(self, idx: int) -> bool:
        """确保视频处于播放状态（静音）。

        未播放的视频不会请求媒体流，`currentTime` 也拖不动，
        截出来只会是封面 + 播放按钮。这是跨类型测试中发现的真实问题。
        """
        try:
            state = await self.browser.page.evaluate(
                """async (i) => {
                    const v = document.querySelectorAll('video')[i];
                    if (!v) return {ok: false, reason: 'no video'};
                    v.muted = true;
                    if (v.paused) {
                        try { await v.play(); }
                        catch (e) { return {ok: false, reason: String(e)}; }
                    }
                    await new Promise(r => setTimeout(r, 1200));
                    return {ok: true, paused: v.paused, ready: v.readyState, dur: v.duration};
                }""",
                idx,
            )
            logger.debug("播放状态: %s", state)
            return bool(state.get("ok"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("强制播放失败: %s", exc)
            return False

    async def _hide_player_ui(self) -> None:
        """隐藏播放器浮层（静音提示、播放按钮等），避免污染截图。

        静音自动播放时抖音会在右下角显示「因浏览器限制，当前为静音」，
        正好压在字幕位置上，必须隐藏。
        """
        try:
            await self.browser.page.evaluate(
                """() => {
                    document.querySelectorAll('div, span').forEach(e => {
                        const t = (e.innerText || '').trim();
                        if (!t || t.length > 60) return;      // 跳过容器级元素
                        if (e.querySelector('video')) return; // 绝不碰包含视频的节点
                        const r = e.getBoundingClientRect();
                        if (r.height > 0 && r.height < 120 &&
                            (t.includes('因浏览器限制') || t === '打开声音' ||
                             t === '点击打开声音')) {
                            e.style.visibility = 'hidden';
                        }
                    });
                }"""
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("隐藏播放器浮层失败: %s", exc)

    # ── 截图 ──────────────────────────────────────────────────────
    async def screenshot_at(
        self, points: list[float], out_dir: Path, prefix: str = "frame"
    ) -> list[dict[str, Any]]:
        """按给定秒数 seek 并截图（仅视频区域）。"""
        out_dir.mkdir(parents=True, exist_ok=True)
        idx = await self._find_video_index()
        if idx < 0:
            raise RuntimeError("页面上没有可播放的 <video> 元素，无法截图")

        # 先确保在播放，否则截到的是封面和播放按钮
        await self._ensure_playing(idx)

        results: list[dict[str, Any]] = []
        for t in points:
            await self.browser.page.evaluate(
                """async ([i, t]) => {
                    const v = document.querySelectorAll('video')[i];
                    v.currentTime = t;
                    await new Promise(res => {
                        const f = () => { v.removeEventListener('seeked', f); res(); };
                        v.addEventListener('seeked', f);
                        setTimeout(res, 4000);
                    });
                    // 保持播放状态：暂停时播放器会叠加播放按钮，污染截图
                    v.muted = true;
                    try { await v.play(); } catch (e) {}
                    await new Promise(r => setTimeout(r, 250));
                }""",
                [idx, t],
            )
            path = out_dir / f"{prefix}_{t:06.2f}s.png"
            await self._hide_player_ui()
            try:
                await self.browser.page.locator("video").nth(idx).screenshot(
                    path=str(path), timeout=8000
                )
                results.append({"t": t, "path": path, "ok": True})
            except Exception as exc:
                logger.warning("截图失败 t=%s: %s", t, exc)
                results.append({"t": t, "path": path, "ok": False})
        return results

    # ── 媒体下载 ──────────────────────────────────────────────────
    async def download_media(
        self, media_url: str, out_path: Path, timeout: int = 60000
    ) -> Path:
        """用浏览器会话请求下载媒体（带 Referer，避开 403）。"""
        out_path.parent.mkdir(parents=True, exist_ok=True)
        resp = await self.browser._context.request.get(
            media_url,
            headers={"Referer": "https://www.douyin.com/"},
            timeout=timeout,
        )
        if resp.status != 200:
            raise RuntimeError(f"媒体下载失败：HTTP {resp.status}")
        data = await resp.body()
        if len(data) < 10_000:
            raise RuntimeError(f"媒体文件过小（{len(data)} bytes），可能是错误页")
        out_path.write_bytes(data)
        logger.info("已下载 %s (%d KB)", out_path.name, len(data) // 1024)
        return out_path

    # ── 音频抽取 ──────────────────────────────────────────────────
    @staticmethod
    def extract_audio(video_path: Path, keep_video: bool = False) -> Path:
        """用 ffmpeg 从视频里抽出音频，避免保留几十 MB 的视频文件。

        3 分钟的合流视频通常 50~90MB，抽出 64kbps 音频后只有 2~3MB。
        依赖 imageio-ffmpeg（自带 ffmpeg 二进制）；未安装则原样返回。
        """
        try:
            import imageio_ffmpeg  # type: ignore
        except ImportError:
            logger.debug("未安装 imageio-ffmpeg，跳过音频抽取")
            return video_path

        ff = imageio_ffmpeg.get_ffmpeg_exe()
        out = video_path.with_suffix(".m4a")
        cmd = [
            ff, "-y", "-i", str(video_path),
            "-vn", "-acodec", "aac", "-b:a", "64k", str(out),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except Exception as exc:  # noqa: BLE001
            logger.warning("音频抽取异常，保留原视频：%s", exc)
            return video_path

        if proc.returncode != 0 or not out.exists():
            logger.warning("音频抽取失败，保留原视频：%s", (proc.stderr or "")[-160:])
            return video_path

        if not keep_video:
            try:
                video_path.unlink()
            except OSError:
                pass

        logger.info("已抽取音频：%s（%d KB）", out.name, out.stat().st_size // 1024)
        return out

    # ── 默认截帧时间点 ────────────────────────────────────────────
    @staticmethod
    def default_points(duration: float, n: int = 8) -> list[float]:
        """按视频时长均匀取 n 个点。

        刻意避开 0 秒与最后一帧：开头常见黑场/封面，末尾可能有转场，
        直接截容易得到纯黑图。
        """
        if duration <= 0:
            return [0.5, 3, 8, 15, 30]
        start = min(0.5, duration * 0.03)
        end = max(duration - 0.5, start)
        if n <= 1:
            return [round(start, 2)]
        return [round(start + (end - start) * i / (n - 1), 2) for i in range(n)]
