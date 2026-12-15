"""Read-only progress for one pinned Home Chat. Never publish command arguments."""

import contextlib
import json
import re
import time

import visible

POLL = 1.2
ACTIVE_POLL = 0.55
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


# The field is a human-facing tool label. Reject anything that resembles a
# credential, path, URL, script or a pasted command before it reaches the DM.
UNSAFE_LABEL = re.compile(
    r"(?i)password|passwd|(?:api|access|private|secret)[ _-]?key|secret|token|bearer"
    r"|authorization|cookie|credential|密钥|密码|令牌|私钥|口令|凭据"
    r"|https?:|://|@|[\\/|;&$\x60<>=\x00-\x1f]|\s--?\w|^-\w|[a-z0-9_+-]{24,}"
    r"|\b(?:cli_|ou_|om_|oc_|sk-|ghp_|github_pat_)[a-z0-9_-]+"
)
GIT_ACTIONS = {
    "status": "查看 Git 状态",
    "diff": "比较代码变更",
    "log": "查看提交历史",
    "show": "查看 Git 提交",
    "branch": "检查分支",
    "fetch": "获取远端更新",
}
ITEM_STATES = {
    "planned": "已列入计划",
    "working": "执行中",
    "in_progress": "执行中",
    "needs_you": "等待你处理",
    "waiting": "等待中",
    "done": "已完成",
    "canceled": "已取消",
}


def tool_label(row):
    """Use the tool's own short description, never an arbitrary command line."""
    description = row["description"]
    if isinstance(description, str):
        description = description.strip()
        if 0 < len(description) <= 160 and not UNSAFE_LABEL.search(description):
            return description
    name = (row["tool"] or "").lower()
    label = TOOLS.get(name, "执行工具")
    if label != "命令":
        return label
    words = str(row["program"] or "").split()
    program = words[0] if words else ""
    if program == "git" and len(words) > 1 and words[1] in GIT_ACTIONS:
        return GIT_ACTIONS[words[1]]
    if program in PROGRAMS:
        if program in ("rg", "grep", "cat", "head", "ls", "pwd"):
            return PROGRAMS[program]
        return "运行 " + PROGRAMS[program]
    return "执行终端命令"


def activity(rows):
    """Render individual actions in order. Preserve running and failed states."""
    lines = []
    for row in rows:
        kind = row["kind"]
        if kind == "message":
            continue
        if kind == "bot-item-note":
            number = row["number"]
            status = ITEM_STATES.get(row["status"])
            if not status or type(number) is not int:
                continue
            lines.append(f"·  事项 #{number} · {status}")
        elif kind == "agent-start":
            lines.append("↗  启动子任务")
        else:
            state = row["lifecycle_state"]
            mark = {
                "completed": "✓",
                "failed": "✕  失败 ·",
                "cancelled": "已取消 ·",
                "interrupted": "已中断 ·",
                "running": "◌",
                "in_progress": "◌",
                "pending": "等待 ·",
                "started": "◌",
            }.get(state, "·")
            lines.append(f"{mark}  {tool_label(row)}")
        if len(lines) == 5:
            break
    return list(reversed(lines))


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
                 CASE WHEN kind='tool-call' THEN substr(json_extract(payload_json,'$.body.input.description'),1,161) END AS description,
                 CASE WHEN kind='bot-item-note' THEN json_extract(payload_json,'$.body.entries[0].number') END AS number,
                 CASE WHEN kind='bot-item-note' THEN json_extract(payload_json,'$.body.entries[0].status') END AS status,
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
    frame["activity"] = activity(rows)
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
            activity=frame.get("activity", []),
            draft=frame.get("draft", ""),
            last=max(frame["last"], snapshot.get("last") or 0),
        )
    return result
