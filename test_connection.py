import unittest
from unittest.mock import MagicMock, patch

import test_local


class Connection(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.addCleanup(self.a.db.close)
        self.a.name = "Demo"
        self.a.bot = "Demo"
        self.a.verify = MagicMock()
        self.a.items = lambda: {"counts": {}, "items": []}
        self.a.jobs = lambda: []
        self.a.db.execute("delete from kv where k in ('stream','dm')")
        self.head = self.enterContext(patch("visible.head", return_value=("epoch", 12)))
        self.enterContext(patch("visible.view", return_value=MagicMock()))
        self.enterContext(patch("panel.native", return_value={"runs": []}))
        self.enterContext(
            patch("special.rpc", side_effect=AssertionError("unexpected RPC"))
        )

    def incoming(self, text):
        self.a.inbound(dict(self.dm, type="im", text=text))

    def test_receipts_and_cursor(self):
        self.incoming("/connect")
        self.assertEqual(self.sent, [("🟢 已连接 Demo，持续同步中",)])
        self.assertEqual(
            self.a.get("stream"), dict(epoch="epoch", cursor=12, chat=self.a.home)
        )
        self.head.return_value = ("epoch", 30)
        self.incoming("/connect")
        self.assertEqual(self.sent[-1], self.sent[0])
        self.assertEqual(self.a.get("stream")["cursor"], 12)
        self.head.assert_called_once()
        self.incoming("/detach")
        self.incoming("/detach")
        self.assertEqual(self.sent[2:], [("⚪ 已断开同步",)] * 2)
        self.assertIsNone(self.a.get("stream"))
        self.assertEqual(self.a.get("dm"), self.dm)
        self.assertIsNone(self.a.get("last_home"))
        self.incoming("/connect")
        self.assertEqual(self.a.get("stream")["cursor"], 30)
        self.assertEqual(len(self.sent), 5)
        self.assertFalse(self.submitted)

    def test_overview_and_clicks_do_not_connect(self):
        self.incoming("/panel")
        self.assertEqual(self.sent[0][1], "interactive")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.a.get("stream", "unset"), "unset")
        ticket = self.a.get("card:om_1")
        action = next(k for k, v in ticket["actions"].items() if v == "look")
        self.a.inbound(
            dict(
                self.dm,
                type="card",
                msg="om_1",
                value=dict(action=action, ref=ticket["ref"]),
            )
        )
        self.assertEqual(len(self.cards), 1)
        self.assertEqual(self.a.get("stream", "unset"), "unset")
        self.head.assert_not_called()
        self.assertFalse(self.submitted)
        self.incoming("普通消息")
        self.assertEqual(self.submitted, [(self.a.home, "普通消息")])

    def test_detach_first_and_panel_while_paused(self):
        self.incoming("/detach")
        self.incoming("/panel")
        self.incoming("普通消息")
        self.assertEqual(self.sent[0], ("⚪ 已断开同步",))
        self.assertEqual(self.sent[1][1], "interactive")
        self.assertIn("/connect", self.sent[2][0])
        self.assertIsNone(self.a.get("stream"))
        self.head.assert_not_called()
        self.assertFalse(self.submitted)

    def test_wrong_dm_and_failed_connect(self):
        self.incoming("/panel")
        for text in ("/connect", "/detach"):
            with self.assertRaises(ValueError):
                self.a.inbound(dict(self.dm, type="im", text=text, chat="oc_other"))
        self.head.side_effect = OSError("journal unavailable")
        with self.assertRaises(OSError):
            self.incoming("/connect")
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.a.get("stream"))
        self.assertFalse(self.submitted)
