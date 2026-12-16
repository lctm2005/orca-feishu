# Orca Feishu

[![Tests](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml/badge.svg)](https://github.com/lctm2005/orca-feishu/actions/workflows/test.yml) · [MIT](LICENSE) · [Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md)

A self-hosted Feishu companion for one Orca Bot. Follow a Home Chat from a private conversation, inspect pending decisions, and keep navigation out of the model's input. The UI is in Chinese. Independent community project, unaffiliated with Orca or Feishu.

**一个飞书应用固定对应一个 Orca Bot。** 服务跟 Orca 一起跑在主机上。你可以关掉笔记本，在飞书私聊里继续接收 Home Chat 的新回复。需要运行中的 Orca 主机和飞书企业自建应用。项目处于实验阶段。

| 在飞书里做什么 | 实际效果 |
| --- | --- |
| 在同租户内部群 @ 机器人（[可选](docs/groups.md)） | 仅本人可派工，沿用 Home Chat，核对归属后在原话题回复 |
| 私聊发送普通文字 | 转交给绑定的 Home Chat，可能触发实际任务 |
| `/panel` 或 `/help` | 只展示事项面板或命令帮助，保持当前跟随状态 |
| `/needs`、`/active`、`/closed 2`、`/item 42` | 查看事项，默认只预览。启用[原生答题](docs/native-answers.md)后点一次即可提交 |
| `/status`、`/stop` | 查看执行状态，停止当前轮次或指定子任务 |
| `/queue`、`/cancel`、`/steer 补充内容` | 查看队列、撤回排队消息、补充指令 |
| 图片、图文消息 | 发送到 Home Chat，需要 [实时控制与图片接入](docs/runtime.md) |
| `/plans`、`/ideas` | 查看自动化记录和建议 |
| `/connect` | 🟢 已连接 Demo，持续同步中 |
| `/detach` | ⚪ 已断开同步 |

## Public cc-connect gateway

[增强飞书网关](docs/cc-gateway.md) 直接从 [chenhg5/cc-connect](https://github.com/chenhg5/cc-connect/tree/4105ea7920a59da6de14f034214597d065a886f9) 获取固定版本。支持分栏与原生表格、CardKit 流式消息、私聊图片引用、附件传输和按需上下文。已有配对、Home Chat、卡片状态和跟随位置可以沿用。

Build from this repository on Linux with Go 1.26, Python 3.11+, Git and tar. The script checks out the upstream commit in a temporary directory. It builds the Feishu transport and leaves Orca in control of sessions.

```sh
python3 gateway/build.py ./cc-feishu-gateway
./cc-feishu-gateway --version
```

Follow the [gateway installation and upgrade guide](docs/cc-gateway.md) before starting the binary. The Node receiver below remains available. Run only one receiver for an app at any time.

## Native slash menu

在飞书私聊输入 `/`，可以看到面板、事项、跟随和执行控制等 15 个常用命令。首次绑定自动补齐缺失的命令，保留已有名称和描述。菜单注册需要 `application:app_slash_command:read` 和 `application:app_slash_command:write`。没有这些权限时仍可手输完整命令。

For QR onboarding with the public cc-connect CLI, run `python3 "$SRC/pair_feishu.py"` from the private instance directory. The helper writes the QR image to `auth/qr.png`, keeps the resulting credentials in `auth/config.toml` and installs the menu directly after approval. To check and fill missing commands on that existing Feishu app without starting registration, use `--existing-only`. See [pairing and menu setup](docs/cc-gateway.md#pairing-and-menu-setup).

## Quick start

Use Linux with Python 3.11+, Node 22 and a running Orca host. The initial adapter targets Orca **1.4.305**. It reads two version-dependent local data files. Review the [data boundaries](SECURITY.md) before connecting a real account. No public inbound port or relay is needed.

1. **Install** under the OS account that owns the Orca runtime.

   ```sh
   git clone https://github.com/lctm2005/orca-feishu.git ~/.local/share/orca-feishu
   cd ~/.local/share/orca-feishu
   npm ci --ignore-scripts
   python3 -B -m unittest discover
   node --test test_receive.cjs
   ```

2. **Choose a bot**. Read its ID, then the ID of the open chat with `home: true`.

   ```sh
   orca-ide bot list --json
   orca-ide bot chats --bot 'YOUR_BOT_NAME' --json
   ```

3. **Create a dedicated [Feishu app](https://open.feishu.cn/app)**. Enable the bot, grant permission to receive direct messages and send as the bot, and restrict availability to the owner. Use the app-specific owner Open ID. Configure long connections for `im.message.receive_v1` and `card.action.trigger`. If Feishu requires an active connection to save subscriptions, start the process in step 4 first. Publish the configured app to the intended user. Never reuse an app already consumed by another process.

4. **Configure and run** from a private directory. Copy the example once, then edit the placeholders locally. `--check` verifies the local Orca binding and journal access without contacting Feishu. For an alternate executable set `ORCA_CLI_COMMAND` to its absolute path.

   ```sh
   src="$HOME/.local/share/orca-feishu"
   inst="$HOME/.local/state/orca-feishu/demo"
   install -d -m 700 "$inst"
   cd "$inst"
   test -e config.toml || install -m 600 "$src/config.example.toml" config.toml
   vi config.toml
   python3 "$src/special.py" --check
   python3 -Bu "$src/special.py"
   ```

5. **Verify** by sending `/panel` in a private chat after `WS_READY`. Open a list and return. The original card should change without a new agent turn. Send `/connect` and then `/detach` to test the one-line receipts. No new panel should appear. For unattended operation stop the foreground process first, then install the [systemd user unit](docs/orca-feishu@.service).

   ```sh
   install -D -m 644 ~/.local/share/orca-feishu/docs/orca-feishu@.service ~/.config/systemd/user/orca-feishu@.service
   systemctl --user daemon-reload
   systemctl --user enable --now orca-feishu@demo
   ```

## Limits

Send `/connect` to follow new replies from the current Home Chat position. A first ordinary DM also starts following. Browsing the panel leaves this setting unchanged. After `/detach`, only `/connect` resumes forwarding. Repeating `/connect` while connected keeps the existing cursor. **All subsequent visible replies in that Home Chat** may reach the bound DM, including replies to work started elsewhere. Keep each trust boundary separate. Use a fresh directory, app and bot for each instance. Owner mentions in internal groups require [separate opt-in](docs/groups.md). The Node receiver handles image input only. The [Go gateway](docs/cc-gateway.md) also stages private attachments and supports bounded file return. [Native item answers](docs/native-answers.md) require owner pairing. [Live controls, approval cards and screenshots](docs/runtime.md) also require the runtime opt-in marker.

Check [setup failures](docs/architecture.md#diagnostics), [contributing](CONTRIBUTING.md) and [security reporting](SECURITY.md).
