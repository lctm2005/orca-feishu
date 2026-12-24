import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from provision_menu import EVENT, SCOPE, provision, items, MENU_PATH


class MenuTests(unittest.TestCase):
    def test_app_specific_icons_are_reused_but_not_shared(self):
        from provision_menu import setup_icons

        with (
            patch(
                "provision_menu.upload_icon",
                side_effect=lambda token, path: "img_" + token + "_" + path.stem,
            ) as upload,
            patch("time.sleep"),
        ):
            folder = self.receipt.parent
            first = setup_icons("first", "cli_first", folder)
            self.assertEqual(len(first), 12)
            self.assertEqual(setup_icons("first", "cli_first", folder), first)
            self.assertEqual(upload.call_count, 12)
            second = setup_icons("second", "cli_second", folder)
            self.assertEqual(upload.call_count, 24)
            self.assertNotEqual(first["worker"], second["worker"])

    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.receipt = Path(t.name) / "receipt.json"
        self.cfg = dict(
            app_id="cli_test",
            online_version_id="v1",
            scopes=[dict(scope=SCOPE, token_types=["tenant"])],
        )
        self.ver = dict(
            app_id="cli_test",
            status=1,
            version="1.1",
            event_infos=[dict(event_type=EVENT)],
            ability=dict(bot=dict(bot_menu_enable=True, bot_menu_display_strategy=3)),
        )
        self.out = dict(bot_menu_items=items(), bot_menu_id="new")
        self.api = Mock(
            side_effect=[
                dict(data=dict(app=self.cfg)),
                dict(data=dict(app_version=self.ver)),
                dict(data=dict(bot_menu=self.out)),
            ]
        )

    def apply(self):
        return provision(self.api, "fixture", "cli_test", "ou_owner", self.receipt)

    def test_matching(self):
        self.assertEqual(self.apply(), "1.1")
        url, payload, _, method = self.api.call_args.args
        self.assertEqual(
            (url, payload["user_id"], method), (MENU_PATH, "ou_owner", "POST")
        )
        self.assertNotIn("send_message", self.receipt.read_text())
        self.assertEqual(self.receipt.stat().st_mode & 0o777, 0o600)

    def test_unpublished(self):
        self.ver["event_infos"] = []
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.api.call_count, 2)

    def test_unknown_owner(self):
        with self.assertRaises(ValueError):
            provision(self.api, "fixture", "cli_test", "", self.receipt)
        self.api.assert_not_called()

    def test_partial(self):
        self.out["bot_menu_items"].pop()
        with self.assertRaises(ValueError):
            self.apply()
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.api.call_count, 3)
