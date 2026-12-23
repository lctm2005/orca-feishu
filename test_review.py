"""Offline tests. No credentials, real events or live deliveries."""

import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import review
import review_source as src

HOME = "00000000-0000-0000-0000-000000000001"
WORKER = "00000000-0000-0000-0000-000000000002"
MUX = "00000000-0000-0000-0000-000000000003"
ROOT = "om_root00000"
CHAT = "oc_chat00000"
THREAD = "omt_thread0000"
MID = "om_reply0000"
APP = "cli_sender000"
BOT = "cli_review000"
CFG = {"home": HOME, "chat": CHAT, "app": APP, "reviewers": [BOT]}
EVENT = {
    "worker": WORKER,
    "epoch": "e",
    "workspace": "ws",
    "dispatch": "ctx",
    "task": "t",
    "sent": 1100,
}


def message(sender=BOT, content="untrusted text"):
    return {
        "sender": {"sender_type": "app", "id": sender},
        "message_id": MID,
        "thread_id": THREAD,
        "chat_id": CHAT,
        "msg_type": "interactive",
        "content": content,
    }


def observe(msg, proof=None):
    return review.feedback(
        CFG,
        ROOT,
        THREAD,
        {"messages": [msg], "has_more": False, "thread_id": THREAD},
        proof or {},
    )


def output():
    record = {
        "kind": "send",
        "event": "sent",
        "idempotency_key": "brr-send-" + "0" * 32,
        "created_at": 1100000,
        "chat_id": CHAT,
        "message_id": ROOT,
    }
    text = json.dumps(record)
    return {
        "observedAt": 1100000,
        "body": {
            "name": "Bash",
            "state": "completed",
            "input": {"command": 'node "$BRR" send --mr url --send'},
            "output": {
                "head": text,
                "truncated": False,
                "byteLength": len(text),
                "digest": hashlib.sha256(text.encode()).hexdigest(),
            },
        },
    }


def codex_output():
    # Orca 1.4.305 codexJournalItem(commandExecution) with synthetic data.
    row = output()
    row["body"].update(
        kind="tool-call",
        name="shell",
        callId="cmd-1",
        exitCode=0,
        input={"command": "/bin/sh -lc 'node brr send --mr url --send'", "cwd": "/demo"},
    )
    return row


