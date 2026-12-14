import unittest
from unittest.mock import MagicMock, Mock, patch

import quota
import test_local

WARNING = (
    "API Error: Request rejected (429) · Example: Claude Code: You've hit your 5-hour limit "
    "· resets 10:50am (America/Los_Angeles) (out of its allowance: not asked again before 10:50 UTC-8)"
    "\nmagpie: (reset after 1h29m28s)"
)


class Quota(unittest.TestCase):
    def test_restart_and_cursor(self):
        test_local.Cases.setUp(self)
        a = self.a
        self.addCleanup(a.db.close)
        a.send = Mock()
        a.verify = lambda: None
        a.nextitems = float("inf")
        a.put("stream", {"epoch": "abc", "cursor": 0, "chat": a.home})
        with (
            patch("visible.view", return_value=MagicMock()),
            patch("visible.head", return_value=("abc", 4)),
            patch("visible.upcoming") as upcoming,
        ):
            upcoming.return_value = [(1, "first", WARNING)]
            a.follow()
            upcoming.return_value = [
                (2, "reply", "正常回复"),
                (3, "later", WARNING.replace("1h29m28s", "1h2m1s")),
                (4, "next", "下一条"),
            ]
            a.follow()
        self.assertEqual(a.send.call_count, 3)
        self.assertEqual(a.get("stream")["cursor"], 4)
        self.assertEqual(len(a.get("stream")["quota_notices"]), 1)
        self.assertFalse(self.submitted)

    def test_different_resets_and_chats(self):
        st = {}
        calls = Mock()
        for msg in [
            WARNING,
            WARNING,
            WARNING.replace("10:50", "11:35"),
            WARNING.replace("Example", "Other"),
        ]:
            quota.forward(st, msg, 100, calls)
        quota.forward({}, WARNING, 105, calls)
        quota.forward(st, WARNING, 100 + 86400, calls)
        self.assertEqual(calls.call_count, 5)

    def test_no_suppression_for_other_messages(self):
        for msg in (
            "429",
            "API Error: Request rejected (429)",
            WARNING + "\n正常内容",
            "引用\n" + WARNING,
        ):
            self.assertIsNone(quota.notice_key(msg))

    def test_failure_is_not_cached(self):
        st = {}
        with self.assertRaises(TimeoutError):
            quota.forward(st, WARNING, 100, Mock(side_effect=TimeoutError))
        self.assertNotIn("quota_notices", st)
