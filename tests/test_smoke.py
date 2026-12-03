"""冒烟测试：不依赖网络与登录，验证核心模块可导入、关键函数行为正确。

运行：
    pip install pytest
    pytest -q
或直接：
    python tests/test_smoke.py
"""

from __future__ import annotations

from pathlib import Path

from douyin_kit.report import build_markdown
from douyin_kit.transcribe import Segment, fmt_ts
from douyin_kit.video import VideoExtractor


def test_fmt_ts():
    assert fmt_ts(0) == "00:00.00"
    assert fmt_ts(65.5) == "01:05.50"
    assert fmt_ts(3725.25) == "01:02:05.25"


def test_default_points():
    pts = VideoExtractor.default_points(60.0, 4)
    assert len(pts) == 4
    assert pts[0] > 0          # 避开 0 秒黑场
    assert pts[-1] < 60.0      # 避开最后一帧
    assert pts == sorted(pts)


def test_build_markdown_with_segments():
    meta = {
        "id": "123",
        "title": "示例标题",
        "author": "某账号",
        "duration": 10.0,
        "digg": 1,
        "is_ad": False,
    }
    segments = [
        Segment(0.0, 3.0, "第一句"),
        Segment(3.0, 6.0, "第二句"),
    ]
    frames = [
        {"t": 1.0, "path": Path("images/f1.png"), "ok": True},
        {"t": 4.0, "path": Path("images/f2.png"), "ok": True},
        {"t": 8.0, "path": Path("images/f3.png"), "ok": False},
    ]
    md = build_markdown(meta, segments, frames)
    assert "示例标题" in md
    assert "分镜表" in md
    assert "第一句" in md
    # 失败的帧不应出现
    assert "f3.png" not in md
    # 有转录时三列表头
    assert "该时刻口播" in md


def test_build_markdown_without_segments():
    meta = {"id": "9", "title": "无转录", "duration": 5.0}
    frames = [{"t": 1.0, "path": Path("images/a.png"), "ok": True}]
    md = build_markdown(meta, [], frames)
    assert "未转录" in md
    assert "该时刻口播" not in md   # 无转录时只输出两列


def test_build_markdown_with_note():
    """空转录时应写清原因，而不是只留一句空话。"""
    meta = {"id": "10", "title": "纯音乐"}
    frames = [{"t": 1.0, "path": Path("images/a.png"), "ok": True}]
    md = build_markdown(meta, [], frames, note="视频不含音轨，无可转录内容")
    assert "视频不含音轨" in md


def test_transcriber_vad_flag():
    """vad_filter 应可配置（用于区分 VAD 误杀与真的没人声）。"""
    from douyin_kit.transcribe import Transcriber

    assert Transcriber().vad_filter is True
    assert Transcriber(vad_filter=False).vad_filter is False


def test_ocr_noise_filter():
    """OCR 噪音过滤：UI 文案/话题标签/纯数字/英文小字应被丢弃。"""
    from douyin_kit.ocr import OcrEngine

    assert OcrEngine._is_noise("#话题标签")
    assert OcrEngine._is_noise("@某用户")
    assert OcrEngine._is_noise("12345")
    assert OcrEngine._is_noise("1s后循环播放当前视频")
    assert OcrEngine._is_noise("Abas ofmodhicosts an RMBatthe suparmarket,")
    assert OcrEngine._is_noise("关注")
    # 真正的字幕内容要保留
    assert not OcrEngine._is_noise("不搅匀就煮，会结干粉粒")
    assert not OcrEngine._is_noise("超市30一盒麻薯")


if __name__ == "__main__":
    test_fmt_ts()
    test_default_points()
    test_build_markdown_with_segments()
    test_build_markdown_without_segments()
    test_build_markdown_with_note()
    test_transcriber_vad_flag()
    test_ocr_noise_filter()
    print("✅ 全部冒烟测试通过")
