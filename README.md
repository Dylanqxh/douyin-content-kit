# douyin-content-kit

<div align="center">

**抖音内容工具箱** —— 私信 · 视频解析 · 关键帧截图 · 语音转录 · 画面文字识别 · 报告生成

基于 Playwright 模拟真人操作网页版抖音，不依赖任何官方 API

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-22c55e)](LICENSE)
[![Playwright](https://img.shields.io/badge/Playwright-1.40%2B-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/)
[![Whisper](https://img.shields.io/badge/Whisper-faster--whisper-8b5cf6)](https://github.com/SYSTRAN/faster-whisper)
[![MCP](https://img.shields.io/badge/MCP-Ready-f97316)](https://modelcontextprotocol.io/)

</div>

---

## 📖 目录

- [它能做什么](#-它能做什么)
- [架构](#-架构)
- [快速开始](#-快速开始)
- [一条命令产出什么](#-一条命令产出什么)
- [命令参考](#-命令参考)
- [转录模型怎么选](#-转录模型怎么选)
- [画面文字 vs 语音转录](#-画面文字-vs-语音转录)
- [接入 MCP](#-接入-mcp)
- [工作原理](#-工作原理)
- [常见问题](#-常见问题)
- [已知限制](#-已知限制)
- [合规与免责](#-合规与免责)

---

## ✨ 它能做什么

| 能力 | 说明 | 命令 |
|:---|:---|:---|
| 💬 **私信** | 列会话、读消息、发消息（支持连续发给多个联系人） | `douyin-kit dm ...` |
| 🔍 **视频解析** | 标题、作者、时长、发布时间、点赞/评论/收藏/分享、背景音乐、广告标识 | `douyin-kit video extract` |
| 📸 **关键帧截图** | 按时间轴精确 seek，只截视频画面，时间点可自定义 | 同上 |
| 🎙️ **语音转录** | 本地 `faster-whisper`（免费离线），或任意 OpenAI 兼容 API | 同上 |
| 🖼️ **画面文字** | OCR 识别烧录字幕，补足「信息在画面上」的教程类视频 | 同上 |
| 📝 **报告生成** | 元数据表 + 分镜表（时间点 / 截图 / 画面文字 / 口播四栏对照）+ 全文转录 | 同上 |
| 📦 **批量处理** | 多个链接 / 文件 / 整个账号主页，输出汇总索引 `index.md` | `douyin-kit video batch` |
| 📚 **主页抓取** | 抓取账号主页作品列表（ID + 标题） | `douyin-kit profile list` |
| 🤖 **MCP Server** | 作为工具接入 WorkBuddy / Claude / Cursor 等 Agent | `python -m douyin_kit.mcp_server` |

> **核心价值**：把「刷视频 → 看内容 → 记笔记」变成一条可复现、可批量的命令。

---

## 🏗️ 架构

```mermaid
flowchart LR
    subgraph UI["入口层"]
        CLI["⌨️ CLI<br/>douyin-kit"]
        MCP["🤖 MCP Server"]
    end

    subgraph CORE["核心层 douyin_kit"]
        B["browser.py<br/>浏览器 / 扫码登录"]
        D["dm.py<br/>私信"]
        V["video.py<br/>解析 / 截帧 / 下载"]
        T["transcribe.py<br/>语音转录"]
        O["ocr.py<br/>画面文字识别"]
        R["report.py<br/>Markdown 报告"]
    end

    subgraph EXT["外部依赖"]
        DY["🌐 抖音网页版"]
        WH["🧠 faster-whisper<br/>或 OpenAI API"]
        RC["🔤 RapidOCR<br/>本地 ONNX"]
    end

    CLI --> CORE
    MCP --> CORE
    B --> DY
    V --> DY
    V --> T
    V --> O
    T --> WH
    O --> RC
    T --> R
    O --> R
    D --> DY
    B -.登录态.-> D
    B -.登录态.-> V

    style UI fill:#eff6ff,stroke:#3b82f6
    style CORE fill:#f0fdf4,stroke:#22c55e
    style EXT fill:#fff7ed,stroke:#f97316
```

---

## 🚀 快速开始

### 环境要求

| 项目 | 要求 |
|:---|:---|
| Python | 3.10 及以上 |
| 浏览器 | Chrome / Edge 任一（或 Playwright 自带 Chromium） |
| 系统 | Windows / macOS / Linux |
| 手机 | 安装抖音 App（用于扫码登录） |

### 1️⃣ 安装

```bash
git clone git@github.com:Dylanqxh/douyin-content-kit.git
cd douyin-content-kit

pip install -e ".[all]"
playwright install chromium
```

> `[all]` 包含本地转录 + 画面文字识别（OCR）+ MCP。只要基础功能可装 `pip install -e .`。
> 国内下载 Chromium 慢可用镜像：
> `PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright playwright install chromium`

### 2️⃣ 登录（只需一次）

```bash
douyin-kit login
```

弹出浏览器后用**手机抖音 App 扫码**。登录态保存在 `~/.douyin_kit/storage.json`，
后续命令自动复用；过期了重跑一次即可。

### 3️⃣ 用起来

```bash
# 一键提取视频 → 截图 + 画面文字 + 转录 + 报告
douyin-kit video extract https://v.douyin.com/xxxx/

# 批量：多个链接 / 文件 / 整个账号主页
douyin-kit video batch <url1> <url2>
douyin-kit video batch --user <主页url> --limit 10

# 私信
douyin-kit dm list
douyin-kit dm send 张三 "你好"
```

---

## 📦 一条命令产出什么

```bash
douyin-kit video extract https://v.douyin.com/xxxx/ --frames 8
```

生成的目录结构：

```text
output/
└── 7714268264351763739_视频标题/
    ├── report.md              ← 主报告（可直接交付）
    ├── meta.json              ← 原始元数据
    ├── images/                ← 关键帧截图
    │   ├── frame_000.50s.png
    │   ├── frame_009.00s.png
    │   ├── frame_020.92s.png
    │   └── ...
    └── media/
        └── media.m4a          ← 抽出的音频（自动从视频压缩，约 2~3MB）
```

> 下载的合流视频通常有几十 MB，工具会用 ffmpeg **立即抽出音频后删除原视频**，
> 磁盘只留几 MB 的 `media.m4a`。需要保留原视频时加 `--keep-video`。

### 报告里的「分镜表」

工具会把**时间点**、**截图**、**该时刻的画面文字（OCR）**、**口播（转录）** 自动对齐：

| 时间点 | 画面（截图内容） | 画面文字（OCR） | 该时刻口播（转录） |
|:---|:---|:---|:---|
| `00:00.50` | 俯拍桌面：产品平放，旁边摊开说明书 | 3 分钟看懂怎么选 | 这是一款主打便携的家用小电器 |
| `00:09.00` | 产品面板特写，指示灯亮起 | 容量 1.5L | 容量比上一代提升了一升 |
| `00:38.00` | 手部演示操作，画中画同步讲解 | 一键切换三种模式 | 一个按键就能切换三种模式 |
| `01:02.00` | 产品全景 + 箭头指向购买入口 | 活动价 299 | 活动期间下单还送配件套装 |

> 报告实际渲染时，第二列是**真实截图图片**，此处以文字描述示意。
> 完整样例见 [`examples/sample_report.md`](examples/sample_report.md)

---

## 🎯 命令参考

### `login`

| 命令 | 作用 |
|:---|:---|
| `douyin-kit login` | 扫码登录，保存登录态 |

### `dm` · 私信

| 命令 | 作用 |
|:---|:---|
| `douyin-kit dm list` | 列出私信会话 |
| `douyin-kit dm read <联系人> --limit 20` | 读取最近 N 条消息 |
| `douyin-kit dm send <联系人> "<内容>"` | 发送私信 |

### `video` · 视频

| 参数 | 说明 | 默认值 |
|:---|:---|:---|
| `<url>` | 视频链接（支持 `v.douyin.com` 短链） | 必填 |
| `--out DIR` | 输出目录 | `output` |
| `--at 0,5,15` | 指定截图时间点（秒） | — |
| `--frames N` | 未指定 `--at` 时均匀截取帧数 | `8` |
| `--no-transcribe` | 只截图不转录（更快） | `false` |
| `--keep-video` | 保留下载的原始视频（默认抽完音频即删除） | `false` |
| `--no-ocr` | 跳过画面文字识别 | `false` |
| `--backend local\|api` | 转录后端 | `local` |
| `--model NAME` | 模型名或本地模型目录 | `small` |
| `--language zh` | 转录语言 | `zh` |

### `video batch` · 批量

| 用法 | 说明 |
|:---|:---|
| `douyin-kit video batch <url1> <url2> ...` | 直接传多个链接 |
| `douyin-kit video batch --file urls.txt` | 从文件读取（每行一个，`#` 开头为注释） |
| `douyin-kit video batch --user <主页url> --limit 10` | 抓账号主页作品批量处理 |

批量结束会生成 `index.md` 汇总表：

| # | 视频 | 时长 | 截图 | 转录 | 状态 |
|---|---|---|---|---|---|
| 1 | [秋日里的青山绿野](…/report.md) | 22.53s | 2 | 0 段 | ✅ |
| 2 | [这次劲好像使大了](…/report.md) | 22.27s | 2 | 18 段 | ✅ |
| 3 | https://www.douyin.com/video/7185912 | - | - | - | ❌ 未能解析视频 ID |

单个失败不影响其它，失败原因会记在索引里。用 `--delay` 控制间隔（默认 2 秒）。

### `profile` · 账号主页

| 命令 | 作用 |
|:---|:---|
| `douyin-kit profile list <主页url> --limit 20` | 抓取作品列表（ID + 标题） |

---

## 🎙️ 转录模型怎么选

| 模型 | 体积 | 速度 | 中文准确率 | 建议 |
|:---|:---:|:---:|:---:|:---|
| `tiny` | ~75MB | ⚡ 极快 | ⭐⭐ | 快速预览 |
| `base` | ~150MB | 🚀 快 | ⭐⭐⭐ | 日常试跑 |
| `small` | ~500MB | 🚗 中 | ⭐⭐⭐⭐ | **默认推荐** |
| `medium` | ~1.5GB | 🐢 慢 | ⭐⭐⭐⭐⭐ | 要求高准确率 |
| `large-v3` | ~3GB | 🐌 很慢 | ⭐⭐⭐⭐⭐ | 极致准确率 |

首次运行会自动下载模型（默认走国内镜像 `hf-mirror.com`）。
下载失败可手动下载后 `--model <本地目录>`，详见 [FAQ](docs/FAQ.md)。

---

## 🖼️ 画面文字 vs 语音转录

两类信息互补，工具会同时提取、并列呈现：

| | 🎙️ 语音转录 | 🖼️ 画面文字（OCR） |
|:---|:---|:---|
| 来源 | 口播声音 | 烧录字幕 |
| 擅长 | 剧情、科普口播、vlog | 教程、步骤演示、参数说明 |
| 实测同一帧 | `國里加牛奶糖 鹽 麵粉 煎腳圓不腳圓就主會結乾粉膩` | `不搅匀就煮，会结干粉粒` |
| 原因 | 语音识别要过声学模型，受口音/语速影响 | 字幕本身就是文字，直接认字 |

> **教程类视频**（美食、手工、软件操作）口播往往只有寥寥几句，关键步骤全压在字幕上。
> 这类视频单靠转录拿不到内容，有了 OCR 才完整。不需要时加 `--no-ocr` 关闭。

---

## 🔌 接入 MCP

任何支持 MCP 的客户端都可以把本工具当工具调用。

```json
{
  "mcpServers": {
    "douyin-kit": {
      "command": "python",
      "args": ["-m", "douyin_kit.mcp_server"]
    }
  }
}
```

| 工具 | 作用 |
|:---|:---|
| `list_conversations` | 列出私信会话 |
| `read_messages` | 读私信 |
| `send_message` | 发私信 |
| `search_user` | 搜索用户 |
| `extract_video` | 视频一键提取（截图 + 画面文字 + 转录 + 报告） |

> 所有工具均为原生 `async def`，共用同一事件循环。
> （早期实现每个调用 `asyncio.run()` 新建循环，会导致第二次调用时 Playwright 浏览器失效——已修复。）

---

## ⚙️ 工作原理

```mermaid
sequenceDiagram
    autonumber
    participant U as 用户
    participant K as douyin-kit
    participant D as 抖音网页版
    participant W as faster-whisper
    participant O as RapidOCR

    U->>K: video extract <url>
    K->>D: 打开视频页（已登录）
    D-->>K: aweme/detail（元数据 + play_addr）
    K->>D: 确保播放，currentTime = t，等 seeked
    K->>K: 截取 <video> 区域 → images/
    K->>O: 识别关键帧画面文字
    O-->>K: 烧录字幕
    K->>D: context.request 下载 play_addr（带 Referer）
    K->>K: ffmpeg 抽音频（删除原视频，90MB→2MB）
    K->>W: 转录
    W-->>K: 带时间戳的文本片段
    K->>K: 时间点 × 截图 × 画面文字 × 转录 对齐
    K-->>U: report.md + meta.json + images/
```

关键技术点：

1. **登录态**：Playwright 扫码登录，`storage_state` 持久化，跨命令复用；
2. **媒体地址**：以详情接口 `aweme_detail.video.play_addr` 为准——它一定属于当前视频。
   早期版本靠监听网络请求抓流，连续处理多个视频时会把**相邻视频的预加载流**误认成当前视频（串号）；
3. **流路径变体**：合流地址有 `tos-cn-ve-15`、`tos-cn-ve-0015c800` 等多种形式，
   统一按 `/video/tos/` 识别，不能硬编码某一种；
4. **下载**：媒体 URL 带签名会过期，用**浏览器上下文请求**（带 Referer）最稳，避免 403；
   下载后用 ffmpeg 抽音频并删掉原视频（90MB → 2MB）；
5. **截图**：先确保视频**正在播放**（未播放时不加载媒体流、`currentTime` 也拖不动），
   再 `currentTime = t` + 等 `seeked`，只截 `<video>` 区域；
6. **画面文字**：对关键帧做 OCR，只排除边缘播放器 UI，识别烧录字幕；
7. **报告**：把时间点、截图、OCR 文字、覆盖该时刻的转录对齐成 Markdown 分镜表。

---

## ❓ 常见问题

完整问答见 **[docs/FAQ.md](docs/FAQ.md)**，高频问题速览：

| 问题 | 解决 |
|:---|:---|
| 浏览器启动失败 | 装 Chrome/Edge，或 `playwright install chromium` |
| 未抓到媒体流 | 确认不是 headless 模式、登录态有效 |
| 媒体下载 403 | URL 有时效，工具内部现抓现用；手动复制的 URL 会失效 |
| 下载模型 502 / 卡住 | 已默认走 hf-mirror 并绕过代理；仍失败见 FAQ 手动下载 |
| 转录为空 | 报告会写明原因（无音轨 / 纯音乐 / 确实没说话），不是静默失败 |
| 教程类内容拿不到 | 已内置 OCR 读烧录字幕，教程关键步骤在画面上也能提取 |
| 发消息显示多条 | 会话列表摘要重复计入，以聊天气泡数为准 |

---

## ⚠️ 已知限制

- **必须使用有头模式**：headless 下播放器不加载媒体流，抓不到音频（本项目默认有头）。
- **抖音改版会导致选择器失效**：私信逻辑集中在 `dm.py`，视频在 `video.py`，改版后按注释更新即可。
- **部分视频没有口播**：纯音乐/纯动作类视频只能拿到画面文字（OCR），报告会标注具体原因。
- **高频操作可能触发风控**：请低频、人工复核。
- **网页版与手机 App 存在差异**：网页版看不到信息流广告角标。

---

## 🛡️ 合规与免责

- 本项目仅用于**个人学习与研究**，通过浏览器自动化模拟人工操作公开页面。
- 请遵守抖音用户协议及当地法律法规，**不得用于**群发营销、骚扰、刷量、
  侵犯他人隐私等用途。
- 自动化操作存在**被限流或账号异常**的风险，请使用测试账号并自负后果。
- 本项目不提供任何账号凭证，登录态仅保存在你本机。

---

## 📁 目录结构

```text
douyin-content-kit/
├── src/douyin_kit/
│   ├── browser.py       # 浏览器管理与扫码登录
│   ├── dm.py            # 私信：会话 / 读 / 发
│   ├── video.py         # 视频解析、截帧、媒体下载、抽音频
│   ├── transcribe.py    # 转录（faster-whisper / API）
│   ├── ocr.py           # 画面文字识别
│   ├── report.py        # Markdown 报告生成
│   ├── cli.py           # 命令行入口（extract / batch）
│   └── mcp_server.py    # MCP Server
├── docs/FAQ.md          # 常见问题
├── examples/            # 输出样例
├── skill/SKILL.md       # Agent Skill 定义
├── tests/test_smoke.py  # 冒烟测试
├── pyproject.toml
└── LICENSE
```

---

## 🧪 开发

```bash
pip install -e ".[all]"
playwright install chromium

# 语法检查
python -m compileall src

# 冒烟测试（不依赖网络与登录）
python tests/test_smoke.py
```

欢迎提 Issue / PR。抖音页面结构变化较快，如发现选择器失效，
欢迎按 `dm.py` / `video.py` 里的注释补充修正。

---

## 📄 License

[MIT](LICENSE)
