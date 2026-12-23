# Orca Feishu

**English** · [简体中文](README.zh-CN.md)

[![Tests](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Give each Orca Bot its own Feishu bot.** Message the bot you want to work with to continue its Home Chat, check subtasks or answer questions. Review handoff can also catch feedback that arrives the next day.

[Quick start](#quick-start) · [Deployment](#deployment) · [Commands](#commands) · [Optional features](#optional-features) · [Troubleshooting](docs/architecture.md#diagnostics) · [Changelog](CHANGELOG.md)

## One Feishu chat per Orca Bot

During setup, pair the Feishu bot **Order Desk** with the Orca Bot `Orders` **1:1**. A DM to Order Desk goes straight to the Home Chat of `Orders`. No need to pick a bot or paste a session ID each time.

Ask `Orders` to investigate duplicate orders on your desktop. Send `/connect` to Order Desk to receive new replies on your phone. When the cause turns up, reply “Add a regression test first.” The same bot continues the investigation.

![Feishu DM example. Orca reproduces duplicate orders on retry. You ask for a regression test in the same chat.](docs/home-chat.svg) ![Item card example. Choose to return the existing order, submit to item 42 and check the receipt.](docs/item-card.svg)

- **Check progress** with `/panel`. Browsing the panel never starts a task.
- **Make a decision** with `/needs`. Preview your answer, or [pair a client](docs/native-answers.md) to submit it to the original item and check the receipt.
- With [live controls](docs/runtime.md), tap the **item or activity count** on a progress card to see open items, subtasks, elapsed time and progress notes. You can stop an eligible subtask individually.

## Review thread handoff

On Monday, the developer chat assigned by `Orders` posts the fix for review in a Feishu group. On Tuesday, someone asks, “What if two retries arrive at the same time?” **You don’t have to find yesterday’s chat and forward the question.**

![Example review thread. A fix is submitted on Monday. A reviewer asks about concurrent retries on Tuesday.](docs/review-handoff.svg) ![While the task is active, the developer chat gets the reminder once idle. Afterward, the bot that assigned the task gets it in Home Chat.](docs/review-routing.svg)

If the task is still active, the **original developer chat** gets a reminder when idle. Once the task ends, the reminder goes to **the Home Chat of `Orders`**.

Handoff tracks each registered thread for 14 days from submission. It sends reminders without approving or merging code. [Enable review handoff](docs/review.md#setup)

### Review handoff compatibility

| Orca Feishu version | Claude Code | Codex |
| --- | --- | --- |
| Released v0.2.0 | Supported | Unsupported |
| Current source (unreleased) | Supported | Supported |

This table covers **review thread registration** only. DM sync is independent. Home Chat must assign the work directly to a local developer chat. Its Orca journal must contain a complete submission receipt. A standalone terminal command or an MR link alone cannot register a thread.

We checked the Orca 1.4.305 journal formats for Claude Code (`Bash`) and Codex (`shell`). [Preview registration from source](docs/review.md#verify-registration)

## Deployment

**Install Orca Feishu on the host that runs Orca.** All you need on your phone or computer is Feishu. The host connects out to Feishu, so you don’t need a public inbound port or a relay.

![A Linux host runs Orca and Orca Feishu together. The gateway exchanges private messages over WebSocket. An optional job reads registered review threads through lark-cli.](docs/deployment.svg)

The installer uses the bundled [cc-connect](https://github.com/chenhg5/cc-connect) CLI for QR setup. At runtime, the [gateway](docs/cc-gateway.md) uses its Feishu adapter for messages and cards.

Review handoff is off by default and checks threads independently when enabled. Sending `/detach` in a DM leaves review reminders running. [Explore the data flow](docs/architecture.md)

## Quick start

> [!IMPORTANT]
> **Ordinary messages can start work with the bot’s permissions.** Use `/panel` to explore without starting a turn. While connected, your DM can receive any new visible reply in the Home Chat, including replies to tasks started elsewhere. Review [what the service reads and stores](SECURITY.md) before connecting.

**The installer supports Linux hosts only (x86-64 or ARM64).** You can use Feishu on a Mac. If Orca runs only on macOS, [v0.2.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.2.0) has no macOS build. Both `npx` and the shell installer exit on macOS.

Open your assistant’s Home Chat in Orca first. Run the command below on that host as the same OS user. You need Node.js 18+ with npx, Python 3.11+, tar and sha256sum.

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
| Pair another Orca Bot with its own Feishu bot or resume setup | `orca-feishu setup` |
| List configured assistants | `orca-feishu status` |
| Check the host | `orca-feishu doctor` |
| Stop without unpairing | `orca-feishu stop` |
| Restart the service | `orca-feishu restart` |
| Enable native answers, approvals and images later | `orca-feishu controls` |

**Already have a dedicated app?** Choose the existing-app option at step 2. This advanced route needs application credentials. Stop its other receivers first and verify that the app is published with message and card subscriptions. A private message identifies the owner, tenant and chat.

**Upgrading a manual installation?** Keep your existing instance and follow the [migration guide](docs/cc-gateway.md). Avoid running a second receiver with the same credentials. [Manual source installation](docs/manual.md) remains available.

## Commands

Type `/` in a DM to open the menu. The last four commands require [live controls](docs/runtime.md).

| DM command | Result |
| --- | --- |
| `/panel` | Open the panel without starting work or changing sync. |
| `/help` | Show command help. |
| `/needs` | List items awaiting your input. |
| `/active` | List active items. |
| `/closed 2` | Show page 2 of closed items. Omit the number for page 1. |
| `/item 42` | Open item 42. Answers are previews until you pair a client. |
| `/plans` | Check automations and their run history. |
| `/ideas` | Browse suggestions from Orca. |
| `/connect` | Start or resume sync for the paired Home Chat without changing the binding. |
| `/detach` | Pause DM sync. Running tasks continue. |
| `/status` | Show a summary. Live controls add task details and pending approvals. |
| `/stop` | Choose the current turn or a subtask to stop. |
| `/queue` | View queued messages. |
| `/cancel` | Choose an eligible queued message to withdraw. |
| `/steer Add tests first` | Send an instruction to the active turn while sync is on. |

<details>
<summary>Missing commands in the menu?</summary>

On the first verified binding, the receiver adds missing menu entries and preserves existing names and descriptions. Menu registration requires `application:app_slash_command:read` and `application:app_slash_command:write`. You can still type full commands without these permissions.

</details>

Your first ordinary message also starts forwarding and goes to Home Chat. After `/detach`, the receiver rejects ordinary messages. Send `/connect` before trying again. Forwarding resumes at the current position without replaying missed replies. **Detaching does not stop running tasks or revoke access.**

## Optional features

The release includes the native client. Native answers, approvals and images require Node.js 22.16+ and local Orca workspace access. Start in basic mode or run `orca-feishu controls` later. Group routing is off by default.

- [Native answers](docs/native-answers.md) and [live controls](docs/runtime.md)
- [Internal groups and thread routing](docs/groups.md)
- [Review handoff](docs/review.md) and [version compatibility](#review-handoff-compatibility)
- [Attachments, quotations and advanced deployment](docs/cc-gateway.md)

## Project

Each instance binds one Feishu app to one owner, one Orca Bot and one Home Chat.

> **Orca Feishu depends on [cc-connect](https://github.com/chenhg5/cc-connect). The required components are bundled, so no separate installation is needed.**
>
> The wizard uses the cc-connect CLI to create a bot by QR code. Our [gateway](docs/cc-gateway.md) builds on the cc-connect Feishu adapter to handle the WebSocket connection, messages, cards and attachments. Orca Feishu handles Home Chat sync, panels, answers and approvals. Orca manages sessions and runs tasks.
>
> Thanks to chenhg5 and the cc-connect community for their open-source work.

Orca Feishu is an experimental, independent community project unaffiliated with Orca or Feishu.

[Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
