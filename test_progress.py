"""Streaming regression checks with a disposable Orca journal and a fake Feishu DM."""

import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import live
import progress
import test_local
import visible


class Streaming(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        a = self.a
        self.addCleanup(a.db.close)
        a.verify = Mock()
        a.send_chat = lambda *a: self.fail("agent write")
        self.engine = live.get(a)
        self.engine.started = 1000
        self.clock = self.enterContext(patch("time.time", return_value=10))
        self.available = self.enterContext(patch("live.available", return_value=False))
        self.engine.client.request = Mock(side_effect=AssertionError("unpaired RPC"))
        self.binding = {"chat": a.home, "epoch": "e", "cursor": 1}
        a.put("stream", self.binding)
        self.enterContext(patch.object(visible, "DB", Path.cwd() / "test.db"))
        self.db = sqlite3.connect(visible.DB, isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE journal_chat_state(session_id,epoch);
            CREATE TABLE journal_items(session_id,epoch,ordinal,item_id,revision,kind,
                message_role,lifecycle_state,hidden,root,subagent_row,turn_item_id,
                assistant_prose,command_entry,payload_json);
            CREATE TABLE journal_text_tail(session_id,epoch,item_id,seq,text);
        """)
        self.db.execute("INSERT INTO journal_chat_state VALUES(?,?)", (a.home, "e"))
        self.turn("running")
        self.events = []
        a.send = lambda obj, kind, key: self.events.append(("send", obj)) or "om_flow"
        a.patch = lambda mid, obj: self.events.append((mid, obj))

    def put(
        self, n, body, *, hidden=0, subagent=0, root=1, parent="t", sid=None, entry=0
    ):
        payload = json.dumps(dict(body=body, observedAt=2000 + n, revision=1))
        self.db.execute(
            "INSERT INTO journal_items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                sid or self.a.home,
                "e",
                n,
                str(n),
                1,
                body["kind"],
                body.get("role"),
                body.get("state"),
                hidden,
                root,
                subagent,
                parent,
                1,
                entry,
                payload,
            ),
        )

    def turn(self, state):
        self.db.execute("DELETE FROM journal_items WHERE kind='turn'")
        self.put(
            2,
            dict(
                kind="turn",
                state=state,
                turnId="one",
                startedAt=2000,
                completedAt=20000 if state != "running" else None,
                outcome="success" if state == "completed" else None,
            ),
        )
        self.db.execute("UPDATE journal_items SET item_id='t' WHERE kind='turn'")

    def tick(self, when):
        self.clock.return_value = when
        self.engine.poll()

    def assistant(self, n, body, role="assistant", **kw):
        self.put(
            n,
            dict(kind="message", role=role, blocks=[dict(type="text", text=body)]),
            **kw,
        )

    def test_stream_single_message_tail_heartbeat_and_end(self):
        self.tick(10)
        self.tick(12)
        self.assertEqual(len(self.events), 1)
        self.put(
            3,
            dict(
                kind="tool-call",
                name="Bash",
                state="completed",
                input={"command": "git status --secret"},
                output="secret",
            ),
        )
        self.put(
            4,
            dict(
                kind="tool-call",
                name="shell",
                state="running",
                input={"command": "python3 /secret"},
                output="secret",
            ),
        )
        self.tick(14)
        self.assertNotIn("条命令", str(self.events[-1]))
        self.assertIn("查看 Git 状态", str(self.events[-1]))
        self.assertIn("Python", str(self.events[-1]))
        self.assistant(5, "试算")
        self.tick(16)
        self.assertIn("试算", str(self.events[-1]))
        self.db.executemany(
            "INSERT INTO journal_text_tail VALUES(?,?,?,?,?)",
            [
                (self.a.home, "e", "5", 1, "错误重复"),
                (self.a.home, "e", "5", 2, "完成"),
                (self.a.home, "e", "5", 3, "一半"),
                ("other", "e", "5", 4, "secret"),
            ],
        )
        self.tick(18)
        self.assertIn("试算完成一半", str(self.events[-1]))
        self.tick(28.5)
        self.assertIn("26s", str(self.events[-1]))
        self.turn("completed")
        self.tick(30)
        self.tick(32)
        self.assertEqual([x[0] for x in self.events], ["send"] + ["om_flow"] * 5)
        self.assertNotIn("secret", str(self.events))
        self.assertNotIn("试算", str(self.events[-1]))
        self.assertIn("本轮完成", str(self.events[-1]))
        self.assertNotIn("停止本轮", str(self.events))
        self.assertEqual(self.a.get("stream"), self.binding)
        self.assertNotIn(
            "试算", str(self.a.db.execute("SELECT val FROM kv").fetchall())
        )

    def test_never_mirror_hidden_or_other_context(self):
        self.assistant(3, "secret", role="reasoning")
        self.assistant(4, "secret", role="user")
        for n, kw in enumerate(
            [
                dict(subagent=1),
                dict(hidden=1),
                dict(root=0),
                dict(entry=1),
                dict(parent="old"),
                dict(sid="elsewhere"),
            ],
            5,
        ):
            self.assistant(n, "secret", **kw)
        self.tick(10)
        self.assertNotIn("secret", str(self.events))
        self.assertEqual(len(self.events), 1)
        self.a.put("stream", None)
        self.tick(23)
        self.a.put("stream", dict(self.binding, epoch="other"))
        self.tick(45)
        self.assertEqual(len(self.events), 1)

    def test_follow_mode_and_private_controls(self):
        self.available.return_value = True
        frame = progress.read(self.binding)
        self.engine.read = Mock(return_value=dict(frame, readonly=False, fence=1))
        self.tick(10)
        self.assertIn("停止本轮", str(self.events[-1]))
        ref = self.a.get("card:om_flow")["ref"]
        self.assistant(3, "继续")
        self.tick(12)
        self.assertEqual(self.a.get("card:om_flow")["ref"], ref)
        self.assertEqual(self.engine.read.call_count, 1)
        self.assertTrue(
            progress.merge(frame, dict(frame, turn="other", readonly=False))["readonly"]
        )
        self.a.put("card:om_flow", dict(self.a.get("card:om_flow"), view="confirm"))
        self.tick(30)
        self.assertEqual(len(self.events), 2)

    def test_no_replay_on_restart(self):
        self.turn("completed")
        self.tick(10)
        self.assertFalse(self.events)
        self.assertFalse(progress.preview("API Error: Request rejected (429)"))
        self.assertLessEqual(len(progress.preview("a" * 1500)), 901)

    def test_pause_and_resume_after_restart(self):
        self.tick(10)
        self.engine = live.Live(self.a)
        self.assistant(3, "继续回复")
        self.tick(14)
        self.assertEqual([entry[0] for entry in self.events], ["send", "om_flow"])
        self.assertIn("继续回复", str(self.events[-1]))

    def test_parent_finishes_while_worker_keeps_ticking(self):
        self.available.return_value = True
        start = dict(progress.read(self.binding), readonly=False, fence=1)
        worker = dict(
            id="task", state="running", agent="Demo", title="检查", start=3000
        )
        end = dict(
            start,
            running=False,
            working=False,
            state="completed",
            outcome="success",
            workers=[worker],
            end=11000,
        )
        self.engine.read = Mock(side_effect=[start, end, end, dict(end, workers=[])])
        self.tick(10)
        self.turn("completed")
        self.tick(12)
        self.assertIn("子任务仍在运行", str(self.events[-1]))
        self.assertIn("执行中 · 9s", str(self.events[-1]))
        self.tick(23)
        self.assertIn("执行中 · 20s", str(self.events[-1]))
        self.tick(28)
        self.assertIn("本轮完成", str(self.events[-1]))
        self.assertEqual(
            [k for k, _ in self.events], ["send", "om_flow", "om_flow", "om_flow"]
        )

    def test_each_action_and_item_change_visible_before_first_answer(self):
        self.put(
            3,
            dict(
                kind="tool-call",
                name="Bash",
                state="completed",
                input={
                    "command": "TOKEN=private python3 /private/task.py",
                    "description": "检查重复任务并预演认领",
                },
            ),
        )
        self.tick(10)
        self.assertIn("检查重复任务并预演认领", str(self.events[-1]))
        self.put(
            4,
            dict(
                kind="tool-call",
                name="Bash",
                state="running",
                input={"command": "run --password private", "description": "创建事项"},
            ),
        )
        self.tick(10.65)
        card = str(self.events[-1])
        self.assertLess(card.index("✓  检查重复任务"), card.index("◌  创建事项"))
        self.put(
            5,
            dict(
                kind="bot-item-note",
                by="bot",
                entries=[dict(number=11, status="working", title="private")],
            ),
        )
        self.tick(11.3)
        self.assertIn("事项 #11 · 执行中", str(self.events[-1]))
        self.assertNotIn("private", str(self.events))
        self.assertNotIn("条命令", str(self.events))
        self.assertEqual([r[0] for r in self.events], ["send", "om_flow", "om_flow"])

    def test_labels_never_copy_arguments_or_hidden_tools(self):
        for n, label in enumerate(
            (
                "查看 /private/config",
                "token: private",
                "调用 https://private",
                "运行 --key private",
            ),
            3,
        ):
            self.put(
                n,
                dict(
                    kind="tool-call",
                    name="shell",
                    state="failed",
                    input={"command": "git diff --private", "description": label},
                ),
            )
        self.put(
            7,
            dict(kind="tool-call", name="Bash", input={"description": "private"}),
            hidden=1,
        )
        self.put(
            8,
            dict(kind="tool-call", name="Bash", input={"description": "private"}),
            subagent=1,
        )
        self.tick(10)
        self.assertNotIn("private", str(self.events))
        self.assertIn("失败 ·  比较代码变更", str(self.events))

    def test_new_visible_prose_leads_card_while_streaming(self):
        self.put(
            3,
            dict(
                kind="tool-call",
                name="Bash",
                state="completed",
                input={"description": "读取配置"},
            ),
        )
        self.assistant(4, "第一段")
        self.tick(10)
        self.assistant(5, "第二段")
        self.tick(10.6)
        card = str(self.events[-1])
        self.assertLess(card.index("第一段"), card.index("第二段"))
        self.assertLess(card.index("第二段"), card.index("读取配置"))
        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.a.get("stream"), self.binding)
        self.assertNotIn("第一段", str(progress.read(dict(self.binding, cursor=4))))

    def test_only_five_recent_changes_without_collapsing_repeated_tools(self):
        for i in range(3, 11):
            self.put(
                i,
                dict(
                    kind="tool-call",
                    name="Bash",
                    state="completed",
                    input={"description": f"操作 {i}"},
                ),
            )
        frame = progress.read(self.binding)
        self.assertEqual(frame["activity"], [f"✓  操作 {i}" for i in range(6, 11)])
