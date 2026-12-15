"""Sample visible Home Chat prose and activity times without reading tool details."""

import contextlib
import json
import re
import time

import visible

POLL = 1.2
ACTIVE_POLL = 0.55
HEARTBEAT = 3


def preview(text):
    if not text or text.startswith(("API Error:", "待你确认 · #", "<reply-CC-")):
        return ""
    # The partial preview is plain text. Final Markdown uses the normal rich sender.
    text = re.sub(r"\[([^\]\n]+)\]\([^\n)]*\)", r"\1", text)
    text = re.sub(r"(?m)^#{1,6} +|[*]{2}|\x60{1,3}", "", text).strip()
    return ("…" if len(text) > 900 else "") + text[-900:]


def assistant_text(db, sid, epoch, row):
    payload = json.loads(row["payload_json"])
    body = payload["body"]
    blocks = body.get("blocks", [])
    if body.get("role") != "assistant" or body.get("kind") != "message":
        return ""
    if len(blocks) != 1 or blocks[0].get("type") != "text":
        return visible.render(row)
    text = blocks[0].get("text") or ""
    # Orca may append text without changing the row ordinal. A final fold
    # advances revision, so old tail segments must never be appended twice.
    if db.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='journal_text_tail'"
    ).fetchone():
        pieces = db.execute(
            """SELECT text FROM journal_text_tail
                  WHERE session_id=? AND epoch=? AND item_id=? AND seq>? ORDER BY seq""",
            (sid, epoch, row["item_id"], payload.get("revision", row["revision"])),
        )
        text += "".join(part[0] for part in pieces)
    return visible.clean(text)


def read(stream):
    """Sample visible rows by stable turn ID, including edits at the same ordinal."""
    sid, epoch = stream["chat"], stream["epoch"]
    with contextlib.closing(visible.view()) as db:
        current, top = visible.head(db, sid)
        if current != epoch or top < stream["cursor"]:
            return None
        row = db.execute(
            """SELECT item_id,ordinal,payload_json FROM journal_items
               WHERE session_id=? AND epoch=? AND kind='turn'
               AND root=1 AND hidden=0 AND subagent_row=0
               ORDER BY ordinal DESC LIMIT 1""",
            (sid, epoch),
        ).fetchone()
        if not row:
            return None
        turn = json.loads(row["payload_json"])["body"]
        if not turn.get("turnId"):
            return None
        running = turn.get("state") == "running"
        start = turn.get("startedAt") or turn.get("requestedAt") or 0
        frame = dict(
            sid=sid,
            epoch=epoch,
            turn=turn["turnId"],
            state=turn.get("state"),
            running=running,
            working=running,
            start=start,
            end=turn.get("completedAt"),
            last=start,
            now=int(time.time() * 1000),
            outcome=turn.get("outcome"),
            prompts=[],
            queue=[],
            workers=[],
            readonly=True,
        )
        if not running:
            return frame
        # Exclude user messages, hidden blocks, reasoning, tool output and subagent rows.
        rows = db.execute(
            """SELECT ordinal,item_id,revision,kind,
                 json_extract(payload_json,'$.observedAt') AS at_ms,
                 CASE WHEN kind='message' THEN payload_json END AS payload_json
               FROM journal_items WHERE session_id=? AND epoch=? AND ordinal>? AND turn_item_id=?
               AND root=1 AND hidden=0 AND subagent_row=0
               AND (kind IN ('tool-call','agent-start') OR
                    (kind='bot-item-note' AND json_extract(payload_json,'$.body.by')='bot') OR
                    (kind='message' AND message_role='assistant' AND assistant_prose=1 AND command_entry=0))
               ORDER BY ordinal DESC LIMIT 64""",
            (sid, epoch, row["ordinal"], row["item_id"]),
        ).fetchall()
        # Combine the still-unsent prose in this turn. Never replay the part
        # preceding a freshly connected stream or move the final sender cursor.
        fragments = []
        remaining = 900
        for r in rows:
            if (
                r["kind"] != "message"
                or not r["payload_json"]
                or r["ordinal"] <= stream["cursor"]
            ):
                continue
            part = preview(assistant_text(db, sid, epoch, r))
            if part:
                fragments.append(part)
                remaining -= len(part)
                if remaining <= 0:
                    break
        if fragments:
            frame["draft"] = preview("\n\n".join(reversed(fragments)))
    if rows:
        frame["last"] = max(start, max(r["at_ms"] or 0 for r in rows))
    return frame


def merge(frame, snapshot):
    """Only the paired client can supply controls, and only for this exact turn."""
    if not snapshot or any(
        frame[k] != snapshot.get(k) for k in ("epoch", "turn", "sid", "running")
    ):
        return frame
    result = dict(snapshot, now=frame["now"])
    if frame["running"]:
        result.update(
            draft=frame.get("draft", ""),
            last=max(frame["last"], snapshot.get("last") or 0),
        )
    return result
