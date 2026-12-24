import json
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
import worker_menu as m
from dock_fixture import project


def worker(state, title="example"):
    return dict(
        state=state,
        title=title,
        stop=False,
        start=100,
        note="never show this",
        sid="private",
    )


def frame(*states):
    return project(
        dict(
            sid="home",
            epoch=3,
            workers=[worker(x, str(i) + " title") for i, x in enumerate(states)],
        )
    )


class Tests(unittest.TestCase):
    def test_recording(self):
        snapshot = frame("background", "running")
        snapshot["workers"][0]["dockState"] = "idle"
        snapshot["workers"][1]["dockState"] = "running"
        pending = [
            dict(
                number=i,
                status="needs_you",
                title="研发：议题",
                lastActivityAt=i,
            )
            for i in [21, 23, 22]
        ]
        pending.append(dict(number=66, status="in_progress", title="not pending"))
        menu = m.build(project(snapshot), pending)
        self.assertEqual([x["name"] for x in menu], ["Needs you · 3", "1 running"])
        self.assertEqual(
            [x["name"] for x in menu[0]["children"]],
            ["#23  议题", "#22  议题", "#21  议题"],
        )
        self.assertEqual(len(menu[1]["children"]), 2)
        self.assertIn("Idle", menu[1]["children"][1]["name"])
        self.assertEqual(
            menu[0]["children"][0]["behaviors"][0]["event_key"], "orca_need_23"
        )
        self.assertTrue(all("behaviors" not in x for x in menu))
        self.assertNotIn("send_message", str(menu))
        self.assertIn("1 running", m.live_cards.dock_activity(snapshot["workers"]))

    def test_width_and_active_icons(self):
        from unittest.mock import patch

        with patch.dict(m.ICONS, {"needs": "img_A", "grid": "img_B", "done": "img_C"}):
            data = [dict(number=123, status="needs_you", title="长" * 80)]
            p, w = m.build(frame("running"), data)
            self.assertEqual(p["icon"]["file_key"], "img_A")
            self.assertEqual(w["icon"]["file_key"], "img_B")
            self.assertEqual(len(p["children"][0]["name"]), 60)
            self.assertNotIn("icon", m.build(frame("idle"), [])[0])
            self.assertEqual(
                m.build(frame("idle"), [])[1]["icon"]["file_key"], m.ICONS["done"]
            )
            self.assertNotEqual(m.signature([w]), m.signature([{**w, "icon": {}}]))
            self.assertLessEqual(
                len(m.short_title("🌙" * 60, "test").encode("utf-16-le")), 120
            )

    def test_many(self):
        pending = [
            dict(number=i, status="needs_you", title="等待") for i in range(1, 10)
        ]
        menu = m.build(frame(*(["running"] * 6)), pending)
        self.assertEqual([len(x["children"]) for x in menu], [5, 5])
        self.assertEqual([x["name"] for x in menu], ["Needs you · 9", "6 running"])
        self.assertEqual(
            [x["children"][-1]["behaviors"][0]["event_key"] for x in menu],
            ["orca_needs", "orca_status"],
        )

    def test_zero_offline(self):
        self.assertEqual(
            [
                x["name"]
                for x in m.build(
                    frame("idle", "waiting", "needs-you", "starting", "background"), []
                )
            ],
            ["Needs you · 0", "1 needs you · 5 workers"],
        )
        self.assertEqual(
            [x["name"] for x in m.build(None)], ["Needs you", "Workers couldn’t load"]
        )
        self.assertEqual(
            m.build(project(dict(frame(), dockAvailable=False)))[1]["name"],
            "Workers couldn’t load",
        )
        self.assertNotIn("title", str(m.build(frame("running"), paused=True)))

    def test_idle_screenshot_and_redirect(self):
        f = frame("background", "background")
        f["now"] = 300 * 60000
        for i, w in enumerate(f["workers"]):
            w.update(
                id=str(i),
                sid="test" + str(i),
                selectable=True,
                dockState="idle",
                updated=f["now"] - [51, 155][i] * 60000,
            )
        f = project(f)
        with patch.dict(m.ICONS, {"done": "img_green", "idle_badge": "img_idle"}):
            d = m.build(f, [])[1]
            self.assertEqual(d["name"], "2 workers")
            self.assertEqual(d["icon"]["file_key"], "img_green")
            for r, age in zip(d["children"], ["51m", "2h"]):
                self.assertTrue(r["name"].startswith("Idle · " + age))
                self.assertEqual(r["icon"]["file_key"], "img_idle")
                self.assertTrue(r["behaviors"][0]["event_key"].startswith("orca_go_"))
            self.assertFalse(m.live_cards.workers_active(f))
            self.assertEqual(m.live_cards.state(f), ("2 workers", "green"))
            self.assertEqual(
                [v["state"] for v in m.live_cards.display_rows(f)], ["idle", "idle"]
            )

    def test_actual_empty_and_unknown(self):
        self.assertEqual(len(m.build(frame(), [])), 1)
        unread = project(dict(frame(), dockAvailable=False))
        self.assertIn("load", m.build(unread, [])[1]["name"])
        self.assertEqual(
            m.build(project(dict(frame(), incomplete=True)), [])[1]["name"],
            "Background work running",
        )

    def test_privacy(self):
        for title in (
            "token=example",
            "/home/team/private",
            "https://example.invalid/test",
        ):
            self.assertEqual(m.short_title(title, "子任务"), "子任务")
        self.assertLessEqual(len(m.short_title("测试" * 300, "子任务")), 60)
        self.assertEqual(
            m.short_title("主人 5 条新评论：设计评审", "子任务"), "设计评审"
        )

    def test_reconcile(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "out.json"
            api = Mock(
                side_effect=lambda url, obj, t, meth: dict(
                    data=dict(bot_menu=dict(bot_menu_id="fake", **obj["bot_menu"]))
                )
            )
            dock = m.Dock(api, Mock(), path)
            self.addCleanup(dock.close)
            app = Mock(expected_dm="oc_bound", home="home", owner="ou_test")
            app.get.return_value = dict(chat="home", epoch=3)
            app.bound.return_value = "oc_wrong"
            live = SimpleNamespace(
                snapshot=frame("idle"),
                app=app,
                item_expiry=time.monotonic() + 30,
                open_items=[],
            )

            def tick():
                dock.next = 0
                dock.sent_at = 0
                dock.update(live)
                if dock.job:
                    dock.job.result(timeout=2)
                self.assertIsNone(dock.failed_spec)

            tick()
            app.bound.return_value = "oc_bound"
            live.snapshot["epoch"] = 2
            tick()
            api.assert_not_called()
            live.snapshot["epoch"] = 3
            tick()
            tick()
            self.assertEqual(api.call_count, 1)
            live.snapshot = frame("running")
            tick()
            self.assertEqual(api.call_count, 2)
            app.get.return_value = None
            tick()
            self.assertNotIn("title", path.read_text())
            self.assertEqual(api.call_count, 3)
