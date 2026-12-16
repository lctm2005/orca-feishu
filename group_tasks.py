"""Owner mentions routed to one Home Chat. Never subscribe a group to the DM feed."""

import contextlib
import hashlib
import json
import re
import secrets
import time
import uuid
from pathlib import Path

import visible
from cards import prose
from commands import classify
from richtext import post, wire_size

FLOW = "group-task:"
TTL = 86400
SENSITIVE = re.compile(
    r"(?i)bearer\s+|(?:token|password|secret|api[_-]?key)\s*[:=]|sk-[a-z0-9_-]{18,}|PRIVATE KEY"
)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def enabled():
    return Path("groups.enabled").is_file()


def prompt(tag, text):
    return (
        f"飞书公司群任务 {tag}，由本人 @ 你派发。群里只能看到此任务的公开结论。"
        "只处理下方请求，不要公开私聊、其他任务、凭据、内部路径或工具输出；审批和答题留在私聊。"
        "不要自行向飞书发消息。最终请单独用以下格式回复，首尾标记必须原样保留：\n"
        f"【群答:{tag}】\n可发回原话题的正文\n【/群答】\n"
        "若需等待子任务，请本轮新建独立 Orca 事项并在事项中记住任务编号和回复格式，"
        f"本轮只回复【群等:{tag}:#事项序号】，后续更新该事项时再按上述格式给出结论。"
        "不读取整群历史，信息不足请按群答格式向群内提问。\n\n群消息：\n" + text
    )


def authorized(app, t):
    dm = app.get("dm")
    return bool(
        enabled()
        and dm
        and t["app"] == app.app == dm["app"]
        and t["owner"] == app.owner == dm["owner"]
        and t["tenant"] == dm["tenant"]
        and t["chat"] != dm["chat"]
        and t["home"] == app.home
        and t["mention"] == app.group_bot
        and re.fullmatch(r"oc_[a-zA-Z0-9_-]+", t["chat"])
        and re.fullmatch(r"om_[a-zA-Z0-9_-]+", t["msg"])
    )


def internal(app, t):
    info = app.group_info(t["chat"])
    return (
        info.get("external") is False
        and info.get("tenant_key") == t["tenant"]
        and info.get("chat_mode") in ("group", "topic")
        and info.get("chat_status") == "normal"
    )


def receive(app, event):
    if (
        event.get("type") != "im"
        or event.get("group") is not True
        or not getattr(app, "group_bot", None)
        or event.get("id") != event.get("msg")
        or event.get("images")
        or getattr(app, "editing", None)
        or not isinstance(event.get("text"), str)
    ):
        return
    t = {k: event.get(k) for k in ("app", "owner", "tenant", "chat", "msg", "mention")}
    t["home"] = app.home
    text = event["text"].strip()
    if not authorized(app, t) or classify(text) is not None or not internal(app, t):
        return
    tag = secrets.token_hex(12)
    message = prompt(tag, text)
    if len(message.encode()) > 24000 or "\x00" in text or classify(message):
        return
    with contextlib.closing(visible.view()) as db:
        epoch, cursor = visible.head(db, app.home)
    request = app._deliver(app.home, message)
    t.update(
        tag=tag,
        request=request,
        epoch=epoch,
        cursor=cursor,
        digest=digest(message),
        expires=time.time() + TTL,
    )
    app.put(FLOW + tag, t)
    app.acknowledge(event)


def body(row):
    return json.loads(row["payload_json"])["body"]


def text_of(row):
    return "".join(
        b["text"] for b in body(row).get("blocks", []) if b.get("type") == "text"
    ).strip()


def notes(db, t, turn):
    for row in db.execute(
        """SELECT payload_json FROM journal_items WHERE session_id=? AND epoch=?
        AND turn_item_id=? AND kind='bot-item-note' AND root=1 AND subagent_row=0""",
        (t["home"], t["epoch"], turn),
    ):
        data = body(row)
        if data.get("by") == "bot":
            yield from data.get("entries", [])


