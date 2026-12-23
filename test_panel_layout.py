import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import panel
from test_navigation import allnodes


class Layout(unittest.TestCase):
    def test_group_order_and_remaining(self):
        old = 1700000000000
        app = MagicMock()
        app.name = "Demo"
        items = [
            dict(number=n, status="done", title="测试" * 60, closedAt=old)
            for n in range(42, 0, -1)
        ]
        items[2]["status"] = "canceled"
        items.insert(
            0,
            dict(
                number=43,
                status="in_progress",
                title="More **text**",
                lastActivityAt=old,
            ),
        )
        data = {"items": items, "counts": {"done": 41, "in_progress": 1, "canceled": 1}}
        job = dict(
            name="定时提醒", id="once", enabled=True, once={"by": old}, nextRunAt=None
        )
        state = {"_enabled": {"look": False, "tidy": True}}
        with patch("panel.nowms", return_value=old + 7200000):
            view = panel.root(app, "ref", data, state, [job])
            card = view.card()
            self.assertEqual(
                [k for k in view.actions.values() if k.startswith("item:")],
                ["item:43", "item:42", "item:41", "item:40", "item:39", "item:38"],
            )
            self.assertNotIn("header", card)
            self.assertTrue(
                {"home", "help", "pause", "resume"}.isdisjoint(view.actions.values())
            )
            self.assertNotIn("button", [node.get("tag") for node in allnodes(card)])
            self.assertIn("Show 37 more", str(card))
            self.assertIn("closed_more", view.actions.values())
            self.assertEqual(
                list(view.actions.values())[-3:], ["tidy", "job:once", "look"]
            )
            self.assertNotIn("Needs you", str(card))
            self.assertTrue(
                str(card).index("In progress")
                < str(card).index("Closed")
                < str(card).index("Automations")
            )
            self.assertTrue(
                all(
                    d["text"]["lines"] == 1
                    for d in allnodes(card)
                    if d.get("tag") == "div"
                )
            )
            self.assertEqual(
                len(
                    [
                        d
                        for d in allnodes(card)
                        if d.get("content") == "2h" and d.get("text_align") == "right"
                    ]
                ),
                6,
            )
            rest = panel.listing(app, "ref", data, "closed_more", 0)
            self.assertEqual(rest.actions["p0"], "item:37")
            self.assertNotIn("item:38", rest.actions.values())
            self.assertIn(
                "item:42", panel.listing(app, "ref", data, "closed", 0).actions.values()
            )
            self.assertIn(
                "单次提醒", str(panel.more(app, "ref", "job:once", state, [job]).card())
            )
            self.assertIn(
                panel.when(old),
                str(panel.more(app, "ref", "job:once", state, [job]).card()),
            )

    def test_item_status_icons(self):
        expected = {
            "in_progress": ("◑", "yellow"),
            "waiting": ("◒", "grey"),
            "planned": ("◌", "grey"),
            "needs_you": ("●", "orange"),
            "done": ("yes_outlined", "green"),
            "canceled": ("ban_outlined", "grey"),
        }
        for status, (symbol, color) in expected.items():
            with self.subTest(status=status):
                row = panel.item_line(dict(number=42, title="Example", status=status))
                icon, number, title = row["columns"]
                self.assertEqual(icon["width"], "16px")
                self.assertEqual(row["horizontal_spacing"], "8px")
                self.assertEqual(number["elements"][0]["text"]["content"], "#42")
                self.assertEqual(title["width"], "weighted")
                cell = icon["elements"][0]
                if symbol.endswith("_outlined"):
                    self.assertEqual(
                        cell["icon"], dict(tag="standard_icon", token=symbol, color=color)
                    )
                else:
                    self.assertEqual(cell["text"]["content"], symbol)
                    self.assertEqual(cell["text"]["text_color"], color)
                    self.assertEqual(cell["text"]["text_align"], "center")

    def test_short_times(self):
        with patch("panel.nowms", return_value=2000000000):
            self.assertEqual(
                [panel.short_age(2000000000 - t * 1000) for t in (5, 120, 7200, 86401)],
                ["now", "2m", "2h", "1d"],
            )

    def test_flags_by_bot(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(Path, "home", return_value=Path(root)),
        ):
            self.assertEqual(panel.builtin_flags("a"), {})
            p = Path(root) / ".orca/profiles/local-default/profile-state.db"
            p.parent.mkdir(parents=True)
            db = sqlite3.connect(p)
            db.execute("CREATE TABLE profile_state_documents(domain TEXT,payload TEXT)")
            db.execute(
                "INSERT INTO profile_state_documents values('bots',?)",
                (
                    json.dumps(
                        [
                            {"id": "a", "lookAround": {"on": False}},
                            {"id": "b", "tidyUp": {"on": False}},
                        ]
                    ),
                ),
            )
            db.commit()
            db.close()
            self.assertEqual(panel.builtin_flags("a"), {"look": False, "tidy": True})
            self.assertEqual(panel.builtin_flags("b"), {"look": True, "tidy": False})
            self.assertEqual(panel.builtin_flags("c"), {})
