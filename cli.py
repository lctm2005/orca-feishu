#!/usr/bin/env python3
"""Interactive Linux installer and instance manager for Orca Feishu."""

import argparse
import contextlib
import fcntl
import getpass
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import unicodedata
from pathlib import Path

import pair_feishu
import slash_menu
import special
import visible
from cc_relay import Gateway

ROOT = Path(__file__).resolve().parent
STATE = Path.home() / ".local/state/orca-feishu"
UNITS = Path.home() / ".config/systemd/user"
os.umask(0o077)


class SetupError(Exception):
    pass


def need(ok, message):
    if not ok:
        raise SetupError(message)


def label(value):
    return "".join(c for c in value if not unicodedata.category(c).startswith("C"))[
        :100
    ]


def atomic(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data.encode())
            f.flush()
            os.fsync(f.fileno())
            temp.chmod(mode)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def dump_toml(sections):
    return "".join(
        f"[{section}]\n"
        + "".join(
            f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in fields.items()
        )
        for section, fields in sections.items()
    )


def choose(title, options):
    need(options, "没有可用选项。")
    print(title)
    for i, item in enumerate(options, 1):
        print(f"  {i}. {label(item)}")
    while True:
        reply = input("输入序号，或 q 退出 › ").strip()
        if reply.lower() == "q":
            raise KeyboardInterrupt
        if reply.isascii() and reply.isdigit() and 1 <= int(reply) <= len(options):
            return int(reply) - 1
        print(f"请选择 1 至 {len(options)}。")


def yes(question, default=False):
    while True:
        s = input(question + (" [Y/n] " if default else " [y/N] ")).strip().lower()
        if not s:
            return default
        if s in ("yes", "y", "是"):
            return True
        if s in ("no", "n", "否"):
            return False
        if s == "q":
            raise KeyboardInterrupt


def configured():
    result = []
    for f in sorted(STATE.glob("*/config.toml")):
        if not f.is_file():
            continue
        try:
            with f.open("rb") as stream:
                cfg = tomllib.load(stream)
            result.append((f.parent, cfg["orca"], cfg["feishu"]["app_id"]))
        except (KeyError, ValueError, OSError):
            raise SetupError(f"已有配置无法读取，请检查 {f}。") from None
    return result


def local_cli():
    need(
        shutil.which(special.CLI), "找不到 orca-ide。请在运行 Orca 的主机和账号下重试。"
    )
    try:
        bots = special.rpc("bot", "list")["bots"]
    except (ValueError, KeyError, subprocess.SubprocessError, OSError):
        raise SetupError("无法读取 Orca 助手。请检查本机 Orca 是否已运行。") from None
    return [b for b in bots if not b.get("paused")]


def home_for(bot):
    try:
        chats = special.rpc("bot", "chats", "--bot", bot["name"])["chats"]
    except (ValueError, KeyError, subprocess.SubprocessError, OSError):
        raise SetupError("无法读取主会话，请检查 Orca。") from None
    homes = [c["id"] for c in chats if c.get("home") and not c.get("closed")]
    need(len(homes) == 1, "没有找到唯一的主会话。请先在 Orca 打开该助手的 Home Chat。")
    try:
        with contextlib.closing(visible.view()) as db:
            visible.head(db, homes[0])
    except (OSError, LookupError, sqlite3.Error):
        raise SetupError(
            "无法读取主会话日志。请确认当前账号和 Orca 本地配置。"
        ) from None
    return homes[0]


def print_qr(lines):
    # Each module is printed by cc-connect as two solid or blank cells.
    # Pack two rows per terminal line and preserve the quiet zone.
    width = max(map(len, lines))
    rows = [s.ljust(width)[::2] for s in lines]
    if len(rows) % 2:
        rows.append(" " * len(rows[0]))
    for a, b in zip(rows[::2], rows[1::2]):
        text = "".join(
            " ▄▀█"[(2 if top == "█" else 0) + (1 if bottom == "█" else 0)]
            for top, bottom in zip(a, b)
        )
        if sys.stdout.isatty() and os.getenv("TERM") != "dumb":
            text = "\033[30;107m" + text + "\033[0m"
        print(text, flush=True)


