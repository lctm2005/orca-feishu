import contextlib
import io
import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import cc_relay
import cli


class Installer(unittest.TestCase):
    def test_menu_resumes_running_instance_on_failure(self):
        folder = self.d / "bot-1111111111111111"
        folder.mkdir()
        with (
            patch.object(sys, "argv", ["orca-feishu", "menu", "Example Bot"]),
            patch.object(cli, "select_instance", return_value=folder),
            patch.object(cli, "manager_ready", return_value=True),
            patch.object(cli, "service", return_value=True) as svc,
            patch("provision_menu.configure", side_effect=ValueError("not published")),
        ):
            with self.assertRaises(ValueError):
                cli.main()
        self.assertEqual(
            [c.args[0] for c in svc.call_args_list], ["is-active", "stop", "start"]
        )

    def test_menu_does_not_start_stopped_receiver(self):
        folder = self.d / "bot-1111111111111111"
        folder.mkdir()
        with (
            patch.object(sys, "argv", ["orca-feishu", "menu"]),
            patch.object(cli, "select_instance", return_value=folder),
            patch.object(cli, "manager_ready", return_value=True),
            patch.object(cli, "service", return_value=False) as svc,
            patch("provision_menu.configure") as config,
        ):
            cli.main()
        config.assert_called_once_with()
        svc.assert_called_once_with("is-active", folder, False)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name).resolve()
        self.enterContext(contextlib.chdir(self.d))
        self.enterContext(patch.object(cli, "STATE", self.d / "state"))
        self.enterContext(patch.object(cli, "ROOT", self.d))
        self.out = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.out))
        (self.d / "bin").mkdir()
        for n in ["cc-feishu-gateway", "cc-connect"]:
            entry = self.d / "bin" / n
            entry.write_text("#!/bin/sh\nexit 1\n")
            entry.chmod(0o700)
        self.bot = {
            "id": "internal-identifier",
            "name": "Example Bot",
            "agent": "codex",
        }
        self.creds = {
            "app_id": "cli_example",
            "app_secret": "never-print-this",
            "allow_from": "ou_test",
        }
        self.remote = {"app_name": "Demo", "open_id": "ou_bot", "activate_status": 2}
        self.event = {
            "app": "cli_example",
            "chat": "oc_DM",
            "owner": "ou_test",
            "tenant": "private-tenant",
            "msg": "om_1",
        }
        self.gateway = Mock()
        self.gateway.reader.readline.return_value = (
            json.dumps(self.event).encode() + b"\n"
        )
        self.open = self.enterContext(
            patch.object(cli, "Gateway", return_value=self.gateway)
        )
        self.enterContext(patch.object(cli.special, "CLI", sys.executable))

        def rpc(*args):
            if args == ("bot", "list"):
                return {"bots": [dict(self.bot, name="Paused", paused=True), self.bot]}
            if args == ("bot", "chats", "--bot", self.bot["name"]):
                return {
                    "chats": [
                        {"id": "closed", "closed": True, "home": True},
                        {"id": "home-private", "home": True, "closed": False},
                    ]
                }
            raise AssertionError(args)

        self.rpc = self.enterContext(patch.object(cli.special, "rpc", side_effect=rpc))
        self.enterContext(patch.object(cli.visible, "view"))
        self.enterContext(patch.object(cli.visible, "head", return_value=("epoch", 1)))

        def post(url, *args):
            if url.startswith("auth/"):
                return {"tenant_access_token": "token"}
            if url == "bot/v3/info":
                return {"bot": self.remote}
            raise AssertionError(url)

        self.enterContext(patch.object(cli.special, "post", side_effect=post))
        self.menu = self.enterContext(
            patch.object(cli.slash_menu, "ensure", return_value=15)
        )

    def test_setup_without_manual_ids(self):
        with (
            patch("builtins.input", side_effect=["1", "1"]),
            patch.object(cli.pair_feishu, "obtain", return_value=self.creds) as qr,
            patch.object(cli, "start") as start,
        ):
            cli.setup(False)
        qr.assert_called_once()
        start.assert_called_once()
        self.menu.assert_called_once()
        self.assertEqual(self.open.call_args.args[0]["pairCode"], "/panel")
        self.gateway.close.assert_called_once()
        folder, info, app = cli.configured()[0]
        self.assertEqual(info["home"], "home-private")
        self.assertEqual(info["bot"], self.bot["id"])
        with (folder / "config.toml").open("rb") as f:
            cfg = tomllib.load(f)
        self.assertEqual(cfg["feishu"]["owner_chat"], "oc_DM")
        self.assertEqual(cfg["feishu"]["tenant"], self.event["tenant"])
        self.assertEqual((folder / "config.toml").stat().st_mode & 0o777, 0o600)
        for hidden in [
            self.creds["app_secret"],
            self.bot["id"],
            "home-private",
            "oc_DM",
            "ou_test",
            "private-tenant",
            app,
            "Paused",
        ]:
            self.assertNotIn(hidden, self.out.getvalue())
        with contextlib.chdir(folder):
            relay = cc_relay.Relay(cfg)
            self.addCleanup(relay.db.close)
            relay.control = Mock()
            relay._deliver = Mock()
            relay.drain()
            relay._deliver.assert_not_called()
            self.assertEqual(relay.control.call_args.args[0].view, "home")
            self.assertEqual(relay.bound(), "oc_DM")
            self.assertIsNone(relay.get("stream"))
        with patch("builtins.input", side_effect=AssertionError("duplicate")):
            cli.setup(False)

    def test_optional_controls_failure_still_starts_service(self):
        with (
            patch("builtins.input", side_effect=["1", "1"]),
            patch.object(cli.pair_feishu, "obtain", return_value=self.creds),
            patch.object(cli, "enable_controls", side_effect=cli.SetupError("fail")),
            patch.object(cli, "start") as start,
        ):
            cli.setup(False)
        start.assert_called_once()
        self.assertIn("orca-feishu controls", self.out.getvalue())

    def test_owner_mismatch_and_timeout(self):
        self.gateway.reader.readline.return_value = (
            json.dumps(dict(self.event, owner="ou_wrong")).encode() + b"\n"
        )
        with self.assertRaises(cli.SetupError):
            cli.claim(self.creds, self.remote)
        self.gateway.reader.readline.return_value = b""
        with self.assertRaises(cli.SetupError):
            cli.claim(self.creds, self.remote)
        self.assertEqual(self.gateway.close.call_count, 2)
        self.assertFalse(cli.configured())

    def test_unknown_owner_uses_ephemeral_code(self):
        cli.claim(dict(self.creds, allow_from="ou_bot"), self.remote)
        self.assertRegex(
            self.open.call_args.args[0]["pairCode"], r"^/pair [0-9a-f]{16}$"
        )
        self.assertNotIn(self.creds["app_secret"], self.out.getvalue())

    def test_wrong_home_aborts_before_config(self):
        with self.assertRaises(cli.SetupError):
            cli.bind(self.d, self.bot, "changed", self.creds, self.remote, self.event)
        self.assertFalse((self.d / "config.toml").exists())

    def test_cannot_replace_existing_binding(self):
        cli.bind(self.d, self.bot, "home-private", self.creds, self.remote, self.event)
        before = (self.d / "config.toml").read_bytes()
        with self.assertRaises(cli.SetupError):
            cli.bind(
                self.d,
                self.bot,
                "home-private",
                self.creds,
                self.remote,
                dict(self.event, owner="ou_other"),
            )
        self.assertEqual(before, (self.d / "config.toml").read_bytes())

    def test_unit_has_no_credentials(self):
        content = cli.service_config(self.d / "bot-0000000000000011")
        self.assertIn("cc_relay.py", content)
        self.assertIn("UMask=0077", content)
        self.assertNotIn(self.creds["app_secret"], content)
        self.assertNotIn("ou_", content)

    def test_qr_does_not_print_credentials(self):
        output = self.d / "log"
        with output.open("w") as f:
            cli.enroll_qr(
                [
                    sys.executable,
                    "-c",
                    "print('URL: https://test.example/scan');print('██'*20);print('QR code saved to: qr.png');print('App ID: cli_never')",
                ],
                stdout=f,
            )
        self.assertIn("https://test.example/scan", self.out.getvalue())
        self.assertIn("▀", self.out.getvalue())
        self.assertNotIn("cli_never", self.out.getvalue() + output.read_text())

    def test_duplicate_application_is_rejected(self):
        existing = cli.STATE / "manual"
        existing.mkdir(parents=True)
        cli.atomic(
            existing / "config.toml",
            cli.dump_toml({"feishu": self.creds, "orca": {"bot": "other"}}),
        )
        with (
            patch("builtins.input", side_effect=["1", "1"]),
            patch.object(cli.pair_feishu, "obtain", return_value=self.creds),
            self.assertRaises(cli.SetupError),
        ):
            cli.setup(False)
        self.open.assert_not_called()
        self.menu.assert_not_called()
