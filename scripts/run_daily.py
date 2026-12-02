"""每日汇总入口 —— 供定时任务调用。

默认汇总「昨天」：零点触发时，刚结束的那一天才是完整的一天。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chat_provider as cp
import digest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYY-MM-DD；缺省为昨天")
    ap.add_argument("--json", action="store_true", help="额外打印结构化摘要")
    args = ap.parse_args()

    date = args.date or (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    cfg = cp.load_config()
    report = digest.build(date, cfg)
    md_path, json_path = digest.save(report, cfg)

    st = report["stats"]
    print(f"[chat-digest] {date} 完成")
    print(f"  消息 {st['messages']} 条 / 活跃会话 {st['active_chats']} 个 / 待办类 {len(report['highlights'])} 条")
    print(f"  平台：就绪 {'、'.join(st['platforms_ready']) or '-'}"
          f"；未就绪 {'、'.join(st['platforms_blocked']) or '-'}")
    print(f"  输出：{md_path}")
    if st["failures"]:
        print("  异常：" + " | ".join(f"{f['platform']}：{f['reason']}" for f in st["failures"]))

    if args.json:
        brief = {
            "date": date,
            "stats": {k: st[k] for k in ("messages", "active_chats", "platforms_ready", "platforms_blocked")},
            "top_highlights": [
                {"time": h["time"], "chat": h["chat"], "deadline": h["deadline"],
                 "text": h["text"][:120], "link": h["link"]}
                for h in report["highlights"][:10]
            ],
            "top_chats": [{"chat": c["chat"], "count": c["count"]} for c in report["by_chat"][:6]],
        }
        print("BRIEF_JSON=" + json.dumps(brief, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
