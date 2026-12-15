"""Read assistant output from a pinned, local Orca Home Chat."""

import json
import re
import sqlite3
from pathlib import Path

DB = Path.home() / ".orca/agent-session-domain.db"


def view():
    c = sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True, timeout=1)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    c.execute("BEGIN")
    return c


def head(db, sid):
    rec = db.execute(
        "SELECT epoch FROM journal_chat_state WHERE session_id=?", (sid,)
    ).fetchone()
    if not rec:
        raise LookupError("missing chat")
    epoch = rec[0]
    row = db.execute(
        "SELECT max(ordinal) FROM journal_items WHERE session_id=? AND epoch=?",
        (sid, epoch),
    ).fetchone()
    return epoch, row[0] if row[0] is not None else -1


def clean(text):
    text = re.sub(r"【群答:[a-f0-9]{24}】|【/群答】", "", text)
    text = re.sub(r"【群等:[a-f0-9]{24}:#(\d+)】", r"群任务已交给事项 #\1。", text)
    text = re.sub(
        r"</?reply-CC-[0-9a-f]+>|\[CC-[0-9a-f]{18}\]", "", text, flags=re.I
    ).strip()
    text = re.sub(r"\[([^\]]+)\]\(item:(\d+)\)", r"\1（#\2）", text)
    return "" if text.upper() == "NO_REPLY" else text


def render(row):
    payload = json.loads(row["payload_json"])
    b = payload["body"]
    if b.get("kind") == "message" and b.get("role") == "assistant":
        return clean(
            "".join(
                x["text"]
                for x in b.get("blocks", [])
                if x.get("type") == "text" and isinstance(x.get("text"), str)
            )
        )
    if b.get("kind") == "bot-item-note" and b.get("by") == "bot":
        messages = []
        for e in b.get("entries", []):
            q = e.get("question")
            if e.get("status") == "needs_you" and isinstance(q, dict) and q.get("text"):
                messages.append(
                    "待你确认 · #"
                    + str(e["number"])
                    + " "
                    + str(e.get("title", ""))
                    + "\n"
                    + clean(q["text"])
                )
        return "\n\n".join(messages)
    return ""


def upcoming(db, link):
    sid = link["chat"]
    epoch, top = head(db, sid)
    if epoch != link["epoch"] or top < link["cursor"]:
        raise LookupError("changed chat")
    rows = db.execute(
        """SELECT j.ordinal,j.item_id,j.revision,j.kind,j.payload_json,
        t.lifecycle_state AS phase FROM journal_items j LEFT JOIN journal_items t
        ON t.session_id=j.session_id AND t.epoch=j.epoch AND t.item_id=j.turn_item_id
        WHERE j.session_id=? AND j.epoch=? AND j.ordinal>? AND j.hidden=0 AND j.root=1 AND j.subagent_row=0
        AND ((j.kind='message' AND j.message_role='assistant') OR j.kind='bot-item-note')
        ORDER BY j.ordinal LIMIT 16""",
        (sid, epoch, link["cursor"]),
    )
    for r in rows:
        # Wait for the next item or a terminal turn status so partial streaming text is not sent.
        if r["ordinal"] == top and r["phase"] not in (
            "completed",
            "failed",
            "cancelled",
            "interrupted",
        ):
            return
        if not r["payload_json"]:
            raise ValueError("unsupported journal payload")
        yield r["ordinal"], r["item_id"], render(r)
