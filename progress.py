"""Read-only progress for one pinned Home Chat. Never publish command arguments."""

import contextlib
import json
import re
import time

import visible

POLL = 1.2
HEARTBEAT = 10
TOOLS = {
    "bash": "命令",
    "shell": "命令",
    "exec_command": "命令",
    "read": "读取文件",
    "read_file": "读取文件",
    "write": "写入文件",
    "edit": "编辑文件",
    "apply_patch": "编辑文件",
    "grep": "搜索",
    "glob": "查找文件",
    "websearch": "联网搜索",
    "webfetch": "读取网页",
    "task": "子任务",
    "agent": "子任务",
}
PROGRAMS = {
    "python": "Python",
    "python3": "Python",
    "git": "Git",
    "node": "Node.js",
    "npm": "npm",
    "go": "Go",
    "pytest": "pytest",
    "rg": "搜索",
    "grep": "搜索",
    "cat": "读取文件",
    "head": "读取文件",
    "ls": "列出文件",
    "pwd": "查看目录",
}


def preview(text):
    if not text or text.startswith(("API Error:", "待你确认 · #", "<reply-CC-")):
        return ""
    # The partial preview is plain text. Final Markdown uses the normal rich sender.
    text = re.sub(r"\[([^\]\n]+)\]\([^\n)]*\)", r"\1", text)
    text = re.sub(r"(?m)^#{1,6} +|[*]{2}|\x60{1,3}", "", text).strip()
    return ("…" if len(text) > 900 else "") + text[-900:]


def activity(rows):
    """Group adjacent tool calls into at most three short, safe activity rows."""
    groups = []
    for row in rows:
        if row["kind"] == "message":
            continue
        name = (row["tool"] or "").lower()
        label = "子任务" if row["kind"] == "agent-start" else TOOLS.get(name, "工具")
        if not groups or groups[-1][0] != label:
            if len(groups) >= 3:
                break
            groups.append((label, [], set()))
        groups[-1][1].append(row["lifecycle_state"])
        if label == "命令":
            word = re.match(r"^\s*([A-Za-z0-9_-]+)(?:\s|$)", str(row["program"] or ""))
            if word and word[1] in PROGRAMS:
                groups[-1][2].add(PROGRAMS[word[1]])
    out = []
    for label, states, programs in reversed(groups):
        active = any(
            x in ("running", "pending", "started", "in_progress") for x in states
        )
        failed = states.count("failed")
        mark = (
            "◌"
            if active
            else "!"
            if failed
            else "✓"
            if all(x == "completed" for x in states)
            else "·"
        )
        if label == "命令":
            name = ("正在执行" if active else "已调用") + f" {len(states)} 条命令"
        else:
            name = label + (f" × {len(states)}" if len(states) > 1 else "")
        if programs:
            name += " · " + "、".join(sorted(programs)[:3])
        if failed:
            name += f" · {failed} 次失败"
        out.append(mark + "  " + name)
    return out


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
            """SELECT ordinal,item_id,revision,kind,lifecycle_state,
                 json_extract(payload_json,'$.observedAt') AS at_ms,
                 CASE WHEN kind='tool-call' THEN json_extract(payload_json,'$.body.name') END AS tool,
                 CASE WHEN kind='tool-call' THEN substr(json_extract(payload_json,'$.body.input.command'),1,40) END AS program,
                 CASE WHEN kind='message' THEN payload_json END AS payload_json
               FROM journal_items WHERE session_id=? AND epoch=? AND ordinal>? AND turn_item_id=?
               AND root=1 AND hidden=0 AND subagent_row=0
               AND (kind IN ('tool-call','agent-start') OR
                    (kind='message' AND message_role='assistant' AND assistant_prose=1 AND command_entry=0))
               ORDER BY ordinal DESC LIMIT 64""",
            (sid, epoch, row["ordinal"], row["item_id"]),
        ).fetchall()
        text = next(
            (
                r
                for r in rows
                if r["kind"] == "message" and r["ordinal"] > stream["cursor"]
            ),
            None,
        )
        if text and text["payload_json"]:
            frame["draft"] = preview(assistant_text(db, sid, epoch, text))
    if rows:
        frame["last"] = max(start, max(r["at_ms"] or 0 for r in rows))
    frame["activity"] = activity(rows)
    return frame


def merge(frame, snapshot):
    """Only the paired client can supply controls, and only for this exact turn."""
    if not snapshot or any(
        frame[k] != snapshot.get(k) for k in ("epoch", "turn", "sid", "running")
    ):
        return frame
    result = dict(snapshot)
    if frame["running"]:
        result.update(
            activity=frame.get("activity", []),
            draft=frame.get("draft", ""),
            now=frame["now"],
            last=max(frame["last"], snapshot.get("last") or 0),
        )
    return result
