# Orca Feishu

**English** · [简体中文](README.zh-CN.md)

[![Tests](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Pick up your Orca session in Feishu.** Check progress, send a follow-up or answer a blocking question from your phone. If review feedback arrives the next day, Orca Feishu can route a reminder to the right chat.

[Quick start](#quick-start) · [Commands](#commands) · [Optional features](#optional-features) · [Troubleshooting](docs/architecture.md#diagnostics) · [Changelog](CHANGELOG.md)

## Continue a desktop task from your phone

You ask Orca why one payment created two orders, then head out. Send `/connect` in a private Feishu chat to get new replies from Home Chat. When Orca finds the cause, reply “Add a regression test first.” Your message goes back to **the same session**, with the logs and investigation already in context.

![Feishu DM example. Orca reproduces duplicate orders on retry. You ask for a regression test in the same chat.](docs/home-chat.svg) ![Item card example. Choose to return the existing order, submit to item 42 and check the receipt.](docs/item-card.svg)

- **Check progress** with `/panel`. Browsing the panel never starts a task.
- **Make a decision** with `/needs`. Preview your answer, or [pair a client](docs/native-answers.md) to submit it to the original item and check the receipt.
- **Intervene** with [live controls](docs/runtime.md) to approve a single tool call or stop a task.

## Who gets a review comment the next day?

On Monday, your bot assigns the fix to a developer chat, which posts it for review in a Feishu group. On Tuesday, a reviewer asks, “What if two retries arrive at the same time?” The developer task may already be over.

![Example review thread. A fix is submitted on Monday. A reviewer asks about concurrent retries on Tuesday.](docs/review-handoff.svg) ![Review handoff. An active dispatch waits for the developer chat to be idle. Once the dispatch ends, the coordinating bot’s Home Chat gets the reminder.](docs/review-routing.svg)

[Review handoff](#review-thread-handoff) saves you from tracking down the old session and forwarding the comment. While the dispatch is active, it waits for the **original developer chat** to become idle before sending a reminder. Once the dispatch ends, the reminder goes to the **coordinating bot’s Home Chat**.

This opt-in feature follows each registered thread for **14 days** from the first submission. The reminder asks for a read-only check and includes only the thread ID, original chat ID and change count. Group text stays out of the prompt. The service never approves or merges code.

## Quick start

> [!IMPORTANT]
> **Ordinary messages can start work with the bot’s permissions.** Use `/panel` to explore without starting a turn. While connected, your DM can receive any new visible reply in the Home Chat, including replies to tasks started elsewhere. Review [what the service reads and stores](SECURITY.md) before connecting.

**Run this on the Linux host running Orca, as the same OS user.** Open your assistant’s Home Chat in Orca first. The installer supports x86-64 and ARM64 and needs Node.js 18+ with npx, Python 3.11+, tar and sha256sum.

```sh
npx orca-feishu@latest
```

If npm prompts you to install the package, enter `y`. The installer verifies the archive for your CPU, installs under your account and opens a Chinese setup wizard. The npm package includes both Linux builds. No sudo, compilation or separate GitHub download is required.

1. **Pick an assistant** by number. The wizard discovers its Home Chat.
2. **Scan the QR code** with the Feishu account that should receive replies. Check your organization before scanning.
3. **Confirm the private chat.** Open the bot named in your terminal and send `/panel`. If a one-time command appears, send that line instead. Keep it out of groups.
4. **Start the service.** Choose whether to enable native controls. The wizard saves the binding and starts the service. Once the panel arrives, send `/connect` to follow the Home Chat.

If `orca-feishu` is outside PATH, use `~/.local/bin/orca-feishu`. The wizard uses a systemd user service when available. In foreground mode, leave the terminal open.

<details>
<summary>No npx? Install with curl</summary>

The script downloads the [release archive](https://github.com/lctm2005/orca-feishu/releases/latest) for your CPU from GitHub, verifies it and opens the same wizard. Basic mode works without Node.js.

```sh
curl -fsSL https://github.com/lctm2005/orca-feishu/releases/latest/download/install.sh | bash
```

</details>

<details>
<summary>No npm or GitHub access on the Orca host? Install offline</summary>

From a machine with GitHub access, download `install.sh`, `SHA256SUMS` and one archive from the [same release](https://github.com/lctm2005/orca-feishu/releases/latest). Run `uname -m` on your Orca host. Choose `orca-feishu-linux-amd64.tar.gz` for `x86_64` or `orca-feishu-linux-arm64.tar.gz` for `aarch64`.

Copy all three files into one directory on the Orca host. In that directory, run the command below. It verifies the local archive and starts the same wizard. Pairing and runtime still require access to Feishu.

```sh
ORCA_FEISHU_OFFLINE="$PWD" bash install.sh
```

</details>

### After installation

| Task | Terminal command |
|---|---|
| Add an assistant or resume pairing | `orca-feishu setup` |
| List configured assistants | `orca-feishu status` |
| Check the host | `orca-feishu doctor` |
| Stop or restart without unpairing | `orca-feishu stop` or `orca-feishu restart` |
| Enable native answers, approvals and images later | `orca-feishu controls` |

**Already have a dedicated app?** Choose the existing-app option at step 2. This advanced route needs application credentials. Stop its other receivers first and verify that the app is published with message and card subscriptions. A private message identifies the owner, tenant and chat.

**Upgrading a manual installation?** Keep your existing instance and follow the [migration guide](docs/cc-gateway.md). Avoid running a second receiver with the same credentials. [Manual source installation](docs/manual.md) remains available.

## Commands

Type `/` in a DM to browse 15 commands. On the first verified binding, the receiver adds missing menu entries and preserves existing names and descriptions. Menu registration requires `application:app_slash_command:read` and `application:app_slash_command:write`. You can still type full commands without these permissions.

| Send in a private chat | Result |
| --- | --- |
| `/panel` · `/help` | Open the interactive panel or command reference. Browsing leaves forwarding unchanged. |
| `/needs` · `/active` · `/closed 2` | List items awaiting your input, active items, or the second page of closed items. |
| `/item 42` | Open item 42. Answers are previews until you pair a client. |
| `/plans` · `/ideas` | Review automation runs or suggestions. |
| `/status` | View a text summary, or live task details when runtime controls are enabled. |
| `/connect` · `/detach` | Start or pause forwarding. Repeating `/connect` while connected preserves your position. |

Your first ordinary message also starts forwarding and goes to Home Chat. After `/detach`, the receiver rejects ordinary messages. Send `/connect` before trying again. Forwarding resumes at the current position without replaying missed replies. **Detaching does not stop running tasks or revoke access.**

## Optional features

The release includes the native client. Native answers, approvals and images require Node.js 22.16+ and local Orca workspace access. Start in basic mode or run `orca-feishu controls` later. Group routing is off by default.

- [Native answers](docs/native-answers.md) and [live controls](docs/runtime.md)
- [Internal groups and thread routing](docs/groups.md)
- [Review thread handoff](#review-thread-handoff)
- [Attachments, quotations and advanced deployment](docs/cc-gateway.md)

### Review thread handoff

Handoff supports local Claude chats dispatched directly by Home Chat. You need an authenticated `lark-cli` profile and zstd. Follow the [setup guide](docs/review.md) to configure the group, sending app and reviewers. Preview the matches and verify ownership before initializing the service and enabling its timer.

Run `npx orca-feishu@0.2.0 --no-setup` to upgrade local files without restarting services. Timer templates are bundled under `~/.local/share/orca-feishu-cli/current/docs/`.

The timer polls through `lark-cli` in read-only mode without opening another WebSocket. The DM command `/detach` leaves this timer running.

```sh
orca-feishu review preview --config "$HOME/.local/state/orca-feishu/review-example/review.toml"
```

## Project

Orca Feishu runs on your Orca host and connects to Feishu over an outbound WebSocket. Each instance binds one Feishu app to one owner, one bot, and one Home Chat. Only the host needs to stay online. No public inbound port or relay is required.

> **Orca Feishu depends on [cc-connect](https://github.com/chenhg5/cc-connect). The required components are bundled, so no separate installation is needed.**
>
> The wizard uses the cc-connect CLI to create a bot by QR code. Our [gateway](docs/cc-gateway.md) builds on the cc-connect Feishu adapter to handle the WebSocket connection, messages, cards and attachments. Orca Feishu handles Home Chat sync, panels, answers and approvals. Orca manages sessions and runs tasks.
>
> Thanks to chenhg5 and the cc-connect community for their open-source work.

Orca Feishu is an experimental, independent community project unaffiliated with Orca or Feishu.

[Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
