# Manual Node.js receiver installation

> For existing or manual deployments. New users can use the [guided installer](../README.md#quick-start).

Use a Linux host running Orca, with Git, Python 3.11+, Node.js 22, npm, and the `orca-ide` CLI. Run the commands below as the OS user who runs Orca. This setup uses the Node.js receiver. For private file transfers or quoted images, see the [cc-connect gateway](cc-gateway.md).

The adapter targets [Orca 1.4.305](https://github.com/stablyai/orca/tree/v1.4.305) and reads version-dependent local data. Run the local check again after upgrading Orca. The panel and command feedback are in Chinese.

## 1. Install the receiver

```sh
src="$HOME/.local/share/orca-feishu"
git clone https://github.com/lctm2005/orca-feishu.git "$src"
cd "$src"
npm ci --ignore-scripts
```

## 2. Identify the Home Chat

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

## 3. Create a dedicated Feishu app

In the [Feishu Developer Console](https://open.feishu.cn/app), create an enterprise app, enable the bot, and limit availability to the owner. Grant the app permission to receive private messages and send messages as the bot.

Use a long connection for the **message event** `im.message.receive_v1` and **card callback** `card.action.trigger`. If the console requires an active connection, start the receiver in step 4, then return to save the subscriptions. Publish the app to the owner before testing.

**QR setup (optional)**

With the cc-connect CLI installed, you can also [create the app by QR code](cc-gateway.md#pairing-and-menu-setup). Run `python3 "$src/pair_feishu.py"` from the instance directory in step 4 and scan `auth/qr.png` with the intended account. Credentials are saved in `auth/config.toml`. You still need to fill in the instance’s `config.toml` and start the service. To repair the menu using saved credentials, run `python3 "$src/pair_feishu.py" --existing-only`.

## 4. Configure and start the service

Keep the [configuration](../config.example.toml) outside the checkout. In the same shell, create a private instance directory and open the file.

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

## 5. Verify the connection

After `WS_READY` appears, send `/panel` in a private chat with the bot. Open a list and go back. The same card should update without starting an Orca turn. Send `/connect` to start receiving new replies.

<details>
<summary>Run the Node.js receiver as a systemd user service</summary>

Stop the foreground process with Ctrl+C first. The [unit](orca-feishu@.service) uses the paths above and starts the instance named `demo`. Run only one receiver per Feishu app.

```sh
install -D -m 644 "$src/docs/orca-feishu@.service" "$HOME/.config/systemd/user/orca-feishu@.service"
systemctl --user daemon-reload
systemctl --user enable --now orca-feishu@demo
systemctl --user status orca-feishu@demo
```

</details>
