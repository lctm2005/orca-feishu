# Live controls

**English** · [简体中文](runtime.zh-CN.md)  /  [Project home](../README.md)

Use `/connect` to follow progress without granting control. To stop tasks, manage the queue, answer live questions, approve tools, or send images, enable the paired client on the Linux host running Orca **1.4.305**.

## Enable

1. [Build and pair the client](native-answers.md). Rebuild it when upgrading an older checkout. Start with a dedicated test bot.
2. Allow the Feishu app to download message resources and add reactions. Publish the changes and check that the long connection receives both messages and card callbacks.
3. In the private directory containing `answer.link`, enable controls for that instance.

```sh
install -m 600 /dev/null "$HOME/.local/state/orca-feishu/demo/runtime.enabled"
```

Send `/connect`, then `/status`. A live snapshot should show the session and available controls. Typed commands work even if the slash menu is missing. Keep both files outside the repository.

To disable controls, move `runtime.enabled` out of the instance directory. To revoke the underlying grant, [unpair the device](native-answers.md#disable-pairing). Revocation affects every instance sharing that device.

## Commands

| Input | What happens |
| --- | --- |
| `/status` | Get a separate snapshot of the Home Chat, elapsed time, workers, pending requests, and queue. |
| `/stop` | Choose the current turn or a stoppable worker. A single stop takes effect immediately on tap. A combined stop asks you to confirm its listed targets. |
| `/queue`, `/cancel` | Inspect pending messages or select one to withdraw. Protected system and collaboration messages cannot be withdrawn. |
| `/steer text` | Send only the argument to the running turn. Support depends on the agent. A turn may finish before delivery. Ordinary chat text still goes through the CLI. |
| Image or rich post | Send text and images together to Orca’s attachment store. Up to 6 images, 10 MiB each and 20 MiB total. The receiver recognizes PNG, JPEG, WebP, and GIF signatures. Provider support varies. |

A combined stop covers the observed Home Chat turn and the listed stoppable workers started during it. Stops run sequentially and may succeed only in part. Orca can also stop a worker’s own helpers. Handle older tasks, other chats, and unlisted or remote-only actions in Orca.

## Streaming progress

Tap the count or progress line to expand the card. Tap again to collapse. Each page shows up to five rows, with open Orca items before workers. Item rows in the progress card and `/status` are read-only. Open `/panel` for item details.

All three views use the same icons. A yellow right half means in progress, a grey lower half means waiting, an orange dot means needs you, and a dotted ring means planned. Closed items use a green circled check for done and a grey slashed circle for canceled.

Worker rows show state, elapsed time and the latest available progress note. Tool inputs, outputs and command lines stay hidden. Only a worker’s separate stop button stops it.

Each turn starts collapsed. The receiver preserves expansion and page selection across clock updates and service restarts. The preview shows up to 900 characters. Providers that publish text only at completion show status until then. The full reply arrives separately.

| Indicator | How to read it |
| --- | --- |
| Elapsed time | Both views time the current turn or, if only background work remains, the oldest active worker. Active workers appear first, longest running first. An open dispatch reporting background work still counts when the agent is idle. Truly idle workers are excluded. |
| Refresh rate | Clock updates target 3 seconds. The journal reader checks about every 1.2 seconds when idle and 0.6 seconds while generating. The paired client polls about every 4 seconds during work and 15 seconds when idle. Host and network delays can slow updates. |
| Inactivity | After 5 minutes without visible activity during a turn, a warning replaces the spinner. The service never automatically retries or resumes a failed turn. |

## Permission boundaries

- **Approvals.** The client handles only requests the host exposes for the Home Chat and its direct workers. It offers one-time choices and distinguishes stopping from denying. Permanent grants are excluded. Handle unsupported, potentially sensitive, or oversized requests in Orca.
- **Questions.** When the original prompt allows free text alongside choices, select **其他（自填）** (Other) and fill in that question’s field. Only the labeled submit button sends answers. Selecting options and browsing leave the draft unsubmitted.
- **Timing.** Single-action buttons execute on the first tap. Older review cards keep their original confirmation steps. Request cards expire after 15 minutes and batch confirmations after 5 minutes. Use `/status` to refresh pending requests.

Keep the DM private. Before writing, the receiver verifies app, owner, tenant, chat, message, and card reference. The client rechecks the relevant session, turn, revision, queued draft, or worker dispatch. The host also validates each operation. If the outcome is uncertain, inspect the original chat. The service does not retry automatically.
