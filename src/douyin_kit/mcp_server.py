"""
MCP Server —— 把工具箱暴露给支持 MCP 的 Agent（WorkBuddy / Claude / Cursor 等）。

设计要点：所有工具都用原生 `async def`。
早期版本每个调用用 asyncio.run() 新建事件循环，而 Playwright 浏览器绑定在
首次循环上，会导致「只有第一次调用有效」——这里统一走同一个事件循环。

运行：
    python -m douyin_kit.mcp_server
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from mcp.server import FastMCP

from .browser import BrowserManager
from .dm import DouyinController
from .report import build_markdown
from .transcribe import Transcriber
from .video import VideoExtractor

logger = logging.getLogger("douyin-kit.mcp")

mcp = FastMCP("Douyin Content Kit")

_bm: BrowserManager | None = None
_ctrl: DouyinController | None = None


async def _browser() -> BrowserManager:
    global _bm
    if _bm is None:
        _bm = BrowserManager(headless=False)
        await _bm.start()
        await _bm.ensure_authenticated()
    return _bm


async def _ctrl() -> DouyinController:
    global _ctrl
    bm = await _browser()
    if _ctrl is None:
        _ctrl = DouyinController(headless=False)
        _ctrl._browser = bm
        _ctrl._initialized = True
    return _ctrl


@mcp.tool()
async def list_conversations() -> str:
    """列出当前抖音账号的私信会话。"""
    ctrl = await _ctrl()
    return await ctrl.list_conversations()


@mcp.tool()
async def read_messages(contact: str, limit: int = 20) -> str:
    """读取与指定联系人的私信。

    Args:
        contact: 联系人昵称
        limit: 读取最近多少条
    """
    ctrl = await _ctrl()
    return await ctrl.read_messages(contact, limit)


@mcp.tool()
async def send_message(contact: str, text: str) -> str:
    """向指定联系人发送私信。

    Args:
        contact: 联系人昵称
        text: 消息内容
    """
    ctrl = await _ctrl()
    return await ctrl.send_message(contact, text)


@mcp.tool()
async def search_user(keyword: str) -> str:
    """搜索抖音用户。"""
    ctrl = await _ctrl()
    return await ctrl.search_user(keyword)


@mcp.tool()
async def extract_video(url: str, frames: int = 8, model: str = "small") -> str:
    """解析抖音视频并生成「截图 + 转录 + 报告」到本地目录。

    Args:
        url: 视频链接（支持 v.douyin.com 短链）
        frames: 均匀截取的帧数
        model: 本地 whisper 模型（tiny/base/small/medium/large-v3）
    """
    bm = await _browser()
    ex = VideoExtractor(bm)
    meta = await ex.resolve(url)
    if not meta["id"]:
        return "解析失败：请确认链接有效且已登录"

    out = Path("output") / f"{meta['id']}_{(meta.get('title') or 'video')[:20]}"
    img_dir = out / "images"
    media_dir = out / "media"
    out.mkdir(parents=True, exist_ok=True)

    points = VideoExtractor.default_points(meta["duration"], frames)
    shots = await ex.screenshot_at(points, img_dir)

    segments = []
    note = ""
    src = meta.get("merged_url") or meta.get("audio_url")
    if src:
        ext = "mp4" if src == meta.get("merged_url") else "m4a"
        try:
            media = await ex.download_media(src, media_dir / f"media.{ext}")
            if media.suffix == ".mp4":
                media = ex.extract_audio(media)
            tr = Transcriber(model_size=model, language="zh")
            segments, note = tr.transcribe_with_diagnosis(media)
        except Exception as exc:  # noqa: BLE001
            logger.warning("转录失败: %s", exc)
            note = f"转录失败：{exc}"

    md = build_markdown(meta, segments, shots, note=note)
    report = out / "report.md"
    report.write_text(md, encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return (
        f"✅ 已生成：{report}\n"
        f"标题：{meta['title']}\n"
        f"时长：{meta['duration']}s ｜ 截图 {sum(1 for s in shots if s['ok'])} 张 ｜ "
        f"转录 {len(segments)} 段"
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    mcp.run()


if __name__ == "__main__":
    main()
