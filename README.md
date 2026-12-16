# Orca Feishu

**English** · [简体中文](README.zh-CN.md)

[![Tests](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Follow an Orca Bot’s Home Chat from a private Feishu conversation. Check which items need your input, watch a task progress, or send a follow-up to the same session you use on your desktop.

Orca Feishu runs on your Orca host and connects to Feishu over an outbound WebSocket. Each instance binds one Feishu app to one owner, one bot, and one Home Chat. Only the host needs to stay online. No public inbound port or relay is required.

[Quick start](#quick-start) · [Commands](#commands) · [Optional features](#optional-features) · [Troubleshooting](docs/architecture.md#diagnostics)

> [!IMPORTANT]
> **Ordinary messages can start work with the bot’s permissions.** Use `/panel` to explore without starting a turn. While connected, your DM can receive any new visible reply in the Home Chat, including replies to tasks started elsewhere. Review [what the service reads and stores](SECURITY.md) before connecting.

## Quick start

Use a Linux host running Orca, with Git, Python 3.11+, Node.js 22, npm, and the `orca-ide` CLI. Run the commands below as the OS user who runs Orca. This setup uses the Node.js receiver. For private file transfers or quoted images, see the [cc-connect gateway](docs/cc-gateway.md).

The adapter targets [Orca 1.4.305](https://github.com/stablyai/orca/tree/v1.4.305) and reads version-dependent local data. Run the local check again after upgrading Orca. The panel and command feedback are in Chinese.

### 1. Install the receiver

```sh
src="$HOME/.local/share/orca-feishu"
git clone https://github.com/lctm2005/orca-feishu.git "$src"
cd "$src"
npm ci --ignore-scripts
```

### 2. Identify the Home Chat

Choose an active bot from the first command. Use its **name** in the second command and save both **IDs** for the configuration.

```sh
orca-ide bot list --json
orca-ide bot chats --bot 'YOUR_BOT_NAME' --json
```

| Configuration key | Value |
| --- | --- |
| `orca.bot` | The bot’s `id` from the first command |
| `orca.home` | The chat’s `id` where `home` is `true` and `closed` is `false` |
| `orca.label` | A short display name for this instance |

### 3. Create a dedicated Feishu app

In the [Feishu Developer Console](https://open.feishu.cn/app), create an enterprise app, enable the bot, and limit availability to the owner. Grant the app permission to receive private messages and send messages as the bot.

Use a long connection for the **message event** `im.message.receive_v1` and **card callback** `card.action.trigger`. If the console requires an active connection, start the receiver in step 4, then return to save the subscriptions. Publish the app to the owner before testing.

**QR setup (optional)**

With the cc-connect CLI installed, you can also [create the app by QR code](docs/cc-gateway.md#pairing-and-menu-setup). Run `python3 "$src/pair_feishu.py"` from the instance directory in step 4 and scan `auth/qr.png` with the intended account. Credentials are saved in `auth/config.toml`. You still need to fill in the instance’s `config.toml` and start the service. To repair the menu using saved credentials, run `python3 "$src/pair_feishu.py" --existing-only`.

### 4. Configure and start the service

Keep the [configuration](config.example.toml) outside the checkout. In the same shell, create a private instance directory and open the file.

```sh
inst="$HOME/.local/state/orca-feishu/demo"
install -d -m 700 "$inst"
cd "$inst"
test -e config.toml || install -m 600 "$src/config.example.toml" config.toml
vi config.toml
```

Fill in `[orca]` with the values from step 2. In `[feishu]`, set `app_id`, `app_secret`, and `owner_open_id`. Use the owner’s Open ID **for this app**.

```sh
python3 "$src/special.py" --check && python3 -Bu "$src/special.py"
```

The check reads the local Orca binding, journal, items, and automations without contacting Feishu. On success, the receiver starts in the foreground. If the CLI is installed elsewhere, set `ORCA_CLI_COMMAND` to its absolute path.

### 5. Verify the connection

After `WS_READY` appears, send `/panel` in a private chat with the bot. Open a list and go back. The same card should update without starting an Orca turn. Send `/connect` to start receiving new replies.

<details>
<summary>Run the Node.js receiver as a systemd user service</summary>

Stop the foreground process with Ctrl+C first. The [unit](docs/orca-feishu@.service) uses the paths above and starts the instance named `demo`. Run only one receiver per Feishu app.

```sh
install -D -m 644 "$src/docs/orca-feishu@.service" "$HOME/.config/systemd/user/orca-feishu@.service"
systemctl --user daemon-reload
systemctl --user enable --now orca-feishu@demo
systemctl --user status orca-feishu@demo
```

</details>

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

| Feature | What it adds |
| --- | --- |
| [Native item answers](docs/native-answers.md) | Pair an owner client to submit structured answers to the original Orca item with **提交到原事项**. |
| [Live controls and images](docs/runtime.md) | Enable approvals, screenshots, `/stop`, `/queue`, `/cancel`, and `/steer <text>`. Only the text after `/steer` is sent to the running turn. |
| [Internal groups](docs/groups.md) | Let the owner mention the bot in a group and receive a verified reply in the original thread. Group tasks share Home Chat context. |
| [cc-connect gateway](docs/cc-gateway.md) | Replace the Node.js receiver with a Go gateway for CardKit streaming, native tables, quoted images, and private file transfers. Build with Go 1.26, Python 3.11+, Git, and tar. |

<details>
<summary>Build the cc-connect gateway from source</summary>

Run these commands from the repository root. The script fetches a [pinned cc-connect revision](https://github.com/chenhg5/cc-connect/tree/4105ea7920a59da6de14f034214597d065a886f9) in a temporary directory.

```sh
python3 gateway/build.py ./cc-feishu-gateway
./cc-feishu-gateway --version
```

Follow the [installation and upgrade guide](docs/cc-gateway.md) to deploy the binary and launch it through `cc_relay.py`. Stop the Node.js receiver for that app before switching.

</details>

## Project

Orca Feishu is an experimental, independent community project unaffiliated with Orca or Feishu.

[Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
