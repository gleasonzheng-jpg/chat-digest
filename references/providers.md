# 两条接入链路的功能范围

## 共同点（上层，平台无关）

| 能力 | 实现 |
|---|---|
| 会话枚举 | `list_chats()`，带 `last_ts` |
| 时间窗取消息 | `fetch(chat, start, end)` |
| 归一化 | 统一 `Message(platform, chat, sender, ts, kind, text, link)` |
| 降噪 | 回应类、表情、图片占位、商业推广 |
| 信号提取 | 强/弱信号词 + 日期线索 + `@所有人` |
| 产出 | `<日期>.md`（人读）+ `<日期>.json`（机读） |
| 失败处理 | `doctor()` 如实标注，日报里单列「未接入」 |

## 微信链路（已打通）

**取数**：`wechat-cli` 直连本地解密库，不依赖微信是否登录/运行。

| 环节 | 做法 | 状态 |
|---|---|---|
| 密钥 | 微信 4.1.15 走 LLDB 抓 passphrase → PBKDF2-SHA512(256000) 派生，20 个库全部 HMAC 校验通过 | ✅ |
| 存储 | `~/.wechat-cli/all_keys.json`（20 库）、`~/.wcdb-key-tool/wechat-passphrase.json`（600 权限） | ✅ |
| 查询 | `sessions` / `history` / `search` | ✅ |
| 已知限制 | 公众号推文只存标题不存正文；图片/文件不解析内容；全局 `search` 对长文本覆盖不全（因此汇总走 per-chat history） | — |

**注意**：微信当前是 ad-hoc 重签名状态，Dock 双击启动会被 Gatekeeper 拦；重装官方版可恢复，且不影响已取到的密钥与查询能力（查询只读数据库）。

## QQ 链路（代码就绪，数据未通）

**已实现**：目录自动发现（多账号取最新 `nt_msg.db`）、加密探测、明文直读、解密快照读取、表结构自适应（`c2c_msg_table` / `group_msg_table`，按列 id 候选集取时间/正文/发送者）、按会话与时间窗过滤、统一 `Message` 输出。

**当前卡点**：

1. `nt_msg.db` 为 SQLCipher 加密（标准 SQLite 头 + 加密页体，页熵 7.26，`sqlite3` 打开报 `file is not a database`）
2. QQ.app（7.0.3，TEAMID `FN2V63AD2J`）是 hardened runtime + 沙箱签名，`task_for_pid` 被系统拒绝 → 不能像微信那样读内存取钥
3. 唯一可行路径与微信相同：ad-hoc 重签名 + LLDB 抓 PBKDF2 passphrase。但这会让 QQ 也变成「Dock 无法启动」，而 QQ 是日常必用工具，**未经用户明确同意不做**

**启用方式（三选一，都不需要改代码）**：

| 方式 | 操作 |
|---|---|
| A. 已解密快照 | 用任意手段得到明文 `nt_msg.db`，放入某目录，配置 `providers.qq.decrypted_dir` |
| B. 明文库 | 若未来 QQ 版本不再加密，脚本会自动识别为 `plaintext` 并直接读 |
| C. 取钥后解密 | 用户同意重签 QQ 后，用与微信同款流程抓 passphrase，再解密到快照目录，走方式 A |

**验证方式**：`python3 -S digest.py doctor` 里 QQ 从 `未就绪` 变为 `就绪`，再跑 `digest.py list` 能看到真实会话即算接通。

## 定时任务与汇总的关系

```
每天 00:00 触发
   ↓
run_daily.py --date=<昨天>      零点时「今天」还没内容，窗口取刚结束的那一天
   ↓
digest.build()  逐平台 doctor → 有会话活跃的才 fetch → 降噪 → 提信号
   ↓
写 <日期>.md / .json 到 ~/Documents/每日消息汇总/
   ↓
模型读该 md，写 300 字要点（最需要注意的 3 件事 + 活跃概况 + 未接入平台说明）
```

脚本负责「取全、去噪、对齐时间」，模型负责「判断轻重、写人话」，两者不在同一个环节里抢职责。