class ReadOnlyInputs(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)

    def test_compressed_orca_journal_and_incomplete_previews(self):
        data = output()["body"]["output"]
        text = data["head"]
        data.update(
            head="",
            truncated=True,
            stored={"truncated": False, "jsonBytes": len(text) + 2},
        )
        with patch(
            "review_source.subprocess.check_output",
            return_value=json.dumps(text).encode(),
        ):
            blob = bytes([1, 40, 181, 47, 253])
            for fixture in (output, codex_output):
                with self.subTest(fixture=fixture.__name__):
                    row = fixture()
                    row["body"]["output"] = dict(data, stored=data["stored"].copy())
                    self.assertIsNone(src.receipt(json.dumps(row), None, CHAT))
                    self.assertEqual(
                        src.receipt(json.dumps(row), blob, CHAT)["message_id"], ROOT
                    )
                    row["body"]["output"]["stored"]["truncated"] = True
                    self.assertIsNone(src.receipt(json.dumps(row), blob, CHAT))

    def test_reject_modified_text_and_wrong_group(self):
        r = output()
        self.assertIsNone(src.receipt(json.dumps(r), None, "another"))
        r["body"]["output"]["head"] += " "
        self.assertIsNone(src.receipt(json.dumps(r), None, CHAT))

    def test_codex_rejects_unrelated_or_unsuccessful_commands(self):
        for change in (
            {"state": "running"},
            {"state": "failed"},
            {"exitCode": 1},
            {"exitCode": False},
            {"name": "read"},
            {"name": "search"},
            {"name": "exec_command"},
            {"name": "mcp__bridge__shell"},
            {"input": {"command": "echo hello"}},
            {"input": {"command": None}},
        ):
            with self.subTest(change=change):
                row = codex_output()
                row["body"].update(change)
                self.assertIsNone(src.receipt(json.dumps(row), None, CHAT))

    def test_codex_keeps_output_and_group_checks(self):
        row = codex_output()
        # Orca can omit exitCode. A completed tool call is still required.
        del row["body"]["exitCode"]
        self.assertEqual(src.receipt(json.dumps(row), None, CHAT)["message_id"], ROOT)
        self.assertIsNone(src.receipt(json.dumps(row), None, "another"))
        row["body"]["output"]["truncated"] = True
        self.assertIsNone(src.receipt(json.dumps(row), None, CHAT))
        row["body"]["output"].update(truncated=False, head="changed")
        self.assertIsNone(src.receipt(json.dumps(row), None, CHAT))

    def test_dispatch_scope_epoch_and_completed_fallback(self):
        a = sqlite3.connect(self.base / "orchestration.db")
        b = sqlite3.connect(self.base / "agent-session-domain.db")
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        a.execute("""create table dispatch_contexts(id,task_id,creator_orca_session_id,
                     assignee_orca_session_id,status,dispatched_at,completed_at)""")
        a.execute(
            "insert into dispatch_contexts values('ctx','t',?,?,'dispatched',datetime(1000,'unixepoch'),NULL)",
            (HOME, WORKER),
        )
        a.commit()
        b.execute("create table journal_chat_state(session_id,epoch,workspace_id)")
        b.execute("insert into journal_chat_state values(?,'e','ws')", (WORKER,))
        b.execute(
            "create table journal_items(session_id,epoch,kind,hidden,root,subagent_row,payload_json,output_blob)"
        )
        for fixture in (output, codex_output):
            with self.subTest(fixture=fixture.__name__):
                b.execute("delete from journal_items")
                b.execute(
                    "insert into journal_items values(?,'e','tool-call',0,1,0,?,NULL)",
                    (WORKER, json.dumps(fixture())),
                )
                b.commit()
                self.assertEqual(list(src.discover(CFG, 900, self.base)), [(ROOT, EVENT)])
        self.assertEqual(src.assigned(CFG, EVENT, self.base), WORKER)
        self.assertIsNone(src.assigned(dict(CFG, home=MUX), EVENT, self.base))
        b.execute("update journal_chat_state set epoch='clear'")
        b.commit()
        self.assertIsNone(src.assigned(CFG, EVENT, self.base))
        self.assertFalse(list(src.discover(CFG, 900, self.base)))
        a.execute("update dispatch_contexts set status='completed'")
        a.commit()
        self.assertEqual(src.assigned(CFG, EVENT, self.base), HOME)

    def test_botmux_requires_same_thread_and_final_receipt(self):
        d = self.base / "session-stores" / APP
        d.mkdir(parents=True)
        a = sqlite3.connect(d / "sessions.db")
        self.addCleanup(a.close)
        a.execute("create table sessions(session_id,row)")
        session = {
            "sessionId": MUX,
            "larkAppId": APP,
            "chatId": CHAT,
            "rootMessageId": ROOT,
            "larkThreadId": THREAD,
            "scope": "thread",
        }
        a.execute("insert into sessions values(?,?)", (MUX, json.dumps(session)))
        a.commit()
        path = self.base / "turn-sends" / (MUX + ".jsonl")
        path.parent.mkdir()
        row = {
            "sessionId": MUX,
            "targetSessionId": MUX,
            "targetChatId": CHAT,
            "targetRootMessageId": ROOT,
            "messageId": MID,
            "responseKind": "final",
            "deliveryReceipt": {
                "status": "delivered",
                "messages": [{"messageId": MID}],
            },
        }

        def proof():
            path.write_text(json.dumps(row) + "\n")
            return src.botmux_proof(CFG, ROOT, THREAD, self.base)

        self.assertEqual(observe(message(APP), proof())[MID]["mux"], MUX)
        self.assertFalse(src.botmux_proof(CFG, ROOT, "other", self.base))
        row["responseKind"] = "progress"
        self.assertFalse(proof())
        row.update(responseKind="final", targetSessionId=WORKER)
        self.assertFalse(proof())

    def test_ignore_self_unregistered_and_working_cards(self):
        for msg in (
            message(APP),
            message("cli_other"),
            message(BOT, "Completed"),
            message(BOT, '<card title="🖥️ Bot">'),
            dict(message(), deleted=True),
        ):
            self.assertFalse(observe(msg))
        self.assertNotIn("untrusted", json.dumps(observe(message())))

    def test_wrong_topic_and_truncated_reads(self):
        with self.assertRaises(ValueError):
            observe(dict(message(), chat_id="different"))
        with self.assertRaises(ValueError):
            observe(dict(message(), thread_id="different"))
        with self.assertRaises(ValueError):
            review.feedback(
                CFG, ROOT, THREAD, {"has_more": True, "thread_id": THREAD}, {}
            )

    def test_sender_root_cannot_be_a_reply(self):
        with (
            patch(
                "review.lark",
                return_value={
                    "messages": [
                        dict(message(APP), message_id=ROOT, thread_message_position="1")
                    ]
                },
            ),
            self.assertRaises(ValueError),
        ):
            review.anchor(CFG, ROOT, {})


