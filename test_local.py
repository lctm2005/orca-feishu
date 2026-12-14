import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from special import App, encode, json, time


class Cases(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(t.name)
        Path("data/inbox").mkdir(parents=True)
        cfg = {
            "feishu": {
                "app_id": "cli_example",
                "app_secret": "test",
                "owner_open_id": "ou_self",
            },
            "orca": {"label": "Demo", "bot": "demo", "home": "home"},
        }
        a = App(cfg)
        self.a = a
        self.sent = []
        self.cards = []
        self.submitted = []
        a.send = lambda *args: self.sent.append(args) or ("om_" + str(len(self.sent)))
        a.patch = lambda mid, c: self.cards.append(c)
        self.item = dict(
            number=42,
            uid="test",
            version=3,
            status="needs_you",
            title="评审",
            chat={"id": "test"},
            question={"eventId": "e1"},
        )
        ask = {
            "questions": [
                {
                    "prompt": "何时开始？",
                    "options": [{"label": "明天"}, {"label": "周五"}],
                    "recommended": 1,
                }
            ]
        }
        a.chat_ids = {"test"}
        a.detail = lambda n: {
            "item": self.item,
            "events": [{"id": "e1", "data": {"ask": ask}}],
        }
        a.send_chat = lambda to, text: self.submitted.append((to, text))
        self.dm = {
            "app": a.app,
            "chat": "oc_private",
            "owner": "ou_self",
            "tenant": "t",
        }
        a.put("dm", self.dm)
        a.put("stream", {"cursor": 1})
        self.click = dict(
            self.dm, type="card", msg="om_1", name="review", fields={"q0": "v1"}
        )

    def test_review(self):
        a = self.a
        a.item_card(42)
        a.inbound(self.click)
        self.assertFalse(self.submitted)
        self.assertNotIn("发送答案", str(self.cards))
        self.assertNotIn("确认转交", str(self.cards))
        self.assertEqual(self.a.get("card:om_1")["kind"], "preview")
        self.assertFalse(self.submitted)

    def test_preview_note(self):
        self.a.item_card(42)
        self.a.inbound(dict(self.click, fields={"q0": "v1", "note": "单独显示"}))
        elements = self.cards[-1]["body"]["elements"]
        self.assertIn("尚未作答", elements[0]["content"])
        self.assertIn("周五", elements[1]["content"])
        self.assertIn("单独显示", elements[2]["content"])
        self.assertFalse(self.submitted)

    def test_stale(self):
        self.a.item_card(42)
        self.item["version"] = 4
        self.a.inbound(self.click)
        self.assertEqual(self.a.get("card:om_1")["kind"], "read")
        self.assertFalse(self.submitted)

    def test_other(self):
        for k in ("tenant", "chat", "owner", "app"):
            with self.assertRaises(ValueError):
                self.a.inbound(dict(self.click, **{k: "other"}))

    def test_dup(self):
        for i in range(2):
            Path("data/inbox/evt.json").write_text(
                encode(dict(self.dm, type="im", text="问候", id="event"))
            )
            self.a.drain()
        self.assertEqual(self.submitted, [(self.a.home, "问候")])

    def test_detach(self):
        self.a.items = lambda: {"counts": {}, "items": []}
        self.a.jobs = lambda: []
        self.a.inbound(dict(self.dm, type="im", text="/detach"))
        self.a.inbound(dict(self.dm, type="im", text="任务"))
        self.assertFalse(self.submitted)

    def test_probe(self):
        a = self.a
        a.put("dm", None)
        a.put(
            "card:om_1",
            dict(
                kind="probe",
                owner=a.owner,
                app=a.app,
                chat="oc_private",
                ref="testref",
                expires=time.time() + 60,
            ),
        )
        ev = dict(self.click, name=None, value={"ref": "testref", "action": "verify"})
        for k in ("app", "owner", "chat"):
            with self.assertRaises(ValueError):
                a.inbound(dict(ev, **{k: "wrong"}))
        a.inbound(ev)
        a.inbound(ev)
        self.assertEqual(len(self.cards), 1)
        self.assertTrue(a.get("probe_click")["patch"])
        self.assertFalse(self.submitted)
        self.assertFalse(a.get("dm"))

    def test_probe_build(self):
        self.a.auth = lambda: "unused"
        with patch(
            "special.post",
            return_value={"data": {"message_id": "om_2", "chat_id": "oc_private"}},
        ) as f:
            self.assertEqual(self.a.probe_card("test"), "probe sent")
            self.a.probe_card("test")
            self.assertEqual(f.call_count, 1)
            self.assertEqual(f.call_args.args[1]["receive_id"], "ou_self")
            c = json.loads(f.call_args.args[1]["content"])
            assert c["schema"] == "2.0" and len(c["body"]["elements"]) == 3

    def tearDown(self):
        self.a.db.close()


if __name__ == "__main__":
    unittest.main()
