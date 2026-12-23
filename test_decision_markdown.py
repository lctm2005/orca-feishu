import unittest
from unittest.mock import patch

import cards
import test_local


class DecisionMarkdown(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.addCleanup(self.a.db.close)
        self.ask = self.a.detail(self.item["number"])["events"][0]["data"]["ask"]

    def render(self, native=True):
        with patch("answers.enabled", return_value=native):
            self.a.item_card(self.item["number"])
        self.assertFalse(self.submitted)
        return self.sent[-1][0]["body"]["elements"]

    def test_complete_markdown_and_original_choices(self):
        context = (
            "**第一段**。\n\n- 核对 `a[0]`\n- 确认 CI\n\n"
            + "示例" * 275
            + "\n\n**第二段**。请确认 `MY_FLAG=1`。"
        )
        self.ask["context"] = context
        q = self.ask["questions"][0]
        q["prompt"] = "启用 **选项** `flag_name`？"
        q["options"][0]["label"] = "**原值**"
        for native in (False, True):
            body = self.render(native)
            self.assertIn(context, body[0]["content"])
            fields = next(e for e in body if e["tag"] == "form")["elements"]
            self.assertEqual(fields[0]["content"], "1. " + q["prompt"])
            self.assertEqual(fields[1]["options"][0]["text"]["content"], "**原值**")
            self.assertEqual(fields[1]["options"][0]["value"], "v0")
            self.assertEqual(fields[1]["options"][0]["text"]["tag"], "plain_text")

    def test_untrusted_markup_cannot_create_mentions_media_or_links(self):
        value = '**ok** <at id=all></at> <person id="x"/> ![x](img_key) [x](url)'
        self.ask["context"] = value
        self.ask["questions"][0]["prompt"] = value
        body = self.render()
        form = next(e for e in body if e["tag"] == "form")
        for text in [body[0]["content"], form["elements"][0]["content"]]:
            self.assertIn("**ok**", text)
            for unsafe in ("<at", "<person", "](img_key)", "](url)"):
                self.assertNotIn(unsafe, text)

    def test_excess_wire_bytes_do_not_leave_a_partial_answer_form(self):
        self.ask["context"] = "测" * 10000
        body = self.render()
        self.assertNotIn("form", [e["tag"] for e in body])
        self.assertIn("完整", str(body))
        self.assertEqual(self.a.get("card:om_1")["kind"], "read")


class DecisionLayout(unittest.TestCase):
    def setUp(self):
        self.view = dict(
            kind="decision",
            title="示例",
            bot="Demo",
            ref="test_ref",
            context=(
                "背景\n- P0：保留现状\n- P1：先测试\n- P2：扩大范围\n"
                "另有 P3：全量\n建议先测试"
            ),
            questions=[dict(prompt="选择范围", options=["保留", "验证", "扩大"], recommended=1, other=True)],
        )

    def render(self):
        body = cards.card(self.view)["body"]["elements"]
        form = next(e for e in body if e["tag"] == "form")
        return body, form["elements"]

    def test_stage_rows_and_suggestion_are_independent_of_answers(self):
        body, fields = self.render()
        panel = body[1]
        self.assertEqual(panel["tag"], "collapsible_panel")
        self.assertTrue(panel["expanded"])
        self.assertEqual(len(panel["elements"]), 4)
        self.assertEqual(panel["vertical_spacing"], "8px")
        for n, surface in enumerate(panel["elements"]):
            self.assertEqual(surface["background_style"], "grey-50")
            self.assertEqual(surface["background_style"], fields[0]["background_style"])
            (column,) = surface["columns"]
            self.assertEqual(column["padding"], "12px")
            (row,) = column["elements"]
            badge, description = row["columns"]
            self.assertIn(f"P{n}", badge["elements"][0]["content"])
            self.assertEqual(description["width"], "weighted")
        self.assertIn("P3", str(panel["elements"][-1]))
        self.assertEqual(body[2]["content"], "建议先测试")
        self.assertNotIn("P3", str(fields))
        self.assertNotIn("behaviors", str(panel))

    def test_recommended_first_preserves_original_form_values(self):
        for multi in (True, False):
            self.view["questions"][0]["multi"] = multi
            _, fields = self.render()
            rows = fields[0]["columns"][0]["elements"]
            self.assertIn("★ 推荐", rows[1]["columns"][1]["elements"][0]["text"]["content"])
            self.assertIn("验证", rows[1]["columns"][1]["elements"][0]["text"]["content"])
            self.assertNotIn("behaviors", str(rows))
            select = fields[1]
            self.assertEqual([o["value"] for o in select["options"]], ["v1", "v0", "v2", "other"])
            self.assertFalse({"initial_option", "initial_index", "selected_values"} & select.keys())
            picks = ["v1", "v0"] if multi else "v1"
            result = cards.draft(self.view, {"q0": picks})
            self.assertEqual(result["answers"], [["验证", "保留"] if multi else ["验证"]])

    def test_untrusted_rows_code_and_free_text(self):
        self.view["questions"][0]["options"][2] = "<at id=all></at> [click](url)"
        self.view["context"] = "- P0：<at id=all></at>\n- P1：![image](img_key)"
        body, fields = self.render()
        from test_navigation import allnodes

        for node in allnodes([body[1], fields[0]]):
            if node.get("tag") == "markdown":
                self.assertNotIn("<at", node["content"])
                self.assertNotIn("](", node["content"])
        self.assertIn(cards.pt(self.view["questions"][0]["options"][2]), list(allnodes(fields[0])))
        for context in ("```\nP0：foo\nP1：bar\n```", "P0：foo\n正文\nP1：bar"):
            self.view["context"] = context
            self.assertIn(context, self.render()[0][0]["content"])

    def test_large_options_keep_complete_compact_controls(self):
        options = [str(i) + "测" * 1600 for i in range(3)]
        self.view["questions"][0]["options"] = options
        _, fields = self.render()
        self.assertEqual(fields[0]["tag"], "markdown")
        self.assertEqual(fields[1]["options"][2]["text"]["content"], options[2])
