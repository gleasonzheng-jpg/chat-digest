"""通用聊天接入层 —— 抽象基类与共享数据结构。

设计要点
--------
1. 上层（digest / 定时任务）只依赖本模块定义的 ChatProvider 接口，不感知平台差异。
2. 平台差异全部收敛到 provider 内部：数据目录、加解密、字段解析。
3. 「能不能读」由 doctor() 显式声明，而不是抛异常猜——汇总引擎据此跳过并如实报告。
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from typing import Iterable

HOME = os.path.expanduser("~")
CONFIG_PATH = os.path.join(HOME, ".chat-access", "config.json")

DEFAULT_CONFIG = {
    "timezone": "Asia/Shanghai",
    "output_dir": os.path.join(HOME, "Documents", "每日消息汇总"),
    "providers": {
        "wechat": {"enabled": True},
        "qq": {"enabled": True},
    },
}


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        cfg = {}
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    for k, v in cfg.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    return merged


# --------------------------------------------------------------------------- 数据模型

@dataclass
class ChatRef:
    platform: str
    chat_id: str
    name: str
    is_group: bool = False
    unread: int = 0
    last_ts: datetime | None = None   # 会话最后活跃时间，用于跳过窗口外的会话


@dataclass
class Message:
    platform: str
    chat_id: str
    chat_name: str
    sender: str
    ts: datetime
    kind: str = "text"          # text / link / image / file / system / other
    text: str = ""
    link: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ts"] = self.ts.strftime("%Y-%m-%d %H:%M")
        return d


@dataclass
class ProviderStatus:
    name: str
    display_name: str
    ready: bool
    reason: str = ""
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- 抽象基类

class ChatProvider:
    """所有平台接入的统一契约。

    子类必须实现 doctor() / list_chats() / fetch()，并给出 name / display_name。
    fetch() 只负责「把某个会话在时间窗内的消息取出来」，不做任何汇总判断。
    """

    name: str = ""
    display_name: str = ""

    def doctor(self) -> ProviderStatus:
        raise NotImplementedError

    def list_chats(self, limit: int = 500) -> list[ChatRef]:
        raise NotImplementedError

    def fetch(self, chat: ChatRef, start: datetime, end: datetime, limit: int = 500) -> list[Message]:
        raise NotImplementedError


# --------------------------------------------------------------------------- 注册表

_REGISTRY: dict[str, type[ChatProvider]] = {}


def register(cls: type[ChatProvider]) -> type[ChatProvider]:
    _REGISTRY[cls.name] = cls
    return cls


def build_providers(cfg: dict | None = None) -> list[ChatProvider]:
    """按配置实例化已注册的 provider（保持注册顺序）。"""
    cfg = cfg or load_config()
    enabled = {k: v for k, v in cfg.get("providers", {}).items() if v.get("enabled", True)}
    out: list[ChatProvider] = []
    for name, cls in _REGISTRY.items():
        if name in enabled:
            out.append(cls(cfg.get("providers", {}).get(name, {})))
    return out


# --------------------------------------------------------------------------- 解析工具

TS_PREFIX = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?::\d{2})?)\]\s*(.*)$", re.S)
SENDER_SPLIT = re.compile(r"^([^:：]{1,40})[:：]\s*(.*)$", re.S)
URL_RE = re.compile(r"https?://[^\s\"'<>）)】]+")


def parse_message_lines(lines: Iterable[str]) -> list[tuple[datetime, str, str]]:
    """把「[时间] 发送者: 内容」风格的多行文本切成 (ts, sender, text)。

    连续的非时间戳行会并入上一条消息（长通知经常跨多行）。
    """
    out: list[tuple[datetime, str, str]] = []
    for raw in lines:
        m = TS_PREFIX.match(raw.strip("\n"))
        if m:
            ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S" if m.group(1).count(":") == 2 else "%Y-%m-%d %H:%M")
            body = m.group(2)
            sm = SENDER_SPLIT.match(body)
            if sm and not body.startswith("http"):
                out.append((ts, sm.group(1).strip(), sm.group(2)))
            else:
                out.append((ts, "", body))
        elif out:
            ts, sender, text = out[-1]
            out[-1] = (ts, sender, text + "\n" + raw)
    return out


def detect_kind(text: str) -> str:
    t = text.strip()
    if t.startswith("[链接]") or t.startswith("[链接/文件]"):
        return "link"
    if t.startswith("[图片]") or t.startswith("[图片/视频]"):
        return "image"
    if t.startswith("[文件]"):
        return "file"
    if t.startswith("[系统]") or "<sysmsg" in t:
        return "system"
    if t.startswith("[语音]") or t.startswith("[表情]"):
        return "other"
    return "text"


def first_url(text: str) -> str:
    m = URL_RE.search(text or "")
    return m.group(0).rstrip(".,;") if m else ""


def day_window(date_str: str) -> tuple[datetime, datetime]:
    """返回某一天的 [00:00, 次日 00:00)。"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    return d, d + timedelta(days=1)