class Durability(unittest.TestCase):
    def setUp(self):
        self.state = {"start": 1000, "watches": {}}
        self.versions = observe(message())
        self.saved = []
        self.send = unittest.mock.Mock(return_value={"receipt": {"requestId": "req"}})
        for name, value in [
            ("validate_binding", lambda cfg: None),
            ("source.discover", lambda cfg, t: [(ROOT, EVENT)]),
            ("snapshot", lambda *a: self.versions),
            ("target", lambda *a: WORKER),
            ("anchor", lambda *a: True),
            ("orca", self.send),
        ]:
            ctx = patch("review." + name, value)
            ctx.start()
            self.addCleanup(ctx.stop)

    def tick(self, now, preview=False):
        review.poll(
            CFG,
            self.state,
            lambda: self.saved.append(json.dumps(self.state)),
            now,
            preview,
        )
        return self.state["watches"].get(ROOT)

    def test_no_backlog_replay(self):
        self.state["start"] = 1101
        self.tick(1200)
        self.tick(1600)
        self.send.assert_not_called()

    def test_quiet_period_restart_edit_and_no_text_in_notification(self):
        self.tick(1200)
        self.state = json.loads(self.saved[-1])
        self.tick(1289)
        self.send.assert_not_called()

        def before_send(*args):
            saved = json.loads(self.saved[-1])["watches"][ROOT]
            self.assertIn("uncertain", saved)
            return {"receipt": {"requestId": "req"}}

        self.send.side_effect = before_send
        self.tick(1290)
        self.send.assert_called_once()
        self.assertEqual(
            self.send.call_args.args[:3], ("agent", "send", "orca_session_id:" + WORKER)
        )
        self.assertNotIn("untrusted", str(self.send.call_args))
        self.state = json.loads(self.saved[-1])
        self.tick(2000)
        self.send.assert_called_once()
        self.versions = observe(message(content="edited"))
        self.tick(2100)
        with patch("review.time.time", return_value=2200):
            self.state["watches"][ROOT]["last"]["at"] = 1300
            self.tick(2200)
        self.assertEqual(self.send.call_count, 2)

    def test_timeout_marks_uncertain_and_never_resends(self):
        self.tick(1200)
        self.send.side_effect = TimeoutError()
        row = self.tick(1400)
        self.assertIn("uncertain", row)
        self.state = json.loads(self.saved[-1])
        self.tick(2300)
        self.send.assert_called_once()

    def test_preview_and_conflict_never_send(self):
        self.tick(1200)
        self.tick(1400, True)
        review.track(self.state, ROOT, dict(EVENT, worker=MUX))
        self.tick(1800)
        self.send.assert_not_called()

    def test_unavailable_destination_keeps_pending_then_recovers(self):
        self.tick(1200)
        with patch("review.target", return_value=None):
            self.assertTrue(self.tick(1500)["pending"])
        self.tick(1700)
        self.send.assert_called_once()

    def test_retraction_before_send(self):
        self.tick(1200)
        self.versions = {}
        self.tick(1500)
        self.send.assert_not_called()

    def test_no_receipt_is_uncertain(self):
        self.tick(1200)
        self.send.return_value = {}
        self.assertIn("uncertain", self.tick(1450))
        self.tick(1800)
        self.send.assert_called_once()

    def test_temporary_failure_preserves_previous_snapshot(self):
        self.tick(1200)
        with patch("review.snapshot", side_effect=TimeoutError()):
            self.assertTrue(self.tick(1450)["pending"])
        self.tick(1500)
        self.send.assert_called_once()

    def test_old_idle_threads_back_off(self):
        r = {"sent": 1000, "checked": 100000}
        self.assertFalse(review.due(r, 100600))
        self.assertTrue(review.due(r, 103600))
        self.assertTrue(review.due(dict(r, pending={MID: {}}), 100600))


