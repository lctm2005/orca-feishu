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
        a.items = Mock(return_value={"items": []})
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
        self.assertNotIn("Git", str(self.events[-1]))
        self.assertNotIn("Python", str(self.events[-1]))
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
        self.assertNotIn("停止本轮", str(self.events[-1]))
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
        self.assertIn("后台执行中", str(self.events[-1]))
        self.assertNotIn("检查", str(self.events[-1]))
        self.assertIn("执行中 · 9s", str(self.events[-1]))
        self.tick(23)
        self.assertIn("执行中 · 20s", str(self.events[-1]))
        self.tick(28)
        self.assertIn("本轮完成", str(self.events[-1]))
        self.assertEqual(
            [k for k, _ in self.events], ["send", "om_flow", "om_flow", "om_flow"]
        )

    def test_one_line_on_a_timer_not_per_tool_event(self):
        self.tick(10)
        first = self.events[-1][1]
        self.put(
            3,
            dict(
                kind="tool-call",
                name="Bash",
                state="running",
                input={"command": "private", "description": "检查重复任务"},
            ),
        )
        self.tick(10.7)
        self.put(
            4,
            dict(
                kind="bot-item-note",
                by="bot",
                entries=[{"number": 11, "status": "working"}],
            ),
        )
        self.tick(11.4)
        self.assertEqual(len(self.events), 1)
        self.tick(13.2)
        self.assertEqual([x[0] for x in self.events], ["send", "om_flow"])
        second = self.events[-1][1]
        for card in (first, second):
            self.assertNotIn("header", card)
            self.assertTrue(card["config"]["update_multi"])
            (line,) = card["body"]["elements"]
            self.assertEqual(line["tag"], "div")
            self.assertNotIn("\n", line["text"]["content"])
            self.assertIn("执行中", line["text"]["content"])
            for hidden in (
                "检查重复任务",
                "private",
                "Bash",
                "事项",
                "条命令",
                "最近活动",
                "工具",
                "子任务",
                "停止本轮",
            ):
                self.assertNotIn(hidden, str(card))
        self.assertIn("8s", str(first))
        self.assertIn("11s", str(second))
        self.assertNotEqual(
            first["body"]["elements"][0]["text"]["content"][0],
            second["body"]["elements"][0]["text"]["content"][0],
        )

    def test_inactivity_replaces_spinner(self):
        self.tick(10)
        self.tick(310)
        self.assertIn("5 分钟无新活动", str(self.events[-1]))
        self.assertNotIn("执行中", str(self.events[-1]))
        self.assertNotRegex(str(self.events[-1]), "[◐◓◑◒]")

    def test_visible_prose_streams_below_the_heartbeat(self):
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
        self.assertNotIn("读取配置", card)
        self.assertEqual(len(self.events[-1][1]["body"]["elements"]), 2)
        self.assertEqual(len(self.events), 2)
        self.assertEqual(self.a.get("stream"), self.binding)
        self.assertNotIn("第一段", str(progress.read(dict(self.binding, cursor=4))))

    def test_worker_churn_does_not_add_rows_or_force_patches(self):
        self.available.return_value = True
        state = dict(
            progress.read(self.binding),
            readonly=False,
            fence=1,
            tool="Bash",
            workers=[
                dict(
                    id="child",
                    title="SELECT FOR UPDATE",
                    agent="claude",
                    state="running",
                    start=1000,
                    stop=True,
                ),
                dict(
                    id="old",
                    title="旧任务",
                    agent="claude",
                    state="idle",
                    start=500,
                    stop=False,
                ),
            ],
        )
        self.engine.read = Mock(return_value=state)
        self.tick(10)
        state["workers"][0]["title"] = "secret new name"
        self.tick(10.8)
        self.assertEqual(len(self.events), 1)
        self.assertEqual(len(self.events[0][1]["body"]["elements"]), 1)
        for hidden in (
            "子任务",
            "SELECT",
            "claude",
            "旧任务",
            "Bash",
            "查看队列",
            "停止本轮",
        ):
            self.assertNotIn(hidden, str(self.events))
