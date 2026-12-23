# Architecture and troubleshooting

**English** · [简体中文](architecture.zh-CN.md)  /  [Project home](../README.md)

Each instance pairs one Feishu bot with one Orca Bot for one owner. `/connect` and `/detach` change sync status without changing the binding. The service stays on the Orca host, so delivery continues independently of the desktop client. For setup problems, go to [Diagnostics](#diagnostics).

![A Linux host runs Orca and Orca Feishu together. The gateway exchanges private messages over WebSocket. An optional job reads registered review threads through lark-cli.](deployment.svg)

## Why a standalone service

Feishu authenticates the outbound WebSocket. The Node.js receiver or [Go gateway](cc-gateway.md) checks the app, sender, and conversation type. The gateway preserves raw card callbacks before cc-connect processes session routes. Python checks the binding and separates navigation from conversation before dispatch.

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
