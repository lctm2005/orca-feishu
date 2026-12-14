import json
import unittest
from unittest.mock import MagicMock, patch

import test_local
from richtext import posts, wire_size
from special import App


def node(post):
    return post["zh_cn"]["content"][0][0]


class Rendering(unittest.TestCase):
    def test_lists(self):
        example = "已完成。\n\n- **做了什么：**\n  - 新增测试\n- **证据：** [CI](https://example.org)"
        (only,) = posts(example)
        self.assertEqual(node(only), {"tag": "md", "text": example})

    def test_multibyte(self):
        example = ('测😀\t\\"' * 3500) + "\n- **完毕**"
        result = list(posts(example))
        self.assertEqual("".join(node(p)["text"] for p in result), example)
        self.assertTrue(all(wire_size(node(p)["text"]) < 16000 for p in result))
        self.assertTrue(node(result[-1])["text"].endswith("- **完毕**"))

    def test_fenced(self):
        code = "print('测')\n" * 5000
        parts = [node(p)["text"] for p in posts("```python\n" + code + "```")]
        self.assertGreater(len(parts), 1)
        self.assertTrue(
            all(x.startswith("```python\n") and x.endswith("```") for x in parts)
        )
        self.assertEqual("".join(x[10:-3].rstrip("\n") + "\n" for x in parts), code)

    def test_mentions(self):
        (only,) = posts('<at user_id="all">All</at> ![photo](img_demo)')
        self.assertNotIn("<at ", str(only))
        self.assertIn(r"\![photo]", node(only)["text"])

    def test_transport_and_retry(self):
        test_local.Cases.setUp(self)
        a = self.a
        self.addCleanup(a.db.close)
        a.send = App.send.__get__(a)
        a.auth = lambda: "dummy"
        a.verify = lambda: None
        a.nextitems = float("inf")
        a.put("stream", {"epoch": "e", "chat": a.home, "cursor": 1})
        with (
            patch("visible.view", return_value=MagicMock()),
            patch("visible.head", return_value=("e", 2)),
            patch("visible.upcoming", return_value=[(2, "id", "**ok**")]),
            patch(
                "special.post",
                side_effect=[TimeoutError(), {"data": {"message_id": "om_demo"}}],
            ) as send,
        ):
            with self.assertRaises(TimeoutError):
                a.follow()
            self.assertEqual(a.get("stream")["cursor"], 1)
            a.follow()
            prev, current = [call.args[1] for call in send.call_args_list]
            self.assertEqual(prev["uuid"], current["uuid"])
            self.assertEqual(current["msg_type"], "post")
            self.assertEqual(
                node(json.loads(current["content"])), {"tag": "md", "text": "**ok**"}
            )
            self.assertEqual(a.get("stream")["cursor"], 2)
            self.assertFalse(self.submitted)