def enroll_qr(argv, **kwargs):
    # Keep the CLI's private credential and diagnostic output off the screen.
    print("请用目标飞书账号扫码创建机器人，二维码最长有效 10 分钟。")
    logfile = kwargs["stdout"]
    lines = []
    with subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        errors="replace",
    ) as proc:
        try:
            for line in proc.stdout:
                if line.startswith("URL: https://"):
                    print(label_url(line[5:]), flush=True)
                elif len(line.rstrip("\r\n")) > 10 and set(line.rstrip("\r\n")) <= {
                    " ",
                    "█",
                }:
                    lines.append(line.rstrip("\r\n"))
                elif line.startswith("QR code saved"):
                    if lines:
                        print_qr(lines)
                    lines.clear()
                    print(
                        "二维码图片位于本机 " + str(Path("auth/qr.png").resolve()),
                        flush=True,
                    )
            print("QR process exit", proc.wait(), file=logfile)
            need(
                proc.returncode == 0,
                "扫码未完成。请重新运行 orca-feishu setup，已保存的配对可继续使用。",
            )
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
            raise


def label_url(value):
    return "".join(c for c in value.strip() if c.isprintable())


def obtain():
    directory = Path("auth").resolve()
    directory.mkdir(mode=0o700, exist_ok=True)
    f = directory / "config.toml"
    if f.exists() and pair_feishu.credentials(f):
        print("继续上次已保存的飞书配对。")
    elif (
        choose(
            "选择飞书入口",
            ["扫码新建专用机器人（推荐）", "绑定已有自建应用（需要开发者凭据）"],
        )
        == 1
    ):
        print(
            "请先停用该应用的其他接收器，并在飞书开放平台启用机器人、长连接、消息接收和卡片回调。"
        )
        app = input("飞书开放平台 → 凭证与基础信息 → App ID › ").strip()
        secret = getpass.getpass("App Secret（隐藏输入）› ").strip()
        need(re.fullmatch(r"cli_[a-zA-Z0-9_-]+", app) and secret, "应用凭据格式无效。")
        return {"app_id": app, "app_secret": secret}
    return pair_feishu.obtain(directory, runner=enroll_qr)


def connect(opts):
    try:
        token = special.post(
            "auth/v3/tenant_access_token/internal",
            {"app_id": opts["app_id"], "app_secret": opts["app_secret"]},
        )["tenant_access_token"]
        bot = special.post("bot/v3/info", None, token, "GET")["bot"]
        need(
            bot.get("activate_status") == 2,
            "飞书机器人还未启用。请检查应用发布状态后重试。",
        )
    except (OSError, KeyError, ValueError, RuntimeError):
        raise SetupError("无法验证飞书应用。请检查凭据、网络及机器人状态。") from None
    try:
        added = slash_menu.ensure(special.post, token)
        print(f"已验证 {len(slash_menu.COMMANDS)} 条原生命令，新增 {added} 条。")
    except (OSError, KeyError, ValueError, RuntimeError, TypeError):
        print("菜单权限不足或请求失败。仍可手输 /panel。所需权限：" + slash_menu.SCOPES)
    return bot


def claim(opts, bot):
    owner = opts.get("allow_from", "")
    if owner == bot["open_id"] or not re.fullmatch(r"ou_[a-zA-Z0-9_-]+", owner):
        owner = ""
    code = "/panel" if owner else "/pair " + secrets.token_hex(8)
    try:
        gw = Gateway(
            {
                "app": opts["app_id"],
                "secret": opts["app_secret"],
                "bot": bot["open_id"],
                "owner": owner,
                "pairCode": code,
            }
        )
    except (RuntimeError, OSError, ValueError, EOFError):
        raise SetupError("飞书长连接未就绪。请检查应用状态、网络及事件订阅。") from None
    try:
        print(f"请在 5 分钟内私聊「{label(bot['app_name'])}」，单独发送以下一行：")
        print("  " + code, flush=True)
        if not owner:
            print("一次性口令仅用于本人私聊，请勿转发。")
        gw.sock.settimeout(305)
        line = gw.reader.readline(8192)
        need(
            line.endswith(b"\n"),
            "未收到私聊。请检查消息事件订阅，再运行 orca-feishu setup。",
        )
        event = json.loads(line)
        need(
            event.get("app") == opts["app_id"]
            and (not owner or owner == event.get("owner"))
            and event.get("tenant")
            and re.fullmatch(r"ou_[A-Za-z0-9_-]+", event.get("owner", ""))
            and re.fullmatch(r"oc_[A-Za-z0-9_-]+", event.get("chat", ""))
            and re.fullmatch(r"om_[A-Za-z0-9_-]+", event.get("msg", "")),
            "无法核对本人和原私聊，已停止。",
        )
        return event
    finally:
        gw.close()


