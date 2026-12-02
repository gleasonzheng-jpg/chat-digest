"""OneBot 事件接收端 —— 把协议端上报的事件落成 qq_events.jsonl。

用法：
    python3 onebot_sink.py --port 8788

配置（在 LLBot / SnowLuma 的「HTTP 上报」里填）：
    http://127.0.0.1:8788/

事件示例（OneBot 11）：
    {"post_type":"message","message_type":"group","group_id":123,
     "user_id":456,"sender":{"card":"张三","nickname":"zs"},
     "raw_message":"明天交作业","time":1763100000,"message_id":789}
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

HOME = os.path.expanduser("~")
EVENTS = os.path.join(HOME, ".chat-access", "qq_events.jsonl")


def normalize(ev: dict) -> dict | None:
    if ev.get("post_type") != "message":
        return None
    mt = ev.get("message_type")
    if mt == "group":
        chat_id = str(ev.get("group_id"))
        sender = (ev.get("sender") or {}).get("card") or \
                 (ev.get("sender") or {}).get("nickname") or str(ev.get("user_id"))
    elif mt == "private":
        chat_id = str(ev.get("user_id"))
        sender = (ev.get("sender") or {}).get("nickname") or chat_id
    else:
        return None
    ts = ev.get("time")
    try:
        t = datetime.fromtimestamp(int(ts)) if ts else datetime.now()
    except (TypeError, ValueError):
        t = datetime.now()
    return {
        "chat_id": chat_id,
        "chat_name": "",
        "sender": sender,
        "text": ev.get("raw_message") or "",
        "ts": t.isoformat(timespec="seconds"),
        "msg_id": str(ev.get("message_id", "")),
        "is_group": mt == "group",
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n)
        saved = 0
        try:
            payload = json.loads(raw or b"{}")
            items = payload if isinstance(payload, list) else [payload]
            os.makedirs(os.path.dirname(EVENTS), exist_ok=True)
            with open(EVENTS, "a", encoding="utf-8") as f:
                for ev in items:
                    rec = normalize(ev)
                    if rec:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        saved += 1
        except json.JSONDecodeError:
            pass
        body = json.dumps({"status": "ok", "saved": saved}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        return


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8788)
    a = ap.parse_args()
    os.makedirs(os.path.dirname(EVENTS), exist_ok=True)
    print(f"[onebot-sink] 监听 0.0.0.0:{a.port} -> {EVENTS}")
    HTTPServer(("0.0.0.0", a.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
