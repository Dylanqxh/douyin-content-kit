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
            if "media-audio" in u or "ve-15" in u or "media-video" in u:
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

        page_url = self.browser.page.url
        m = _VID_RE.search(page_url)
        vid = m.group(1) if m else ""

        ad = (detail.get("d") or {}).get("aweme_detail") or {}
        stats = ad.get("statistics") or {}
        music = ad.get("music") or {}
        author = ad.get("author") or {}
        ct = ad.get("create_time")

        audio_url = next((u for u in reversed(flows) if "media-audio" in u), None)
        merged_url = next((u for u in reversed(flows) if "ve-15" in u), None)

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

    # ── 截图 ──────────────────────────────────────────────────────
    async def screenshot_at(
        self, points: list[float], out_dir: Path, prefix: str = "frame"
    ) -> list[dict[str, Any]]:
        """按给定秒数 seek 并截图（仅视频区域）。"""
        out_dir.mkdir(parents=True, exist_ok=True)
        idx = await self.browser.page.evaluate(
            "() => Array.from(document.querySelectorAll('video')).findIndex(v => v.readyState >= 2)"
        )
        if idx is None or idx < 0:
            raise RuntimeError("页面上没有可播放的 <video> 元素，无法截图")

        results: list[dict[str, Any]] = []
        for t in points:
            await self.browser.page.evaluate(
                """async ([i, t]) => {
                    const v = document.querySelectorAll('video')[i];
                    v.pause();
                    v.currentTime = t;
                    await new Promise(res => {
                        const f = () => { v.removeEventListener('seeked', f); res(); };
                        v.addEventListener('seeked', f);
                        setTimeout(res, 4000);
                    });
                }""",
                [idx, t],
            )
            await asyncio.sleep(0.8)
            path = out_dir / f"{prefix}_{t:06.2f}s.png"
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
