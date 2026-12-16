# Why a standalone service

```mermaid
flowchart LR
  Group[Owner mention in internal group] -->|opt in| SDK
  R -->|verified mention| Chat
  Chat -->|tagged result| Gate[Receipt and journal checks]
  Gate -->|reply to original message| Group
  DM[Feishu owner DM] -->|WebSocket| SDK[Public cc-connect gateway or Node SDK]
  SDK -->|durable inbox| R{Python router}
  R -->|ordinary message| Chat[Orca Home Chat]
  R -->|slash or callback| Panel[Panel and review]
  Panel -->|explicit submit| Client[Optional paired owner client]
  Client -->|question ID and request ID| Item[Original Orca item]
  Panel -->|Card 2.0| DM
  Client <-->|turns, queue, prompts and images| Chat
  Chat -->|local journal| Follow[Visible assistant replies]
  Follow -->|post / md| DM
```

The host runs one supervised service per instance. The [Go gateway](cc-gateway.md) uses a pinned public cc-connect source revision and preserves raw card callbacks before its built-in session routes. Feishu handles authentication of the connection. The receiver filters by application, sender and conversation type. Python validates the pinned binding and classifies commands before authorizing a single send. No terminal adoption, laptop relay or shared routing bot is required.

## Extension fit

Orca's [manifest](https://github.com/stablyai/orca/blob/v1.4.305/docs/reference/plugin-manifest.md) supports a Node trusted worker and a persistent status bar contribution. A companion plugin could expose configuration, health and pause state. The [plugin host API](https://github.com/stablyai/orca/blob/v1.4.305/docs/reference/plugin-host-api.md) reports agent state. Its session history API omits transcripts. This version lacks a public plugin contract for the Home Chat journal, item questions and owner answers. Wrapping the process in a plugin would retain those dependencies.

Keep lifecycle management on the host. Replace the version-dependent adapter when a scoped event stream is available. An optional plugin should expose a narrow local control interface, with no access to arbitrary shell commands. The current repository is installed as a service.

## Data paths

- `special.py` checks bot identity and Home Chat ownership using the Orca CLI. Ordinary messages go to that pinned session. The optional runtime accepts image input and an explicit steering argument there too.
- `visible.py` opens `~/.orca/agent-session-domain.db` read-only. It filters out subagents, hidden items and tool blocks. `panel.py` reads `~/.orca/bot-look-around.json` for suggestions and scheduled runs. For the default local profile it also reads the pinned bot’s Look around and Tidy memory switches from the bots document in `~/.orca/profiles/local-default/profile-state.db` in read-only mode. If unavailable the bridge omits pause markers for those built-ins. These are private storage formats and can change.
- Each DM activation pins the app, tenant, sender and chat. A changed epoch or rewound journal suspends following. The outbound cursor advances after the complete reply succeeds. Stable UUIDs reduce duplicates within Feishu's deduplication window. There is no exactly-once guarantee. The bridge forwards a standalone five-hour quota notice once per provider and reset window within a stream. It ignores a changing countdown, advances the cursor and preserves ordinary replies. This only affects Feishu notifications. Orca still decides when a worker update wakes an agent.
- Incoming event IDs are persisted before dispatch. An ambiguous delivery is recorded for review instead of resending a potentially consequential prompt.
- The preview flow checks the original question, owner, item version, chat and ticket. [Orca owner actions](https://github.com/stablyai/orca/blob/v1.4.305/src/main/runtime/rpc/methods/bots-caller-gates.ts) reject agent CLI calls. A normal chat message or a status change would not carry the same semantics. Previewing sends no answer. An optional [paired client](native-answers.md) submits only on the owner's labeled submit action. See [live requests](runtime.md) for controls and their opt-in boundary.

## Diagnostics

| Symptom | Check |
| --- | --- |
| Local check fails | Confirm the executable, exact bot ID and active Home Chat. Verify journal compatibility before upgrading. |
| No connection | Check the app status, secret and egress. Only run one receiver per app. |
| No card updates | Verify the card action subscription, app version, original DM and ticket age. Reopen with `/panel`. |
| No forwarded replies | Inspect the service journal for watch errors. Verify the Home Chat before `/connect`. Resuming starts at the current position. |
| Pending decision after preview | Look for 提交到原事项 on a fresh card. Without pairing, open Needs you in Orca. |

Use `systemctl --user stop orca-feishu@demo` to stop a deployment. Keep the instance directory private. Before a rollback stop the process and back up state locally. Recheck the bot identity and journal schema before starting a different version.
