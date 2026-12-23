import io
import unittest
from unittest.mock import Mock, patch

import live
import panel
import test_local
from commands import classify
from runtime import Refusal
from test_navigation import allnodes


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.addCleanup(self.a.db.close)
        self.a.verify = lambda *args: None
        self.a.items = Mock(return_value={"items": []})
        self.a.chat_ids = {self.a.home}
        self.a.send_chat = lambda *args: self.fail("leaked control")
        self.a.activate = lambda *args: None
        self.live = live.get(self.a)
        on = patch("live.available", return_value=True)
        on.start()
        self.addCleanup(on.stop)
        self.a.put("stream", {"chat": self.a.home, "epoch": "e", "cursor": 0})
        self.s = dict(
            sid=self.a.home,
            turn="turn",
            epoch="e",
            fence=1,
            now=420000,
            start=10000,
            last=60000,
            running=True,
            working=True,
            prompts=[],
            workers=[],
            queue=[],
        )
        self.live.client.request = Mock(return_value=self.s)

    def dm_event(self, text, **kw):
        return self.a.inbound(dict(self.dm, type="im", text=text, **kw))

    def press(self, label, **overrides):
        card = self.cards[-1] if self.cards else self.sent[-1][0]
        node = next(
            n
            for n in allnodes(card)
            if n.get("tag") == "button" and label == n["text"]["content"]
        )
        e = dict(
            self.dm,
            type="card",
            msg="om_1",
            tag="button",
            value=node["behaviors"][0]["value"],
        )
        e.update(overrides)
        self.a.inbound(e)
        return e

    def test_controls(self):
        for verb in ("status", "stop", "queue", "cancel", "steer"):
            self.assertIn(classify("/" + verb).view, live.COMMANDS)
        self.assertEqual(classify("/steer 追加 ①").hint, "追加 ①")
        for t in ["/steer /stop", "/steer hi\nother", "/cancel 1", "/stop all"]:
            self.assertEqual(classify(t).view, "hint")
        self.dm_event("/stop")
        self.assertIn("5 分钟", str(self.sent))
        self.live.client.request.assert_called_once_with("snapshot", self.a.home)
        self.live.client.request.return_value = {"requested": True}
        event = self.press("停止本轮")
        self.a.inbound(event)
        self.assertEqual(self.live.client.request.call_count, 2)
        self.assertIn("停止请求", str(self.cards[-1]))

    def test_old_and_foreign_clicks(self):
        self.dm_event("/status")
        with self.assertRaises(ValueError):
            self.press("停止本轮", owner="other")
        self.press("停止本轮", value={"ref": "fake", "action": "a1"})
        self.live.client.request.assert_called_once()
        self.live.client.request.side_effect = Refusal("stale")
        self.press("停止本轮")
        self.assertIn("未执行", str(self.cards[-1]))

    def test_queue(self):
        self.s["queue"] = [
            dict(id="system", allow=False, position=1, hash="h", text="系统"),
            dict(id="mine", allow=True, position=2, hash="my", text="撤回"),
        ]
        self.dm_event("/cancel")
        self.live.client.request.return_value = {"deleted": True}
        self.press("撤回此条")
        self.assertEqual(
            self.live.client.request.call_args.kwargs["target"]["id"], "mine"
        )

    def test_approval_confirm_only(self):
        q = dict(
            type="approval",
            source="Worker",
            id="a",
            sid=self.a.home,
            rev=1,
            hash="body",
            details="date",
            choices=[{"intent": "allow_once", "id": "accept"}],
        )
        self.s["prompts"] = [q]
        self.live.prompts(self.a.home, self.s)
        self.live.prompts(self.a.home, self.s)
        self.assertEqual(len(self.sent), 1)
        self.live.client.request.assert_not_called()
        self.live.client.request.return_value = {"resolved": True}
        self.press("仅本次允许")
        self.live.client.request.assert_called_once_with(
            home=self.a.home, op="resolve", target=q, answer="accept"
        )

    def test_question_form(self):
        q = dict(
            type="question",
            source="Worker",
            id="a",
            sid=self.a.home,
            rev=1,
            hash="body",
            questions=[
                dict(
                    id="k",
                    question="pick",
                    multi=True,
                    options=[dict(id="option", label="yes")],
                    free=False,
                ),
                dict(id="t", question="write", multi=False, options=[], free=True),
            ],
        )
        self.s["prompts"] = [q]
        self.live.prompts(self.a.home, self.s)
        t = self.a.get("card:om_1")
        self.live.client.request.return_value = {"resolved": True}
        self.a.inbound(
            dict(
                self.dm,
                type="card",
                msg="om_1",
                tag="button",
                name="submit_" + t["ref"],
                fields=dict(q0=["v0"], q1="demo"),
            )
        )
        self.live.client.request.assert_called_once()
        self.assertEqual(
            self.live.client.request.call_args.kwargs["answer"], [["option"], "demo"]
        )

    def test_status_patch(self):
        self.live.summary(self.a.home, self.s, True)
        self.s.update(running=False, working=False, outcome="success", end=421000)
        self.live.summary(self.a.home, self.s)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("本轮完成", str(self.cards[-1]))
        self.assertNotIn("停止本轮", str(self.cards[-1]))

    def test_image(self):
        self.a.auth = lambda: "dummy"
        opener = Mock()
        opener.open.return_value = io.BytesIO(b"\x89PNG\r\n\x1a\nexample")
        with patch("media.urllib.request.build_opener", return_value=opener):
            self.dm_event("", images=["img_demo"], msg="om_x")
        req = self.live.client.request.call_args_list[0]
        self.assertEqual(req.args, ("images", self.a.home))
        self.assertEqual(req.kwargs["images"][0]["ext"], "png")
        self.assertNotIn("path", req.kwargs["images"][0])
        self.live.client.request.reset_mock()
        self.dm_event("/stop", images=["img_demo"], msg="om_x")
        self.assertIn("分开", self.sent[-1][0])
        self.live.client.request.assert_not_called()

    def test_bad_image(self):
        self.dm_event("hello", images=["../wrong"], msg="om_x")
        self.assertIn("没有转交", self.sent[-1][0])
        self.live.client.request.assert_not_called()

    def test_disconnect(self):
        self.a.put("stream", None)
        self.dm_event("/steer test")
        self.assertIn("暂停", self.sent[-1][0])
        self.assertFalse(self.submitted)

    def test_bulk_is_the_exception(self):
        self.s["workers"] = [
            dict(
                id="new",
                title="unit",
                state="running",
                agent="codex",
                start=12000,
                stop=True,
            ),
            dict(
                id="prior",
                title="earlier",
                state="running",
                agent="codex",
                start=8000,
                stop=True,
            ),
        ]
        self.dm_event("/stop")
        self.press("停止本轮及 1 个子任务")
        self.live.client.request.assert_called_once()
        self.live.client.request.return_value = {"requested": True}
        self.press("确认执行")
        self.assertEqual(
            [c.kwargs["op"] for c in self.live.client.request.call_args_list[1:]],
            ["stop", "workerStop"],
        )
        self.assertEqual(
            self.live.client.request.call_args.kwargs["target"]["dispatch"], "new"
        )

    def test_worker_only(self):
        self.s["workers"] = [
            dict(
                id="new",
                title="unit",
                state="running",
                agent="codex",
                start=12000,
                stop=True,
            )
        ]
        self.dm_event("/stop")
        self.live.client.request.return_value = {"requested": True}
        self.press("停止此子任务")
        self.assertEqual(self.live.client.request.call_args.kwargs["op"], "workerStop")

    def test_steer(self):
        self.a.steer = Mock()
        self.dm_event("/steer 只检查")
        self.a.steer.assert_called_once_with("只检查")
        self.s["running"] = False
        self.dm_event("/steer 不应发出")
        self.a.steer.assert_called_once()

    def test_sensitive_prompts(self):
        q = dict(
            type="approval",
            source="Worker",
            id="s",
            sid=self.a.home,
            rev=1,
            hash="body",
            details="password=private",
            choices=[{"intent": "allow_once", "id": "accept"}],
        )
        self.s["prompts"] = [q]
        self.live.prompts(self.a.home, self.s)
        self.assertNotIn("private", str(self.sent))
        self.assertNotIn("仅本次允许", str(self.sent))

    def test_worker_activity_after_parent(self):
        self.s.update(
            running=False,
            working=False,
            outcome="success",
            workers=[
                dict(
                    id="only",
                    title="small",
                    start=123,
                    agent="codex",
                    state="running",
                    stop=True,
                )
            ],
        )
        self.live.summary(self.a.home, self.s, True)
        self.assertIn("后台执行中", str(self.sent))
        self.assertNotIn("small", str(self.sent))
        self.dm_event("/status")
        self.assertIn("small", str(self.sent[-1]))
        self.assertIn("查看子任务", str(self.sent[-1]))
        self.assertEqual(self.a.get("live:status:" + self.a.home)["mid"], "om_1")
        self.s["workers"] = []
        self.live.summary(self.a.home, self.s)
        self.assertIn("本轮完成", str(self.cards[-1]))

    def test_background_clock_matches_snapshot_and_stop(self):
        now = 2000000
        workers = [dict(id="idle", title="idle", start=1000, state="idle", stop=False)]
        workers += [
            dict(
                id=str(i),
                title=f"new{i}",
                start=now - 20000 - i,
                state="running",
                stop=True,
            )
            for i in range(5)
        ]
        workers.append(
            dict(
                id="old",
                title="longest",
                start=now - 1221000,
                state="running",
                stop=True,
            )
        )
        self.s.update(
            running=False,
            working=False,
            outcome="success",
            start=10000,
            end=19000,
            now=now,
            workers=workers,
        )
        heartbeat = live.cards.heartbeat("test", self.s)
        self.assertIn("后台执行中 · 20m 21s", str(heartbeat.elements))
        self.assertNotIn("longest", str(heartbeat.elements))
        self.assertEqual(heartbeat.actions, {"fold": {"fold": 0}})
        for detail in (False, True):
            view = live.cards.overview("test", self.s, detail)
            self.assertEqual(view.title, heartbeat.title)
            self.assertIn("最长运行 20m 21s", str(view.elements[0]))
            self.assertNotIn("主会话用时", str(view.elements))
            self.assertIn("活跃 6 / 7", str(view.elements))
            self.assertIn("longest", str(view.elements[2]))
            if detail:
                self.assertEqual(
                    view.actions["a0"]["execute"]["target"]["dispatch"], "old"
                )
        workers.pop()
        self.assertIn("20s", str(live.cards.overview("test", self.s).elements[0]))
        workers[1:] = []
        self.assertEqual(live.cards.overview("test", self.s).title, "本轮完成")
        self.assertIn("用时 9s", str(live.cards.overview("test", self.s).elements[0]))

    def test_missing_worker_time_never_borrows_parent_time(self):
        self.s.update(
            running=False,
            working=False,
            start=10000,
            end=19000,
            workers=[dict(state="running", title="test", start=None, stop=False)],
        )
        heartbeat = live.cards.heartbeat("test", self.s)
        view = live.cards.overview("test", self.s)
        self.assertNotIn("9s", str(heartbeat.elements))
        self.assertIn("开始时间未知", str(view.elements))
        self.assertNotIn("当前没有运行", str(view.elements))

    def test_primary_turn_keeps_its_clock(self):
        self.s.update(
            now=30000,
            last=29000,
            start=20000,
            workers=[dict(state="running", title="test", start=1000, stop=True)],
        )
        self.assertIn(
            "执行中 · 10s", str(live.cards.heartbeat("test", self.s).elements)
        )
        self.assertIn("用时 10s", str(live.cards.overview("test", self.s).elements[0]))
        self.s["prompts"] = [dict(type="question")]
        self.assertEqual(live.cards.overview("test", self.s).title, "等待你处理")

    def test_timezone(self):
        self.assertIn(
            "02:50",
            live.cards.reset_label(
                {"limit": "10:50am (America/Los_Angeles)", "now": 1797268561000}
            ),
        )

    def test_idle_agent_with_background_work_counts_until_it_finishes(self):
        bg = dict(
            id="bg",
            title="older",
            state="background",
            agent="demo",
            start=10000,
            stop=True,
        )
        other = dict(
            id="fg",
            title="newer",
            state="running",
            agent="demo",
            start=60000,
            stop=True,
        )
        self.s.update(
            running=False,
            working=False,
            outcome="success",
            end=19000,
            workers=[other, bg],
        )
        heartbeat = live.cards.heartbeat("test", self.s)
        self.assertIn("后台执行中 · 6m 50s", str(heartbeat.elements))
        self.assertNotIn("older", str(heartbeat.elements))
        for detail in (True, False):
            view = live.cards.overview("test", self.s, detail)
            self.assertIn("活跃 2 / 2", str(view.elements))
            self.assertIn("older · 后台执行中 · 6m 50s", str(view.elements[2]))
            self.assertNotIn("空闲", str(view.elements))
            if detail:
                self.assertEqual(
                    view.actions["a0"]["execute"]["target"]["dispatch"], "bg"
                )
        bg["state"] = "idle"
        rest = live.cards.overview("test", self.s)
        self.assertIn("活跃 1 / 2", str(rest.elements))
        self.assertIn("最长运行 6m 00s", str(rest.elements))

    def fold_fixture(self, count=2):
        self.s.update(running=False, working=False, outcome="success", end=19000)
        self.s["workers"] = [
            dict(
                id=f"child{i}",
                title=f"worker title {i}",
                agent="claude",
                state="background" if i == 0 else "idle",
                start=5000 + i,
                updated=300000,
                stop=True,
                note="explicit progress",
                noteAt=411000,
            )
            for i in range(count)
        ]
        self.live.summary(self.a.home, self.s, True)

    def fold_click(self, action="fold", tag="interactive_container", **kwargs):
        card = self.cards[-1] if self.cards else self.sent[0][0]
        matched = next(
            el
            for el in allnodes(card)
            if el.get("behaviors")
            and el["behaviors"][0]["value"].get("action") == action
        )
        return dict(
            self.dm,
            type="card",
            msg="om_1",
            tag=tag,
            value=matched["behaviors"][0]["value"],
            **kwargs,
        )

    def test_item_status_survives_failed_dispatch_and_missing_workers(self):
        self.a.items.return_value = {
            "items": [
                dict(number=66, status="waiting", title="事务"),
                dict(
                    number=67,
                    status="waiting",
                    title="SELECT FOR UPDATE",
                    description="secret",
                ),
                dict(number=73, status="done", title="closed"),
                dict(number=79, status="in_progress", title="回归调查"),
            ]
        }
        self.s["workers"] = [
            dict(
                id="old",
                title="Demo #67 · SELECT FOR UPDATE",
                state="failed",
                stop=False,
                start=1,
            ),
        ]
        self.live.summary(self.a.home, self.s, True)
        self.assertIn("事项 3", str(self.sent))
        self.a.inbound(self.fold_click())
        expanded = str(self.cards[-1])
        self.assertLess(expanded.index("#79"), expanded.index("#66"))
        self.assertIn("SELECT FOR UPDATE", expanded)
        self.assertEqual(expanded.count("◒"), 2)
        self.assertIn("◑", expanded)
        self.assertNotIn("等待中", expanded)
        self.assertNotIn("进行中", expanded)
        for text in ("失败", "#73", "secret", "worker_stop_"):
            self.assertNotIn(text, expanded)
        self.dm_event("/status")
        status = str(self.sent[-1])
        self.assertLess(status.index("◒"), status.index("#67"))
        self.assertLess(status.index("子任务 ·"), status.index("子任务执行失败"))
        self.assertFalse(self.submitted)

    def test_item_icons_match_panel_without_adding_live_actions(self):
        items = [
            dict(number=n, title="示例", status=status, lastActivityAt=1700000000000)
            for n, status in enumerate(("needs_you", "in_progress", "waiting", "planned"), 1)
        ]
        self.a.items.return_value = {"items": items}
        with patch("panel.nowms", return_value=1700000120000):
            self.live.summary(self.a.home, self.s, True)
            self.a.inbound(self.fold_click())
            self.dm_event("/status")
            for card in (self.cards[-1], self.sent[-1][0]):
                for item in items:
                    row = panel.item_line(item)
                    self.assertIn(row, card["body"]["elements"])
                    self.assertNotIn("behaviors", row)
        self.assertFalse(self.submitted)

    def test_item_pages_refresh_and_do_not_change_worker_stop_target(self):
        self.a.items.return_value = {
            "items": [
                dict(number=n, status="waiting", title="waiting item") for n in range(6)
            ]
        }
        self.fold_fixture(1)
        self.a.inbound(self.fold_click())
        self.assertNotIn("worker_stop_", str(self.cards[-1]))
        self.press("下一页")
        self.assertIn("#5", str(self.cards[-1]))
        self.assertIn("waiting item", str(self.cards[-1]))
        self.assertIn("worker_stop_0", str(self.cards[-1]))
        old = self.fold_click("worker_stop_0", "button")
        self.a.items.return_value = {"items": []}
        self.s["workers"] = []
        self.s.update(running=True, working=True)
        self.live.summary(self.a.home, self.s, True)
        self.a.inbound(old)
        self.assertNotIn("waiting item", str(self.cards[-1]))
        self.assertTrue(
            all(
                c.args[0] == "snapshot" for c in self.live.client.request.call_args_list
            )
        )

    def test_items_only_and_failed_refresh(self):
        self.live.remember_items(
            {"items": [dict(number=67, status="waiting", title="Task")]}
        )
        self.live.summary(self.a.home, self.s, True)
        self.a.items.assert_not_called()
        self.a.items.side_effect = ValueError("invalid binding")
        self.a.inbound(self.fold_click())
        self.assertIn("事项暂不可用", str(self.cards[-1]))
        self.assertNotIn("#67", str(self.cards[-1]))
        self.assertFalse(self.submitted)

    def test_fold_keeps_one_message_and_survives_ticks_and_restart(self):
        self.fold_fixture()
        card = self.sent[0][0]
        self.assertIn("活跃 1/2", str(card))
        self.assertNotIn("worker title", str(card))
        self.assertNotIn("explicit progress", str(card))
        self.assertEqual(len(card["body"]["elements"]), 1)
        event = self.fold_click()
        self.a.inbound(event)
        self.assertIn("worker title 0", str(self.cards[-1]))
        self.assertIn("explicit progress", str(self.cards[-1]))
        self.assertIn("刚刚", str(self.cards[-1]))
        self.assertIn("空闲", str(self.cards[-1]))
        self.assertNotIn("child0", str(self.cards[-1]))
        self.a.inbound(event)
        self.assertEqual(len(self.cards), 1)
        changed = dict(self.s, now=self.s["now"] + 8000)
        with patch("live.time.time", return_value=2000000000):
            live.Live(self.a).summary(self.a.home, changed)
        self.assertIn("worker title 1", str(self.cards[-1]))
        self.assertIn("7m 03s", str(self.cards[-1]))
        self.a.inbound(self.fold_click())
        self.assertNotIn("worker title", str(self.cards[-1]))
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(
            all(
                call.args[0] == "snapshot"
                for call in self.live.client.request.call_args_list
            )
        )
        self.assertFalse(self.submitted)

    def test_fold_targets_one_worker_and_ignores_duplicate(self):
        self.fold_fixture()
        self.a.inbound(self.fold_click())
        stop = self.fold_click("worker_stop_1", "button")
        self.a.inbound(dict(stop, tag="interactive_container"))
        self.assertEqual(len(self.cards), 1)
        self.live.client.request.side_effect = [self.s, {"requested": True}]
        self.a.inbound(stop)
        self.a.inbound(stop)
        self.assertEqual(
            self.live.client.request.call_args.args, ("workerStop", self.a.home)
        )
        self.assertEqual(
            self.live.client.request.call_args.kwargs["target"]["dispatch"], "child1"
        )
        self.assertEqual(self.live.client.request.call_count, 3)
        self.assertIn("已请求停止", str(self.cards[-1]))
        self.assertNotIn("worker_stop_1", str(self.cards[-1]))
        self.assertIn("worker title 0", str(self.cards[-1]))
        self.assertEqual(len(self.sent), 1)

    def test_fold_is_bound_to_turn_and_worker_start(self):
        self.fold_fixture()
        event = self.fold_click()
        self.a.inbound(dict(event, msg="om_other"))
        self.assertFalse(self.cards)
        self.a.inbound(event)
        button = self.fold_click("worker_stop_0", "button")
        self.s["workers"][0]["start"] += 1
        self.a.inbound(button)
        self.a.inbound(button)
        self.assertTrue(
            all(
                c.args[0] == "snapshot" for c in self.live.client.request.call_args_list
            )
        )
        visible = len(self.cards)
        self.s["turn"] = "replacement"
        self.a.inbound(self.fold_click())
        self.assertEqual(visible, len(self.cards))
        self.live.summary(self.a.home, self.s, True)
        self.assertNotIn("worker title", str(self.sent[-1]))
        self.assertFalse(self.submitted)

    def test_fold_paging_and_completion(self):
        self.fold_fixture(7)
        self.a.inbound(self.fold_click())
        self.assertIn("worker title 4", str(self.cards[-1]))
        self.assertNotIn("worker title 5", str(self.cards[-1]))
        self.press("下一页")
        self.assertIn("worker title 6", str(self.cards[-1]))
        self.s["workers"] = self.s["workers"][:2]
        self.live.summary(self.a.home, self.s, True)
        self.assertIn("worker title 0", str(self.cards[-1]))
        self.assertNotIn("上一页", str(self.cards[-1]))
        self.s["workers"] = []
        self.live.summary(self.a.home, self.s)
        self.assertIn("本轮完成", str(self.cards[-1]))
        self.assertNotIn("behaviors", str(self.cards[-1]))
        self.assertEqual(len(self.sent), 1)
