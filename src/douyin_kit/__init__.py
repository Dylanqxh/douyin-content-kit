"""douyin-content-kit —— 抖音内容工具箱。

私信 · 视频解析 · 关键帧截图 · 语音转录 · 报告生成
"""

from __future__ import annotations

__version__ = "0.1.0"

from .browser import BrowserManager
from .dm import DouyinController
from .report import build_markdown
from .transcribe import Segment, Transcriber
from .video import VideoExtractor

__all__ = [
    "BrowserManager",
    "DouyinController",
    "VideoExtractor",
    "Transcriber",
    "Segment",
    "build_markdown",
    "__version__",
]
