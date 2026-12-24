import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import live
import media
import test_local
from cc_relay import Relay, display_filename


class GatewayRelay(unittest.TestCase):
    def setUp(self):
        test_local.Cases.setUp(self)
        self.a.db.close()
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(self.folder.rmdir)
        self.cfg = {
            "feishu": {
                "app_id": "cli_example",
                "app_secret": "test",
                "owner_open_id": "ou_self",
                "tenant": "t",
                "owner_chat": "oc_private",
                "test_group": "oc_test",
            },
            "orca": {
                "label": "Demo",
                "home": "home",
                "bot": "demo",
                "attachment_dir": str(self.folder),
            },
        }
        a = self.a = Relay(self.cfg)
        self.addCleanup(a.db.close)
        a.gw = Mock()
        a.gw.call.return_value = {"mid": "om_1", "card": "id", "kind": "interactive"}
        a._deliver = Mock()
        a.send_chat = Mock()
        a.verify = Mock()
        a.acknowledge = Mock()
        a.activate = Mock()
        self.im = dict(self.dm, type="im", id="om_u", msg="om_u", text="hi", at="123")

    def test_floating(self):
        menu = dict(self.dm, type="menu", id="e1", key="orca_panel")
        before = self.a.get("stream")
        with patch.object(self.a, "control") as view, patch("live.get") as live_get:
            for k in (
                "panel",
                "status",
                "queue",
                "needs",
                "active",
                "plans",
                "ideas",
                "help",
                "stop",
                "connect",
                "detach",
                "malformed",
            ):
                self.a.inbound(dict(menu, key="orca_" + k, text="ignored"))
            self.assertEqual(
                [c.args[0].view for c in view.call_args_list],
                ["home", "pending", "active", "plans", "ideas", "help"],
            )
            self.assertEqual(
                [c.args[0].view for c in live_get.return_value.command.call_args_list],
                ["status", "queue"],
            )
            for field in ("app", "tenant", "chat", "owner", "group"):
                with self.assertRaises(ValueError):
                    self.a.inbound(dict(menu, **{field: "other"}))
            self.a.put("dm", None)
            with self.assertRaises(ValueError):
                self.a.inbound(menu)
        self.assertEqual(before, self.a.get("stream"))
        self.a._deliver.assert_not_called()
        self.a.activate.assert_not_called()
        self.a.gw.call.assert_not_called()

    def test_open_pending_item_only(self):
        event = dict(self.dm, type="menu", id="e1", key="orca_need_42")
        with (
            patch.object(self.a, "items") as items,
            patch("item_actions.open_sheet") as show,
            patch.object(self.a, "panel") as panel,
        ):
            items.return_value = {"items": [{"number": 42, "status": "needs_you"}]}
            self.a.inbound(event)
            show.assert_called_once_with(self.a,42)
            items.return_value = {"items": [{"number": 42, "status": "done"}]}
            self.a.inbound(event)
            panel.assert_called_once_with("pending")
            self.a.inbound(dict(event, key="orca_need_42 /stop"))
            with self.assertRaises(ValueError):
                self.a.inbound(dict(event, owner="ou_other"))
            show.assert_called_once_with(self.a,42)
            self.a._deliver.assert_not_called()
            self.a.activate.assert_not_called()

    def test_identity_before_fetch(self):
        for field in ("chat", "app", "tenant", "owner"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.a.inbound(dict(self.im, parent="om_quoted", **{field: "other"}))
        self.a.gw.call.assert_not_called()

    def test_native_commands_bypass_history(self):
        with patch.object(self.a, "control") as control:
            for text in ("/panel", "/nope", "/pannel", "/history", "/connect x"):
                self.a.inbound(dict(self.im, text=text, parent="om_q"))
            self.assertEqual(control.call_count, 5)
        self.a._deliver.assert_not_called()
        self.a.gw.call.assert_not_called()

    def test_quoted_slash_cannot_become_command(self):
        self.a.gw.call.return_value = "/stop"
        self.a.inbound(dict(self.im, parent="om_q"))
        self.a._deliver.assert_called_once()
        self.assertTrue(self.a._deliver.call_args.args[1].startswith("hi"))
        self.assertNotIn("/stop", self.a._deliver.call_args.args[1])
        self.a.gw.call.assert_called_once_with(
            op="quote", chat="oc_private", parent="om_q", kind="private"
        )

    def test_explicit_history(self):
        self.a.gw.call.return_value = '{"message_id":"om_test","text":"ctx"}'
        self.a.inbound(
            dict(self.im, text="[history] summarize", thread="omt_t", root="om_r")
        )
        self.assertEqual(self.a.gw.call.call_args.kwargs["thread"], "omt_t")
        self.assertIn("ctx", self.a._deliver.call_args.args[1])
        self.a.send = Mock()
        self.a.inbound(dict(self.im, text="[history] /stop"))
        self.a._deliver.assert_called_once()
        self.a.send.assert_called_once()

    def test_history_keeps_commands_out(self):
        self.a.gw.call.return_value = '{"message_id":"om_a","text":"/connect"}\n{"summary":"/panel"}\n{"message_id":"om_b","text":"abc"}'
        self.a.inbound(dict(self.im, text="[history] remind"))
        body = self.a._deliver.call_args.args[1]
        self.assertIn("abc", body)
        self.assertNotIn("/connect", body)
        self.assertNotIn("/panel", body)

    def test_empty_history_rejected(self):
        self.a.send = Mock()
        self.a.gw.call.return_value = (
            '<feishu_history partial="true">\n</feishu_history>'
        )
        self.a.inbound(dict(self.im, text="[history] summarize"))
        self.a._deliver.assert_not_called()

    def test_no_general_group_history(self):
        e = dict(
            self.im, group=True, chat="oc_test", text="[history] summarize", msg="om_q"
        )
        self.a.remember(dict(e, msg="om_foreign", chat="oc_other"))
        self.a.remember(dict(e, msg="om_otherthread", root="om_root"))
        self.a.remember(dict(e, msg="om_authorized"))
        self.a.gw.call.return_value = "confirmed"
        self.assertIn("confirmed", self.a.context(e))
        self.a.gw.call.assert_called_once_with(
            op="quote", chat="oc_test", parent="om_authorized"
        )
        with self.assertRaises(ValueError):
            self.a.context(dict(e, root="om_no_such_thread"))

    def test_cross_group_rejected(self):
        self.a.group_bot = "ou_bot"
        with (
            patch("group_tasks.enabled", return_value=True),
            patch("special.post") as network,
        ):
            with self.assertRaises(ValueError):
                self.a.inbound(
                    dict(
                        self.im,
                        chat="oc_other",
                        group=True,
                        mention="ou_bot",
                        parent="om_x",
                    )
                )
            network.assert_not_called()
        self.a.gw.call.assert_not_called()

    def test_stream_resume(self):
        def frame(md, mark="◐"):
            return {
                "config": {},
                "body": {
                    "elements": [
                        {"tag": "div", "text": mark},
                        {"tag": "markdown", "content": md},
                    ]
                },
            }

        mid = self.a.progress_card(None, frame("A"), "turn-1")
        self.a.progress_card(mid, frame("AB"), None)
        self.a.progress_card(mid, frame("ABC", "◓"), None)
        self.a.progress_card(mid, frame("done", "✓"), None)
        requests = [c.kwargs for c in self.a.gw.call.call_args_list]
        self.assertEqual(
            [q["op"] for q in requests], ["send", "stream", "finalize", "finalize"]
        )
        self.assertEqual([q["sequence"] for q in requests[1:]], [1, 2, 3])
        self.assertFalse(
            json.loads(requests[-1]["content"])["config"].get("streaming_mode")
        )

    def test_uncertain_no_replay(self):
        self.a.gw.call.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.a.progress_card(
                None,
                {"config": {}, "body": {"elements": [{"tag": "div", "text": "◐"}]}},
                "k",
            )
        self.a.gw.call.assert_called_once()

    def test_resource_isolated_and_bound(self):
        def download(**kw):
            if kw["op"] == "download":
                with (self.folder / kw["name"]).open("xb") as f:
                    f.write(b"ok")
                return {"size": 2, "digest": hashlib.sha256(b"ok").hexdigest()}

        self.a.gw.call.side_effect = download
        self.a.inbound(
            dict(
                self.im,
                text="",
                resource={"name": "../../foo.txt", "key": "file_1", "kind": "file"},
            )
        )
        (f,) = self.folder.iterdir()
        self.assertRegex(f.name, r"^[a-f0-9]{24}\.txt$")
        self.addCleanup(f.unlink)
        self.assertEqual(f.read_bytes(), b"ok")
        self.a.inbound(dict(self.im, text="/media"))
        self.assertEqual(self.a.gw.call.call_args.kwargs["op"], "media")
        self.assertEqual(self.a.gw.call.call_args.kwargs["name"], "foo.txt")
        self.a._deliver.assert_called_once()
        f.write_bytes(b"modified")
        with self.assertRaises(ValueError):
            self.a.inbound(dict(self.im, text="/media"))

    def test_attachment_failure_is_not_navigation(self):
        self.a.send = Mock()
        for exc, hint in (
            (RuntimeError("too_large"), "512 MiB"),
            (OSError("disk"), "下载或校验失败"),
        ):
            self.a.gw.call.side_effect = exc
            self.a.inbound(
                dict(
                    self.im,
                    text="",
                    resource={"key": "file_x", "name": "sample.dmg", "kind": "file"},
                )
            )
            msg = self.a.send.call_args.args[0]
            self.assertIn(hint, msg)
            self.assertNotIn("/panel", msg)
        self.a._deliver.assert_not_called()
        self.assertIsNone(self.a.get("last_file"))

    def test_stable_outbound(self):
        for i in range(2):
            self.a.send(
                {"zh_cn": {"content": [[{"tag": "md", "text": "**hi**"}]]}},
                "post",
                "same",
            )
        c1, c2 = self.a.gw.call.call_args_list
        self.assertEqual(c1.kwargs, c2.kwargs)
        self.assertEqual(c1.kwargs["kind"], "md")

    def test_dm_image_quote_downloads_using_parent(self):
        a = self.a
        a.gw.call.return_value = {"mid": "om_q", "images": ["img_test"], "text": ""}
        cli = live.get(a)
        cli.scope = Mock()
        cli.started_message = Mock()
        cli.client = Mock()
        a.fetch_resource = Mock(return_value=b"\x89PNG\r\n\x1a\nfixture")
        with patch("live.available", return_value=True):
            a.inbound(dict(self.im, parent="om_q"))
        a.fetch_resource.assert_called_once_with("om_q", "img_test", "image")
        cli.client.request.assert_called_once()
        self.assertEqual(cli.client.request.call_args.args, ("images", a.home))
        args = cli.client.request.call_args.kwargs
        self.assertEqual(args["text"], "hi")
        self.assertEqual(
            base64.b64decode(args["images"][0]["data"]), a.fetch_resource.return_value
        )
        a._deliver.assert_not_called()

    def test_quote_image_limits_and_parent_scope(self):
        e = dict(
            self.im,
            parent="om_p",
            images=["img_here"],
            quote_images={"mid": "om_p", "images": ["img_there"]},
        )
        a = self.a
        a.fetch_resource = Mock(return_value=b"GIF89a...")
        self.assertEqual(len(media.fetch(a, e)), 2)
        self.assertEqual(
            [call.args[0] for call in a.fetch_resource.call_args_list], ["om_u", "om_p"]
        )
        a.fetch_resource.reset_mock()
        for change in (
            {"group": True},
            {"parent": "om_wrong"},
            {"images": ["img_many"] * 6},
            {"quote_images": {"mid": "om_p", "images": ["file_x"]}},
        ):
            with self.assertRaises(ValueError):
                media.fetch(a, {**e, **change})
        a.fetch_resource.assert_not_called()
        with patch("media.TOTAL", 10), self.assertRaises(ValueError):
            media.fetch(a, e)

    def test_invalid_quote_fails_without_prompt(self):
        self.a.gw.call.return_value = {"mid": "om_wrong", "images": ["img_test"]}
        self.a.send = Mock()
        self.a.inbound(dict(self.im, parent="om_q"))
        self.a.send.assert_called_once()
        self.a._deliver.assert_not_called()

    def test_display_filename_is_not_a_path(self):
        self.assertEqual(
            display_filename(r"C:\tmp\说明 2.txt", "fallback"), "说明 2.txt"
        )
        for name in (
            None,
            "",
            ".",
            "..",
            "unsafe\r\nheader",
            "spoof\u202efile.txt",
            "太" * 100,
        ):
            self.assertEqual(display_filename(name, "fallback"), "fallback")
