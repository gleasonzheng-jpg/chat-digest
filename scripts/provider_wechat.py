"""微信接入 —— 基于 wechat-cli 的本地数据库只读查询。

依赖：wechat-cli（py-wechat-cli 0.2.4+）与 ~/.wechat-cli/all_keys.json
不依赖微信客户端是否运行：wechat-cli 直接解密本地库。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime

from chat_provider import (
    ChatProvider, ChatRef, Message, ProviderStatus, register,
    detect_kind, first_url, parse_message_lines,
)

HOME = os.path.expanduser("~")
DEFAULT_BIN = os.path.join(HOME, ".workbuddy/binaries/python/versions/3.13.12/bin/wechat-cli")
KEYS = os.path.join(HOME, ".wechat-cli", "all_keys.json")


@register
class WeChatProvider(ChatProvider):
    name = "wechat"
    display_name = "微信"

    def __init__(self, conf: dict | None = None):
        conf = conf or {}
        self.bin = conf.get("bin") or shutil.which("wechat-cli") or DEFAULT_BIN
        self.timeout = int(conf.get("timeout", 120))

    # ------------------------------------------------------------------ 内部
    def _run(self, args: list[str]) -> dict:
        r = subprocess.run([self.bin, *args], capture_output=True, text=True, timeout=self.timeout)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout or "wechat-cli 执行失败").strip()[:300])
        return json.loads(r.stdout)

    # ------------------------------------------------------------------ 接口
    def doctor(self) -> ProviderStatus:
        d = {"bin": self.bin, "keys": KEYS}
        if not os.path.exists(self.bin):
            return ProviderStatus(self.name, self.display_name, False, "未找到 wechat-cli 可执行文件", d)
        if not os.path.exists(KEYS) or os.path.getsize(KEYS) < 20:
            return ProviderStatus(self.name, self.display_name, False,
                                  "缺少解密密钥 ~/.wechat-cli/all_keys.json，需先完成取钥", d)
        try:
            data = self._run(["sessions", "--limit", "1"])
            n = len(data) if isinstance(data, list) else 0
            d["probe_sessions"] = n
            if n == 0:
                return ProviderStatus(self.name, self.display_name, False, "密钥可用但读不到会话", d)
        except Exception as e:  # noqa: BLE001
            return ProviderStatus(self.name, self.display_name, False, f"探测失败：{e}", d)
        return ProviderStatus(self.name, self.display_name, True, "就绪", d)

    def list_chats(self, limit: int = 500) -> list[ChatRef]:
        data = self._run(["sessions", "--limit", str(limit)])
        out = []
        for s in data:
            ts = s.get("timestamp")
            last = datetime.fromtimestamp(int(ts)) if ts else None
            out.append(ChatRef(
                platform=self.name,
                chat_id=s.get("username") or s.get("chat", ""),
                name=s.get("chat", ""),
                is_group=bool(s.get("is_group")),
                unread=int(s.get("unread") or 0),
                last_ts=last,
            ))
        return out

    def fetch(self, chat: ChatRef, start: datetime, end: datetime, limit: int = 500) -> list[Message]:
        args = ["history", chat.name, "--limit", str(limit),
                "--start-time", start.strftime("%Y-%m-%d %H:%M:%S"),
                "--end-time", end.strftime("%Y-%m-%d %H:%M:%S")]
        try:
            data = self._run(args)
        except RuntimeError:
            # 个别版本对时间参数不友好，退化为全量取回后本地过滤
            data = self._run(["history", chat.name, "--limit", str(limit)])
        msgs: list[Message] = []
        for ts, sender, text in parse_message_lines(data.get("messages", [])):
            if not (start <= ts < end):
                continue
            kind = detect_kind(text)
            if kind == "system":
                continue
            msgs.append(Message(
                platform=self.name, chat_id=chat.chat_id, chat_name=chat.name,
                sender=sender or chat.name, ts=ts, kind=kind, text=text.strip(),
                link=first_url(text),
            ))
        return msgs
