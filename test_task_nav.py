from dock_fixture import project
import unittest, time, json
from unittest.mock import patch, Mock
import test_cc_relay, task_nav as nav, live, worker_menu
from runtime import Refusal


class Nav(unittest.TestCase):
    def setUp(self):
        test_cc_relay.GatewayRelay.setUp(self)
        a = self.a
        a.chat_ids = {"home"}
        a._live = live.Live(a)
        self.l = a._live
        self.l.client = Mock()
        self.home = dict(chat="home", epoch="epoch", cursor=3)
        a.put("stream", self.home)
        self.w = dict(
            id="dispatch",
            sid="child",
            selectable=True,
            title="Read only",
            state="running",
            start=21,
        )
        self.frame = dict(epoch="epoch", sid="home", workers=[self.w])
        self.dest = dict(
            epoch="e2",
            sid="child",
            workers=[],
            background=[dict(kind="command", start=500)],
            now=1100,
        )
        self.l.client.request.side_effect = self.request
        self.a.send = Mock()
        for attr, val in [("live.available", True), ("visible.head", ("e2", 100))]:
            p = patch(attr, return_value=val)
            p.start()
            self.addCleanup(p.stop)
        db = patch("visible.view", return_value=Mock())
        db.start()
        self.addCleanup(db.stop)
        self.key = "orca_" + nav.key_for(self.frame, self.w)

    def request(self, op, home, **kw):
        if op == "snapshot":
            return self.frame if home == "home" else self.dest
        if op == "taskMessage":
            return dict(message="ack", queued=True)
        raise AssertionError(op)

    def menu(self, key, **kw):
        self.a.inbound(
            dict(
                dict(
                    self.dm,
                    type="menu",
                    id="event",
                    key=key,
                    at=str(int(time.time() * 1000) + 100),
                ),
                **kw,
            )
        )

    def enter(self):
        self.menu(self.key)
        self.assertEqual(nav.sid(self.a), "child")
        self.assertEqual(self.a.get("stream"), self.home)

    def send(self, text, **kw):
        return self.a.inbound(
            dict(dict(self.im, text=text, at=str(int(time.time() * 1000) + 200)), **kw)
        )

    def test_enter_and_back(self):
        self.enter()
        self.a._deliver.assert_not_called()
        self.assertEqual(nav.stream(self.a)["cursor"], 100)
        focus = nav.selection(self.a)
        menu = worker_menu.build(project(self.dest), [], False, focus)
        self.assertEqual(menu[0]["name"], "↩ Home")
        self.assertEqual(menu[-1]["name"], "1 background command")
        self.menu(menu[0]["behaviors"][0]["event_key"])
        self.assertEqual(nav.sid(self.a), "home")
        self.assertEqual(self.a.get("stream"), self.home)
        self.send("for home")
        self.a._deliver.assert_called_once_with("home", "for home")

    def test_plain_to_task_and_slash_home(self):
        self.enter()
        self.send("only for child")
        args = self.l.client.request.call_args
        self.assertEqual(args.args, ("taskMessage", "child"))
        self.assertEqual(args.kwargs["path"][0]["dispatch"], "dispatch")
        self.assertEqual(args.kwargs["text"], "only for child")
        self.send("/home")
        self.assertEqual(nav.sid(self.a), "home")
        self.a._deliver.assert_not_called()
        self.a.activate.assert_called_once()

    def test_stale_and_cross_owner(self):
        for k in ("owner", "app", "tenant", "chat"):
            with self.assertRaises(ValueError):
                self.menu(self.key, **{k: "wrong"})
        self.w["id"] = "different"
        self.menu(self.key)
        self.assertEqual(nav.sid(self.a), "home")
        self.a._deliver.assert_not_called()

    def test_late_im_and_stale_back(self):
        self.enter()
        self.send("late", at="123")
        self.send("[history] private")
        self.menu("orca_up_" + "0" * 20)
        self.assertEqual(nav.sid(self.a), "child")
        self.assertFalse(
            any(
                c.args[0] == "taskMessage" for c in self.l.client.request.call_args_list
            )
        )
        self.a._deliver.assert_not_called()

    def test_task_follow_only(self):
        self.enter()
        self.a.nextitems = time.time() + 99
        nav.visible.head.return_value = ("epoch", 10)
        self.a.send.reset_mock()
        with patch(
            "visible.upcoming", return_value=[(101, "one", "child output")]
        ) as pull:
            self.a.follow()
            self.assertEqual(pull.call_args.args[1]["chat"], "child")
        self.assertEqual(nav.stream(self.a)["cursor"], 101)
        self.assertEqual(self.a.get("stream"), self.home)
        self.assertIn("child output", str(self.a.send.call_args))

    def test_missing_task_does_not_fallback(self):
        self.enter()
        self.l.client.request.side_effect = Refusal("stale")
        self.send("not home")
        self.assertEqual(nav.sid(self.a), "child")
        self.a._deliver.assert_not_called()
        self.assertIn("Home", self.a.send.call_args.args[0])

    def test_group_stays_on_root(self):
        self.enter()
        self.assertEqual(self.a.home, "home")
        self.assertEqual(self.a.route["home"], "home")
        with (
            patch("group_tasks.authorized", return_value=True),
            patch("group_tasks.internal", return_value=True),
            patch("group_tasks.receive") as receive,
        ):
            self.a.inbound(dict(self.im, group=True, chat="oc_group"))
            receive.assert_called_once()
            self.assertEqual(receive.call_args.args[0].home, "home")

    def test_paused(self):
        self.a.put("stream", None)
        self.menu(self.key)
        self.assertIsNone(nav.selection(self.a))
        self.a._deliver.assert_not_called()

    def test_private_history_skips_input_to_child_after_return(self):
        self.enter()
        self.send("child only", msg="om_branch")
        self.send("/home", msg="om_leave")
        self.a.gw.call.return_value = '{"message_id":"om_branch","text":"child only"}\n{"message_id":"om_before","text":"main"}'
        self.assertNotIn(
            "child only", self.a.context(dict(self.im, text="[history] go"))
        )

    def test_unselectable_and_paused(self):
        self.w["selectable"] = False
        self.menu(self.key)
        self.assertIsNone(nav.selection(self.a))
        self.assertEqual(nav.sid(self.a), "home")