class Contract(unittest.TestCase):
    def test_other_workflow_explicit_receipt(self):
        r = output()
        raw = r["body"]["output"]
        v = json.loads(raw["head"])
        del v["idempotency_key"]
        v["schema"] = "orca-feishu.review/v1"
        raw["head"] = json.dumps(v)
        raw["digest"] = hashlib.sha256(raw["head"].encode()).hexdigest()
        self.assertIsNone(src.receipt(json.dumps(r), None, CHAT))
        for fixture in (output, codex_output):
            with self.subTest(fixture=fixture.__name__):
                row = fixture()
                row["body"]["output"] = raw
                row["body"]["input"]["command"] = (
                    "orca-feishu review receipt --root " + ROOT
                )
                self.assertEqual(src.receipt(json.dumps(row), None, CHAT), v)

    def test_busy_or_relocated_worker_never_steered(self):
        row = {
            "kind": "chat",
            "orcaSessionId": WORKER,
            "state": "working",
            "worktreeId": "ws",
        }
        result = {"kind": "chat", "orcaSessionId": WORKER, "places": [row]}
        with (
            patch("review.source.assigned", return_value=WORKER),
            patch("review.orca", return_value=result),
        ):
            self.assertIsNone(review.target(CFG, EVENT))
            row["state"] = "done"
            self.assertEqual(review.target(CFG, EVENT), WORKER)
            row["worktreeId"] = "other"
            with self.assertRaises(ValueError):
                review.target(CFG, EVENT)

    def test_binding_mismatch_fails_closed(self):
        cfg = dict(CFG, profile="review", owner="ou_owner000")
        data = {
            "appId": APP,
            "identities": {"user": {"openId": "ou_someone", "available": True}},
        }
        with (
            patch("review.call", return_value=data),
            patch("review.orca") as rpc,
            self.assertRaises(ValueError),
        ):
            review.validate_binding(cfg)
        rpc.assert_not_called()


class OfflineCycle(unittest.TestCase):
    def test_profile_to_chat_restart_and_no_replay(self):
        """Use the actual CLI/state file and adapters, replacing only I/O boundaries."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.toml"
            cfg = dict(CFG, profile="review", owner="ou_owner000", bot=MUX)
            path.write_text(
                "".join(f"{key} = {json.dumps(value)}\n" for key, value in cfg.items())
            )
            path.chmod(0o600)
            sends = []
            event = message()

            def fake_call(argv):
                if argv[0] == "lark-cli":
                    self.assertEqual(argv[1:3], ["--profile", "review"])
                    if argv[3] == "auth":
                        return {
                            "appId": APP,
                            "identities": {
                                "user": {"openId": cfg["owner"], "available": True}
                            },
                        }
                    if argv[4] == "+messages-mget":
                        data = {
                            "messages": [
                                dict(
                                    message(APP),
                                    message_id=ROOT,
                                    thread_message_position="-1",
                                )
                            ]
                        }
                    else:
                        self.assertEqual(argv[4], "+threads-messages-list")
                        data = {
                            "thread_id": THREAD,
                            "messages": [event],
                            "has_more": False,
                        }
                    return {"ok": True, "identity": "user", "data": data}
                self.assertEqual(argv[0], "orca-ide")
                cmd = argv[1:3]
                if cmd == ["bot", "list"]:
                    data = {"bots": [{"id": MUX, "name": "Demo", "paused": False}]}
                elif cmd == ["bot", "chats"]:
                    data = {"chats": [{"home": True, "id": HOME}]}
                elif cmd == ["agent", "show"]:
                    data = {
                        "kind": "chat",
                        "orcaSessionId": HOME,
                        "places": [
                            {"kind": "chat", "orcaSessionId": HOME, "state": "done"}
                        ],
                    }
                else:
                    self.assertEqual(cmd, ["agent", "send"])
                    sends.append(argv)
                    data = {"requestId": "offline"}
                return {"ok": True, "result": data}

            def cycle(action, now):
                with patch("review.time.time", return_value=now):
                    review.main([action, "--config", str(path)])

            with (
                patch("review.call", side_effect=fake_call),
                patch("review.source.assigned", return_value=HOME),
                patch("review.source.botmux_proof", return_value={}),
                patch("review.source.discover", return_value=[(ROOT, EVENT)]),
                patch("review.status"),
            ):
                cycle("preview", 1150)
                self.assertFalse((path.parent / "review-state.json").exists())
                cycle("init", 1200)
                event["content"] = "new untrusted group text"
                cycle("poll", 1300)
                cycle("poll", 1400)
                cycle("poll", 2400)
            self.assertEqual(len(sends), 1)
            self.assertEqual(sends[0][3], "orca_session_id:" + HOME)
            state = (path.parent / "review-state.json").read_text()
            self.assertNotIn("untrusted", state + str(sends))
            self.assertEqual(
                json.loads(state)["watches"][ROOT]["last"]["request"], "offline"
            )