def inspect(db, t):
    """Accept a complete final answer, never the next assistant message by time."""
    epoch, top = visible.head(db, t["home"])
    if epoch != t["epoch"] or top < t["cursor"]:
        return "closed", None
    if top == t["cursor"]:
        return "pending", None
    scope = (t["home"], epoch)
    tag = t["tag"]
    if t.get("item"):
        # A later worker notification must also update the exact newly created item.
        turn = db.execute(
            """SELECT tr.* FROM journal_items a JOIN journal_items tr
            ON tr.session_id=a.session_id AND tr.epoch=a.epoch AND tr.item_id=a.turn_item_id
            WHERE a.session_id=? AND a.epoch=? AND a.ordinal>? AND a.message_role='assistant'
            AND a.root=1 AND a.hidden=0 AND a.subagent_row=0 AND instr(a.payload_json,?)>0
            AND tr.kind='turn' ORDER BY a.ordinal LIMIT 1""",
            (*scope, t["cursor"], tag),
        ).fetchone()
    else:
        opener = db.execute(
            """SELECT ordinal,payload_json FROM journal_items WHERE session_id=? AND epoch=?
            AND ordinal>? AND kind='message' AND message_role='user' AND root=1 AND hidden=0
            AND subagent_row=0 AND instr(payload_json,?)>0 ORDER BY ordinal LIMIT 1""",
            (*scope, t["cursor"], tag),
        ).fetchone()
        if not opener:
            return "pending", None
        if digest(text_of(opener)) != t["digest"]:
            return "closed", None
        turn = db.execute(
            """SELECT * FROM journal_items WHERE session_id=? AND epoch=? AND ordinal>?
            AND root=1 AND subagent_row=0 AND (kind='turn' OR message_role='user')
            ORDER BY ordinal LIMIT 1""",
            (*scope, opener["ordinal"]),
        ).fetchone()
    if not turn:
        return "pending", None
    if (
        turn["kind"] != "turn"
        or turn["hidden"]
        or not turn["root"]
        or turn["subagent_row"]
    ):
        return "closed", None
    if turn["lifecycle_state"] not in (
        "completed",
        "failed",
        "cancelled",
        "interrupted",
    ):
        return "pending", None
    if turn["lifecycle_state"] != "completed" or body(turn).get("outcome") != "success":
        return "closed", None
    last = db.execute(
        """SELECT ordinal,payload_json FROM journal_items WHERE session_id=? AND epoch=?
        AND turn_item_id=? AND kind='message' AND message_role='assistant'
        AND hidden=0 AND root=1 AND subagent_row=0 AND assistant_prose=1 AND command_entry=0
        ORDER BY ordinal DESC LIMIT 1""",
        (*scope, turn["item_id"]),
    ).fetchone()
    if (
        not last
        or db.execute(
            """SELECT 1 FROM journal_items WHERE session_id=? AND epoch=? AND ordinal>?
        AND ordinal<=? AND root=1 AND (message_role='user' OR kind='turn') LIMIT 1""",
            (*scope, turn["ordinal"], last["ordinal"]),
        ).fetchone()
    ):
        return "closed", None
    output = text_of(last)
    entries = list(notes(db, t, turn["item_id"]))
    if t.get("item"):
        if {e.get("uid") for e in entries} != {t["item"]}:
            return "closed", None
    else:
        wait = re.fullmatch(rf"【群等:{tag}:#([1-9]\d*)】", output)
        if wait:
            ids = {
                e["uid"]
                for e in entries
                if e.get("event") == "made"
                and e.get("uid")
                and str(e.get("number")) == wait[1]
            }
            if len(ids) == 1:
                return "deferred", dict(item=ids.pop(), cursor=last["ordinal"])
    match = re.fullmatch(rf"【群答:{tag}】\s*(.+?)\s*【/群答】", output, re.S)
    if not match:
        return "closed", None
    result = match[1].strip()
    if (
        not result
        or re.search(r"【/?群[答等]|\b[0-9a-f]{24}\b|^NO_REPLY$|^API Error:", result)
        or SENSITIVE.search(result)
        or wire_size(post(prose(result))) > 24000
    ):
        return "closed", None
    return "reply", result


def poll(app):
    if not enabled() or not getattr(app, "group_bot", None):
        return
    now = time.time()
    if now < getattr(app, "next_group_check", 0):
        return
    app.next_group_check = now + 3
    pending = app.db.execute(
        "select k,val from kv where k glob 'group-task:*'"
    ).fetchall()
    for key, data in pending:
        t = json.loads(data)
        if not authorized(app, t) or key != FLOW + t["tag"]:
            app.db.execute("delete from kv where k=?", (key,))
            continue
        state, value = "closed", None
        if now < t["expires"]:
            with contextlib.closing(visible.view()) as db:
                state, value = inspect(db, t)
        if state == "pending":
            continue
        if state != "closed" and not t.get("item"):
            r = app.group_receipt(t["request"])
            if r.get("status") == "timed_out":
                continue
            if not (
                r.get("status") == "done"
                and r.get("turn") == "own"
                and r.get("outcome") == "success"
                and r.get("requestId") == t["request"]
                and r.get("orcaSessionId") in (app.home, "orca_session_id:" + app.home)
            ):
                state = "closed"
        if state == "deferred":
            app.put(key, dict(t, **value))
            continue
        if state == "reply":
            app.verify(True)
            if not internal(app, t):
                state = "closed"
        # Claim before network I/O. Never retry an ambiguous external write.
        if not app.db.execute(
            "delete from kv where k=? and val=?", (key, data)
        ).rowcount:
            continue
        if state == "reply":
            try:
                app.group_reply(
                    t["msg"],
                    post(prose(value)),
                    str(uuid.uuid5(uuid.NAMESPACE_URL, app.app + "|" + t["msg"])),
                    chat=t["chat"],
                )
                continue
            except Exception:
                app.send("群回复未获确认，请核对原话题。没有自动重发。")
        else:
            app.send("未能独立核对群任务结果，未回群。请在原 Home Chat 查看。")
