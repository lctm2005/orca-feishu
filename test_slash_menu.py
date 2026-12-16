import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import commands
import pair_feishu
import slash_menu
import test_local


class Menu(unittest.TestCase):
    def setUp(self):
        self.names = set()
        self.creates = []
        timer = patch("slash_menu.time.sleep")
        timer.start()
        self.addCleanup(timer.stop)

    def api(self, url, payload, token=None, method="POST"):
        if url.startswith("auth/"):
            return {"tenant_access_token": "fixture"}
        self.assertEqual(token, "fixture")
        if url == "bot/v3/info":
            return {"bot": {"open_id": "ou_bot", "activate_status": 2}}
        self.assertTrue(url.startswith(slash_menu.PATH))
        if method == "GET":
            return {"data": {"items": [{"command": x} for x in self.names]}}
        self.assertEqual(method, "POST")
        name = payload["command"]
        self.assertNotIn(name, self.names)
        self.assertTrue(payload["description"]["i18n"]["zh_cn"])
        self.names.add(name)
        self.creates.append(name)
        return {"data": {}}

    def test_enroll_then_resume(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            def register(argv, **kw):
                self.assertEqual(argv[1:3], ["feishu", "new"])
                with (root / "config.toml").open("a") as f:
                    f.write(
                        '[[projects.platforms]]\ntype="feishu"\n[projects.platforms.options]\napp_id="cli_test"\napp_secret="fixture"\n'
                    )

            with (
                patch("pair_feishu.shutil.which", return_value="/test/cc-connect"),
                patch("pair_feishu.post", side_effect=self.api),
                patch("pair_feishu.subprocess.run", side_effect=register) as cli,
            ):
                self.assertEqual(pair_feishu.enroll(root), 15)
                self.assertEqual(pair_feishu.enroll(root), 0)
                cli.assert_called_once()
                self.names.remove("panel")
                self.names.add("custom")
                self.assertEqual(pair_feishu.enroll(root, True), 1)
                self.assertIn("custom", self.names)
                cli.assert_called_once()
        for name in slash_menu.COMMANDS:
            self.assertNotEqual(
                commands.classify("/item 42" if name == "item" else "/" + name).view,
                "hint",
            )

    def test_partial_and_ambiguous_write(self):
        self.names = {"/panel", "custom"}

        def api(*args):
            result = self.api(*args)
            if len(self.creates) == 1 and args[1] is not None:
                raise TimeoutError()
            return result

        self.assertEqual(slash_menu.ensure(api, "fixture"), 14)
        self.assertNotIn("panel", self.creates)
        self.assertEqual(len(self.creates), 14)

    def test_fail_closed_if_listing_is_incomplete(self):
        api = Mock(return_value={"data": {"items": [], "has_more": True}})
        with self.assertRaises(ValueError):
            slash_menu.ensure(api, "fixture")
        api.assert_called_once()

    def test_existing_only_never_enrolls(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch("pair_feishu.subprocess.run") as cli,
        ):
            with self.assertRaises(ValueError):
                pair_feishu.enroll(Path(td), True)
            cli.assert_not_called()

    def test_binding_checks_menu_once_per_identity_and_never_touches_chat(self):
        test_local.Cases.setUp(self)
        a = self.a
        self.addCleanup(a.db.close)
        a.verify = Mock()
        a.auth = Mock(return_value="fixture")
        before = (a.get("dm"), a.get("stream"))
        with patch("special.post", side_effect=self.api):
            with patch("slash_menu.ensure", side_effect=PermissionError()):
                a.bind_application()
            self.assertIsNone(a.get(slash_menu.VERSION))
            a.bind_application()
            self.assertEqual(a.get(slash_menu.VERSION), a.identity)
            with patch("slash_menu.ensure") as skipped:
                a.bind_application()
                skipped.assert_not_called()
        self.assertEqual(len(self.creates), 15)
        self.assertEqual(before, (a.get("dm"), a.get("stream")))
        self.assertFalse(self.submitted)
