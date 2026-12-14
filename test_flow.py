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

    def test_cycle(self):
        self.a.item_card(42)
        self.assertIn("来自第 2 页", str(self.sent))
        self.tap("保留")
        self.assertFalse(self.submitted)
        self.tap("修改草稿")
        self.tap("保留")
        self.assertIn("尚未作答", str(self.cards[-1]))
        self.assertNotIn("确认转交", str(self.cards[-1]))
        self.item.update(status="in_progress", question=None)
        self.a.reconcile({"items": [self.item]})
        self.assertIn("进行中", str(self.cards[-1]))
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.submitted)

    def test_other_device(self):
        self.a.item_card(42)
        self.item["version"] += 1
        self.tap("取消")
        self.assertFalse(self.submitted)
        self.assertIn("已变化", str(self.cards[-1]))

    def test_old_ticket_no_chat(self):
        self.a.item_card(42)
        self.tap("保留")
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
        self.a.item_card(42)
        self.tap("保留")
        n = len(self.cards)
        self.a.reconcile({"items": [self.item]})
        self.assertEqual(len(self.cards), n)
        self.assertFalse(self.submitted)

    def test_fallback(self):
        self.assertEqual(ask_data(self.item, [])["questions"][0]["recommended"], 0)

    def test_form(self):
        self.a.item_card(42)
        self.tap("补充说明")
        self.assertIn("'tag': 'form'", str(self.cards[-1]))
        self.assertFalse(self.submitted)


if __name__ == "__main__":
    unittest.main()
