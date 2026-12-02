"""汇总引擎 —— 把各平台 provider 的原始消息归一化、降噪、提炼，产出日报。

用法：
    python3 digest.py doctor                      # 各平台连通性
    python3 digest.py list                        # 列出会话
    python3 digest.py run --date 2026-11-14       # 生成该日日报（默认昨天）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chat_provider as cp
import provider_wechat  # noqa: F401  注册副作用
import provider_qq      # noqa: F401
import provider_qq_onebot  # noqa: F401

# 需要人处理 / 值得关注的信号词：强信号直接入选，弱信号需配合日期/截止线索
STRONG_WORDS = [
    "截止", "报名", "提交", "招募", "缴费", "选课", "考试", "作业", "ddl", "DDL",
    "收集", "填写", "评审", "答辩", "公示", "领取", "面试", "统计", "确认",
]
WEAK_WORDS = ["活动", "讲座", "宣讲", "签到", "打卡", "开会", "例会", "比赛", "竞赛"]
NOISE_PAT = re.compile(r"^(已填|收到|好的?|谢谢|感谢|收到啦|[+＋]1|1|冲|赞|ok|OK|已|来了)[!！。.\s]*$")
MENTION_ALL = re.compile(r"@所有人|@全体成员")
# 商业推广/接龙类内容：没有 @所有人 时不进入待办
PROMO_PAT = re.compile(
    r"小程序|接龙|会员|赠券|优惠券|满\s*\d+\s*元|满\s*\d+\s*[-–]\s*\d+|集单|下单|秒杀|直播间|限时福利|新人礼"
    r"|礼遇|双十?一|折扣|仅限线上|抽奖|拼团|开团|砍价|积分兑|咨询小|欢迎咨询|活动时间：\s*\d")
DEADLINE_PAT = re.compile(r"(\d{1,2}\s*[月/-]\s*\d{1,2}\s*日?|\d{1,2}[:：]\d{2}|今晚|明天|明日|本周[一二三四五六日天]|下周一?|今天)")
PLACEHOLDER_CHATS = {"brandsessionholder", "brandservicesessionholder",
                     "@placeholder_foldgroup", "filehelper"}


def is_noise(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    if len(t) <= 12 and NOISE_PAT.match(t):
        return True
    return False


def signals(text: str) -> dict:
    """返回 {strong:[], weak:[], deadline:str, promo:bool}"""
    t = text or ""
    strong = [w for w in STRONG_WORDS if w in t]
    weak = [w for w in WEAK_WORDS if w in t]
    m = DEADLINE_PAT.search(t)
    return {"strong": strong, "weak": weak,
            "deadline": m.group(0).strip() if m else "",
            "promo": bool(PROMO_PAT.search(t))}


def is_highlight(sig: dict, mention_all: bool, is_group: bool = True, text_len: int = 999) -> bool:
    if mention_all:
        return True
    if sig["promo"]:
        return False
    # 单聊里的随口一句（如「写个作业再回去吧」）不算待办，除非带明确日期
    if not is_group and text_len < 20 and not sig["deadline"]:
        return False
    if sig["strong"]:
        return True
    if sig["weak"] and sig["deadline"]:
        return True
    return False


def build(date_str: str, cfg: dict | None = None) -> dict:
    cfg = cfg or cp.load_config()
    start, end = cp.day_window(date_str)
    providers = cp.build_providers(cfg)

    report = {
        "date": date_str,
        "window": [start.strftime("%Y-%m-%d %H:%M"), end.strftime("%Y-%m-%d %H:%M")],
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "platforms": [],
        "stats": {},
        "highlights": [],
        "by_chat": [],
    }

    total_msgs = 0
    all_highlights: list[dict] = []
    all_links: list[dict] = []
    chat_rows: list[dict] = []
    failures: list[dict] = []

    for p in providers:
        st = p.doctor()
        entry = {"platform": p.name, "display": p.display_name, **st.to_dict()}
        report["platforms"].append(entry)
        if not st.ready:
            failures.append({"platform": p.display_name, "reason": st.reason})
            continue

        try:
            chats = p.list_chats()
        except Exception as e:  # noqa: BLE001
            failures.append({"platform": p.display_name, "reason": f"会话枚举失败：{e}"})
            continue

        for chat in chats:
            if chat.chat_id in PLACEHOLDER_CHATS or chat.name in PLACEHOLDER_CHATS:
                continue
            # 跳过窗口内没有活跃的会话，避免对 340 个会话逐个查询
            if chat.last_ts is not None and chat.last_ts < start:
                continue
            try:
                msgs = p.fetch(chat, start, end, limit=int(cfg.get("providers", {})
                                                          .get(p.name, {}).get("limit", 500)))
            except Exception as e:  # noqa: BLE001
                failures.append({"platform": p.display_name, "chat": chat.name, "reason": str(e)[:160]})
                continue
            msgs = [m for m in msgs if not is_noise(m.text)]
            if not msgs:
                continue
            total_msgs += len(msgs)
            chat_rows.append({
                "platform": p.name, "chat": chat.name, "is_group": chat.is_group,
                "count": len(msgs),
                "senders": Counter(m.sender for m in msgs).most_common(3),
                "first": msgs[0].ts.strftime("%H:%M"), "last": msgs[-1].ts.strftime("%H:%M"),
            })
            for m in msgs:
                if m.kind == "link" or m.link:
                    all_links.append({
                        "platform": p.name, "chat": m.chat_name, "sender": m.sender,
                        "time": m.ts.strftime("%H:%M"), "text": m.text[:200], "link": m.link,
                    })
                sig = signals(m.text)
                mention_all = bool(MENTION_ALL.search(m.text))
                if not is_highlight(sig, mention_all, chat.is_group, len(m.text)):
                    continue
                all_highlights.append({
                    "platform": p.name, "chat": m.chat_name, "sender": m.sender,
                    "time": m.ts.strftime("%H:%M"), "text": m.text[:400],
                    "signals": sorted(set(sig["strong"] + sig["weak"])),
                    "deadline": sig["deadline"], "link": m.link,
                    "mention_all": mention_all, "is_group": chat.is_group,
                })

    report["stats"] = {
        "messages": total_msgs,
        "active_chats": len(chat_rows),
        "platforms_ready": [e["display"] for e in report["platforms"] if e["ready"]],
        "platforms_blocked": [e["display"] for e in report["platforms"] if not e["ready"]],
        "failures": failures,
    }
    chat_rows.sort(key=lambda r: -r["count"])
    report["by_chat"] = chat_rows
    all_highlights.sort(key=lambda h: (h["time"], h["chat"]))
    report["highlights"] = all_highlights

    seen = set()
    uniq_links = []
    for L in all_links:
        key = (L["chat"], L["text"][:60])
        if key in seen:
            continue
        seen.add(key)
        uniq_links.append(L)
    report["links"] = uniq_links
    return report


MD_HEAD = """# 每日消息汇总 · {date}

