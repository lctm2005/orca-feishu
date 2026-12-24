# Orca Feishu

**English** · [简体中文](README.zh-CN.md)

[![Tests](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Start a task in Orca Desktop and pick it up in Feishu on your phone.** Each Orca Bot has its own Feishu bot. Ask a follow-up, check progress or answer a question, then return to the same task on your computer.

[Quick start](#quick-start) · [Mobile demo](#pick-up-where-you-left-off) · [Review handoff](#review-thread-handoff) · [Deployment](#deployment) · [Commands](#commands)

![Orca Desktop and Feishu on a phone show the same item, #42. Start the investigation on the laptop and submit your answer on the phone.](docs/desktop-mobile.svg)

Ask `Orders` why one payment created two orders. Send `/connect` to **Order Desk**, its paired Feishu bot, to get the reply on your phone. Choose “Reuse existing order” on your phone and submit. Back at your desk, the answer is on **item #42**.

## Quick start

Open the bot’s Home Chat in Orca. On the **Linux host running Orca**, use the same OS account to run the installer. You can use a Mac as your desktop client. The installer supports Linux x86-64 and ARM64 only.

```sh
npx orca-feishu@latest
```

You need Node.js 18+ with npx, Python 3.11+, tar and sha256sum. Enter `y` if npm prompts you. The package includes the [cc-connect](https://github.com/chenhg5/cc-connect) components. No sudo or compilation required.

1. **Pick a bot.** In the Chinese setup wizard, choose your bot by number. The wizard finds its Home Chat.
2. **Pair it with Feishu.** Choose **扫码新建专用机器人**. Check your Feishu organization and scan the QR code. Open the bot named in the terminal and send `/panel` in a DM. If the wizard gives you a one-time command, send that instead. Keep it private.
3. **Start and verify.** Choose whether to enable native controls. When the panel appears, send `/connect`. Look for **已连接** and the name of your bot. New Home Chat replies will appear in this DM.

> [!IMPORTANT]
> **Start with `/panel` to browse safely.** Ordinary messages can start work with the bot’s permissions. While sync is on, your DM can include replies to tasks started elsewhere. [See what the service reads and stores](SECURITY.md).

[Other installation methods](#installation-and-maintenance) · [Upgrade](#upgrade-an-existing-installation) · [Troubleshooting](docs/architecture.md#diagnostics)

## Pick up where you left off

Open the DM for the bot you want. The **1:1 pairing** happens during setup. Sending `/connect` turns on sync without creating a session or switching bots.

![Feishu DM demo. Send /connect, expand progress, compare options, submit an answer to item 42 and see the receipt.](docs/demo.svg)

*18-second demo with sample data and English captions. The wizard and Feishu controls are in Chinese.*

| What you need | What to do in Feishu |
| --- | --- |
| Confirm the cause of the duplicate order | Reply “Add a regression test first.” The bot continues in the same Home Chat with the earlier logs and discussion. |
| See which subtask is still running | Tap the count on the progress card to see items, elapsed time and progress notes. With [live controls](docs/runtime.md), you can also stop an eligible subtask. |
| Answer a blocking question | Send `/needs`, open the item and compare the options. A star marks the recommendation. Nothing is preselected. [Pair the client](docs/native-answers.md) to submit and check the receipt. |
| Follow a second project | Run `orca-feishu setup` on the host to pair another bot. Each bot gets a separate DM. |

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

**Only the Orca host needs to stay online.** Orca Desktop connects directly to Orca. Your phone reaches the same bot through Feishu. Orca Feishu runs alongside Orca and connects out to Feishu, so you don’t need a public inbound port.

![Orca Desktop connects directly to Orca. The Feishu gateway uses cc-connect to reach the same Home Chat. Review handoff reads threads separately with lark-cli.](docs/deployment.svg)

The bundled [cc-connect](https://github.com/chenhg5/cc-connect) CLI creates the bot by QR code. The [gateway](docs/cc-gateway.md) uses its Feishu adapter to exchange messages and cards. Orca Feishu verifies the pairing and routes each action. Orca owns the session and runs the tasks. Optional review handoff uses `lark-cli` to check registered threads separately.

### Where a message goes

“Add a test first” goes to the bot’s Home Chat. A choice on a card stays in the form until you explicitly submit it to the original item.

![The panel updates a card, a follow-up continues Home Chat, and a confirmed answer goes to the original item.](docs/message-flow.svg)

### What stays running

| Action | What happens |
| --- | --- |
| Close Orca Desktop | Your phone keeps receiving replies while the Linux host runs Orca and the gateway. If your laptop is the host, putting it to sleep interrupts sync. |
| Send `/detach` | DM sync pauses. Tasks, device permissions and the review timer stay active. Resuming sync skips replies from the pause. |
| Restart Orca Feishu | The pairing stays in place. Sync resumes from the last delivered reply if the journal is intact. If it resets or rolls back, sync pauses until you check the session. |

[Components and data flow](docs/architecture.md) · [Configuration and logs](docs/architecture.md#configuration-and-logs) · [Source map](docs/architecture.md#source-map)

## Commands

The [floating menu](docs/floating-menu.md) lets the owner open pending items and send DM messages to a verified worker session. Tap **↩ Home** or send `/home` to return. Group requests keep using Home Chat.

Type `/` in a DM to open the menu. Your first ordinary message also starts sync. After pausing, reconnect and resend anything you want the bot to receive. The last four commands require [live controls](docs/runtime.md).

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

## Installation and maintenance

Use `~/.local/bin/orca-feishu` if the command is outside your PATH. The wizard uses a systemd user service when available. In foreground mode, leave the terminal open.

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

## Optional features

The release includes the native client. Native answers, approvals and images require Node.js 22.16+ and local Orca workspace access. Start in basic mode or run `orca-feishu controls` later. Group routing is off by default.

- [Native answers](docs/native-answers.md) and [live controls](docs/runtime.md)
- [Internal groups and thread routing](docs/groups.md)
- [Review handoff](docs/review.md) and [version compatibility](#review-handoff-compatibility)
- [Attachments, quotations and advanced deployment](docs/cc-gateway.md)

## Project

Thanks to chenhg5 and the [cc-connect](https://github.com/chenhg5/cc-connect) community for the adapter and QR setup tools.

Orca Feishu is an experimental, independent community project unaffiliated with Orca or Feishu.

[Architecture](docs/architecture.md) · [Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
