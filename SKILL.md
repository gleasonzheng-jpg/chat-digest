---
name: chat-digest
description: 跨平台本地聊天记录汇总（微信 / QQ）。把「取消息」抽象成统一 provider 接口，按天生成日报：概览、待办信号、链接资料、活跃会话。当用户说「汇总今天的微信/QQ消息」「昨天聊了什么重要的」「每日消息日报」「接入 QQ 消息」时使用。
---

# chat-digest · 跨平台聊天日报

## 这套东西解决什么问题

「读微信」和「读 QQ」的差异不在汇总逻辑，而在**数据从哪来、能不能读**。所以这里把能力拆成两层：

```
上层（平台无关）  digest.py  →  归一化 / 降噪 / 信号提取 / 出日报
                        ↑ 只依赖 ChatProvider 接口
下层（平台相关）  provider_wechat.py   provider_qq.py
                 各自解决：数据目录、解密、字段解析、能不能读
```

新增一个平台 = 新写一个 `@register` 的 provider，上层一行不用改。

## 统一接口（chat_provider.py）

| 成员 | 作用 |
|---|---|
| `doctor() -> ProviderStatus` | 显式声明「能不能读、为什么不能」 |
| `list_chats() -> list[ChatRef]` | 会话清单，带 `last_ts` 供上层跳过冷会话 |
| `fetch(chat, start, end) -> list[Message]` | 只取时间窗内消息，不做判断 |
| `Message.kind` | text / link / image / file / other，供降噪分派 |

`digest.py` 的降噪规则：去掉「已填/收到/+1/表情」这类回应，按强信号词（截止/报名/提交/招募/缴费/考试/作业…）与弱信号词（活动/讲座/签到…）分级，弱信号必须同时出现日期线索才算待办；商业推广（小程序/接龙/满减/礼遇）默认排除，除非是 `@所有人`。

## 用法

```bash
PY=python3
cd ~/.workbuddy/skills/chat-digest/scripts

$PY -S digest.py doctor                  # 各平台连通性
$PY -S digest.py list                    # 会话清单
$PY -S digest.py run --date 2026-11-13    # 指定某天
$PY -S run_daily.py                       # 默认「昨天」，定时任务用这个
$PY -S run_daily.py --json                # 附带 BRIEF_JSON 摘要，便于模型二次加工
```

产物：`~/Documents/每日消息汇总/<日期>.md` 与同名 `.json`。

## 各平台状态（当前机器）

| 平台 | 状态 | 依据 |
|---|---|---|
| 微信 | ✅ 就绪 | `wechat-cli` 0.2.4 + `~/.wechat-cli/all_keys.json`（20/20 库 HMAC 通过） |
| QQ（本地库） | ⛔ 未就绪 | `nt_msg.db` = 1024 字节自定义头 + SQLCipher4；密钥需 LLDB 断 `nt_sqlite3_key_v2` 取得 |
| QQ（OneBot） | ⚙️ 待接后端 | `provider_qq_onebot.py` + `onebot_sink.py` 已就绪，接 LLBot/SnowLuma 即可用 |

QQ 两条路的启用方式：

- 本地库：取到 16 字节密钥 → 解密到某目录 → 配置 `providers.qq.decrypted_dir`
- 在线事件：启动 `onebot_sink.py --port 8788`，在协议端把 HTTP 上报指向它，配置 `providers.qq_onebot.enabled=true`（同时把 `providers.qq.enabled` 关掉，避免两个同名 provider 重复采集）

详见 `references/providers.md`。

## 配置

`~/.chat-access/config.json`

```json
{
  "output_dir": "~/Documents/每日消息汇总",
  "providers": {
    "wechat": {"enabled": true, "limit": 500, "timeout": 180},
    "qq": {"enabled": true, "decrypted_dir": null, "limit": 500}
  }
}
```

## 边界

- 只读：不发送、不回复、不改任何消息
- 本地：不外传聊天内容与密钥
- 诚实：读不到就报 `未就绪` 并说明原因，绝不编造平台内容
