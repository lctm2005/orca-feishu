import unittest
from unittest.mock import patch

import special
import test_navigation
from commands import classify


class Slash(unittest.TestCase):
    def setUp(self):
        test_navigation.Navigation.setUp(self)
        self.a.send_chat = lambda *args: self.fail("control reached agent")
        guard = patch("special.rpc", side_effect=AssertionError("unexpected command"))
        guard.start()
        self.addCleanup(guard.stop)

    def tearDown(self):
        self.a.db.close()

    def incoming(self, t):
        self.a.inbound(dict(self.dm, type="im", text=t))

    def test_navigation(self):
        for cmd in [
            "/panel",
            "/help",
            "/needs",
            "/active",
            "/closed",
            "/closed 2",
            "/item 42",
            "/item #42",
            "/ideas",
            "/plans",
            "/look",
            "/tidy",
            "/status",
            "/detach",
            "/connect",
            "/PANEL",
            "/",
            "/home",
            "/start",
            "/list",
            "/refresh",
        ]:
            with self.subTest(cmd=cmd):
                prev = len(self.sent)
                self.incoming(cmd)
                self.assertEqual(len(self.sent), prev + 1)
                self.assertNotEqual(classify(cmd).view, "hint")

    def test_no_fallthrough(self):
        for msg in [
            "一个标题\n/panel",
            "/panel error",
            "/item 0",
            "/item xxx",
            "/ii",
            "/item 1\n继续",
            "/switch Demo",
            "/panel\n做任务",
            "/panel@abc",
            "/plans; abc",
            "/answer 1",
            "/confirm",
            "/未知",
            "/items",
            "/opt/foo",
            "/adopt",
            "断开",
            "暂停同步",
            "当前助手",
            "进行中",
            "已关闭",
            "面板",
            "帮助",
            "#42",
            "列表",
            "建议",
            "自动化",
            "唤起",
            "连接",
            "刷新",
            "菜单",
            "",
        ]:
            self.incoming(msg)
            self.assertIsInstance(self.sent[-1][0], str)
            self.assertIn("/", self.sent[-1][0])
        self.assertTrue(self.a.get("stream"))

    def test_invisible(self):
        for raw in (
            " \u200b/panel\u200e",
            "\ufeff/PANEL",
            "／ｐａｎｅｌ",
            "　 /panel　",
        ):
            self.incoming(raw)
            self.assertEqual(classify(raw).view, "home")

    def test_legacy_draft(self):
        self.a.put(
            "card:om_old",
            dict(kind="draft", ref="old", dm=self.dm, expires=9e10, text="不可发送"),
        )
        self.a.inbound(
            dict(
                self.dm,
                type="card",
                msg="om_old",
                value={"ref": "old", "action": "run_draft"},
            )
        )
        self.assertIn("未提交", str(self.cards))
        self.assertFalse(self.submitted)

    def test_fault(self):
        with patch.object(self.a, "panel", side_effect=OSError("down")):
            with self.assertRaises(OSError):
                self.incoming("/panel")

    def test_bad_event(self):
        with self.assertRaises(ValueError):
            self.a.inbound(dict(self.dm, type="unknown", text="not a DM"))

    def test_typical_text(self):
        self.a.send_chat = lambda sid, text: self.submitted.append(text)
        body = "这个面板要怎么用？/panel 是入口吗？"
        self.incoming(body)
        self.assertEqual(self.submitted, [body])


class Guard(unittest.TestCase):
    def test_unrequested_writes_denied(self):
        with patch("special.subprocess.run") as sub:
            for x in [
                ("agent", "send", "orca_session_id:x", "--text", "/panel"),
                ("bot", "item", "comment", "42"),
                ("orchestration", "send"),
            ]:
                with self.assertRaises(ValueError):
                    special.rpc(*x)
            sub.assert_not_called()

    def test_single_send(self):
        a = object.__new__(special.App)
        a.home = "example"
        a.chat_ids = {a.home}
        a.verify = lambda _: None
        a.put = lambda k, v: None
        with patch("special.subprocess.run") as sub:
            sub.return_value.stdout = '{"ok":true,"result":{"requestId":"r"}}'
            self.assertEqual(a._deliver(a.home, "继续核对"), "r")
            for text in [
                "/panel",
                "/item 42",
                "面板",
                "/oops",
                "打开面板",
                "断开",
                "／panel",
            ]:
                with self.assertRaises(ValueError):
                    a._deliver(a.home, text)
            with self.assertRaises(ValueError):
                a.send_chat(a.home, "第二次")
            self.assertEqual(sub.call_count, 1)


if __name__ == "__main__":
    unittest.main()
