# Review thread handoff

[简体中文](review.zh-CN.md) · [Project](../README.md)

The optional `orca-feishu review` job checks registered Feishu threads and notifies their originating Orca chat. Completed or failed dispatches route to the original coordinator's pinned Home Chat. A busy or ambiguous recipient stays pending. No extra WebSocket or Feishu write API is needed.

## Scope and trust

Use a trusted, dedicated Linux account. The named Lark profile reads the entire registered thread as the configured owner. Pin the sending app, group, reviewer app IDs or user open IDs, local bot and its Home Chat. Only local developer chats assigned directly by that Home Chat are discovered. The job checks dispatch, task, session, workspace and journal generation. A group message, MR number or recent terminal cannot choose a recipient.

A successful send with a brr-send receipt is recognized automatically. For other senders, have the original developer chat run this as a separate command immediately after confirming the send. Orca records it as `Bash` for Claude Code and `shell` for Codex. Leave its complete output in the journal. A standalone shell cannot bind a chat.

```sh
orca-feishu review receipt --config "$D/review.toml" --root om_example01
```

The app and root are read back before delivery. A same-app reply needs independent Botmux session and final delivery evidence in the matching app, chat, root and thread. Missing evidence fails closed. The notification carries IDs and a count only. It does not pass through group text, approve actions or write to Feishu. Existing DM sync may mirror an agent's answer to the owner. Local Orca dispatch and journal tables and Botmux session and delivery records are version-dependent. Preview after upgrades.

## Setup

Version 0.2.0 only recognizes Claude Code `Bash` receipts. For Codex, [verify registration](#verify-registration) first. Timer templates are in `~/.local/share/orca-feishu-cli/current/docs/`. Sending `/detach` in a DM leaves the timer running.

Use Python 3.11+, zstd, orca-ide and an authenticated lark-cli with thread read access. Set `D="$HOME/.local/state/orca-feishu/review-example"`. Create a dedicated directory with mode 0700 and a review.toml file with mode 0600. Replace the synthetic IDs using local bot list, bot chats and the selected profile's auth status.

```toml
bot = "00000000-0000-0000-0000-000000000001"
home = "00000000-0000-0000-0000-000000000002"
profile = "review"
app = "cli_example01"
owner = "ou_example01"
chat = "oc_example01"
reviewers = ["cli_example02"]
```

Inspect the [service](orca-feishu-review@.service) and [timer](orca-feishu-review@.timer) paths before enabling. Adjust PATH and the binary location for your installation.

```sh
orca-feishu review preview --config "$D/review.toml"
orca-feishu review init --config "$D/review.toml"
install -d "$HOME/.config/systemd/user"
install -m 600 docs/orca-feishu-review@.{service,timer} "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now orca-feishu-review@review-example.timer
orca-feishu review status --config "$D/review.toml"
```

Init baselines receipts from the previous day without replaying history. Watches last 14 days from submission. Polling starts at about one minute and slows to ten minutes after six idle hours and hourly after one day. Changes settle for 90 seconds and notifications for a thread are spaced at least ten minutes apart. Short-lived waits have independent cursors.

## Verify registration

Current source recognizes Claude Code `Bash` and Codex `shell` journal entries in Orca 1.4.305. The command must be complete with a zero exit code when present. Chat text, file reads, searches, failed commands and incomplete output that cannot be restored are skipped.

After configuring `review.toml` and submitting a review from the developer chat, run this command from the updated source tree on the same Linux host. The first preview looks back 24 hours and sends no reminders.

```sh
python3 -B cli.py review preview --config "$D/review.toml"
```

In `watches`, verify `root` (Feishu root message), `worker` (developer chat) and `task`. Check that `error` is null and there is no conflict. Repeat after Orca upgrades. Preview leaves installed services unchanged. For unreleased source, use the same checkout for initialization and scheduled polling. In the service template, replace `%h/.local/bin/orca-feishu` with the actual absolute paths, for example `/usr/bin/python3 -B /path/to/orca-feishu/cli.py`.

## Operations

Keep review-state.json private. It stores IDs, fingerprints, timestamps and receipts. An intent is persisted before sending. A request ID means acceptance only. Check the intended chat before acknowledging an uncertain delivery via `review ack --config … --root …`. Conflicting ownership stops routing. Use `review close --config … --root …` to stop one watch. To stop all watches, disable the timer with `systemctl --user disable --now orca-feishu-review@review-example.timer` and stop the matching service. Use a fresh directory for a different binding.