> 统计窗口 {w0} → {w1} ｜ 生成于 {gen}
> 覆盖平台：{ready}{blocked}

## 一、概览

| 指标 | 数值 |
|---|---|
| 有效消息 | {msgs} 条 |
| 活跃会话 | {chats} 个 |
| 待办/通知类条目 | {hl} 条 |

"""


def to_markdown(r: dict) -> str:
    ready = "、".join(r["stats"]["platforms_ready"]) or "（无）"
    blocked = r["stats"]["platforms_blocked"]
    blocked_txt = f"｜未接入：{'、'.join(blocked)}" if blocked else ""
    md = MD_HEAD.format(date=r["date"], w0=r["window"][0], w1=r["window"][1],
                        gen=r["generated_at"], ready=ready, blocked=blocked_txt,
                        msgs=r["stats"]["messages"], chats=r["stats"]["active_chats"],
                        hl=len(r["highlights"]))

    if r["stats"]["failures"]:
        md += "**异常**：\n" + "\n".join(
            f"- {f['platform']}" + (f" / {f['chat']}" if f.get("chat") else "") + f"：{f['reason']}"
            for f in r["stats"]["failures"]) + "\n\n"

    md += "## 二、需要处理（含截止/报名/提交等信号）\n\n"
    if not r["highlights"]:
        md += "_当日没有抓取到明显的待办类消息。_\n\n"
    else:
        for h in r["highlights"]:
            tag = "【群公告】" if h["mention_all"] else ""
            md += f"- **{h['time']}｜{h['chat']}**{'（' + h['sender'] + '）' if h['sender'] else ''}\n"
            md += f"  {tag}{h['text'].replace(chr(10), ' ')}\n"
            if h["signals"]:
                md += f"  · 信号：{'、'.join(h['signals'])}\n"
            if h.get("deadline"):
                md += f"  · 时间线索：{h['deadline']}\n"
            if h["link"]:
                md += f"  · 链接：{h['link']}\n"
            md += "\n"

    md += "## 三、链接与资料\n\n"
    if not r.get("links"):
        md += "_当日无链接类消息。_\n\n"
    else:
        for L in r["links"][:40]:
            body = L["text"].replace("\n", " ")
            md += f"- {L['time']}｜{L['chat']}：{body}\n"
            if L["link"]:
                md += f"  <{L['link']}>\n"
        md += "\n"

    md += "## 四、活跃会话\n\n| 会话 | 平台 | 条数 | 时段 | 主要发言人 |\n|---|---|---|---|---|\n"
    for c in r["by_chat"][:20]:
        who = "、".join(f"{n}×{k}" for n, k in c["senders"][:2]) or "-"
        md += f"| {c['chat']} | {c['platform']} | {c['count']} | {c['first']}–{c['last']} | {who} |\n"

    md += "\n## 五、平台接入状态\n\n| 平台 | 状态 | 说明 |\n|---|---|---|\n"
    for e in r["platforms"]:
        md += f"| {e['display']} | {'就绪' if e['ready'] else '未就绪'} | {e['reason']} |\n"
    md += "\n---\n*由 chat-digest 自动生成，数据仅在本机处理。*\n"
    return md


def save(r: dict, cfg: dict) -> tuple[str, str]:
    out_dir = cfg.get("output_dir") or cp.DEFAULT_CONFIG["output_dir"]
    os.makedirs(out_dir, exist_ok=True)
    md_path = os.path.join(out_dir, f"{r['date']}.md")
    json_path = os.path.join(out_dir, f"{r['date']}.json")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(to_markdown(r))
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    return md_path, json_path


def main() -> int:
    ap = argparse.ArgumentParser(description="跨平台聊天日报")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser("list")
    p_run = sub.add_parser("run")
    p_run.add_argument("--date", default=None, help="YYYY-MM-DD，默认昨天")
    p_run.add_argument("--print-json", action="store_true")
    args = ap.parse_args()

    cfg = cp.load_config()

    if args.cmd == "doctor":
        for p in cp.build_providers(cfg):
            st = p.doctor()
            print(f"[{'OK ' if st.ready else 'NO '}] {st.display_name:4s} {st.reason}")
            for k, v in st.details.items():
                print(f"        {k}: {v}")
        return 0

    if args.cmd == "list":
        for p in cp.build_providers(cfg):
            st = p.doctor()
            print(f"== {st.display_name} ==")
            if not st.ready:
                print(f"   跳过：{st.reason}")
                continue
            for c in p.list_chats()[:40]:
                print(f"   {'群' if c.is_group else '人'}  {c.name}  (unread={c.unread})")
        return 0

    date = args.date or (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    r = build(date, cfg)
    md_path, json_path = save(r, cfg)
    print(f"日报已生成：{md_path}")
    print(f"结构化数据：{json_path}")
    print(f"消息 {r['stats']['messages']} 条 / 活跃会话 {r['stats']['active_chats']} 个 / "
          f"待办类 {len(r['highlights'])} 条")
    if r["stats"]["failures"]:
        print("异常：" + "; ".join(f"{f['platform']}:{f['reason']}" for f in r["stats"]["failures"]))
    if args.print_json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
