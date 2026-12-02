# chat-digest

一个面向 AI Agent 的**跨平台本地聊天记录汇总 Skill（微信 / QQ）**：通过统一的 `ChatProvider` 接口将“数据采集”与“汇总降噪”彻底解耦，按天生成结构化的 Markdown 与 JSON 日报（含概览、待办信号、链接资料、活跃会话）。

## 架构设计

```text
上层（平台无关）  scripts/digest.py          → 归一化 / 降噪 / 信号提取 / 产出日报
                        ↑ 只依赖 ChatProvider 接口
下层（平台相关）  scripts/provider_wechat.py   (基于 wechat-cli 本地只读查询)
                 scripts/provider_qq.py       (本地明文/已解密 nt_msg.db 只读)
                 scripts/provider_qq_onebot.py + scripts/onebot_sink.py (OneBot 11 在线事件)
```

- **可扩展 Provider**：新增聊天平台只需实现一个 `@register` 的 `ChatProvider` 子类（`doctor()`、`list_chats()`、`fetch()`），上层汇总引擎无需改动。
- **分级降噪与信号提取**：过滤“收到 / 已填 / +1 / 表情”等回应与商业推广（`@所有人` 除外），区分强信号词（截止、报名、提交、缴费、考试、作业等）与弱信号词（需附带日期线索才记为待办）。
- **诚实状态报告**：每个平台通过 `doctor()` 显式声明连通状态与不可用原因，日报中如实标注，绝不编造内容。

## 目录结构

```text
chat-digest/
├── SKILL.md                          # Skill 主指令、命令用法、配置格式与安全边界
├── references/
│   └── providers.md                  # 微信 / QQ 接入链路范围、限制与定时任务说明
├── scripts/
│   ├── chat_provider.py              # ChatProvider 抽象基类与统一数据结构
│   ├── digest.py                     # 平台无关的汇总、降噪、信号提取与日报生成引擎
│   ├── run_daily.py                  # 每日定时汇总入口（默认汇总前一天，支持 --json）
│   ├── provider_wechat.py            # 微信只读 Provider（依赖 wechat-cli）
│   ├── provider_qq.py                # QQ 本地数据库只读 Provider（明文/解密快照）
│   ├── provider_qq_onebot.py         # QQ OneBot 11 事件消费 Provider
│   └── onebot_sink.py                # OneBot 11 HTTP 上报事件本地落盘服务
├── LICENSE
└── README.md
```

## 安装与配置

```bash
git clone https://github.com/gleasonzheng-jpg/chat-digest.git

# 安装到你的 Agent skills 目录（按实际工具选择其一）
ln -s "$(pwd)/chat-digest" ~/.gemini/config/skills/chat-digest
# 或
cp -R chat-digest ~/.workbuddy/skills/chat-digest
```

在 `~/.chat-access/config.json` 中配置输出目录与各平台开关：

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

## 常用命令

```bash
cd scripts

python3 -S digest.py doctor                   # 检查各平台连通状态
python3 -S digest.py list                     # 查看活跃会话清单
python3 -S digest.py run --date 2026-11-13    # 汇总指定日期消息
python3 -S run_daily.py                       # 汇总昨天（适合定时任务）
python3 -S run_daily.py --json                # 附带 BRIEF_JSON 摘要供模型二次加工
```

如使用 QQ OneBot 11 链路，启动本地事件接收服务并在协议端（如 LLBot / SnowLuma）将 HTTP 上报指向 `http://127.0.0.1:8788/`：

```bash
python3 -S scripts/onebot_sink.py --port 8788
```

产物默认输出为 `~/Documents/每日消息汇总/<日期>.md` 与同名 `.json`，可与配套 Skill [todo-sync](https://github.com/gleasonzheng-jpg/todo-sync) 串联使用。

## 安全与使用边界

- **只读**：不发送、不回复、不修改任何聊天记录。
- **纯本地**：聊天内容与本地解密密钥均保存在本机，不对外上传。
- **如实报错**：读不到的平台直接标注 `未就绪` 并给出原因。

## License

[MIT](./LICENSE)
