import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import group_tasks
import test_local
import visible


class GroupTasks(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.addCleanup(self.a.db.close)
        Path("groups.enabled").touch()
        self.a.group_bot = "ou_target"
        self.room = dict(
            self.dm,
            chat="oc_room",
            id="om_source",
            msg="om_source",
            group=True,
            mention="ou_target",
            type="im",
            text="请评审",
        )
        self.a.group_info = Mock(
            return_value=dict(
                tenant_key=self.dm["tenant"],
                external=False,
                chat_mode="group",
                chat_status="normal",
            )
        )
        self.a.group_receipt = Mock(
            return_value=dict(
                requestId="request",
                status="done",
                outcome="success",
                turn="own",
                orcaSessionId=self.a.home,
            )
        )
        self.a.verify = Mock()
        self.a.acknowledge = Mock()
        self.a.send_chat = Mock(return_value="request")
        self.a.group_reply = Mock()
        self.a.activate = Mock(
            side_effect=AssertionError("group modified private binding")
        )
        self.a.chat_ids.add(self.a.home)
        self.db = sqlite3.connect("journal.sqlite", isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.executescript("""
        CREATE TABLE journal_chat_state(session_id,epoch);
        CREATE TABLE journal_items(session_id,epoch,ordinal,item_id,turn_item_id,
            kind,message_role,lifecycle_state,hidden,root,subagent_row,assistant_prose,command_entry,payload_json);
        """)
        self.db.execute("insert into journal_chat_state values(?,1)", (self.a.home,))
        dbpatch = patch.object(visible, "DB", Path("journal.sqlite").resolve())
        dbpatch.start()
        self.addCleanup(dbpatch.stop)

    def add(
        self, n, role, text="", turn=None, phase="completed", hidden=0, entries=None
    ):
        kind = "turn" if role == "turn" else "bot-item-note" if entries else "message"
        body = dict(
            kind=kind,
            role=role,
            blocks=[dict(type="text", text=text)],
            outcome="success",
            by="bot",
            entries=entries,
        )
        self.db.execute(
            "insert into journal_items values(?,1,?,?,?,?,?,?,?,1,0,?,0,?)",
            (
                self.a.home,
                n,
                str(n),
                str(turn) if turn else None,
                kind,
                role,
                phase,
                hidden,
                int(role == "assistant"),
                json.dumps(dict(body=body), ensure_ascii=False),
            ),
        )

    def begin(self, n=1):
        self.a.inbound(self.room)
        sid, text = self.a.send_chat.call_args.args
        self.assertEqual(sid, self.a.home)
        self.assertTrue(text.endswith(self.room["text"]))
        self.add(n, "user", text)
        self.add(n + 1, "turn")
        return text.split()[1][:24]

    def tick(self):
        self.a.next_group_check = 0
        group_tasks.poll(self.a)

    def answer(self, tag):
        return f"【群答:{tag}】\n**完成**\n【/群答】"

    def test_detached_and_no_duplicate_reply(self):
        self.a.put("stream", None)
        tag = self.begin()
        self.add(3, "assistant", "private draft", 2)
        self.add(4, "assistant", self.answer(tag), 2)
        self.add(5, "user", "private")
        self.add(6, "turn")
        self.add(7, "assistant", "private answer", 6)
        self.tick()
        self.tick()
        self.assertEqual(self.a.get("dm"), self.dm)
        self.assertIsNone(self.a.get("stream"))
        self.a.group_reply.assert_called_once()
        mid, post, _ = self.a.group_reply.call_args.args
        self.assertEqual(mid, "om_source")
        self.assertEqual(post["zh_cn"]["content"][0][0]["text"], "**完成**")
        self.assertEqual(visible.clean(self.answer(tag)), "**完成**")
        self.assertFalse(self.sent)
        self.assertEqual(self.a.group_info.call_count, 2)

    def test_thread_reply_endpoint(self):
        self.a.auth = lambda: "fake"
        with patch("special.post") as api:
            type(self.a).group_reply(self.a, "om_source", {"key": "value"}, "uuid")
        url, data, _ = api.call_args.args
        self.assertEqual(url, "im/v1/messages/om_source/reply")
        self.assertTrue(data["reply_in_thread"])
        self.assertNotIn("receive_id", data)

    def test_dm_and_stream_required_only_for_private_input(self):
        for changes in [
            dict(tenant="other"),
            dict(chat=self.dm["chat"]),
            dict(mention="other"),
            dict(text="/connect"),
            dict(text="/stop"),
            dict(text="标题\n/panel"),
            dict(type="card"),
            dict(images=["img"]),
            dict(msg="om_other"),
        ]:
            self.a.inbound(dict(self.room, **changes))
        self.a.group_info.return_value["external"] = True
        self.a.inbound(self.room)
        self.a.group_info.return_value["external"] = False
        self.a.group_info.return_value["tenant_key"] = "foreign"
        self.a.inbound(self.room)
        self.a.group_info.return_value["tenant_key"] = self.dm["tenant"]
        Path("groups.enabled").unlink()
        self.a.inbound(self.room)
        self.assertEqual(self.a.get("stream"), dict(cursor=1))
        self.a.put("dm", None)
        Path("groups.enabled").touch()
        self.a.inbound(self.room)
        self.a.send_chat.assert_not_called()
        self.a.group_reply.assert_not_called()
        self.assertIsNone(self.a.get("dm"))

    def test_inbox_dedup(self):
        for _ in range(2):
            Path("data/inbox/event.json").write_text(json.dumps(self.room))
            self.a.drain()
        self.a.send_chat.assert_called_once()
        self.a.acknowledge.assert_called_once_with(self.room)
        self.assertEqual(self.a.get("stream"), dict(cursor=1))

    def test_no_cross_delivery(self):
        t1 = self.begin()
        self.room.update(chat="oc_second", id="om_two", msg="om_two")
        t2 = self.begin(5)
        self.add(4, "assistant", self.answer(t2), 2)
        self.add(7, "assistant", self.answer(t1), 6)
        self.tick()
        self.a.group_reply.assert_not_called()
        self.assertEqual(len(self.sent), 2)

    def test_stale_shared_and_unsafe(self):
        for i, case in enumerate(
            ("unmarked", "mixed", "hidden", "shared", "secret", "external", "epoch")
        ):
            with self.subTest(case=case):
                n = i * 10 + 1
                tag = self.begin(n)
                text = self.answer(tag)
                if case == "unmarked":
                    text = "private answer"
                if case == "mixed":
                    self.add(n + 2, "user", "steer")
                if case == "secret":
                    text = text.replace("完成", "password=private")
                if case == "external":
                    self.a.group_info.return_value["external"] = True
                if case == "shared":
                    self.a.group_receipt.return_value["turn"] = "shared"
                if case == "epoch":
                    self.db.execute("update journal_chat_state set epoch=2")
                self.add(n + 3, "assistant", text, n + 1, hidden=int(case == "hidden"))
                self.tick()
                self.a.group_reply.assert_not_called()
                self.assertEqual(len(self.sent), i + 1)
                self.a.group_receipt.return_value["turn"] = "own"
                self.a.group_info.return_value["external"] = False

    def test_wait_for_complete_then_ambiguous_network(self):
        tag = self.begin()
        self.add(3, "assistant", self.answer(tag), 2)
        self.db.execute(
            "update journal_items set lifecycle_state='running' where ordinal=2"
        )
        self.tick()
        self.a.group_reply.assert_not_called()
        self.db.execute(
            "update journal_items set lifecycle_state='completed' where ordinal=2"
        )
        self.a.group_reply.side_effect = TimeoutError()
        self.tick()
        self.tick()
        self.a.group_reply.assert_called_once()
        self.assertIn("没有自动重发", str(self.sent))

    def deferred(self, uid):
        tag = self.begin()
        self.add(
            3, "note", turn=2, entries=[dict(uid="item-a", number=12, event="made")]
        )
        self.add(4, "assistant", f"【群等:{tag}:#12】", 2)
        self.tick()
        self.a.group_reply.assert_not_called()
        self.add(5, "user", "worker report")
        self.add(6, "turn")
        self.add(7, "note", turn=6, entries=[dict(uid=uid, number=12, event="status")])
        self.add(8, "assistant", self.answer(tag), 6)
        self.tick()

    def test_deferred(self):
        self.deferred("item-a")
        self.a.group_reply.assert_called_once()

    def test_reused_number_not_same_item(self):
        self.deferred("different")
        self.a.group_reply.assert_not_called()
