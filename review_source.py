"""Read-only adapters for submitted reviews and independent Botmux responses."""

import hashlib
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

UUID = r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}"
MESSAGE = r"om_[a-zA-Z0-9_-]{8,100}"


def readonly(path):
    db = sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only = ON")
    return db


def dispatch_rows(db, home, since):
    return db.execute(
        """SELECT id, task_id, assignee_orca_session_id AS worker, status,
                  CAST(strftime('%s',dispatched_at) AS INTEGER) AS starts, CAST(strftime('%s',completed_at) AS INTEGER) AS ends
           FROM dispatch_contexts WHERE creator_orca_session_id=?
             AND (completed_at IS NULL OR CAST(strftime('%s',completed_at) AS INTEGER)>=?)
             AND assignee_orca_session_id IS NOT NULL ORDER BY dispatched_at""",
        (home, since),
    )


def receipt(payload, blob, chat):
    """Only successful send tool calls. Never parse human or assistant prose."""
    event = json.loads(payload)
    body = event["body"]
    # Orca journals Claude Code commands as Bash and Codex commands as shell.
    # Both carry input.command and the same bounded output with a digest.
    if body.get("state") != "completed" or body.get("name") not in ("Bash", "shell"):
        return
    code = body.get("exitCode", 0)
    if type(code) is not int or code != 0:
        return
    command = body["input"].get("command")
    if not isinstance(command, str):
        return
    explicit = "review receipt" in command
    if not explicit and not (
        re.search(r"\bsend\s", command) and "--mr" in command and "--send" in command
    ):
        return
    out = body.get("output") or {}
    # Orca can truncate the inline preview while storing a complete compressed output.
    if (not blob and out.get("truncated")) or out.get("byteLength", 0) > 65536:
        return
    text = out.get("head", "")
    if blob:
        if (
            blob[:2] != b"\x01\x28"
            or out.get("stored", {}).get("truncated") is not False
            or out["stored"].get("jsonBytes", 0) > 131072
        ):
            return
        raw = subprocess.check_output(
            ["zstd", "-dc", "-M8MB"],
            input=blob[1:],
            timeout=4,
            stderr=subprocess.DEVNULL,
        )
        text = json.loads(raw)
    if not isinstance(text, str) or not text:
        return
    if hashlib.sha256(text.encode()).hexdigest() != out.get("digest"):
        return
    for line in text.splitlines():
        if not line.startswith("{") or not (
            "brr-send-" in line or "orca-feishu.review/v1" in line
        ):
            continue
        record = json.loads(line)
        if (
            record.get("kind") == "send"
            and record.get("event") == "sent"
            and record.get("chat_id") == chat
            and re.fullmatch(MESSAGE, record.get("message_id", ""))
            and (
                (explicit and record.get("schema") == "orca-feishu.review/v1")
                or (
                    not explicit
                    and re.fullmatch(
                        r"brr-send-[0-9a-f]{32}", record.get("idempotency_key", "")
                    )
                )
            )
            and abs(record["created_at"] - event["observedAt"]) <= 300_000
        ):
            return record


def discover(config, since, base=None):
    """Link a journal item to its dispatch at send time, never to the latest worker."""
    base = base or Path.home() / ".orca"
    with (
        closing(readonly(base / "orchestration.db")) as orch,
        closing(readonly(base / "agent-session-domain.db")) as db,
    ):
        for ctx in dispatch_rows(orch, config["home"], since):
            worker = ctx["worker"]
            if not re.fullmatch(UUID, worker) or not ctx["starts"]:
                continue
            rows = db.execute(
                """SELECT j.payload_json, j.output_blob, j.epoch, s.workspace_id
                   FROM journal_items j JOIN journal_chat_state s
                   ON j.session_id=s.session_id AND j.epoch=s.epoch
                   WHERE j.session_id=? AND j.kind='tool-call' AND j.hidden=0
                     AND j.root=1 AND j.subagent_row=0
                     AND ((instr(j.payload_json,'--send') AND instr(j.payload_json,'--mr'))
                          OR instr(j.payload_json,'review receipt'))
                     AND length(j.payload_json)<262144
                     AND coalesce(length(j.output_blob),0)<131072""",
                (worker,),
            )
            for row in rows:
                try:
                    rec = receipt(
                        row["payload_json"], row["output_blob"], config["chat"]
                    )
                except (
                    ValueError,
                    TypeError,
                    KeyError,
                    AttributeError,
                    subprocess.SubprocessError,
                ):
                    continue
                if not rec:
                    continue
                stamp = rec["created_at"] // 1000
                if stamp < max(since, ctx["starts"]) or (
                    ctx["ends"] and stamp > ctx["ends"]
                ):
                    continue
                yield (
                    rec["message_id"],
                    {
                        "worker": worker,
                        "workspace": row["workspace_id"],
                        "epoch": row["epoch"],
                        "dispatch": ctx["id"],
                        "task": ctx["task_id"],
                        "sent": stamp,
                    },
                )


def assigned(config, watch, base=None):
    """Return a chat ID only while both ownership and the session generation agree."""
    base = base or Path.home() / ".orca"
    with closing(readonly(base / "orchestration.db")) as db:
        row = db.execute(
            """SELECT status FROM dispatch_contexts WHERE id=? AND task_id=?
               AND creator_orca_session_id=? AND assignee_orca_session_id=?""",
            (watch["dispatch"], watch["task"], config["home"], watch["worker"]),
        ).fetchone()
    if not row:
        return None
    if row[0] in ("completed", "failed", "cancelled", "canceled"):
        return config["home"]
    if row[0] != "dispatched":
        return None
    with closing(readonly(base / "agent-session-domain.db")) as db:
        current = db.execute(
            "SELECT epoch,workspace_id FROM journal_chat_state WHERE session_id=?",
            (watch["worker"],),
        ).fetchone()
    if current and tuple(current) == (watch["epoch"], watch["workspace"]):
        return watch["worker"]
    return None


def botmux_proof(config, root, thread, base=None):
    """Map same-app output to a different, thread-scoped Botmux session."""
    base = base or Path.home() / ".botmux/data"
    app = config["app"]
    store = base / "session-stores" / app / "sessions.db"
    if not store.is_file():
        return {}
    proof = {}
    with closing(readonly(store)) as db:
        rows = db.execute(
            """SELECT session_id,row FROM sessions
               WHERE json_extract(row,'$.rootMessageId')=?""",
            (root,),
        )
        for sid, raw in rows:
            s = json.loads(raw)
            if not (
                re.fullmatch(UUID, sid)
                and s.get("sessionId") == sid
                and s.get("larkAppId") == app
                and s.get("chatId") == config["chat"]
                and s.get("larkThreadId") == thread
                and s.get("scope") == "thread"
            ):
                continue
            if (
                s.get("streamCardId")
                and (s.get("lastTurn") or {}).get("outcome") == "delivered"
            ):
                proof[s["streamCardId"]] = sid
            ledger = base / "turn-sends" / (sid + ".jsonl")
            if not ledger.is_file():
                continue
            with ledger.open() as lines:
                for line in lines:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    receipt = event.get("deliveryReceipt") or {}
                    if (
                        event.get("sessionId") == event.get("targetSessionId") == sid
                        and event.get("targetChatId") == config["chat"]
                        and event.get("targetRootMessageId") == root
                        and event.get("responseKind") == "final"
                        and receipt.get("status") == "delivered"
                    ):
                        for msg in receipt.get("messages", []):
                            if msg.get("messageId") == event.get("messageId"):
                                proof[msg["messageId"]] = sid
    return proof
