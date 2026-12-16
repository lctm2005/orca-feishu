import unittest
from unittest.mock import patch

import cards
import live_cards
import panel
import progress
import richtext
import test_local
from test_navigation import allnodes

BODY = "**结果**。\n\n- 检查 `data[0]`\n- 下一项"
UNTRUSTED = '<at id="all"></at> ![icon](img_key) [label](url)'


class CardProse(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.addCleanup(self.a.db.close)

    def markdown(self, card):
        return "\n".join(
            x["content"] for x in allnodes(card) if x.get("tag") == "markdown"
        )

    def test_item_detail_preserves_full_paragraphs_without_active_tags(self):
        for closed in [False, True]:
            note = "测" * 1200 + "\n" + BODY + "\n" + UNTRUSTED
            done = "验" * 500 + "\n" + BODY
            item = {
                "title": "**标题**",
                "status": "done" if closed else "in_progress",
                "closedAt": 1000 if closed else None,
                "doneMeans": done,
                "description": note,
            }
            self.a.detail = lambda n, item=item: {"item": item, "events": []}
            self.a.item_card(42)
            card = self.sent[-1][0]
            text = self.markdown(card)
            self.assertIn("结论" if closed else "最新进展", text)
            self.assertEqual(text.count(BODY), 2)
            self.assertIn(done, text)
            self.assertNotIn("<at", text)
            self.assertNotIn("](", text)
            self.assertEqual(card["header"]["title"]["content"], "#42 · 标题")
            self.assertFalse(self.submitted)

    def test_idea_and_preview_do_not_send(self):
        idea = {
            "id": "one",
            "title": "**示例**",
            "why": BODY,
            "ask": BODY,
            "status": "open",
            "createdAt": panel.nowms(),
        }
        view = panel.more(self.a, "ref", "idea:one", {"suggestions": [idea]}, [])
        self.assertEqual(self.markdown(view.card()).count(BODY), 2)
        route = next(r for r in view.actions.values() if r.startswith("start:"))
        with patch.object(self.a, "suggestion", return_value=idea):
            self.a.panel(route)
        self.assertIn(BODY, self.markdown(self.sent[-1][0]))
        self.assertFalse(self.submitted)

    def test_progress_preview_and_compact_rows(self):
        draft = progress.preview(BODY + "\n" + UNTRUSTED)
        s = {
            "now": 9000,
            "last": 8900,
            "running": True,
            "working": True,
            "start": 1000,
            "queue": [],
            "prompts": [],
            "workers": [],
            "draft": draft,
        }
        for make in (live_cards.heartbeat, live_cards.overview):
            view = make("test", s)
            text = self.markdown(view.elements)
            self.assertIn(BODY, text)
            self.assertNotIn("<at", text)
            self.assertNotIn("](url)", text)
        self.assertEqual(cards.compact_text("**检查** `a_b`"), "检查 a_b")

    def test_runtime_question_and_approval_use_different_renderers(self):
        label = "**exact**"
        q = {
            "type": "question",
            "source": "Demo",
            "questions": [
                {
                    "question": BODY,
                    "free": False,
                    "multi": False,
                    "options": [{"id": "a", "label": label}],
                }
            ],
        }
        view = live_cards.ask("test", q)
        self.assertIn(BODY, self.markdown(view.elements))
        self.assertEqual(view.form, q)
        self.assertIn(cards.pt(label), list(allnodes(view.elements)))
        self.assertEqual(
            live_cards.review(q, {"q0": "v0"})["review"][0]["answer"], [["a"]]
        )
        command = "echo '**literal**' && ls *.py"
        approval = live_cards.ask(
            "test",
            {"type": "approval", "source": "Demo", "details": command, "choices": []},
        )
        self.assertIn(cards.pt(command), list(allnodes(approval.elements)))
        self.assertNotIn(command, self.markdown(approval.elements))

    def test_oversize_cards_are_explicit(self):
        long_text = panel.description("测" * 9000)
        self.assertLess(richtext.wire_size(long_text), 12000)
        self.assertIn("查看全文", long_text)
        q = {
            "type": "question",
            "source": "Demo",
            "questions": [
                {
                    "question": "**确认**",
                    "free": False,
                    "multi": False,
                    "options": [{"label": "选" * 195} for _ in range(20)],
                }
                for _ in range(5)
            ],
        }
        view = live_cards.ask("test", q)
        self.assertIsNone(view.form)
        self.assertIn("完整问题", str(view.elements))


class OtherRuntime(unittest.TestCase):
    def test_only_when_supported(self):
        row = dict(
            id="q",
            question="Pick",
            multi=False,
            options=[dict(id="a", label="A")],
            free=True,
        )
        q = dict(type="question", source="worker", questions=[row])
        self.assertIn("其他（自填）", str(live_cards.ask("lab", q).elements))
        fields = dict(q0="other", other0="B")
        self.assertEqual(
            live_cards.review(q, fields)["review"][0]["answer"],
            [{"picks": [], "other": "B"}],
        )
        row.update(multi=True)
        self.assertEqual(
            live_cards.review(q, dict(q0=["v0", "other"], other0="B"))["review"][0][
                "answer"
            ],
            [{"picks": ["a"], "other": "B"}],
        )
        row.update(free=False, multi=False)
        self.assertNotIn("其他（自填）", str(live_cards.ask("lab", q).elements))
        with self.assertRaises(ValueError):
            live_cards.review(q, fields)
