# Floating menu and task conversations

**English** · [简体中文](floating-menu.zh-CN.md) · [Project home](../README.md)

Open **Needs you** to see pending items. Choose an item to open its action card. The second menu shows the current conversation’s workers and background activity. It disappears when Orca reports an empty roster.

## Enable it on one app

1. Use a dedicated Feishu application with a paired owner DM, the [cc-connect gateway](cc-gateway.md) and [native controls](runtime.md). Install the gateway and Python service from the same revision. Keep one receiver per app.
2. In the Feishu developer console, enable the [floating bot menu](https://open.feishu.cn/document/client-docs/bot-v3/bot-customized-menu). Set a default Panel action to **push an event** with key `orca_panel`. Subscribe to `application.bot.menu_v6` over the existing long connection. Keep the message and card subscriptions.
3. Publish the app with `application:bot.menu:write` and either `im:resource` or `im:resource:upload` for the icons. Check that the release is live. The command below replaces the personalized menu for this owner and app. It does not change the app’s permissions or publish a version.
4. In an installation containing this feature, run `orca-feishu menu "Orders"` with your configured bot label. The command briefly stops a running user service and starts it again on exit. For manual deployments, stop the receiver, run `python3 "$SRC/provision_menu.py"` in the private instance directory, then restart it. Use `--no-icons` with the Python script to skip uploads.
5. Open the owner DM and send `/connect` if paused. Check both the menu and `/status`. Menu changes can take a few minutes to appear in Feishu. The command line and cards remain available if a client does not show the menu.

## Routing and controls

- **Switch tasks.** Select a worker and wait for the confirmation naming it. Subsequent DM messages go to its existing session. You receive new visible replies from the selection point. The same Feishu conversation holds both views. Tap **↩ Home** or send `/home` to resume the saved Home Chat cursor. Group mentions still go to Home Chat.
- **Stale tasks.** Selection survives restarts. The gateway checks owner, tenant, chat, session epoch and dispatch ancestry. A finished or unverified task cannot receive a new message through the old menu. Return to Home explicitly. `/detach` pauses forwarding and exits the selected task.
- **Status.** Two idle workers appear as `2 workers`. One running and one idle appear as `1 running` with both rows available. Waiting, failures, subagents and background commands have separate labels. Ages use the most recent state change. A task in a child session can keep running after its parent becomes idle.
- **Decisions.** The deployed interaction uses two menu levels and one action card. Choose view/answer, snooze, or finish/cancel. Selecting a time snoozes the item in Orca. Choosing Done or Cancel closes it and may end the associated task. These actions use the paired owner API. They do not send text prompts.
- **Data.** The personalized menu sends shortened task titles, counts and status to Feishu. The instance stores icon identifiers, selection, cursors and card receipts under its private data directory. See [Security](../SECURITY.md).

## Rebuild the status renderer

The committed `native/orca-dock.cjs` includes MIT-licensed display functions from Orca v1.4.319. Its [license](../native/orca-dock.LICENSE) ships in the archive. With both Orca v1.4.305 and v1.4.319 available in the local Git clone, run these from this repository.

```sh
export ORCA_SRC=/path/to/orca
npm ci --prefix native --ignore-scripts
python3 native/check-orca.py
python3 native/build-orca.py
bash native/test-store.sh "$ORCA_SRC"
```

The store tests require the checkout at the pinned v1.4.305 revision. The display build reads its own pinned revision from Git without switching the checkout. Pass an additional fetched revision to the checker when evaluating an upgrade.
