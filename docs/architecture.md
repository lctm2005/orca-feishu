# Architecture and troubleshooting

**English** · [简体中文](architecture.zh-CN.md)  /  [Project home](../README.md)

Each instance pairs one Feishu bot with one Orca Bot for one owner. `/connect` and `/detach` change sync status without changing the binding. The service stays on the Orca host, so delivery continues independently of the desktop client. For setup problems, go to [Diagnostics](#diagnostics).

![Orca Desktop connects directly to Orca. The Feishu gateway uses cc-connect to reach the same Home Chat. Review handoff reads threads separately with lark-cli.](deployment.svg)

## What runs where

| Component | Location | Responsibility |
| --- | --- | --- |
| Orca Desktop | Your computer | Start a task in Home Chat and inspect items and answers. |
| Feishu | Phone or computer | Send a DM to the paired bot, follow progress and interact with cards. |
| Feishu gateway | Linux host, one per service instance | Use the cc-connect adapter for the WebSocket, messages, cards and attachments. |
| Orca Feishu service | Same host, one instance per pairing | Check identity, route commands and card actions, and save the sync position. |
| Orca Bot | Orca host | Own the session context, execute tasks and handle native actions. |

**Why pair one bot per DM?** Work started on the desktop already has a workspace, logs and a discussion. Your follow-up reaches that same Home Chat. Run `orca-feishu setup` for each additional bot when projects need separate contexts or permissions. Optional [group routing](groups.md) shares the same Home Chat and permissions as the DM.

**Review handoff** runs on a separate, optional systemd timer. It uses `lark-cli` to read registered threads. Reminders carry IDs and counts only. Group text stays out of the prompt. [See registration and delivery rules](review.md#verify-registration).

## Message flow

The [floating menu](floating-menu.md) lets the owner open pending items and send DM messages to a verified worker session. Tap **↩ Home** or send `/home` to return. Group requests keep using Home Chat.

![The panel updates a card, a follow-up continues Home Chat, and a confirmed answer goes to the original item.](message-flow.svg)

Feishu authenticates the outbound WebSocket. The Node.js receiver or [Go gateway](cc-gateway.md) checks the app, sender, and conversation type. The gateway preserves raw card callbacks before cc-connect processes session routes. Python checks the binding and separates navigation from conversation before dispatch.

<details>
<summary>Trace commands, group requests and paired actions</summary>

```mermaid
flowchart TD
  DM["Feishu DM"] --> WS["Receiver and durable inbox"]
  G["Internal group mention"] -->|Opt in| WS
  WS --> R{"Python router"}
  R -->|Text or verified mention| H["Orca Home Chat"]
  H -->|Local journal| F["Visible replies"]
  F --> DM
  H -->|Verified thread reply| G
  R -->|Command or callback| P["Panel"]
  P -->|Update card| DM
  P -->|Submit| C["Paired client"]
  C --> I["Original item"]
  C <-->|Controls and images| H
```

</details>

## Data paths

| Component | Responsibility |
| --- | --- |
| [Router](../special.py) | Check the bot and Home Chat with the Orca CLI. Send ordinary messages to the bound session. The optional [runtime client](runtime.md) handles images and live actions. Only the argument of `/steer` becomes conversational input from a slash command. |
| [Journal reader](../visible.py) | Open `~/.orca/agent-session-domain.db` read-only. Exclude subagents, hidden items, and tool blocks. |
| [Panel](../panel.py) | Read suggestions and scheduled runs from `~/.orca/bot-look-around.json`. For the default local profile, read Look around and Tidy memory settings from `~/.orca/profiles/local-default/profile-state.db` in read-only mode. Omit pause markers if unavailable. |
| [Item answers](native-answers.md) | Check the original question, owner, item version, chat, and ticket. Preview sends nothing. Only explicit submission uses the paired client because [Orca’s owner checks](https://github.com/stablyai/orca/blob/v1.4.305/src/main/runtime/rpc/methods/bots-caller-gates.ts) reject agent CLI calls for these actions. |

The local storage formats can change across Orca releases. Recheck them after an upgrade.

## Delivery guarantees

- **Incoming events.** Record IDs before dispatch. Record ambiguous outcomes for review to avoid sending a consequential prompt twice.
- **Reply forwarding.** Bind the app, tenant, sender, and DM. Suspend forwarding when the journal epoch changes or the journal rewinds. Advance the cursor after the complete reply succeeds. Stable UUIDs reduce duplicates within Feishu’s deduplication window, but delivery can still repeat.
- **Quota notices.** Within a stream, forward a standalone five-hour notice once per provider and reset window. Ignore countdown changes while advancing the cursor. Ordinary replies and Orca’s worker wake-up decisions are unaffected.

## Configuration and logs

The wizard keeps each bot’s state in `~/.local/state/orca-feishu/bot-<16-character-id>/`. Paths below are relative to that directory. For manual installations, use the service working directory.

| Path | When to check it |
| --- | --- |
| `config.toml` | Check the bot and Home Chat binding. It contains app credentials. Keep it private. |
| `data/events.sqlite`, `data/inbox/` | Inspect event processing, card state and the saved sync position. Use read-only access. |
| `data/service.log` | Check systemd startup and gateway connectivity. For foreground mode, check the terminal output. |
| `answer.link`, `runtime.enabled` | Check pairing and live controls. Treat `answer.link` as a credential. |
| `groups.enabled` | Opt into group routing. Restart the instance after changing this flag. |

The wizard writes `~/.config/systemd/user/orca-feishu-bot-<16-character-id>.service`. Check `orca-feishu status`, then use `orca-feishu restart` to select a bot. Restarting briefly disconnects Feishu. Orca continues to manage the original chat and its tasks.

## Source map

| Change | Start here |
| --- | --- |
| Installation, QR setup and pairing | [npx.cjs](../npx.cjs), [cli.py](../cli.py), [pair_feishu.py](../pair_feishu.py) |
| Message intake and routing | [cc_relay.py](../cc_relay.py), [commands.py](../commands.py), [special.py](../special.py) |
| Panel and item answers | [panel.py](../panel.py), [cards.py](../cards.py), [answers.py](../answers.py) |
| Live progress and stop actions | [live.py](../live.py), [live_cards.py](../live_cards.py), [native client](../native/runtime.cjs) |
| Review registration and reminders | [review_source.py](../review_source.py), [review.py](../review.py) |

## Extension fit

Orca 1.4.305 supports a trusted Node worker and a persistent status bar through its [plugin manifest](https://github.com/stablyai/orca/blob/v1.4.305/docs/reference/plugin-manifest.md). The [host API](https://github.com/stablyai/orca/blob/v1.4.305/docs/reference/plugin-host-api.md) exposes agent state but omits transcripts from session history. It lacks public interfaces for the Home Chat journal, item questions, and owner answers.

A future plugin could show configuration, health, and pause state through a narrow local interface without arbitrary shell access. The host would still manage the service. A scoped event stream could eventually replace the version-dependent reader.

## Diagnostics

| Symptom | First check | Next step |
| --- | --- | --- |
| Local check fails | CLI path, bot ID, active Home Chat, and journal compatibility | Stop the instance and rerun its `--check` from the private directory. |
| No connection | App status, secret, network egress, and competing receivers | Start one receiver per app and wait for WebSocket readiness. |
| Card stops updating | Published app version, `card.action.trigger`, original DM, and card age | Open a fresh card with `/panel`. |
| Replies stop arriving | Service logs for journal errors and the active Home Chat | Verify the chat before sending `/connect`. Forwarding resumes at the current position. |
| Item remains pending | Look for **提交到原事项** on a fresh card | Without pairing, answer in Orca’s Needs you view. If already submitted, inspect the original item before retrying. |

For the sample deployment, stop the service with `systemctl --user stop orca-feishu@demo`. Before rollback, back up private state locally. Recheck the bot and journal schema before starting another version.
