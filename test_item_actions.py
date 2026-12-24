from dock_fixture import project
import time
import unittest
from datetime import datetime
from unittest.mock import Mock, patch
import test_cc_relay
import item_actions as ia
import worker_menu


class Sheet(unittest.TestCase):
    def setUp(self):
        test_cc_relay.GatewayRelay.setUp(self)
        self.a.chat_ids = {"test"}
        self.item.update(
            owner={"botId": self.a.route["bot"]},
            othersLastEventId="e5",
            lastEventId="e6",
        )
        self.a.detail = Mock(side_effect=lambda n: dict(item=self.item, events=[]))
        self.a.items = Mock(side_effect=lambda: dict(items=[self.item]))
        self.mid = "om_1"
        self.menu = dict(self.dm, type="menu", id="evt", key="orca_need_42")
        self.a.inbound(self.menu)

    def ticket(self):
        return self.a.get("card:" + self.mid)

    def trigger(self, action, ref=None, **extra):
        payload = dict(
            self.dm,
            type="card",
            msg=self.mid,
            tag="button",
            value=dict(ref=ref or self.ticket()["ref"], action=action),
        )
        self.a.inbound({**payload, **extra})

    def test_open_answer(self):
        self.assertEqual(self.ticket()["allow"], ["view", "snooze", "finish"])
        with (
            patch.object(self.a, "item_card") as answer,
            patch("answers.paired") as rpc,
        ):
            self.trigger("view")
            answer.assert_called_once_with(42)
            rpc.assert_not_called()
        self.a._deliver.assert_not_called()

    def test_never_write_on_navigation(self):
        with patch("answers.paired") as rpc:
            self.trigger("done")
            self.trigger("snooze")
            self.trigger("main")
            self.trigger("finish")
            self.trigger("main")
            rpc.assert_not_called()
        self.a._deliver.assert_not_called()

    @patch("answers.enabled", return_value=True)
    @patch("answers.paired", return_value={"ok": True, "eventId": "e8"})
    def test_single_finish(self, rpc, enabled):
        ref = self.ticket()["ref"]
        self.trigger("finish")
        self.trigger("canceled", ref=ref)
        self.trigger("canceled", fields={"bad": 1})
        rpc.assert_not_called()
        ref = self.ticket()["ref"]
        self.trigger("canceled")
        self.trigger("canceled", ref=ref)
        self.assertEqual(rpc.call_count, 1)
        self.assertEqual(rpc.call_args.args[0]["action"], "canceled")
        self.assertTrue(self.ticket()["used"])
        self.a._deliver.assert_not_called()

    @patch("answers.enabled", return_value=True)
    @patch("answers.paired", side_effect=TimeoutError())
    def test_uncertain_never_repeat_or_switch(self, rpc, enabled):
        self.trigger("finish")
        self.trigger("done")
        self.a.inbound(self.menu)
        self.trigger("finish")
        self.trigger("canceled")
        self.assertEqual(rpc.call_count, 1)
        self.a._deliver.assert_not_called()

    @patch("answers.enabled", return_value=True)
    @patch("answers.paired", return_value={"ok": True, "eventId": "e9"})
    def test_snooze(self, rpc, enabled):
        self.trigger("snooze")
        t = self.ticket()
        self.trigger("until0")
        args = rpc.call_args.args[0]
        self.assertEqual(args["action"], "snooze")
        self.assertEqual(args["until"], t["times"]["until0"])
        self.assertEqual(args["others"], "e5")
        self.assertGreater(args["until"], time.time() * 1000)

    def test_wrong_owner_and_stale(self):
        with patch("answers.paired") as rpc:
            self.trigger("finish")
            with self.assertRaises(ValueError):
                self.trigger("done", owner="ou_other")
            self.item["version"] += 1
            self.trigger("done")
            rpc.assert_not_called()
        self.a._deliver.assert_not_called()

    def test_snooze_times_and_menu(self):
        opts = ia.options(datetime(2026, 12, 27, 19, 0, tzinfo=ia.TZ))
        self.assertEqual(len(opts), len(set(opts.values())))
        i = dict(self.item, snoozedUntil=time.time() * 1000 + 100000)
        self.assertEqual(worker_menu.build(None, [i])[0]["name"], "Needs you · 0")

    def test_worker(self):
        with patch.dict(worker_menu.ICONS, {"worker": "img_test"}):
            w = dict(start=1000, state="background", title="label", dockState="running")
            frame = dict(
                now=1000 + 39 * 60000,
                workers=[w, dict(w, dockState="starting"), dict(w, dockState="idle")],
            )
            m = worker_menu.build(project(frame), [])[1]
            self.assertEqual(m["name"], "2 running")
            self.assertEqual(m["children"][0]["icon"]["file_key"], "img_test")
            self.assertIn("39m", m["children"][0]["name"])
