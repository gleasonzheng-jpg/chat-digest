"""QQ 接入（在线事件版）—— 消费 OneBot 11 协议端的事件。

适用后端：LLBot（原 LLOneBot）、SnowLuma、Lagrange + OneBot 适配器等，
只要它能把事件以 HTTP POST 上报到本机即可，不关心其内部实现。

为什么不用 OneBot 的「拉历史」接口：OneBot 11 没有历史消息查询，只有事件推送
和 get_msg（按 message_id 单条取）。所以本 provider 的 fetch() 读的是
onebot_sink.py 落盘的 qq_events.jsonl，而不是实时问后端。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime

from chat_provider import (
    ChatProvider, ChatRef, Message, ProviderStatus, register, detect_kind, first_url,
)

HOME = os.path.expanduser("~")
EVENTS = os.path.join(HOME, ".chat-access", "qq_events.jsonl")


@register
class OneBotProvider(ChatProvider):
    name = "qq_onebot"
    display_name = "QQ（OneBot）"

    def __init__(self, conf: dict | None = None):
        conf = conf or {}
        self.base = (conf.get("base_url") or "http://127.0.0.1:3000").rstrip("/")
        self.token = conf.get("access_token") or ""
        self.events = conf.get("events_file") or EVENTS
        self.timeout = int(conf.get("timeout", 8))
        self._names: dict[str, str] = {}

    # ------------------------------------------------------------------ 内部
    def _api(self, path: str, payload: dict | None = None) -> dict:
        url = f"{self.base}{path}"
        data = json.dumps(payload or {}).encode() if payload is not None else None
        req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        if data:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read() or b"{}")

    def _group_name(self, gid: str) -> str:
        if gid in self._names:
            return self._names[gid]
        return f"群{gid}"

    # ------------------------------------------------------------------ 接口
    def doctor(self) -> ProviderStatus:
        d = {"base_url": self.base, "events_file": self.events}
        if not self.token:
            d["warn"] = "未配置 access_token，多数协议端会拒绝请求"
        try:
            info = self._api("/get_login_info")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return ProviderStatus(self.name, self.display_name, False,
                                  f"连不上协议端 {self.base}（{e.__class__.__name__}）："
                                  "请确认 LLBot/SnowLuma 已启动并开启了 HTTP 服务", d)
        except Exception as e:  # noqa: BLE001
            return ProviderStatus(self.name, self.display_name, False, f"协议端返回异常：{e}", d)
        if info.get("status") not in ("ok", "async", None):
            return ProviderStatus(self.name, self.display_name, False,
                                  f"协议端未就绪：{info.get('message') or info.get('retcode')}", d)
        data = info.get("data") or {}
        d["login"] = data.get("nickname") or data.get("user_id")
        if not os.path.exists(self.events):
            d["warn_events"] = "还没有事件落盘，请启动 onebot_sink.py 并把上报地址指向它"
        return ProviderStatus(self.name, self.display_name, True, "就绪", d)

    def list_chats(self, limit: int = 500) -> list[ChatRef]:
        out: list[ChatRef] = []
        try:
            gl = self._api("/get_group_list").get("data") or []
            for g in gl[:limit]:
                gid = str(g.get("group_id"))
                name = g.get("group_name") or gid
                self._names[gid] = name
                out.append(ChatRef(self.name, gid, name, True))
        except Exception:  # noqa: BLE001
            pass
        try:
            fl = self._api("/get_friend_list").get("data") or []
            for f in fl[:limit]:
                uid = str(f.get("user_id"))
                name = f.get("remark") or f.get("nickname") or uid
                out.append(ChatRef(self.name, uid, name, False))
        except Exception:  # noqa: BLE001
            pass
        return out

    def fetch(self, chat: ChatRef, start: datetime, end: datetime, limit: int = 500) -> list[Message]:
        if not os.path.exists(self.events):
            return []
        msgs: list[Message] = []
        with open(self.events, encoding="utf-8") as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if str(ev.get("chat_id")) != str(chat.chat_id):
                    continue
                ts = ev.get("ts")
                try:
                    t = datetime.fromisoformat(ts)
                except (TypeError, ValueError):
                    continue
                if not (start <= t < end):
                    continue
                text = ev.get("text") or ""
                kind = detect_kind(text)
                if kind == "system":
                    continue
                msgs.append(Message(self.name, str(chat.chat_id), chat.name,
                                    ev.get("sender") or chat.name, t, kind, text,
                                    first_url(text)))
        msgs.sort(key=lambda m: m.ts)
        return msgs[-limit:]
