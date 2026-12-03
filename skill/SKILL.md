---
name: douyin-content-kit
description: 抖音内容处理工具箱。当用户需要：发送/读取抖音私信、抓取某个抖音视频的关键帧截图、把视频口播转成文字、提炼视频内容并生成 Markdown 文档、批量查看某账号主页作品时使用。触发词：抖音私信、抖音视频、口播转文字、视频提炼、抖音截图、抖音账号作品。
---

# douyin-content-kit

基于 Playwright 操作网页版抖音，提供私信、视频解析、截图、转录、报告生成能力。

## 前置条件

1. 已安装：`pip install -e ".[all]"` 且 `playwright install chromium`
2. 已登录：`douyin-kit login`（扫码一次，登录态存 `~/.douyin_kit/storage.json`）
3. **必须使用有头模式**（默认即是），headless 抓不到媒体流

## 命令速查

```bash
# 私信
douyin-kit dm list
douyin-kit dm read <联系人> --limit 20
douyin-kit dm send <联系人> "<内容>"

# 视频一键提取（截图 + 画面文字 + 转录 + 报告）
douyin-kit video extract <url>
douyin-kit video extract <url> --at 0,3,8,30,60
douyin-kit video extract <url> --no-transcribe
douyin-kit video extract <url> --backend api --api-key sk-xxx

# 批量
douyin-kit video batch <url1> <url2> <url3>
douyin-kit video batch --user <主页url> --limit 10

# 账号主页作品列表
douyin-kit profile list <主页url> --limit 20
```

## 典型任务模板

### 1. 用户发来一个抖音视频链接，要提炼内容

```bash
douyin-kit video extract "<链接>"
```

然后读取输出目录下的 `report.md`（含元数据、分镜表、全文转录），
基于转录内容做提炼：
- 一句话主题
- 核心观点/卖点（分点）
- 结构拆解（开头钩子 / 中段 / 结尾）
- 关键数据（价格、参数等，注明是「视频里出现过的表述」）

### 2. 用户要发私信给某人

```bash
douyin-kit dm send "<昵称>" "<内容>"
```

发送前先 `douyin-kit dm list` 确认联系人在列表中，避免发错人。

### 3. 用户要分析某账号的一批视频

```bash
douyin-kit profile list "<主页url>" --limit 20
# 再对感兴趣的视频逐个 extract
```

## 注意事项

- 抖音媒体 URL 带签名会过期，工具内部现抓现用，不要缓存 URL 复用
- 转录为语音识别结果，数字/同音字可能有误差，重要内容以原视频为准
- 视频若为纯音乐/无口播，转录为空属正常
- 价格、参数等口径只作为「视频里出现过的表述」，不要当作真实售价
- 合规：仅用于个人研究，禁止群发营销、骚扰、刷量
