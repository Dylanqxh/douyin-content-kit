"""
Markdown 报告生成。

把「元数据 + 关键帧截图 + 转录片段」对齐成一份可直接阅读/交付的文档：
  - 基本信息表（标题、作者、时长、发布、互动、背景音乐）
  - 分镜表（时间点 | 截图 | 该时刻的口播/字幕文本）
  - 全文转录（带时间戳）
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from .transcribe import Segment, fmt_ts


def _pick_text(segments: list[Segment], t: float) -> str:
    """取覆盖 t 的片段；没有则取时间上最近的一段。"""
    for s in segments:
        if s.start <= t <= s.end:
            return s.text
    if not segments:
        return ""
    nearest = min(segments, key=lambda s: min(abs(s.start - t), abs(s.end - t)))
    return nearest.text


def build_markdown(
    meta: dict[str, Any],
    segments: list[Segment],
    frames: list[dict[str, Any]],
    image_prefix: str = "images",
    title: Optional[str] = None,
    note: str = "",
) -> str:
    """生成 Markdown 文本。frames 需含 t 与 path（Path），path 已在 image_prefix 下。

    note 用于说明「转录为空」的具体原因（无音轨 / 纯音乐 / 未识别人声）。
    """
    name = title or meta.get("title") or meta.get("id") or "抖音视频"
    lines: list[str] = []

    lines.append(f"# {name}")
    lines.append("")
    lines.append("> 由 `douyin-content-kit` 自动生成：视频页解析 + 关键帧截图 + 语音转录。")
    lines.append("")

    # ── 基本信息 ──
    lines.append("## 基本信息")
    lines.append("")
    lines.append("| 项目 | 内容 |")
    lines.append("|---|---|")
    lines.append(f"| 视频 ID | `{meta.get('id', '')}` |")
    if meta.get("author"):
        lines.append(f"| 作者 | {meta['author']} |")
    if meta.get("duration"):
        lines.append(f"| 时长 | {meta['duration']} 秒 |")
    if meta.get("create_time"):
        lines.append(f"| 发布时间 | {meta['create_time']} |")
    stats = []
    for label, key in (("点赞", "digg"), ("评论", "comment"), ("收藏", "collect"), ("分享", "share")):
        if meta.get(key) is not None:
            stats.append(f"{label} {meta[key]}")
    if stats:
        lines.append(f"| 互动数据 | {' / '.join(stats)} |")
    if meta.get("music"):
        lines.append(f"| 背景音乐 | {meta['music']} |")
    if meta.get("is_ad") is not None:
        lines.append(f"| 广告标识（接口） | {'是' if meta['is_ad'] else '否'} |")
    if meta.get("url"):
        lines.append(f"| 页面 | {meta['url']} |")
    lines.append("")

    # ── 分镜表 ──
    if frames:
        lines.append("## 分镜表")
        lines.append("")
        ok_frames = [f for f in frames if f.get("ok")]
        has_ocr = any((f.get("text") or "").strip() for f in ok_frames)

        if segments and has_ocr:
            lines.append("| 时间点 | 截图 | 画面文字（OCR） | 该时刻口播（转录） |")
            lines.append("|---|---|---|---|")
            for fr in ok_frames:
                rel = f"{image_prefix}/{Path(fr['path']).name}"
                ocr = (fr.get("text") or "").replace("|", "\\|")
                say = _pick_text(segments, fr["t"]).replace("|", "\\|")
                lines.append(
                    f"| {fmt_ts(fr['t'])} | ![{fmt_ts(fr['t'])}]({rel}) | {ocr} | {say} |"
                )
        elif segments:
            lines.append("| 时间点 | 截图 | 该时刻口播（转录） |")
            lines.append("|---|---|---|")
            for fr in ok_frames:
                rel = f"{image_prefix}/{Path(fr['path']).name}"
                say = _pick_text(segments, fr["t"]).replace("|", "\\|")
                lines.append(f"| {fmt_ts(fr['t'])} | ![{fmt_ts(fr['t'])}]({rel}) | {say} |")
        elif has_ocr:
            # 没有口播但有画面文字：对教程/演示类视频依然有信息量
            lines.append("| 时间点 | 截图 | 画面文字（OCR） |")
            lines.append("|---|---|---|")
            for fr in ok_frames:
                rel = f"{image_prefix}/{Path(fr['path']).name}"
                ocr = (fr.get("text") or "").replace("|", "\\|")
                lines.append(f"| {fmt_ts(fr['t'])} | ![{fmt_ts(fr['t'])}]({rel}) | {ocr} |")
        else:
            lines.append("| 时间点 | 截图 |")
            lines.append("|---|---|")
            for fr in ok_frames:
                rel = f"{image_prefix}/{Path(fr['path']).name}"
                lines.append(f"| {fmt_ts(fr['t'])} | ![{fmt_ts(fr['t'])}]({rel}) |")
        lines.append("")

    # ── 全文转录 ──
    lines.append("## 全文转录")
    lines.append("")
    if segments:
        for s in segments:
            lines.append(f"- **[{fmt_ts(s.start)} → {fmt_ts(s.end)}]** {s.text}")
    else:
        lines.append(f"_{note or '未转录或未检测到语音'}_")
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        "*说明：截图为视频页按时间点 seek 所得；转录为语音识别结果，"
        "可能存在同音字/数字误差，请以原视频为准。*"
    )
    lines.append("")
    return "\n".join(lines)
