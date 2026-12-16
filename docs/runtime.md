# Live controls

The optional paired client runs on the same Linux machine as Orca. It uses the pinned Orca 1.4.305 client sources. The CLI continues to deliver ordinary text to Home Chat. Only the explicit argument of `/steer` can enter a running chat from a command.

## Enable

1. Follow [native client setup](native-answers.md) and rebuild the client when updating an older checkout. Test on a dedicated private bot first.
2. Grant the Feishu application permission to download message resources and add reactions. Publish the configured app. The long connection must receive messages and card actions.
3. In the private instance directory containing `answer.link`, create the opt-in marker with `install -m 600 /dev/null runtime.enabled`. The marker enables controls, image input, and worker and queue details for that instance. Basic read-only progress requires only an active Home Chat subscription. Never commit it or the pairing file.
4. Use `/connect`, then `/status`. The service accepts typed commands even if they have not been registered in the Feishu app menu.
5. To turn controls off, move the marker out of the instance directory. To revoke the underlying connection, revoke the device in Orca. Removing a shared device affects all instances using that pairing.

## Commands

| Input | Behavior |
| --- | --- |
| `/status` | An on-demand snapshot of the current Home Chat, elapsed time, workers, pending requests and queue. The automatic line and this snapshot share the same clock. While the Home Chat is running, they time its current turn. When only background work remains, they time the oldest active worker. Active workers appear first, longest running first. When a live, open dispatch reports background work, its timer continues even if the agent itself is idle. A genuinely idle worker does not count toward elapsed time. The snapshot is independent of the live message. |
| `/stop` | Choose the current turn or a specific stoppable worker. A single stop takes effect with one tap. The combined operation lists its targets before confirmation. |
| `/queue`, `/cancel` | Inspect the queue and select a waiting message to withdraw. Protected system and collaboration messages have no withdraw button. |
| `/steer text` | Add the argument to a running chat using Orca's send-now behavior. Availability depends on the agent. A turn can end between the active check and delivery. |
| Screenshot or rich post containing images | Download message-bound resources, then upload to Orca's attachment store. Text and images are sent together. Maximum 6 images, 10 MiB each and 20 MiB total. PNG, JPEG, WebP and GIF signatures are recognized. Actual support depends on the provider. |

## Streaming progress

With following enabled, one line on the same message shows a rotating indicator, the current state and elapsed time. Clock-only updates target three seconds. When workers are present, tap the activity count or the line to expand it in place. The card starts collapsed on each new turn. Expansion and page selection survive clock updates and service restarts. Each page shows up to five workers, with state, elapsed time, and a recent progress note when one was published. Tool input, output and background command lines are excluded. Tap the line again to collapse. Only the separate Stop button beside a stoppable worker can stop that dispatch. Use `/status` for a snapshot or `/stop` for the full controls. Approval requests and questions keep their own cards.

As visible reply text arrives, up to 900 characters appear below the line. The full reply arrives via the normal rich message path. The reader checks for activity approximately every 1.2 seconds when idle and targets 0.6 seconds during generation. Slow host reads or Feishu requests can delay updates. A provider that waits until the end to publish prose will show only the status line while working.

The paired client checks active work about every four seconds and idle sessions about every fifteen seconds. After five minutes without visible activity in the current turn, a warning replaces the rotating indicator. The bridge does not retry failed turns or resume them automatically.

The combined stop covers the observed Home Chat turn and the explicitly listed stoppable workers in its dock that started during the turn. It is sequential and can partially succeed. Orca may stop a worker's own helpers. Older tasks and other chats are outside the selection. Use Orca for unlisted or remote-only controls.

## Permission boundaries

The runtime polls for current Home Chat prompts and direct workers in its dock. Only prompts exposed by the host can be handled. Tool approvals show available once-only choices. Permanent grants are omitted. A provider's Stop option is distinguished from denial. Unsupported, sensitive-looking or oversized approval requests are referred to Orca. Keep the DM private since prompts and commands can contain sensitive data.

A new single-action button executes on the first click. If the original runtime question allows free text alongside choices, the dropdown offers **其他（自填）**. Enter that answer in the field for the same question. A question submits only when the owner presses the labeled submit button. Neither selecting a dropdown nor navigating a panel submits anything. Cards from earlier versions retain their original review semantics. A runtime request card is valid for 15 minutes. Use `/status` to refresh pending requests. Batch confirmations expire after five minutes.

The receiver binds the application, owner, tenant, chat, original message and opaque card reference. Before writing, the client checks the target session and current turn, revision, queued draft or worker dispatch as appropriate. The host applies its own runtime fence and operation checks. An ambiguous result is never automatically retried. Inspect the original chat before repeating it.
