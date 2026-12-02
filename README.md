<div align="center">

# chat-digest

**A cross-platform local chat digest Agent Skill (`SKILL.md`) for WeChat & QQ — unified read-only provider architecture for daily Markdown & JSON summaries · 微信/QQ 跨平台聊天日报**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)](./scripts/digest.py)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-SKILL.md-10B981)](./SKILL.md)
[![Architecture](https://img.shields.io/badge/Local--First-Read--Only%20%7C%20OneBot%2011-0EA5E9)](#platform-matrix--prerequisites)

<p>
  <strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a>
</p>

</div>

---

## Why This Exists

Important deadlines and announcements get buried under hundreds of "+1", "received", and promotional messages across WeChat and QQ groups every day. **chat-digest** separates platform-specific message reading (`ChatProvider`) from denoising, deadline detection, and daily report generation—producing clean `<YYYY-MM-DD>.md` and `.json` digests locally without ever sending messages or uploading chat logs.

![chat-digest preview](./assets/preview.svg)

---

## Key Features & Architecture

- **Decoupled `ChatProvider` Abstraction (`scripts/chat_provider.py`)**: Upper-layer normalization, filtering, and reporting (`digest.py`) depend only on `doctor()`, `list_chats()`, and `fetch()`—adding a new chat platform requires zero changes to the digest engine.
- **Noise Reduction & Signal Scoring**: Drops short acknowledgments (`已填` / `收到` / `+1` / emojis) and promo spam (unless `@所有人`), ranks strong action signals (`截止`, `报名`, `提交`, `缴费`, `考试`, `作业`) vs. weak signals (promoted only when paired with a date/time clue).
- **Honest Status Reporting**: Each provider reports explicit readiness via `doctor()`; unavailable platforms are clearly marked `未就绪` in the digest with reasons—never fabricated.
- **Pipeline Handoff (`run_daily.py --json`)**: Emits `BRIEF_JSON` summaries for LLM post-processing and feeds structured `<YYYY-MM-DD>.json` reports straight into [todo-sync](https://github.com/gleasonzheng-jpg/todo-sync).

```mermaid
flowchart LR
    P1["provider_wechat.py (wechat-cli)"] --> I["ChatProvider Interface (doctor / list_chats / fetch)"]
    P2["provider_qq.py (decrypted nt_msg.db)"] --> I
    P3["provider_qq_onebot.py + onebot_sink.py (OneBot 11)"] --> I
    I --> E["digest.py (Denoise + Signals + Deadlines)"]
    E --> O1["~/Documents/每日消息汇总/YYYY-MM-DD.md"]
    E --> O2["YYYY-MM-DD.json -> todo-sync"]
```

---

## Example Output

<details>
<summary>View sample doctor check & generated daily digest Markdown (synthesized example)</summary>

**`python3 -S scripts/digest.py doctor`**

```text
[OK ] 微信   wechat-cli 就绪，20 个库可读
        keys: ~/.wechat-cli/all_keys.json
[NO ] QQ     nt_msg.db 为 SQLCipher 加密且 QQ.app 为 hardened runtime；可配置 decrypted_dir 或改用 OneBot
```

**Generated `<YYYY-MM-DD>.md` Digest Excerpt**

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

## Platform Matrix & Prerequisites

| Provider | Mechanism | Prerequisites | Status / Notes |
|---|---|---|---|
| **WeChat (`provider_wechat.py`)** | Local SQLite read via `wechat-cli` | [py-wechat-cli](https://github.com/jidechao/py-wechat-cli) (`0.2.4+`) + `~/.wechat-cli/all_keys.json` | ✅ Ready offline without requiring WeChat UI open |
| **QQ Local (`provider_qq.py`)** | Direct read of plaintext / decrypted `nt_msg.db` | Plaintext DB or `providers.qq.decrypted_dir` snapshot | ⚙️ Requires pre-decrypted snapshot (macOS QQ uses hardened runtime) |
| **QQ OneBot (`provider_qq_onebot.py`)** | Consumes OneBot 11 HTTP POST events | `onebot_sink.py` + OneBot 11 backend (e.g., LLBot / SnowLuma) | ⚙️ Ready when backend posts events to `127.0.0.1:8788` |

> **Tip**: If enabling `qq_onebot`, disable `providers.qq.enabled` in `~/.chat-access/config.json` to avoid duplicate QQ provider entries.

---

## Quick Start

### 1. Install & Configure

```bash
git clone https://github.com/gleasonzheng-jpg/chat-digest.git

# Symlink for Antigravity / Gemini CLI
ln -s "$(pwd)/chat-digest" ~/.gemini/config/skills/chat-digest

# Or copy to Claude Code / WorkBuddy
cp -R chat-digest ~/.workbuddy/skills/chat-digest
```

Create `~/.chat-access/config.json`:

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

### 2. Run Digest Commands

```bash
cd scripts

python3 -S digest.py doctor                   # Check platform connectivity
python3 -S digest.py list                     # List active chats
python3 -S digest.py run --date 2026-11-13    # Build digest for a specific date
python3 -S run_daily.py                       # Build yesterday's digest (for cron)
python3 -S run_daily.py --json                # Print BRIEF_JSON for LLM summary
```

Optional OneBot 11 local event sink (configure your protocol adapter's HTTP POST target to `http://127.0.0.1:8788/`):

```bash
python3 -S scripts/onebot_sink.py --port 8788
```

---

## Repository Structure

```text
chat-digest/
├── SKILL.md                          # Skill instructions, CLI usage & boundaries
├── assets/
│   └── preview.svg                   # Architecture preview graphic
├── references/
│   └── providers.md                  # Platform scope, QQ constraints & cron workflow
├── scripts/
│   ├── chat_provider.py              # ChatProvider abstract base class & Message schema
│   ├── digest.py                     # Platform-agnostic denoise, scoring & report builder
│   ├── run_daily.py                  # Daily cron entry point (defaults to yesterday)
│   ├── provider_wechat.py            # WeChat read-only provider via wechat-cli
│   ├── provider_qq.py                # QQ local DB provider (plaintext / decrypted_dir)
│   ├── provider_qq_onebot.py         # QQ OneBot 11 event provider
│   └── onebot_sink.py                # Lightweight local OneBot 11 HTTP event sink
├── LICENSE
├── README.md
└── README.zh-CN.md
```

---

## Privacy & Boundaries

- **Strictly Read-Only**: Never sends, replies to, or alters any message.
- **Local-First**: Chat histories and decryption keys remain exclusively on your machine.
- **Honest Failure Modes**: Unreachable platforms are reported transparently via `doctor()`.

---

## Related Agent Skills

Explore the complete suite at [gleasonzheng-jpg](https://github.com/gleasonzheng-jpg):

| Skill | Focus | Links |
|---|---|---|
| **prompt-enhancer** | Intent-preserving prompt optimizer & deterministic validator | [Repo](https://github.com/gleasonzheng-jpg/prompt-enhancer) · [中文](https://github.com/gleasonzheng-jpg/prompt-enhancer/blob/main/README.zh-CN.md) |
| **wechat-video-digest** | WeChat articles & videos → fact-checked Obsidian notes | [Repo](https://github.com/gleasonzheng-jpg/wechat-video-digest) · [中文](https://github.com/gleasonzheng-jpg/wechat-video-digest/blob/main/README.zh-CN.md) |
| **xhs-science-digest** | Xiaohongshu science posts → verified Obsidian cards | [Repo](https://github.com/gleasonzheng-jpg/xhs-science-digest) · [中文](https://github.com/gleasonzheng-jpg/xhs-science-digest/blob/main/README.zh-CN.md) |
| **chat-digest** | Cross-platform WeChat & QQ local daily chat digest | [Repo](https://github.com/gleasonzheng-jpg/chat-digest) · [中文](./README.zh-CN.md) |
| **todo-sync** | Actionable todo extractor, outbox contract & guarded QQ bot | [Repo](https://github.com/gleasonzheng-jpg/todo-sync) · [中文](https://github.com/gleasonzheng-jpg/todo-sync/blob/main/README.zh-CN.md) |

## License

[MIT](./LICENSE)