def enable_controls():
    if Path("answer.link").exists():
        if not Path("runtime.enabled").exists() and yes(
            "检测到已有本机配对，启用原生操作？"
        ):
            Path("runtime.enabled").touch(mode=0o600)
        print("已保留本机 Orca 配对。")
        return
    node = shutil.which("node")
    if not node or not (ROOT / "native/orca-api.cjs").exists():
        print(
            "未检测到 Node.js 22.16+ 或原生客户端，先使用基础模式。可稍后用 orca-feishu controls 开通。"
        )
        return
    ver = subprocess.check_output(
        [node, "-p", "process.versions.node"], text=True
    ).split(".")
    if tuple(map(int, ver[:2])) < (22, 16):
        print("升级至 Node.js 22.16+ 后可运行 orca-feishu controls。基础模式可用。")
        return
    print("可选：原生答题、图片、审批和停止需要授予本机客户端 Orca 工作区权限。")
    if not yes("已确认 Orca 仅监听本机回环、没有其他待用配对邀请，并同意授权？"):
        return
    p = subprocess.run(
        [
            str(special.CLI),
            "pair",
            "--environment",
            "local",
            "--address",
            "127.0.0.1",
            "--json",
        ],
        capture_output=True,
        timeout=35,
        check=False,
    )
    need(p.returncode == 0, "未能获取本机 Orca 配对，请检查服务。")
    result = subprocess.run(
        [node, str(ROOT / "native/client.cjs"), "pair"],
        input=p.stdout,
        capture_output=True,
        timeout=35,
        check=False,
    )
    need(
        result.returncode == 0 and json.loads(result.stdout).get("ok"),
        "Orca 配对未获确认。请核对本机设备列表。",
    )
    Path("runtime.enabled").touch(mode=0o600)
    print("已启用原生操作。")


def unit(d):
    need(
        re.fullmatch(r"bot-[a-f0-9]{16}", d.name),
        "该实例由手动配置管理，请使用原服务。",
    )
    return "orca-feishu-" + d.name + ".service"


def manager_ready():
    return bool(
        shutil.which("systemctl")
        and subprocess.run(
            ["systemctl", "--user", "show-environment"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        ).returncode
        == 0
    )


def service(action, d, check=True):
    name = unit(d)
    r = subprocess.run(
        ["systemctl", "--user", *action.split(), name],
        capture_output=True,
        timeout=30,
        check=False,
    )
    if check:
        need(
            r.returncode == 0,
            "用户服务操作失败，请检查 systemctl --user status " + name,
        )
    return r.returncode == 0


def service_config(d):
    def quote(x):
        s = str(x)
        need(not any(c in s for c in "\r\n\0"), "安装路径无效。")
        return (
            '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'
        )

    python = quote(sys.executable)
    src = quote(ROOT / "cc_relay.py")
    cli_path = shutil.which(special.CLI) or str(special.CLI)
    search = os.pathsep.join(
        dict.fromkeys(
            [str(Path(p).parent) for p in [shutil.which("node"), cli_path] if p]
            + ["/usr/local/bin", "/usr/bin", "/bin"]
        )
    )
    return f"""[Unit]
Description=Orca Feishu
After=network-online.target
StartLimitIntervalSec=240
StartLimitBurst=6

[Service]
Type=simple
WorkingDirectory={str(d).replace("%", "%%")}
Environment={quote("ORCA_CLI_COMMAND=" + cli_path)}
Environment={quote("PATH=" + search)}
ExecStart={python} -Bu {src}
UMask=0077
NoNewPrivileges=yes
Restart=on-failure
RestartSec=10
StandardOutput=append:{str(d).replace("%", "%%")}/data/service.log
StandardError=inherit

[Install]
WantedBy=default.target
"""


def start(d, foreground=False):
    cmd = [sys.executable, "-Bu", str(ROOT / "cc_relay.py")]
    checked = subprocess.run(
        [*cmd, "--check"], cwd=d, capture_output=True, timeout=85, check=False
    )
    need(
        checked.returncode == 0,
        "本地检查失败。确认 Orca 已运行、主会话未改变且没有重复启动。",
    )
    if foreground or not manager_ready():
        print("正在前台启动。保持终端打开，按 Ctrl+C 退出。", flush=True)
        os.chdir(d)
        os.execv(sys.executable, cmd)
    UNITS.mkdir(mode=0o700, parents=True, exist_ok=True)
    atomic(UNITS / unit(d), service_config(d))
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, timeout=20)
    log = d / "data/service.log"
    pos = log.stat().st_size if log.exists() else 0
    service("enable --now", d)
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        if log.exists():
            with log.open("rb") as stream:
                stream.seek(pos)
                if b"cc-connect gateway started" in stream.read() and service(
                    "is-active", d, False
                ):
                    print("✓ 飞书长连接就绪，用户服务已启动。")
                    return
        time.sleep(0.5)
    raise SetupError(f"未能确认连接。已保留配置，请查看 {log}。")


