"""Submit only a freshly confirmed, bound Feishu answer via the local paired client."""

import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

CLIENT = Path(__file__).resolve().parent / "native" / "client.cjs"
ACTION = "answer_item_v1"


def enabled():
    try:
        st = Path("answer.link").stat()
        return (
            st.st_uid == os.getuid()
            and not st.st_mode & 0o077
            and st.st_size > 0
            and CLIENT.is_file()
            and CLIENT.with_name("orca-api.cjs").is_file()
        )
    except OSError:
        return False


def paired(payload):
    proc = subprocess.run(
        ["node", str(CLIENT)],
        input=json.dumps(payload).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=20,
        check=False,
    )
    return json.loads(proc.stdout)


def offer(ticket, selection):
    # Only store the draft server-side. Callbacks carry a random reference, never the answer.
    if ticket["view"].get("native") and enabled():
        # Feishu's validated form uses lists for both single and multi select.
        # Orca needs one string per single-choice question.
        selection = dict(
            selection,
            answers=[
                choice[0] if isinstance(choice, list) and not q["multi"] else choice
                for q, choice in zip(
                    ticket["view"]["questions"], selection["answers"], strict=True
                )
            ],
        )
        ticket.update(
            kind="answer_review", selection=selection, expires=time.time() + 900
        )


def submit(app, event, ticket):
    mid = event["msg"]
    direct = (
        ticket.get("kind") == "question"
        and ticket.get("view", {}).get("direct")
        and event.get("name") == "answer_" + ticket["ref"]
        and not event.get("value")
    )
    legacy = ticket.get("kind") == "answer_review" and event.get("value") == {
        "action": ACTION,
        "ref": ticket["ref"],
    }
    if (
        not (direct or legacy)
        or event.get("type") != "card"
        or event.get("tag") != "button"
        or getattr(app, "editing", None) != mid
        or not ticket.get("view", {}).get("native")
        or ticket["dm"]
        != {key: event.get(key) for key in ("app", "owner", "tenant", "chat")}
        or ticket["dm"] != app.get("dm")
        or ticket["expires"] <= time.time()
        or ticket.get("used")
        or ticket != app.get("card:" + mid)
    ):
        return

    def finish(message):
        ticket.pop("selection", None)
        app.receipt(mid, ticket, message)

    if not enabled():
        return finish("未提交。答题连接不可用，请在 Orca 原事项中作答。")
    if not app.valid(ticket):
        return finish("原问题已变化，未提交。")
    if direct:
        from cards import OtherAnswerError, draft

        try:
            fields = draft(dict(ticket["view"], ref=ticket["ref"]), event.get("fields"))
            normalized = dict(ticket)
            offer(normalized, fields)
            entry = normalized["selection"]
        except OtherAnswerError as exc:
            return app.send(str(exc))
        except (TypeError, ValueError, KeyError):
            return app.send("请完整填写当前表单，尚未提交。")
    else:
        entry = ticket["selection"]
    key = json.dumps([app.app, app.route["bot"], ticket["uid"], ticket["event"]])
    request_id = hashlib.sha256(key.encode()).hexdigest()
    ledger = "answer:" + request_id
    payload = {
        "op": "answer",
        "bot": app.route["bot"],
        "uid": ticket["uid"],
        "chat": ticket["chat"],
        "version": ticket["version"],
        "event": ticket["event"],
        "requestId": request_id,
        "answers": entry["answers"],
        "note": entry["note"],
    }
    # One attempt per question across all cards and service restarts.
    claimed = app.db.execute(
        "INSERT OR IGNORE INTO kv (k,val) VALUES (?,?)",
        (ledger, json.dumps({"state": "pending"})),
    ).rowcount
    if not claimed:
        return finish("这道题已有提交记录，未重复提交。请查看原事项。")
    try:
        result = paired(payload)
        receipt = result.get("eventId")
        if (
            result.get("ok") is True
            and isinstance(receipt, str)
            and re.fullmatch("e[1-9][0-9]*", receipt)
        ):
            app.put(ledger, {"state": "accepted", "event": receipt})
            return finish(f"已提交到 Orca 事项 #{ticket['number']}。回执 {receipt}。")
        if result.get("error") in {
            "unsupported",
            "private_link_required",
            "shape",
            "choice",
            "invalid",
            "item_changed",
            "wrong_item",
            "item_closed",
            "invalid_argument",
            "permission_denied",
            "local_only",
        }:
            app.db.execute("DELETE FROM kv WHERE k=?", (ledger,))
            return finish("Orca 未接受这份答案。请重新打开原事项，核对问题或答题连接。")
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        pass
    # A lost response must not cause another write. Check the original activity.
    try:
        rows = app.detail(ticket["number"])["events"]
        proof = next(
            (
                e
                for e in rows
                if e.get("kind") == "commented"
                and (e.get("actor") or {}).get("kind") == "owner"
                and (e.get("data") or {}).get("requestId") == request_id
                and e["data"].get("answers") == ticket["event"]
            ),
            None,
        )
    except Exception:
        proof = None
    if proof:
        app.put(ledger, {"state": "accepted", "event": proof["id"]})
        return finish(
            f"已核实 Orca 事项 #{ticket['number']} 收到答案。回执 {proof['id']}。"
        )
    app.put(ledger, {"state": "unknown"})
    return finish("回执未确认，未自动重试。请在 Orca 原事项中查看。")
