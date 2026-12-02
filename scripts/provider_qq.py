"""QQ 接入 —— 读取 QQ NT 的本地 nt_msg.db（只读）。

当前机器状态（如实记录）
------------------------
QQ 7.0.3 (macOS) 的 nt_db/*.db 全部是 SQLCipher 加密库（页熵 7.26，标准 SQLite 头 +
加密页体），且 QQ.app 为 hardened runtime + 腾讯签名（TEAMID FN2V63AD2J），
task_for_pid 被系统拒绝 → 无法从内存取钥。

因此本 provider 设计成「查询层与取钥层解耦」：
  1) 若 nt_msg.db 是明文（未来版本或已解密）→ 直接读；
  2) 若配置了 decrypted_dir（外部工具产出的解密快照）→ 读快照；
  3) 否则 doctor() 返回 NEEDS_KEY，汇总引擎跳过并如实报告，不伪造数据。

取钥属于独立后端（与微信同思路：ad-hoc 重签名 + LLDB），不在本文件职责内。
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime

from chat_provider import (
    ChatProvider, ChatRef, Message, ProviderStatus, register,
    detect_kind, first_url,
)

HOME = os.path.expanduser("~")
QQ_ROOT = os.path.join(HOME, "Library/Containers/com.tencent.qq/Data/Library/Application Support/QQ")

# QQ NT 的列名是数字 id，不同版本略有差异，这里给候选集并按存在性取用
COL_TIME = ("40011", "40021", "40026", "40027", "msg_time", "msgTime", "send_time")
COL_TEXT = ("40030", "msg_content", "content", "text")
COL_SENDER = ("40050", "40051", "40033", "sender_name", "senderName", "sender")
COL_TYPE = ("40020", "40012", "msg_type", "msgType")
COL_CHAT = ("40021", "40002", "40003", "peer_uid", "peerUin")
COL_NAME = ("40090", "40093", "chat_name", "peer_name")


def _pick(cols: list[str], candidates: tuple[str, ...]) -> str | None:
    for c in candidates:
        if c in cols:
            return c
    return None


def _discover_nt_db(custom: str | None) -> str | None:
    if custom and os.path.isdir(custom):
        # 既接受 nt_db 目录，也接受直接指向 nt_msg.db
        if custom.endswith(".db") and os.path.exists(custom):
            return os.path.dirname(custom)
        return custom
    if not os.path.isdir(QQ_ROOT):
        return None
    best, best_mtime = None, 0.0
    for entry in os.listdir(QQ_ROOT):
        db_dir = os.path.join(QQ_ROOT, entry, "nt_db")
        f = os.path.join(db_dir, "nt_msg.db")
        if os.path.exists(f):
            m = os.path.getmtime(f)
            if m > best_mtime:
                best, best_mtime = db_dir, m
    return best


def _is_readable(path: str) -> tuple[bool, str]:
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        con.execute("select count(*) from sqlite_master").fetchone()
        con.close()
        return True, ""
    except Exception as e:  # noqa: BLE001
        return False, str(e)


@register
class QQProvider(ChatProvider):
    name = "qq"
    display_name = "QQ"

    def __init__(self, conf: dict | None = None):
        conf = conf or {}
        self.conf = conf
        self.db_dir = _discover_nt_db(conf.get("db_dir"))
        self.decrypted_dir = conf.get("decrypted_dir")

    # ------------------------------------------------------------------ 内部
    def _msg_db(self) -> str | None:
        if self.decrypted_dir:
            p = os.path.join(self.decrypted_dir, "nt_msg.db")
            if os.path.exists(p):
                return p
        if self.db_dir:
            p = os.path.join(self.db_dir, "nt_msg.db")
            if os.path.exists(p):
                return p
        return None

    # ------------------------------------------------------------------ 接口
    def doctor(self) -> ProviderStatus:
        d = {"db_dir": self.db_dir, "decrypted_dir": self.decrypted_dir}
        path = self._msg_db()
        if not path:
            return ProviderStatus(self.name, self.display_name, False,
                                  "未找到 QQ 本地消息库 nt_msg.db", d)
        d["nt_msg"] = path
        ok, err = _is_readable(path)
        if not ok:
            d["error"] = err[:200]
            return ProviderStatus(
                self.name, self.display_name, False,
                "nt_msg.db 尚未解密：QQ 的库是「1024 字节自定义头 + SQLCipher4 流」"
                "（salt 在偏移 1024，kdf_iter=4000，HMAC-SHA1，KDF=PBKDF2-SHA512），"
                "密钥由 wrapper.node 的 nt_sqlite3_key_v2 在登录时传入。"
                "取到 16 字节密钥后解密到 providers.qq.decrypted_dir 即可读取。",
                d,
            )
        d["mode"] = "plaintext" if not self.decrypted_dir else "decrypted_snapshot"
        return ProviderStatus(self.name, self.display_name, True, "就绪", d)

    def list_chats(self, limit: int = 500) -> list[ChatRef]:
        path = self._msg_db()
        if not path:
            return []
        out: list[ChatRef] = []
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            tables = [r[0] for r in con.execute(
                "select name from sqlite_master where type='table'")]
            for t in tables:
                if not (t.startswith("c2c_msg_table") or t.startswith("group_msg_table")):
                    continue
                is_group = t.startswith("group")
                cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
                c_chat = _pick(cols, COL_CHAT)
                c_name = _pick(cols, COL_NAME)
                if not c_chat:
                    continue
                sel = f"distinct {c_chat}" + (f", {c_name}" if c_name else "")
                try:
                    rows = con.execute(f"select {sel} from {t} limit {int(limit)}").fetchall()
                except sqlite3.Error:
                    continue
                for row in rows:
                    cid = str(row[0])
                    nm = str(row[1]) if len(row) > 1 and row[1] else cid
                    if any(c.chat_id == cid and c.is_group == is_group for c in out):
                        continue
                    out.append(ChatRef(self.name, cid, nm, is_group))
        finally:
            con.close()
        return out

    def fetch(self, chat: ChatRef, start: datetime, end: datetime, limit: int = 500) -> list[Message]:
        path = self._msg_db()
        if not path:
            return []
        table_kind = "group_msg_table" if chat.is_group else "c2c_msg_table"
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            tables = [r[0] for r in con.execute(
                "select name from sqlite_master where type='table'")]
            targets = [t for t in tables if t.startswith(table_kind)]
            msgs: list[Message] = []
            for t in targets:
                cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
                c_time, c_text = _pick(cols, COL_TIME), _pick(cols, COL_TEXT)
                c_send, c_type = _pick(cols, COL_SENDER), _pick(cols, COL_TYPE)
                c_chat = _pick(cols, COL_CHAT)
                if not (c_time and c_text):
                    continue
                where = f"where {c_chat} = ?" if c_chat else ""
                params = (chat.chat_id,) if c_chat else ()
                try:
                    rows = con.execute(
                        f"select {c_time}, {c_text}" + (f", {c_send}" if c_send else "")
                        + (f", {c_type}" if c_type else "")
                        + f" from {t} {where} order by {c_time} desc limit {int(limit)}",
                        params).fetchall()
                except sqlite3.Error:
                    continue
                for row in rows:
                    raw_ts = row[0]
                    ts = datetime.fromtimestamp(int(raw_ts)) if str(raw_ts).isdigit() and int(raw_ts) > 1e9 else None
                    if not ts or not (start <= ts < end):
                        continue
                    text = row[1] or ""
                    if isinstance(text, bytes):
                        text = text.decode("utf-8", "ignore")
                    sender = str(row[2]) if len(row) > 2 and row[2] else chat.name
                    kind = detect_kind(text)
                    if kind == "system":
                        continue
                    msgs.append(Message(self.name, chat.chat_id, chat.name, sender, ts,
                                        kind, text.strip(), first_url(text)))
            msgs.sort(key=lambda m: m.ts)
            return msgs
        finally:
            con.close()