def bind(d, bot, home, opts, remote, event):
    need(home_for(bot) == home, "主会话在配对中发生变化。请重新运行 setup 核对。")
    folder = d / "received"
    folder.mkdir(mode=0o700, exist_ok=True)
    cfg = {
        "feishu": {
            "app_id": opts["app_id"],
            "app_secret": opts["app_secret"],
            "owner_open_id": event["owner"],
            "tenant": event["tenant"],
            "owner_chat": event["chat"],
        },
        "orca": {
            "label": bot["name"],
            "bot": bot["id"],
            "home": home,
            "attachment_dir": str(folder),
        },
    }
    inbox = d / "data/inbox"
    inbox.mkdir(mode=0o700, parents=True, exist_ok=True)
    need(not (d / "config.toml").exists(), "已有配对，未覆盖。")
    # Only preserve an authenticated request to open the local panel. No
    # enrollment code, free-form text or chat history is ever forwarded.
    action = dict(event, type="im", text="/panel", id=event["msg"])
    key = special.data_key("im|" + event["msg"])
    atomic(d / "config.toml", dump_toml(cfg))
    atomic(inbox / (key + ".json"), special.encode(action))
    print(
        f"✓ 已绑定「{label(remote['app_name'])}」与「{label(bot['name'])}」的主会话。"
    )


def provision(d):
    (d / "bin").mkdir(mode=0o700, exist_ok=True)
    for name in ("cc-feishu-gateway", "cc-connect"):
        target = ROOT / "bin" / name
        need(
            target.is_file() and os.access(target, os.X_OK),
            "未找到预编译组件，请通过安装命令安装正式发布包。",
        )
        link = d / "bin" / name
        temp = link.with_name("." + name + "-" + secrets.token_hex(5))
        temp.symlink_to(target)
        temp.replace(link)


def setup(foreground):
    print("1/4  选择本机 Orca 助手")
    bots = local_cli()
    need(bots, "请先在 Orca 新建或恢复一个助手，并打开它的主会话。")
    installed = configured()
    taken = {c["bot"] for _, c, _ in installed}
    choices = [b for b in bots if b["id"] not in taken]
    if not choices:
        print(
            "全部助手已有配置。用 orca-feishu status 查看状态，或 orca-feishu start 启动。"
        )
        return
    bot = choices[
        choose(
            "以下助手尚未配对",
            [b["name"] + "  ·  " + b.get("agent", "") for b in choices],
        )
    ]
    need(
        sum(x["name"] == bot["name"] for x in bots) == 1,
        "同名助手无法区分，请先在 Orca 中改名。",
    )
    home = home_for(bot)
    d = STATE / ("bot-" + hashlib.sha256(bot["id"].encode()).hexdigest()[:16])
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    need(
        not d.is_symlink()
        and d.stat().st_uid == os.getuid()
        and not d.stat().st_mode & 0o077,
        "实例目录必须仅当前用户可读写。",
    )
    with contextlib.chdir(d):
        provision(d)
        print("2/4  配对飞书")
        opts = obtain()
        need(
            not any(other == opts["app_id"] for _, _, other in installed),
            "这个飞书应用已用于其他助手。",
        )
        remote = connect(opts)
        print("3/4  确认飞书私聊")
        event = claim(opts, remote)
        bind(d, bot, home, opts, remote, event)
        print("4/4  启动服务")
        try:
            enable_controls()
        except (SetupError, OSError, ValueError, subprocess.SubprocessError):
            print("原生操作未能启用，先启动基础服务。稍后可运行 orca-feishu controls。")
        start(d, foreground)
    print("现在回到飞书查看面板。发送 /connect 开始跟随，/detach 暂停。")


