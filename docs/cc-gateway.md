# cc-connect Feishu gateway

> Start with the [guided installer](../README.md#quick-start). It includes the gateway and QR tool. This page covers source builds and existing deployments.

**English** · [简体中文](cc-gateway.zh-CN.md)  /  [Project home](../README.md)

Choose the Go gateway for CardKit streaming, native tables, quoted images, private file transfers, or explicit history requests. It replaces the Node.js **receiver**. The Python relay still routes the Home Chat and commands. The paired Node.js **client** still performs owner actions.

[Build](#build) · [New instance](#configure-an-isolated-instance) · [Upgrade](#upgrade-an-existing-instance) · [File limits](#behavior) · [Rollback](#operations)

> [!IMPORTANT]
> Run one receiver per Feishu app. Start the gateway through `cc_relay.py`. The binary receives configuration over an inherited socket. Only `--version` runs independently.

## Build

Use Go 1.26, Python 3.11+, Git, and tar. Start at the repository root on the Linux host. Keep the same shell for the commands below. The build stages a new binary alongside the installed one.

```sh
SRC="$PWD"
INSTANCE="$HOME/.local/state/orca-feishu/demo"
install -d -m 700 "$INSTANCE" "$INSTANCE/bin"
python3 gateway/build.py "$INSTANCE/bin/cc-feishu-gateway.new"
"$INSTANCE/bin/cc-feishu-gateway.new" --version
```

The script fetches [cc-connect at 4105ea7](https://github.com/chenhg5/cc-connect/tree/4105ea7920a59da6de14f034214597d065a886f9), extracts the required packages into a temporary tree, and uses the upstream `go.mod` and `go.sum`. It checks the event and receipt hooks and runs gateway tests before compiling. An absent or ambiguous hook stops the build. The original checkout is unchanged.

| Build option | When to use it |
| --- | --- |
| Local checkout | Pass its path before the output path if the clone contains the pinned commit. |
| `--linux` | Cross-compile for Linux x86-64. Run the version check on the destination host. |
| `--all-tests` | Include upstream Feishu platform tests. Live replays and standalone CLI tests require separate upstream configuration. |

## Pairing and menu setup

Skip QR enrollment if you already have app credentials. This step creates a Feishu app. [Orca device pairing](native-answers.md) is a separate grant.

1. Install the public cc-connect CLI as `$INSTANCE/bin/cc-connect` or put it on `PATH`. Use a private instance directory for each app.
2. Run `cd "$INSTANCE"`, then `python3 "$SRC/pair_feishu.py"`. Scan `auth/qr.png` with the intended account. The helper uses project `binding` and reuses credentials in `auth/config.toml` when present. Keep the QR code, log, and configuration private.
3. Grant and publish `application:app_slash_command:read` and `application:app_slash_command:write`. The helper verifies the app, creates missing commands, and checks the final list. Existing names and descriptions are preserved.
4. If registration is incomplete, retain the credentials, correct permissions, and run `python3 "$SRC/pair_feishu.py" --existing-only`.
5. Copy the app and owner credentials into the instance’s private `config.toml`. Select the Home Chat and start the service separately.

Both receivers check the menu on the first verified binding, including manually configured apps. A menu error leaves ordinary chat available. The service does not retry registration on every message. The local `--check` stays offline.

## Configure an isolated instance

Follow the [manual setup](manual.md) through configuration and [pair the client](native-answers.md). Use a dedicated app, owner, bot, and Home Chat. Subscribe to message events and card actions. Leave the Node.js receiver stopped.

Merge the following keys into the existing sections of `$INSTANCE/config.toml`. Preserve the credentials and IDs already present. Obtain the tenant and chat IDs from the intended app and trusted tenant records.

```toml
[feishu]
# app_id, app_secret, owner_open_id
tenant = "REPLACE"
owner_chat = "oc_REPLACE"
test_group = "oc_REPLACE"

[orca]
# label, bot, home
attachment_dir = "/path/to/dedicated/bot/received"
```

| Setting | Meaning |
| --- | --- |
| `tenant` and `owner_chat` | Tenant key and the private conversation ID between the app and its owner. Pin this chat to use quoted images. |
| `attachment_dir` | Absolute path inside the dedicated bot workspace. Create it first with mode `0700`, owned by the service user. |
| `test_group` | Optional restriction to a private group with one person and one bot. Omit the key if unused. Without it, enabling groups covers all eligible internal groups in the tenant. |

Enable [images and controls](runtime.md) with `runtime.enabled`. [Group routing](groups.md) stays off until `groups.enabled` exists. Group tasks share Home Chat context. The service checks group eligibility on receipt and again before replying.

### Start and verify

With the instance stopped, install the staged binary and run the check. The check takes the instance lock. If replacing an existing binary, follow the [upgrade procedure](#upgrade-an-existing-instance) first.

```sh
(
  set -e
  cd "$INSTANCE"
  mv -i bin/cc-feishu-gateway.new bin/cc-feishu-gateway
  test ! -e bin/cc-feishu-gateway.new
  python3 -B "$SRC/cc_relay.py" --check
  python3 -Bu "$SRC/cc_relay.py"
)
```

Wait for `cc-connect gateway started`, which follows the SDK’s WebSocket-ready event. On a new test instance, send `/panel`, open a sample item, then use `/connect` to verify forwarding. Resolve authentication or connection failures before migrating another app.

For a user service, keep the same private working directory and OS account. Change the [example unit](orca-feishu@.service) entry point from `special.py` to `cc_relay.py`. Stop the foreground process before starting the unit.

## Upgrade an existing instance

1. Verify the app, tenant, owner, private chat, Home Chat, and group policy. Keep the instance directory and pairing. Wait for the inbox to drain, then stop the service.
2. Back up the configuration, binary, service unit, and SQLite database privately.
3. Build and check the staged binary. When migrating from Node.js, add the [gateway settings](#configure-an-isolated-instance) and switch the entry point to `cc_relay.py`. Existing gateway deployments keep their current entry point.
4. [Install and verify](#start-and-verify) the new binary. Run only one receiver. Confirm that the binding and forwarding position are intact. Leave a deliberately paused instance detached.

## Behavior

| Input | Result and limits |
| --- | --- |
| Ordinary DM, slash command, or control card | Existing routing and identity checks apply. Navigation stays out of chat. Only the argument of `/steer` becomes conversational input from a command. |
| Private image or rich post | Validate the original images and upload through the paired client. New and quoted images share a limit of 6 images, 10 MiB each and 20 MiB total. |
| Private file, Opus audio, or video | Up to 512 MiB per file with a 5-minute download deadline. Orca receives the display name, byte count, type, and local path for acknowledgment. The gateway does not transcribe media. |
| `/media` | Return the latest non-image file to the same DM within 1 hour, up to 30 MiB, if the digest still matches. Use the original display name when safe. |
| Owner mention | Send at most one verified result to the original thread. The group never receives the private feed. |

Downloads use private temporary files and chunks up to 2 MiB when the server supports Range. The gateway checks length before publishing a randomized file path. The relay verifies SHA-256. It never mounts or runs the file. Failed or oversized downloads produce a DM notice without dispatching a prompt. Feishu may impose additional limits. Slow transfers can delay later actions.

**Files remain on disk after the return window closes.** Monitor space, protect backups, and manage retention in the private attachment directory.

## Context and limits

| Request | Context included |
| --- | --- |
| Reply to a message | Only the selected message in the same chat. In the pinned DM, replying to the owner’s or bot’s image or image-bearing post includes images fetched with the original message ID. Group quotes remain text-only. |
| `[history] What did I ask earlier?` in a DM | Up to 12 prior messages and 6,000 characters from the owner in this DM or thread. The gateway deduplicates pages, skips the trigger and commands, and shortens older messages without an external summarizer. |
| `[history]` followed by a space and a question in a group | Up to 3 earlier owner mentions in the same topic within the last hour. Only stored message references are used. No group history listing is requested. |

Control commands are excluded. If requested context is empty or inaccessible, dispatch stops.

## Operations

The upstream client handles authentication, WebSocket recovery, Markdown, tables, CardKit, and media. The gateway starts neither a cc-connect Engine nor an ACP process. A private Unix socket pair connects it to the relay. Upload keys and message-bound resource keys are distinct in send receipts.

Incoming events reach the durable inbox before acknowledgment. The router persists card tickets, Home Chat cursors, and CardKit sequence numbers. If the CardKit entity is unavailable before message creation, the gateway falls back to an inline card. Panels preserve Orca action names and Feishu component types. Missing acknowledgments never trigger a second prompt.

**To roll back**, stop the gateway and restore the previous binary, configuration, and unit. Keep the current database so accepted events remain deduplicated. Before returning to Node.js, recheck the app, owner, private chat, and Home Chat. The Node.js receiver ignores `test_group`. Disable group routing until you have reviewed its wider scope.
