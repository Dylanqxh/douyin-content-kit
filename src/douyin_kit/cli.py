"""
命令行入口。

用法示例：
    douyin-kit login
    douyin-kit dm list
    douyin-kit dm read 张三
    douyin-kit dm send 张三 "你好"
    douyin-kit video extract https://v.douyin.com/xxxx/ --at 0,5,15,30
    douyin-kit profile list https://www.douyin.com/user/MS4wLj...
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import sys
from pathlib import Path

import click

from .browser import BrowserManager
from .dm import DouyinController
from .report import build_markdown
from .transcribe import Transcriber
from .video import VideoExtractor

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def _setup_log(verbose: bool = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format=LOG_FORMAT,
    )


def _run(coro):
    return asyncio.run(coro)


_BAD_NAME = re.compile(r"[\\/:*?\"<>|#＃？：＊｜“”‘’《》\s]+")


def _slug(text: str) -> str:
    """把标题转成安全的目录名（同时清理半角/全角标点）。"""
    text = _BAD_NAME.sub("_", text or "video")
    text = text.strip("_. ")
    return text[:40] or "video"


# ══════════════════════════════════════════════════════════════════
#  login
# ══════════════════════════════════════════════════════════════════

@click.group()
@click.version_option(package_name="douyin-content-kit")
@click.option("--verbose", is_flag=True, help="输出调试日志")
def main(verbose: bool) -> None:
    """抖音内容工具箱：私信 + 视频解析 + 截图 + 转录 + 报告生成。"""
    _setup_log(verbose)


@main.command()
def login() -> None:
    """扫码登录抖音，登录态会保存到本地（之后无需重复扫码）。"""

    async def _do():
        bm = BrowserManager(headless=False)
        await bm.start()
        await bm.ensure_authenticated()
        click.echo("✅ 登录态已保存，之后可直接使用其它命令。")
        await bm.close()

    _run(_do())


# ══════════════════════════════════════════════════════════════════
#  dm —— 私信
# ══════════════════════════════════════════════════════════════════

@main.group()
def dm() -> None:
    """私信相关操作（列会话 / 读消息 / 发消息）。"""


@dm.command("list")
def dm_list() -> None:
    """列出当前账号的私信会话。"""

    async def _do():
        bm = BrowserManager(headless=False)
        await bm.start()
        await bm.ensure_authenticated()
        ctrl = DouyinController(headless=False)
        ctrl._browser = bm
        ctrl._initialized = True
        click.echo(await ctrl.list_conversations())
        await bm.close()

    _run(_do())


@dm.command("read")
@click.argument("contact")
@click.option("--limit", default=20, help="读取最近多少条")
def dm_read(contact: str, limit: int) -> None:
    """读取与指定联系人的私信。"""

    async def _do():
        bm = BrowserManager(headless=False)
        await bm.start()
        await bm.ensure_authenticated()
        ctrl = DouyinController(headless=False)
        ctrl._browser = bm
        ctrl._initialized = True
        click.echo(await ctrl.read_messages(contact, limit))
        await bm.close()

    _run(_do())


@dm.command("send")
@click.argument("contact")
@click.argument("text")
def dm_send(contact: str, text: str) -> None:
    """向指定联系人发送私信。"""

    async def _do():
        bm = BrowserManager(headless=False)
        await bm.start()
        await bm.ensure_authenticated()
        ctrl = DouyinController(headless=False)
        ctrl._browser = bm
        ctrl._initialized = True
        click.echo(await ctrl.send_message(contact, text))
        await bm.close()

    _run(_do())


# ══════════════════════════════════════════════════════════════════
#  video —— 视频解析
# ══════════════════════════════════════════════════════════════════

@main.group()
def video() -> None:
    """视频解析、截图、转录与报告生成。"""


@video.command("extract")
@click.argument("url")
@click.option("--out", type=click.Path(path_type=Path), default=Path("output"), help="输出根目录")
@click.option("--at", "at", default=None, help="指定截图时间点（秒），逗号分隔，如 0,5,15,30")
@click.option("--frames", default=8, help="未指定 --at 时，按时长均匀截取的帧数")
@click.option("--no-transcribe", is_flag=True, help="只截图不转录")
@click.option("--backend", type=click.Choice(["local", "api"]), default="local", help="转录后端")
@click.option("--model", default="small", help="本地 whisper 模型：tiny/base/small/medium/large-v3，也可传本地模型目录路径")
@click.option("--api-key", default=None, help="API 后端 Key（或用 OPENAI_API_KEY）")
@click.option("--api-base", default=None, help="API 后端 Base URL（或用 OPENAI_BASE_URL）")
@click.option("--language", default="zh", help="转录语言")
@click.option("--keep-video", is_flag=True, help="保留下载的原始视频（默认抽完音频即删除）")
@click.option("--no-ocr", is_flag=True, help="跳过画面文字识别")
def video_extract(
    url: str, out: Path, at: str | None, frames: int, no_transcribe: bool,
    backend: str, model: str, api_key: str | None, api_base: str | None,
    language: str, keep_video: bool, no_ocr: bool,
) -> None:
    """一键提取视频：截图 + 转录 + 生成 Markdown 报告。"""

    async def _do():
        bm = BrowserManager(headless=False)
        await bm.start()
        await bm.ensure_authenticated()
        ex = VideoExtractor(bm)

        click.echo("→ 解析视频页…")
        meta = await ex.resolve(url)
        if not meta["id"]:
            raise click.ClickException("未能解析视频 ID，请确认链接有效且已登录")
        click.echo(f"  标题：{meta['title'][:50]}")
        click.echo(f"  时长：{meta['duration']}s ｜ 作者：{meta['author']}")

        slug = f"{meta['id']}_{_slug(meta['title'])}"
        work = out / slug
        img_dir = work / "images"
        media_dir = work / "media"
        work.mkdir(parents=True, exist_ok=True)

        if at:
            points = [float(x) for x in at.split(",") if x.strip()]
        else:
            points = VideoExtractor.default_points(meta["duration"], frames)

        click.echo(f"→ 截取 {len(points)} 帧…")
        shots = await ex.screenshot_at(points, img_dir)

        if not no_ocr:
            from .ocr import OcrEngine

            engine = OcrEngine()
            if engine.available():
                click.echo("→ 识别画面文字（OCR）…")
                for s in shots:
                    if s.get("ok"):
                        s["text"] = " ".join(engine.ocr(s["path"]))
            else:
                click.echo("⚠ 未安装 OCR 依赖，已跳过（pip install \"douyin-content-kit[ocr]\"）")

        media_path = None
        if not no_transcribe:
            # 优先用详情接口给的合流地址（一定属于当前视频）；
            # 网络监听得到的独立音频流可能串号，只作兜底。
            src_url = meta.get("merged_url") or meta.get("audio_url")
            if not src_url:
                click.echo("⚠ 未抓到媒体流，跳过转录（可重试或检查登录态）")
            else:
                ext = "mp4" if src_url == meta.get("merged_url") else "m4a"
                click.echo(f"→ 下载媒体（{ext}）…")
                try:
                    media_path = await ex.download_media(src_url, media_dir / f"media.{ext}")
                    if media_path.suffix == ".mp4":
                        click.echo("→ 抽取音频（压缩体积）…")
                        media_path = ex.extract_audio(media_path, keep_video=keep_video)
                except Exception as exc:  # noqa: BLE001
                    click.echo(f"⚠ 媒体下载失败：{exc}")

        segments: list = []
        note = ""
        if media_path:
            click.echo(f"→ 转录（backend={backend}, model={model}）…首次运行会下载模型")
            tr = Transcriber(
                backend=backend, model_size=model, language=language,
                api_key=api_key, api_base=api_base,
            )
            segments, note = tr.transcribe_with_diagnosis(media_path)
            if note:
                click.echo(f"  ⚠ {note}")
            else:
                click.echo(f"  转录片段：{len(segments)}")

        await bm.close()

        md = build_markdown(meta, segments, shots, image_prefix="images", note=note)
        report_path = work / "report.md"
        report_path.write_text(md, encoding="utf-8")
        (work / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        click.echo("")
        click.echo(f"✅ 完成：{report_path}")
        click.echo(f"   截图 {len([s for s in shots if s['ok']])} 张 → {img_dir}")

    _run(_do())


# ══════════════════════════════════════════════════════════════════
#  profile —— 账号主页
# ══════════════════════════════════════════════════════════════════

_PROFILE_JS = """() => {
  const wrap = document.querySelector('[data-e2e="user-post-list"]');
  if (!wrap) return [];
  const out = [];
  wrap.querySelectorAll('li').forEach(li => {
    const a = li.querySelector('a[href*="/video/"]');
    if (!a) return;
    const m = (a.getAttribute('href') || '').match(/\\/video\\/(\\d+)/);
    if (!m) return;
    const img = li.querySelector('img');
    let t = (img && img.getAttribute('alt')) || '';
    if (!t) {
      t = (li.innerText || '').trim().split(/\\n/)
        .map(s => s.trim()).filter(s => s && !/^\\d+$/.test(s) && s.length > 4).join(' / ');
    }
    out.push({id: m[1], title: t.slice(0, 180)});
  });
  const seen = new Set();
  return out.filter(x => { if (seen.has(x.id)) return false; seen.add(x.id); return true; });
}"""


@main.group()
def profile() -> None:
    """账号主页操作。"""


@profile.command("list")
@click.argument("url")
@click.option("--limit", default=20, help="最多返回多少条")
@click.option("--scrolls", default=6, help="向下滚动次数（加载更多）")
def profile_list(url: str, limit: int, scrolls: int) -> None:
    """列出账号主页的作品（视频 ID + 标题）。"""

    async def _do():
        bm = BrowserManager(headless=False)
        await bm.start()
        await bm.ensure_authenticated()
        await bm.navigate(url)
        await asyncio.sleep(9)

        found: list[dict] = []
        seen: set[str] = set()

        async def collect():
            for v in await bm.page.evaluate(_PROFILE_JS):
                if v["id"] not in seen:
                    seen.add(v["id"])
                    found.append(v)

        await collect()
        for _ in range(scrolls):
            if len(found) >= limit:
                break
            await bm.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(3)
            await collect()
        await bm.close()

        for v in found[:limit]:
            click.echo(f"{v['id']}\t{v['title']}")

    _run(_do())


if __name__ == "__main__":
    main()