def select_instance(argument):
    entries = [x for x in configured() if re.fullmatch("bot-[a-f0-9]{16}", x[0].name)]
    need(entries, "尚无向导管理的助手，运行 orca-feishu setup。")
    if argument:
        entries = [x for x in entries if x[1]["label"] == argument]
        need(len(entries) == 1, "请使用 status 中的完整助手名称。")
    i = choose("选择助手", [x[1]["label"] for x in entries]) if len(entries) > 1 else 0
    return entries[i][0]


def main():
    if sys.argv[1:2] == ["review"]:
        import review

        return review.main(sys.argv[2:])
    parser = argparse.ArgumentParser(
        prog="orca-feishu",
        description="将本机 Orca 助手接入飞书。评审接力见 orca-feishu review --help",
    )
    parser.add_argument(
        "action",
        choices=[
            "setup",
            "status",
            "doctor",
            "start",
            "stop",
            "restart",
            "controls",
            "menu",
        ],
        default="setup",
        nargs="?",
    )
    parser.add_argument("bot", nargs="?", help="助手名称，省略时提供选择菜单")
    parser.add_argument(
        "--foreground", action="store_true", help="不注册用户服务，直接运行"
    )
    parser.add_argument(
        "--version",
        action="version",
        version=(ROOT / "VERSION").read_text().strip()
        if (ROOT / "VERSION").is_file()
        else "development",
    )
    args = parser.parse_args()
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.action == "doctor":
        print("Orca 可用，活跃助手", len(local_cli()), "个")
        print(
            "飞书网关",
            subprocess.check_output(
                [ROOT / "bin/cc-feishu-gateway", "--version"], text=True
            ).strip(),
        )
        print("常驻方式", "systemd 用户服务" if manager_ready() else "前台")
        print(
            "Node.js",
            subprocess.check_output(["node", "--version"], text=True).strip()
            if shutil.which("node")
            else "未安装，基础模式可用",
        )
        return
    if args.action == "status":
        entries = configured()
        if not entries:
            print("尚无向导管理的实例，运行 orca-feishu setup。")
        for d, o, _ in entries:
            managed = bool(re.fullmatch("bot-[a-f0-9]{16}", d.name))
            state = "手动管理"
            if managed:
                state = (
                    "后台运行"
                    if manager_ready() and service("is-active", d, False)
                    else "未在后台运行"
                )
            print(f"{label(o['label'])}  ·  {state}")
        return
    with (STATE / ".setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "setup":
            setup(args.foreground)
            return
        d = select_instance(args.bot)
        with contextlib.chdir(d):
            if args.action == "menu":
                import provision_menu

                running = manager_ready() and service("is-active", d, False)
                if running:
                    service("stop", d)
                try:
                    provision_menu.configure()
                finally:
                    if running:
                        service("start", d)
                return
            if args.action == "controls":
                enable_controls()
                return
            if args.action in ("restart", "stop"):
                service("stop", d)
                if args.action == "stop":
                    print("已停止，配对保留。")
                    return
            if manager_ready() and service("is-active", d, False):
                print("服务已在运行。")
                return
            provision(d)
            start(d, args.foreground)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\n已退出。可用 orca-feishu setup 继续，已有配对会保留。")
    except SetupError as err:
        sys.exit(str(err))
    except BlockingIOError:
        sys.exit("另一个配对向导正在运行，请先完成该窗口。")
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        RuntimeError,
        sqlite3.Error,
        TypeError,
    ) as exc:
        sys.exit(
            f"此步骤未完成（{type(exc).__name__}）。请检查网络、Orca 服务和本机配置。已保存的凭据保留在本机。"
        )
