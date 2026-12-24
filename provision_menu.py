"""Provision the pinned owner's native menu using the bot's menu-only permission."""

import json
import os
import re
import tempfile
from pathlib import Path

MENU_PATH = "bot/v3/bot_menu?user_id_type=open_id"
EVENT = "application.bot.menu_v6"
SCOPE = "application:bot.menu:write"


def entry(name, en, key):
    return dict(
        name=name,
        i18n_name={"zh_cn": name, "en_us": en},
        behaviors=[
            {"type": "event_key", "event_key": "orca_" + key, "is_primary": True}
        ],
    )


def items():
    return [
        entry("Needs you", "Needs you", "needs"),
        entry("Running", "Running", "status"),
    ]


def signature(nodes):
    return [
        (
            node["name"],
            (node.get("icon") or {}).get("file_key"),
            [(b["type"], b["event_key"]) for b in node.get("behaviors") or []],
            signature(node.get("children") or []),
        )
        for node in nodes
    ]


def verify_app(post, token, app, owner):
    if not re.fullmatch("cli_[a-zA-Z0-9_]+", app) or not re.fullmatch(
        "ou_[a-zA-Z0-9_-]+", owner
    ):
        raise ValueError("Invalid binding")
    prefix = f"application/v6/applications/{app}"
    cfg = post(prefix + "?lang=zh_cn", None, token, "GET")["data"]["app"]
    if (
        cfg["app_id"] != app
        or cfg.get("unaudit_version_id")
        or not any(
            s["scope"] == SCOPE and "tenant" in s["token_types"] for s in cfg["scopes"]
        )
    ):
        raise ValueError("Check published menu write permission and app identity")
    version = post(
        prefix + "/app_versions/" + cfg["online_version_id"] + "?lang=zh_cn",
        None,
        token,
        "GET",
    )["data"]["app_version"]
    bot = version["ability"]["bot"]
    if not (
        version["app_id"] == app
        and version["status"] == 1
        and any(e["event_type"] == EVENT for e in version["event_infos"])
        and bot.get("bot_menu_enable")
        and bot.get("bot_menu_display_strategy") == 3
    ):
        raise ValueError("Publish the menu event and enable floating style first")
    return version["version"]


def provision(post, token, app, owner, receipt):
    version = verify_app(post, token, app, owner)
    install(post, token, owner, receipt, items())
    return version


def install(post, token, owner, receipt, spec):
    if not re.fullmatch("ou_[a-zA-Z0-9_-]+", owner):
        raise ValueError("Invalid owner")
    payload = dict(user_id=owner, bot_menu=dict(bot_menu_items=spec))
    result = post(MENU_PATH, payload, token, "POST")["data"]["bot_menu"]
    if not result.get("bot_menu_id") or signature(spec) != signature(
        result["bot_menu_items"]
    ):
        raise ValueError("Unverified menu receipt. Inspect before retrying.")
    with tempfile.NamedTemporaryFile(dir=receipt.parent, mode="w", delete=False) as f:
        json.dump(result, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, receipt)


def upload_icon(token, path):
    import secrets
    from urllib.request import Request, urlopen

    boundary = secrets.token_hex(16)
    content = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="image_type"\r\n\r\nmessage\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{path.name}"\r\n'
            f"Content-Type: image/{path.suffix[1:]}\r\n\r\n"
        ).encode()
        + path.read_bytes()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    request = Request(
        "https://open.feishu.cn/open-apis/im/v1/images",
        data=content,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "multipart/form-data; boundary=" + boundary,
        },
    )
    with urlopen(request, timeout=15) as response:
        body = json.load(response)
    key = (body.get("data") or {}).get("image_key", "")
    if body.get("code") != 0 or not re.fullmatch("img_[A-Za-z0-9_-]+", key):
        raise ValueError("Icon upload failed")
    return key


def setup_icons(token, app, dest=Path("data")):
    import hashlib
    import time

    target = dest / "menu-icons.json"
    cache = dest / "menu-icons-index.json"
    assets = Path(__file__).resolve().parent / "assets" / "menu"
    paths = sorted(
        p
        for p in assets.iterdir()
        if p.suffix in (".png", ".gif") and not p.is_symlink()
    )
    if not paths:
        raise ValueError("Missing bundled menu icons")
    keys = json.loads(target.read_text()) if target.exists() else {}
    memo = json.loads(cache.read_text()) if cache.exists() else {}
    for p in paths:
        name = p.stem
        digest = hashlib.sha256(app.encode() + p.read_bytes()).hexdigest()
        if memo.get(name) == digest and re.fullmatch(
            r"img_[A-Za-z0-9_-]+", keys.get(name, "")
        ):
            continue
        keys[name] = upload_icon(token, p)
        memo[name] = digest
        for path, obj in [(target, keys), (cache, memo)]:
            with tempfile.NamedTemporaryFile(dir=dest, mode="w", delete=False) as f:
                json.dump(obj, f)
            os.replace(f.name, path)
        time.sleep(0.25)
    return keys


def enable(relay, with_icons=True):
    import live
    import worker_menu
    from special import post

    if not relay.expected_dm or relay.bound() != relay.expected_dm:
        raise ValueError("This command requires a pinned direct chat")
    relay.verify(True)
    token = relay.auth()
    version = verify_app(post, token, relay.app, relay.owner)
    current = live.get(relay)
    if not live.available():
        raise ValueError("Pair the local runtime and enable controls first")
    from task_nav import selection, sid

    focus = selection(relay)
    paused = not relay.get("stream")
    frame = current.read(sid(relay)) if not paused else None
    if frame and frame.get("sid") != sid(relay):
        raise ValueError("Session changed")
    if not paused:
        current.remember_items(relay.items())
    if with_icons:
        worker_menu.ICONS = setup_icons(token, relay.app)
    spec = worker_menu.build(frame, current.open_items, paused, focus)
    install(post, token, relay.owner, worker_menu.RECEIPT, spec)
    return version


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-icons",
        action="store_true",
        help="Keep existing icons and skip media uploads.",
    )
    args = parser.parse_args(argv)
    return configure(not args.no_icons)


def configure(with_icons=True):
    import fcntl, tomllib
    from cc_relay import Relay

    os.umask(0o077)
    path = Path("config.toml")
    if (
        not path.is_file()
        or path.stat().st_uid != os.getuid()
        or path.stat().st_mode & 0o077
    ):
        raise SystemExit(
            "Run from the configured instance directory with a private config.toml."
        )
    with path.open("rb") as f:
        cfg = tomllib.load(f)
    if not Path("data/events.sqlite").is_file():
        raise SystemExit("Pair the owner DM before menu setup.")
    with open("data/instance.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(
                "Stop the receiver before provisioning its menu."
            ) from None
        relay = Relay(cfg)
        try:
            version = enable(relay, with_icons)
        finally:
            if hasattr(relay, "_live"):
                relay._live.client.close()
            relay.db.close()
    print("Verified owner menu for app version", version)


if __name__ == "__main__":
    main()
