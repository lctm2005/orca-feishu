import unittest
from unittest.mock import patch

import test_local
from special import App, ask_data
from test_navigation import allnodes


class Flow(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.a.activate = lambda *a: None
        self.a.verify = lambda *a: None
        self.item.update(
            assignee={"botId": self.a.route["bot"]},
            question={
                "eventId": "e55",
                "decisions": [
                    {
                        "question": "继续吗？",
                        "replies": [
                            {"label": "保留", "recommended": True},
                            {"label": "取消"},
                        ],
                    }
                ],
            },
        )
        self.a.detail = App.detail.__get__(self.a)
        self.a.send_chat = lambda sid, text: self.submitted.append((sid, text)) or "job"
        self.calls = []

        def rpc(*args):
            self.calls.append(args)
            if args[0] == "agent":
                return {"status": "done", "outcome": "success"}
            if "--after" in args:
                assert args[-1] == "e50"
                return {
                    "item": self.item,
                    "events": [
                        {
                            "id": "e55",
                            "data": {
                                "ask": {
                                    "context": "来自第 2 页",
                                    "questions": [
                                        {
                                            "prompt": "继续吗？",
                                            "options": [
                                                {"label": "保留"},
                                                {"label": "取消"},
                                            ],
                                        }
                                    ],
                                }
                            },
                        }
                    ],
                }
            return {"item": self.item, "events": [{"id": "e50"}], "nextCursor": "50"}

        m = patch("special.rpc", rpc)
        m.start()
        self.addCleanup(m.stop)

    def tearDown(self):
        self.a.db.close()

    def tap(self, name):
        src = self.cards[-1] if self.cards else self.sent[0][0]
        b = next(
            x
            for x in allnodes(src)
            if "behaviors" in x and name in str(x.get("elements") or x.get("text"))
        )
        e = dict(self.dm, msg="om_1", type="card", value=b["behaviors"][0]["value"])
        self.a.inbound(e)
        return e

    def review(self, option="v0"):
        self.a.inbound(
            dict(self.click, tag="button", fields={"q0": option, "note": "补充说明"})
        )

    def test_cycle(self):
        self.a.item_card(self.item["number"])
        self.assertIn("来自第 2 页", str(self.sent))
        self.review()
        self.assertFalse(self.submitted)
        self.tap("修改草稿")
        self.review()
        self.assertIn("尚未作答", str(self.cards[-1]))
        self.assertNotIn("确认转交", str(self.cards[-1]))
        self.item.update(status="in_progress", question=None)
        self.a.reconcile({"items": [self.item]})
        self.assertIn("进行中", str(self.cards[-1]))
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.submitted)

    def test_other_device(self):
        self.a.item_card(self.item["number"])
        self.item["version"] += 1
        self.review("v1")
        self.assertFalse(self.submitted)
        self.assertIn("已变化", str(self.cards[-1]))

    def test_old_ticket_no_chat(self):
        self.a.item_card(self.item["number"])
        self.review()
        t = self.a.get("card:om_1")
        t.update(kind="confirm", can_submit=True, text="previous business answer")
        self.a.put("card:om_1", t)
        self.a.inbound(
            dict(
                self.dm,
                msg="om_1",
                type="card",
                tag="button",
                value={"ref": t["ref"], "action": "confirm"},
            )
        )
        self.assertFalse(self.submitted)

    def test_no_state_mutation(self):
        self.a.item_card(self.item["number"])
        self.review()
        n = len(self.cards)
        self.a.reconcile({"items": [self.item]})
        self.assertEqual(len(self.cards), n)
        self.assertFalse(self.submitted)

    def test_fallback(self):
        self.assertEqual(ask_data(self.item, [])["questions"][0]["recommended"], 0)

    def test_single_question_starts_with_a_dropdown(self):
        self.a.item_card(self.item["number"])
        (form,) = [x for x in allnodes(self.sent[0][0]) if x.get("tag") == "form"]
        fields = {x["name"]: x for x in form["elements"] if x.get("name")}
        self.assertEqual(fields["q0"]["tag"], "select_static")
        self.assertFalse(
            {"initial_option", "initial_index", "selected_values"} & fields["q0"].keys()
        )
        self.assertEqual(
            [o["text"]["content"] for o in fields["q0"]["options"]],
            ["保留", "取消", "其他（自填）"],
        )
        self.assertEqual(fields["note"]["tag"], "input")
        self.assertEqual(fields["review"]["form_action_type"], "submit")
        self.assertNotIn("quick", self.a.get("card:om_1"))
        self.a.inbound(dict(self.click, tag="select_static"))
        self.assertFalse(self.cards)
        self.review("v1")
        self.assertIn("取消", str(self.cards[-1]))
        self.assertIn("补充说明", str(self.cards[-1]))
        self.assertFalse(self.submitted)

    def test_mixed_fields(self):
        qs = [
            {
                "prompt": "单项",
                "options": [{"label": "甲"}, {"label": "乙"}],
                "recommended": 1,
            },
            {
                "prompt": "多项",
                "options": [{"label": "丙"}, {"label": "丁"}],
                "multi": True,
            },
            {"prompt": "说明", "options": []},
        ]
        self.a.detail = lambda n: {
            "item": self.item,
            "events": [{"id": "e55", "data": {"ask": {"questions": qs}}}],
        }
        self.a.item_card(self.item["number"])
        fields = [
            x for x in allnodes(self.sent[0][0]) if x.get("name") in ("q0", "q1", "q2")
        ]
        self.assertEqual(
            [x["tag"] for x in fields],
            ["select_static", "multi_select_static", "input"],
        )
        self.assertEqual(fields[0]["options"][1]["text"]["content"], "乙（推荐）")
        self.assertNotIn("selected_values", fields[1])
        self.assertTrue(all(x["required"] for x in fields))
        self.assertFalse(self.submitted)

    def test_obsolete_pick_ticket(self):
        self.a.item_card(self.item["number"])
        old = dict(self.a.get("card:om_1"), quick=True, actions={"p0": "choice:0"})
        self.a.put("card:om_1", old)
        self.a.inbound(
            dict(
                self.dm,
                msg="om_1",
                type="card",
                tag="interactive_container",
                value={"ref": old["ref"], "action": "p0"},
            )
        )
        self.assertFalse(self.cards)
        self.assertEqual(self.a.get("card:om_1"), old)
        self.assertFalse(self.submitted)


if __name__ == "__main__":
    unittest.main()
