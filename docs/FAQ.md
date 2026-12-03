# 常见问题（FAQ）

## 安装与登录

### Q: `playwright install chromium` 下载很慢 / 失败

用国内镜像：

```bash
# Windows (PowerShell)
$env:PLAYWRIGHT_DOWNLOAD_HOST="https://npmmirror.com/mirrors/playwright"
playwright install chromium

# macOS / Linux
PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright playwright install chromium
```

### Q: 登录时浏览器启动失败 / 报"所有浏览器启动方式均失败"

本项目会自动尝试：系统 Chrome → 系统 Edge → Playwright 自带 Chromium。
如果都失败，请先确认本机装了 Chrome 或 Edge，或执行 `playwright install chromium`。

### Q: 登录态多久过期？

抖音的会话 Cookie 有效期不固定，通常数天到数周。命令报"未登录"时重跑
`douyin-kit login` 即可。登录态文件在 `~/.douyin_kit/storage.json`，
**不要提交到 Git**。

---

## 视频提取

### Q: 提示"未抓到媒体流"

按顺序排查：

1. **是否 headless 模式？** headless 下播放器不加载媒体流，必须用有头模式（本项目默认）。
2. **登录态是否有效？** 重跑 `douyin-kit login`。
3. **视频是否可正常播放？** 有些视频有地区/权限限制。
4. **页面是否加载完？** 网络慢时可在 `resolve()` 里调大 `wait` 参数。

### Q: 媒体下载 403

媒体 URL 带签名且有时效。本项目在**解析后立即下载**，正常不会 403。
如果你手动复制 URL 隔很久再用，一定会失效——必须现抓现用。

### Q: 一次处理很多视频

```bash
# 方式一：直接传多个链接
douyin-kit video batch <url1> <url2> <url3>

# 方式二：从文件读取（每行一个，# 开头为注释）
douyin-kit video batch --file urls.txt

# 方式三：直接抓某个账号的主页作品
douyin-kit video batch --user <主页url> --limit 20
```

- 批量结束会在输出目录生成 `index.md` 汇总表（时长/截图数/转录段数/状态）。
- **单个失败不影响其它**，失败原因会写进索引。
- 相邻视频默认间隔 2 秒，用 `--delay` 调整。不建议低于 1 秒，容易触发风控。

### Q: 截图是黑屏 / 只有播放按钮

- 黑屏：seek 后还没渲染完。本项目已等待 `seeked` 事件 + 0.8s，若仍黑屏可加大等待。
- 播放按钮：网页播放器在暂停状态会叠加播放按钮图标，**属于播放器 UI，不是视频内容**。

### Q: 转录结果为空

报告会给出**具体原因**，不会只留一个空白：

| 报告里的提示 | 含义 |
|:---|:---|
| 视频不含音轨，无可转录内容 | 图文/默片类，只能看截图 |
| 检测到音频但未识别出人声 | 纯音乐、现场环境音、无口播视频 |
| 音频中未检测到人声 | 有音轨，但确实没人说话 |

其它排查：

- 语言不是中文 → 用 `--language en` 等指定。
- 识别不准 → 试试 `--model medium` 提高识别率。

### Q: 下载的视频文件很大

不会。工具会用 ffmpeg **立即抽出音频并删除原视频**，
例如 4 分钟的视频（原 90MB）抽出后只剩约 2MB 的 `media.m4a`。

需要保留原始视频时加 `--keep-video`。

### Q: 首次运行下载模型报 502 / 一直卡住

本项目默认使用 **hf-mirror.com** 国内镜像，并会自动把该域名加入
`NO_PROXY`（避免本地代理/梯子拦截导致 502）。如果仍然失败，手动下载模型：

```bash
# 以 tiny 模型为例
mkdir whisper-tiny && cd whisper-tiny
for f in config.json model.bin tokenizer.json vocabulary.txt; do
  curl -L -o "$f" "https://hf-mirror.com/Systran/faster-whisper-tiny/resolve/main/$f"
done

# 然后把 --model 指向这个目录
douyin-kit video extract <url> --model ./whisper-tiny
```

其它模型把 URL 里的 `faster-whisper-tiny` 换成
`faster-whisper-base` / `faster-whisper-small` / `faster-whisper-medium` 即可。

### Q: 转录太慢

- 换小模型：`--model base` 或 `--model tiny`。
- 有 GPU 的可改 `transcribe.py` 里的 `device="cuda"`。
- 或用 API 后端：`--backend api`。

---

## 画面文字识别（OCR）

### Q: OCR 和转录有什么区别？都要开吗？

| | 转录 | OCR |
|:---|:---|:---|
| 来源 | 声音（口播） | 画面（烧录字幕） |
| 擅长 | 剧情、口播科普、vlog | 教程、演示、步骤类 |
| 实测 | `國里加牛奶糖 鹽 麵粉`（识别偏差） | `不搅匀就煮，会结干粉粒`（准确） |

**建议都开**。教程类视频口播往往只有几句，关键步骤全在字幕上；
而 OCR 直接读字，比语音识别更准。不想用时加 `--no-ocr`。

### Q: OCR 没识别到文字

- 视频本身没有烧录字幕（纯实拍无字幕）→ 正常，只能靠转录。
- 字幕在画面边缘被过滤掉了 → 工具会排除顶部 5%、底部 5% 和竖屏右侧 15%（这些位置通常是播放器 UI）。
- 字幕太小/太模糊 → 提高关键帧密度：`--frames 12`，让更多帧参与识别。

### Q: 没装 OCR 依赖会怎样？

不会报错，只是跳过 OCR 并在命令行提示。需要时安装：

```bash
pip install "douyin-content-kit[ocr]"
```

---

## 私信

### Q: 会话列表为空 / 找不到联系人

1. 确认登录态有效。
2. 抖音私信页地址已从 `/messages` 改为 `/chat?isPopup=1`，本项目已适配；
   若抖音再次改版，修改 `browser.py` 里的 `MESSAGES_URL`。
3. 会话列表需要加载时间，本项目已加等待 + 重试；网络慢时可调大等待。

### Q: 消息发出去了但显示多条

抖音会话列表的"最后一条消息"摘要会重复计入 DOM 文本统计，
**以聊天窗口里的气泡数为准**，通常实际只发了 1 条。

### Q: 发送按钮点不到

发送键是 `<svg class="... e2e-send-msg-btn">`，不是普通 button。
若抖音改版导致选择器失效，更新 `dm.py` 里 `_click_send` 的选择器列表。

---

## 平台与合规

### Q: 会不会被封号？

浏览器自动化存在被风控的风险。建议：
- 用测试账号先试；
- 低频、间隔操作，不要短时间大量发送；
- 内容人工复核，不做群发营销。

### Q: 能抓取别人主页全部作品吗？

`profile list` 通过滚动加载，能拿到公开的作品列表（ID + 标题）。
批量解析每个视频时请控制频率。
