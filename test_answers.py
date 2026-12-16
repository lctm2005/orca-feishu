import unittest
from unittest.mock import patch

import answers
import test_local


class Answers(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.addCleanup(self.a.db.close)
        self.a.send_chat = lambda *x: self.fail("answer leaked to chat")
        self.a.verify = lambda *x: None
        self.active = patch("answers.enabled", return_value=True)
        self.active.start()
        self.addCleanup(self.active.stop)
        transport = patch("answers.paired", return_value={"ok": True, "eventId": "e18"})
        self.writer = transport.start()
        self.addCleanup(transport.stop)
        self.a.item_card(self.item["number"])

    def test_one_tap_form(self):
        t = self.a.get("card:om_1")
        self.assertTrue(t["view"]["direct"])
        self.assertIn("提交到原事项", str(self.sent))
        self.a.inbound(dict(self.click, tag="button", name="answer_wrong"))
        self.a.inbound(dict(self.click, tag="select_static", name="answer_" + t["ref"]))
        self.writer.assert_not_called()
        e = dict(self.click, tag="button", name="answer_" + t["ref"])
        self.a.inbound(e)
        self.a.inbound(e)
        self.writer.assert_called_once()
        self.assertEqual(self.writer.call_args.args[0]["answers"], ["周五"])
        self.assertIn("回执 e18", str(self.cards))

    def preview(self, fields=None):
        # A card already issued with the old Review button must retain two steps.
        old = self.a.get("card:om_1")
        old["view"].pop("direct", None)
        self.a.put("card:om_1", old)
        self.a.inbound(dict(self.click, fields=fields or self.click["fields"]))
        t = self.a.get("card:om_1")
        self.assertEqual(t["kind"], "answer_review")
        self.assertIn("提交到原事项", str(self.cards[-1]))
        self.writer.assert_not_called()
        return dict(
            self.dm,
            type="card",
            msg="om_1",
            tag="button",
            value={"ref": t["ref"], "action": answers.ACTION},
        )

    def test_click_once(self):
        e = self.preview()
        self.a.inbound(e)
        self.a.inbound(e)
        self.writer.assert_called_once()
        submitted = self.writer.call_args.args[0]
        self.assertEqual(submitted["answers"], ["周五"])
        self.assertEqual(submitted["event"], "e1")
        self.assertIn("回执 e18", str(self.cards[-1]))
        self.assertNotIn("selection", self.a.get("card:om_1"))

    def test_multiple_and_note(self):
        qs = [
            dict(prompt="选择", multi=True, options=[{"label": "甲"}, {"label": "乙"}]),
            dict(prompt="补充", options=[]),
        ]
        self.a.detail = lambda n: dict(
            item=self.item, events=[dict(id="e1", data=dict(ask=dict(questions=qs)))]
        )
        self.a.editing = "om_1"
        self.a.item_card(self.item["number"])
        self.a.editing = None
        e = self.preview({"q0": ["v1", "v0"], "q1": "明天", "note": "理由"})
        self.a.inbound(e)
        self.assertEqual(
            self.writer.call_args.args[0]["answers"], [["乙", "甲"], "明天"]
        )
        self.assertEqual(self.writer.call_args.args[0]["note"], "理由")

    def test_stale_and_forged(self):
        e = self.preview()
        for key in ("app", "tenant", "owner", "chat"):
            with self.assertRaises(ValueError):
                self.a.inbound(dict(e, **{key: "other"}))
        for params in (
            {"msg": "om_other"},
            {"tag": "form"},
            {"value": dict(e["value"], answers=["x"])},
            {"value": dict(e["value"], ref="other")},
        ):
            self.a.inbound(dict(e, **params))
        self.item["version"] += 1
        self.a.inbound(e)
        self.assertIn("未提交", str(self.cards[-1]))
        self.writer.assert_not_called()

    def test_expired(self):
        e = self.preview()
        self.a.put("card:om_1", dict(self.a.get("card:om_1"), expires=0))
        self.a.inbound(e)
        self.writer.assert_not_called()

    def test_reconnected_read_only(self):
        e = self.preview()
        with patch("answers.enabled", return_value=False):
            self.a.inbound(e)
        self.writer.assert_not_called()

    def test_timeout(self):
        e = self.preview()
        self.writer.side_effect = TimeoutError()
        self.a.inbound(e)
        self.assertIn("回执未确认", str(self.cards[-1]))
        self.assertNotIn("已提交到", str(self.cards[-1]))
        self.a.inbound(e)
        self.writer.assert_called_once()

    def test_lost_response_with_evidence(self):
        e = self.preview()
        previous = self.a.detail

        def lost(req):
            d = previous(1)
            d["events"].append(
                dict(
                    id="e21",
                    kind="commented",
                    actor={"kind": "owner"},
                    data={"answers": "e1", "requestId": req["requestId"]},
                )
            )
            self.a.detail = lambda n: d
            raise TimeoutError()

        self.writer.side_effect = lost
        self.a.inbound(e)
        self.assertIn("回执 e21", str(self.cards[-1]))

    def test_double_card(self):
        e = self.preview()
        self.a.put("card:om_2", self.a.get("card:om_1"))
        self.a.inbound(e)
        self.a.inbound(dict(e, msg="om_2"))
        self.writer.assert_called_once()
        self.assertIn("未重复提交", str(self.cards[-1]))

    def test_other_is_an_answer_not_a_note(self):
        questions = [
            dict(prompt="选择模型", options=[{"label": "Claude"}]),
            dict(prompt="范围", options=[{"label": "两类都查"}, {"label": "一种"}]),
        ]
        self.a.detail = lambda n: dict(
            item=self.item,
            events=[dict(id="e1", data={"ask": {"questions": questions}})],
        )
        self.a.editing = "om_1"
        self.a.item_card(self.item["number"])
        self.a.editing = None
        ticket = self.a.get("card:om_1")
        form = next(
            el for el in self.cards[-1]["body"]["elements"] if el["tag"] == "form"
        )
        by_name = {x["name"]: x for x in form["elements"] if "name" in x}
        for index in (0, 1):
            self.assertEqual(by_name[f"q{index}"]["options"][-1]["value"], "other")
            self.assertNotIn("initial_option", by_name[f"q{index}"])
            self.assertFalse(by_name[f"other{index}"].get("required"))
        data = dict(q0="other", other0=" Codex ", q1="v0", other1="", note="仅调查")
        click = dict(
            self.click, tag="button", name="answer_" + ticket["ref"], fields=data
        )
        self.a.inbound(dict(click, tag="select_static"))
        self.writer.assert_not_called()
        self.a.inbound(click)
        self.a.inbound(click)
        self.writer.assert_called_once()
        sent = self.writer.call_args.args[0]
        self.assertEqual(sent["answers"], [{"picks": [], "other": "Codex"}, "两类都查"])
        self.assertEqual(sent["note"], "仅调查")

    def test_other_incomplete_and_conflict_allow_correction(self):
        ticket = self.a.get("card:om_1")
        e = dict(self.click, tag="button", name="answer_" + ticket["ref"])
        for fields in [
            {"q0": "other", "note": "Codex"},
            {"q0": "other", "other0": "   "},
            {"q0": "other", "other0": "x" * 501},
            {"q0": "v0", "other0": "Codex"},
            {"q0": "v0", "other2": "Codex"},
            {"q0": ["v0", "other"], "other0": "Codex"},
            {"q0": "other", "other0": "a\x00b"},
        ]:
            self.a.inbound(dict(e, fields=fields))
            self.writer.assert_not_called()
            self.assertEqual(self.a.get("card:om_1"), ticket)
        self.a.inbound(dict(e, fields={"q0": "v1", "other0": ""}))
        self.writer.assert_called_once()

    def test_multiple_other_and_preview(self):
        qs = [dict(prompt="语言", multi=True, options=[{"label": "A"}, {"label": "B"}])]
        self.a.detail = lambda n: dict(
            item=self.item, events=[dict(id="e1", data={"ask": {"questions": qs}})]
        )
        self.a.editing = "om_1"
        self.a.item_card(self.item["number"])
        self.a.editing = None
        e = self.preview({"q0": ["v1", "other"], "other0": "C"})
        self.assertIn("B、C", str(self.cards[-1]))
        self.a.inbound(e)
        self.assertEqual(
            self.writer.call_args.args[0]["answers"], [{"picks": ["B"], "other": "C"}]
        )
