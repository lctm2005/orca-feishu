"""Create a Feishu bot via the public cc-connect CLI and provision its native menu."""

import argparse
import fcntl
import os
import re
import shutil
import subprocess
import time
import tomllib
from pathlib import Path

import slash_menu
from special import post, require


def credentials(config):
    require(config.stat().st_uid == os.getuid() and not config.stat().st_mode & 0o077)
    with config.open("rb") as f:
        data = tomllib.load(f)
    (project,) = data["projects"]
    require(project["name"] == "binding")
    if not project.get("platforms"):
        return None
    (platform,) = project["platforms"]
    o = platform["options"]
    require(
        platform["type"] == "feishu"
        and re.fullmatch("cli_[A-Za-z0-9_-]+", o["app_id"])
        and o["app_secret"]
    )
    return o


def obtain(directory, existing_only=False, runner=None):
    cfg = directory / "config.toml"
    if not cfg.exists():
        require(not existing_only)
        with cfg.open("x") as stream:
            stream.write(
                '[[projects]]\nname = "binding"\n[projects.agent]\ntype = "codex"\n[projects.agent.options]\n'
            )
    opts = credentials(cfg)
    if opts is None:
        require(not existing_only)
        cli = Path("bin/cc-connect").resolve()
        command = str(cli) if cli.is_file() else shutil.which("cc-connect")
        require(command)
        (directory / "started").write_text(str(int(time.time())))
        with (directory / "enroll.log").open("w") as log:
            (runner or subprocess.run)(
                [
                    command,
                    "feishu",
                    "new",
                    "--project",
                    "binding",
                    "--config",
                    str(cfg),
                    "--set-allow-from-empty",
                    "--timeout",
                    "600",
                    "--qr-image",
                    str(directory / "qr.png"),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
        opts = credentials(cfg)
        require(opts is not None)
    return opts


def enroll(directory, existing_only=False):
    opts = obtain(directory, existing_only)
    token = post(
        "auth/v3/tenant_access_token/internal",
        {"app_id": opts["app_id"], "app_secret": opts["app_secret"]},
    )["tenant_access_token"]
    bot = post("bot/v3/info", None, token, "GET")["bot"]
    require(bot.get("activate_status") == 2)
    return slash_menu.ensure(post, token)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--existing-only",
        action="store_true",
        help="Only reconcile an existing app, never start QR enrollment.",
    )
    args = parser.parse_args()
    os.umask(0o077)
    directory = Path("auth").resolve()
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / "registration.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not args.existing_only:
            print(
                "New applications use auth/qr.png. Scan with the intended tenant.",
                flush=True,
            )
        try:
            count = enroll(directory, args.existing_only)
        except (
            OSError,
            RuntimeError,
            KeyError,
            ValueError,
            TypeError,
            subprocess.CalledProcessError,
        ):
            raise SystemExit(
                "Pairing or menu setup incomplete. Keep auth/config.toml and check application status and permissions: "
                + slash_menu.SCOPES
            ) from None
        print(
            f"Feishu menu verified: {len(slash_menu.COMMANDS)} commands, {count} added."
        )


if __name__ == "__main__":
    main()
