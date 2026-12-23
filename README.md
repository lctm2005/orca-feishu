# Orca Feishu

**English** · [简体中文](README.zh-CN.md)

[![Tests](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Keep working with your Orca Bots from Feishu.** Each bot gets its own private chat. Follow a task from your phone, answer a question that’s holding it up, or let Orca Feishu route late review feedback to the right session.

[Quick start](#quick-start) · [Deployment](#deployment) · [Commands](#commands) · [Optional features](#optional-features) · [Troubleshooting](docs/architecture.md#diagnostics) · [Changelog](CHANGELOG.md)

## Pick up where you left off

You ask the `Orders` bot on your desktop why one payment created two orders. Then you head out.

During setup, you paired `Orders` with **Order Desk** in Feishu. Send `/connect` to Order Desk and new replies from the bot’s Home Chat will reach your phone. When the bot finds the cause, reply “Add a regression test first.” The investigation continues in the same session, with the logs and earlier decisions still in context.

![Feishu DM demo. Send /connect, expand progress, compare options, submit an answer to item 42 and see the receipt.](docs/demo.svg)

*This 18-second demo uses sample data and English captions. The setup wizard and Feishu controls are in Chinese.*

- **Check progress.** Send `/panel` to browse items without starting a task. With [live controls](docs/runtime.md), tap the count on a progress card to see open items, active subtasks and elapsed time.
- **Answer a question.** Send `/needs` to see what’s waiting on you. Compare the options, choose an answer and check the receipt. You can preview answers before [pairing the client](docs/native-answers.md).
- **Stop a subtask.** With live controls enabled, tap the stop button next to the task you want to end. Other tasks can keep running.

## Review thread handoff

A day after you post the fix, a reviewer asks what happens when two retries arrive at once. [Review handoff](docs/review.md#setup) watches registered Feishu threads for 14 days. If the task is still open, the original developer chat gets the reminder when it’s idle. Once the task ends, the reminder goes to the bot that assigned it.

![Example review thread. A fix is submitted on Monday. A reviewer asks about concurrent retries on Tuesday.](docs/review-handoff.svg) ![While the task is active, the developer chat gets the reminder once idle. Afterward, the bot that assigned the task gets it in Home Chat.](docs/review-routing.svg)

### Review handoff compatibility

| Orca Feishu version | Claude Code | Codex |
| --- | --- | --- |
| v0.3.0 | Supported | Supported |
| v0.2.0 | Supported | Unsupported |

This applies to review registration only. The developer chat must run on the same host, receive the task directly from Home Chat and record a complete submission receipt. [Check your setup](docs/review.md#verify-registration) after upgrading Orca.

## Deployment

**Install Orca Feishu on the Linux host running Orca.** The host makes an outbound connection to Feishu. You don’t need a public inbound port or a relay. As long as the host stays online, you can use Feishu from your phone or computer.

![A Linux host runs Orca and Orca Feishu together. The gateway exchanges private messages over WebSocket. An optional job reads registered review threads through lark-cli.](docs/deployment.svg)

The installer uses the bundled [cc-connect](https://github.com/chenhg5/cc-connect) CLI for QR setup. At runtime, the [gateway](docs/cc-gateway.md) uses its Feishu adapter for messages and cards.

Review handoff is off by default and checks threads independently when enabled. Sending `/detach` in a DM leaves review reminders running. [Explore the data flow](docs/architecture.md)

## Quick start

> [!IMPORTANT]
> **Ordinary messages can start work with the bot’s permissions.** Use `/panel` to explore without starting a turn. While connected, your DM can receive any new visible reply in the Home Chat, including replies to tasks started elsewhere. Review [what the service reads and stores](SECURITY.md) before connecting.

Run the command below **on the Linux host running Orca**, using the same OS account. Open the bot’s Home Chat in Orca first.

- **Host** — Linux x86-64 or ARM64, Node.js 18+ with npx, Python 3.11+, tar and sha256sum.
- **Mac users** — You can use Feishu on macOS. If Orca itself runs on your Mac, the Linux installer won’t work there.

```sh
npx orca-feishu@latest
```

If npm asks to install the package, enter `y`. The installer verifies the archive for your CPU and opens a Chinese setup wizard. Both Linux builds are included. You won’t need sudo, a compiler or a separate GitHub download.

1. **Choose an Orca Bot** by number. The wizard finds its Home Chat.
2. **Create its Feishu bot.** Choose **扫码新建专用机器人** and scan the QR code with the Feishu account you’ll use. Check the organization before scanning.
3. **Confirm the private chat.** Open the bot named in your terminal. Send the one-time command if the wizard shows one. Otherwise send `/panel`. Keep the command private.
4. **Start following the bot.** Decide whether to enable live controls. The wizard saves the pairing and starts the service. Once the panel appears, send `/connect`.

If the command isn’t on your PATH, use `~/.local/bin/orca-feishu`. The wizard uses a systemd user service when available. In foreground mode, leave the terminal open.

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

### Upgrade an existing installation

Install the new files without reopening the wizard or restarting running bots.

```sh
npx orca-feishu@0.3.0 --no-setup
~/.local/bin/orca-feishu --version
```

For a wizard-managed service, run `orca-feishu restart` and select the bot to switch it to v0.3.0. Repeat for each bot. For a manual deployment, follow the [migration guide](docs/cc-gateway.md).

### Manage your bots

| Task | Terminal command |
|---|---|
| Pair another Orca Bot with its own Feishu bot or resume setup | `orca-feishu setup` |
| List configured assistants | `orca-feishu status` |
| Check the host | `orca-feishu doctor` |
| Stop without unpairing | `orca-feishu stop` |
| Restart the service | `orca-feishu restart` |
| Enable native answers, approvals and images later | `orca-feishu controls` |

**Already have a dedicated app?** Choose the existing-app option at step 2. This advanced route needs application credentials. Stop its other receivers first and verify that the app is published with message and card subscriptions. A private message identifies the owner, tenant and chat.

For a source checkout, see [manual installation](docs/manual.md). Run only one receiver per Feishu app.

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
| `/stop` | Choose the current run or a subtask to stop. |
| `/queue` | View queued messages. |
| `/cancel` | Withdraw a queued message if Orca allows it. |
| `/steer Add tests first` | Add instructions to the current run while sync is on. |

<details>
<summary>Missing commands in the menu?</summary>

When you first pair a bot, Orca Feishu adds any missing menu entries and keeps existing names and descriptions. Menu registration requires `application:app_slash_command:read` and `application:app_slash_command:write`. You can still type full commands without these permissions.

</details>

Your first ordinary message also starts sync and goes to Home Chat. After `/detach`, ordinary messages stay in Feishu. Send `/connect` and then resend anything you want the bot to receive. Sync resumes with new replies only. **Pausing sync leaves running tasks and permissions unchanged.**

## Optional features

The release includes the native client. Native answers, approvals and images require Node.js 22.16+ and local Orca workspace access. Start in basic mode or run `orca-feishu controls` later. Group routing is off by default.

- [Native answers](docs/native-answers.md) and [live controls](docs/runtime.md)
- [Internal groups and thread routing](docs/groups.md)
- [Review handoff](docs/review.md) and [version compatibility](#review-handoff-compatibility)
- [Attachments, quotations and advanced deployment](docs/cc-gateway.md)

## Project

Each instance binds one Feishu app to one owner, one Orca Bot and one Home Chat.

The installer includes the [cc-connect](https://github.com/chenhg5/cc-connect) components it needs. Thanks to chenhg5 and the cc-connect community for the Feishu adapter and QR setup tools.

Orca Feishu is an experimental, independent community project unaffiliated with Orca or Feishu.

[Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
