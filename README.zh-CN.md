<div align="center">

# chat-digest

**面向 AI Agent 的微信 / QQ 跨平台本地聊天记录汇总 Skill（`SKILL.md`）：统一 `ChatProvider` 接口、分级降噪与每日 Markdown / JSON 日报**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)](./scripts/digest.py)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-SKILL.md-10B981)](./SKILL.md)
[![Architecture](https://img.shields.io/badge/本地优先-只读采集%20%7C%20OneBot%2011-0EA5E9)](#平台适配状态与前置依赖)

<p>
  <a href="./README.md">English</a> · <strong>简体中文</strong>
</p>

</div>

---

## 为什么需要它

微信和 QQ 群每天都有大量“收到 / +1 / 表情 / 小程序推广”，真正的截止通知、报名和作业经常被淹没。**chat-digest** 把“各平台怎么取消息（`ChatProvider`）”与“如何降噪、提取待办信号、出日报（`digest.py`）”彻底解耦，在本地按天输出 `<日期>.md` 和 `.json` 日报，全程只读、绝不外传聊天内容。

![chat-digest 架构预览](./assets/preview.svg)

---

## 核心特性与架构

- **平台无关抽象层（[chat_provider.py](./scripts/chat_provider.py)）**：上层逻辑只依赖 `doctor()`、`list_chats()` 和 `fetch()`，新增平台只需实现并 `@register` 一个新 Provider。
- **分级降噪与信号打分（[digest.py](./scripts/digest.py)）**：过滤“已填/收到/+1/表情”与营销接龙（`@所有人` 除外）；区分强信号词（截止、报名、提交、缴费、考试、作业等）与弱信号词（必须同时含日期线索才入选）。
- **诚实诊断机制**：通过 `doctor()` 显式汇报各平台就绪状态，读不到就直接标 `未就绪` 并写明原因，绝不编造。
- **下游流水线衔接（[run_daily.py](./scripts/run_daily.py)）**：支持 `--json` 输出 `BRIEF_JSON` 摘要供模型二次精炼，同时产出供 [todo-sync](https://github.com/gleasonzheng-jpg/todo-sync) 消费的标准日报 JSON。

```mermaid
flowchart LR
    P1["provider_wechat.py (wechat-cli)"] --> I["ChatProvider 接口 (doctor / list_chats / fetch)"]
    P2["provider_qq.py (解密 nt_msg.db)"] --> I
    P3["provider_qq_onebot.py + onebot_sink.py (OneBot 11)"] --> I
    I --> E["digest.py (降噪 + 信号提取 + 截止线索)"]
    E --> O1["~/Documents/每日消息汇总/YYYY-MM-DD.md"]
    E --> O2["YYYY-MM-DD.json -> todo-sync"]
```

---

## 效果样例

<details>
<summary>查看 doctor 自检输出与生成的每日汇总 Markdown 示例（脱敏合成样例）</summary>

**运行 `python3 -S scripts/digest.py doctor`**

```text
[OK ] 微信   wechat-cli 就绪，20 个库可读
        keys: ~/.wechat-cli/all_keys.json
[NO ] QQ     nt_msg.db 为 SQLCipher 加密且 QQ.app 为 hardened runtime；可配置 decrypted_dir 或改用 OneBot
```

**生成的 `<YYYY-MM-DD>.md` 日报节选**

```markdown
# 每日消息汇总 · 2026-11-13

> 统计窗口 2026-11-13 00:00 → 2026-11-13 23:59 ｜ 生成于 2026-11-14 00:00
> 覆盖平台：微信｜未接入：QQ

## 一、概览

| 指标 | 数值 |
|---|---|
| 有效消息 | 184 条 |
| 活跃会话 | 9 个 |
| 待办/通知类条目 | 3 条 |

## 二、需要处理（含截止/报名/提交等信号）

- **14:20｜课程通知群**（教务老师）
  【群公告】请于 11 月 16 日 18:00 前提交实验分组确认表。
  · 信号：提交、确认
  · 时间线索：11 月 16 日

## 五、平台接入状态

| 平台 | 状态 | 说明 |
|---|---|---|
| 微信 | 就绪 | wechat-cli 本地只读可用 |
| QQ | 未就绪 | 本地库加密，未配置 decrypted_dir |
```

</details>

---

## 平台适配状态与前置依赖

| 接入链路 | 机制 | 前置依赖 | 当前状态与说明 |
|---|---|---|---|
| **微信（[provider_wechat.py](./scripts/provider_wechat.py)）** | `wechat-cli` 直读本地解密库 | [py-wechat-cli](https://github.com/jidechao/py-wechat-cli)（`0.2.4+`）+ `~/.wechat-cli/all_keys.json` | ✅ 开箱可用，不依赖微信客户端在线运行 |
| **QQ 本地库（[provider_qq.py](./scripts/provider_qq.py)）** | 读取明文或已解密快照 `nt_msg.db` | 明文库或配置 `providers.qq.decrypted_dir` | ⚙️ macOS QQ 为 hardened runtime 加密库，需先自行提供明文快照 |
| **QQ OneBot（[provider_qq_onebot.py](./scripts/provider_qq_onebot.py)）** | 消费 OneBot 11 HTTP 上报事件 | 启动 `onebot_sink.py` + 协议端（如 LLBot / SnowLuma） | ⚙️ 协议端上报至 `127.0.0.1:8788` 即可实时接入 |

> **提示**：启用 `qq_onebot` 时，建议把 `~/.chat-access/config.json` 中的 `providers.qq.enabled` 设为 `false`，避免重复采集。

---

## 快速开始

### 1. 安装与配置

```bash
git clone https://github.com/gleasonzheng-jpg/chat-digest.git

# 软链到 Antigravity / Gemini 配置目录
ln -s "$(pwd)/chat-digest" ~/.gemini/config/skills/chat-digest

# 或复制到 Claude Code / WorkBuddy
cp -R chat-digest ~/.workbuddy/skills/chat-digest
```

在 `~/.chat-access/config.json` 中配置输出路径与数据源：

```json
{
  "output_dir": "~/Documents/每日消息汇总",
  "providers": {
    "wechat": { "enabled": true, "limit": 500, "timeout": 180 },
    "qq": { "enabled": false, "decrypted_dir": null, "limit": 500 },
    "qq_onebot": { "enabled": false }
  }
}
```

### 2. 常用命令

```bash
cd scripts

python3 -S digest.py doctor                   # 检查各平台连通性
python3 -S digest.py list                     # 查看活跃会话清单
python3 -S digest.py run --date 2026-11-13    # 生成指定日期日报
python3 -S run_daily.py                       # 汇总昨天（适合定时任务）
python3 -S run_daily.py --json                # 附带 BRIEF_JSON 供模型总结
```

如需接入 OneBot 11 事件上报，运行本地接收器并在协议端填 `http://127.0.0.1:8788/`：

```bash
python3 -S scripts/onebot_sink.py --port 8788
```

---

## 目录结构

```text
chat-digest/
├── SKILL.md                          # Skill 主指令、命令用法与安全边界
├── assets/
│   └── preview.svg                   # 架构预览图
├── references/
│   └── providers.md                  # 微信 / QQ 接入范围、限制与定时任务链路
├── scripts/
│   ├── chat_provider.py              # ChatProvider 抽象基类与 Message 模型
│   ├── digest.py                     # 平台无关汇总、降噪与日报生成引擎
│   ├── run_daily.py                  # 每日定时汇总入口（默认昨天）
│   ├── provider_wechat.py            # 微信只读 Provider（基于 wechat-cli）
│   ├── provider_qq.py                # QQ 本地数据库 Provider
│   ├── provider_qq_onebot.py         # QQ OneBot 11 在线事件 Provider
│   └── onebot_sink.py                # OneBot 11 HTTP 上报本地接收服务
├── LICENSE
├── README.md
└── README.zh-CN.md
```

---

## 隐私与安全边界

- **只读**：不发送、不回复、不修改任何聊天记录。
- **纯本地**：聊天记录与本地密钥不上传任何远端服务。
- **如实反馈**：平台未就绪时明确报错，不编造消息。

---

## 系列 Skill 导航

完整合集见 [gleasonzheng-jpg](https://github.com/gleasonzheng-jpg)：

| Skill | 核心功能 | 传送门 |
|---|---|---|
| **prompt-enhancer** | 结构化提示词增强器与确定性自检 | [仓库](https://github.com/gleasonzheng-jpg/prompt-enhancer/blob/main/README.zh-CN.md) · [English](https://github.com/gleasonzheng-jpg/prompt-enhancer) |
| **wechat-video-digest** | 微信公众号视频与长文深度总结沉淀（Obsidian） | [仓库](https://github.com/gleasonzheng-jpg/wechat-video-digest/blob/main/README.zh-CN.md) · [English](https://github.com/gleasonzheng-jpg/wechat-video-digest) |
| **xhs-science-digest** | 小红书科普视频与图文深度核查沉淀（Obsidian） | [仓库](https://github.com/gleasonzheng-jpg/xhs-science-digest/blob/main/README.zh-CN.md) · [English](https://github.com/gleasonzheng-jpg/xhs-science-digest) |
| **chat-digest** | 微信 / QQ 跨平台本地聊天日报与信号提取 | [仓库](./README.zh-CN.md) · [English](./README.md) |
| **todo-sync** | 聊天待办自动抽取去重、标准 outbox 与 QQ 官方机器人 | [仓库](https://github.com/gleasonzheng-jpg/todo-sync/blob/main/README.zh-CN.md) · [English](https://github.com/gleasonzheng-jpg/todo-sync) |

## License

[MIT](./LICENSE)
