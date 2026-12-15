import unittest
from unittest.mock import patch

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
