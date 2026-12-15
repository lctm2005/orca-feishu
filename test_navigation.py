import unittest
from unittest.mock import patch

import panel
import test_local


def allnodes(c):
    if isinstance(c, dict):
        yield c
        for v in c.values():
            yield from allnodes(v)
    if isinstance(c, list):
        for v in c:
            yield from allnodes(v)


class Navigation(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.a.items = lambda: {
            "counts": {"done": 15, "in_progress": 1},
            "items": [{"number": 16, "title": "示例进行中", "status": "in_progress"}]
            + [
                {"number": n, "title": "示例完成" + str(n), "status": "done"}
                for n in range(15, 0, -1)
            ],
        }
        self.a.jobs = lambda: []
        self.a.detail = lambda n: {
            "item": dict(number=n, title="详情甲", status="done", closeNote="已核对"),
            "events": [],
        }
        self.a.verify = lambda *a: None
        self.a.activate = lambda *a: None
        self.nat = {
            "runs": [],
            "suggestions": [
                dict(
                    id="1",
                    status="open",
                    title="清理条目",
                    why="过期",
                    ask="核对",
                    createdAt=panel.nowms(),
                ),
                dict(
                    id="2",
                    status="open",
                    title="超时建议",
                    createdAt=panel.nowms() - 73 * 3600000,
                ),
            ],
        }
        m = patch("panel.native", return_value=self.nat)
        m.start()
        self.addCleanup(m.stop)

    def tearDown(self):
        self.a.db.close()

    def current(self):
        return self.cards[-1] if self.cards else self.sent[0][0]

    def event(self, word):
        for node in allnodes(self.current()):
            if node.get("behaviors") and word in str(
                node.get("text", node.get("elements"))
            ):
                return dict(
                    self.dm,
                    msg="om_1",
                    type="card",
                    value=node["behaviors"][0]["value"],
                )
        self.fail(word)

    def tap(self, word):
        self.a.inbound(self.event(word))

    def start(self):
        self.a.inbound(dict(self.dm, type="im", text="/panel"))

    def test_menu(self):
        self.start()
        for word in [
            "示例进行中",
            "示例完成15",
            "清理条目",
            "Look around",
            "Tidy memory",
        ]:
            self.assertIn(word, str(self.current()))
        self.assertNotIn("超时建议", str(self.current()))
        self.tap("Show 10 more")
        self.assertNotIn("示例完成15", str(self.current()))
        self.tap("下一页")
        self.assertIn("示例完成1", str(self.current()))
        self.tap("示例完成1")
        self.assertIn("已核对", str(self.current()))
        self.tap("返回面板")
        self.tap("Tidy memory")
        self.tap("预览记忆整理")
        self.tap("返回面板")
        self.tap("清理条目")
        self.tap("预览草稿")
        self.tap("返回面板")
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.submitted)

    def test_stale_suggestion(self):
        self.start()
        self.tap("清理条目")
        self.nat["suggestions"][0]["status"] = "dismissed"
        self.tap("预览草稿")
        self.assertFalse(self.submitted)
        self.assertIn("暂无待采纳", str(self.current()))

    def test_suggestion_readonly(self):
        self.start()
        self.tap("清理条目")
        self.tap("预览草稿")
        self.assertNotIn("run_draft", str(self.current()))
        self.assertFalse(self.submitted)

    def test_expired(self):
        self.start()
        e = self.event("Look around")
        t = self.a.get("card:om_1")
        t["expires"] = 0
        self.a.put("card:om_1", t)
        self.a.inbound(e)
        self.assertIn("失效", self.sent[1][0])
        self.assertFalse(self.submitted)

    def test_refresh_changes_only(self):
        self.start()
        self.a.refresh_home(self.a.items())
        self.assertFalse(self.cards)
        d = self.a.items()
        d["items"][0]["version"] = 11
        self.a.refresh_home(d)
        self.assertEqual(len(self.cards), 1)
        self.a.refresh_home(d)
        self.assertEqual(len(self.cards), 1)
        self.tap("Look around")
        self.a.refresh_home(self.a.items())
        self.assertEqual(len(self.cards), 2)
        self.assertIn("最近执行", str(self.cards[-1]))

    def test_pending_empty(self):
        self.a.inbound(dict(self.dm, type="im", text="/needs"))
        self.assertIn("暂无相关事项", str(self.current()))

    def test_detach(self):
        self.start()
        self.a.inbound(dict(self.dm, type="im", text="/detach"))
        self.assertIsNone(self.a.get("stream"))
        self.assertFalse(self.submitted)
        for card, *_ in self.sent:
            self.assertNotIn("button", [node.get("tag") for node in allnodes(card)])

    def test_old_click(self):
        self.start()
        ev = self.event("清理条目")
        self.tap("Look around")
        self.a.inbound(ev)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.cards), 1)


if __name__ == "__main__":
    unittest.main()
