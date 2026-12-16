# cc-connect Feishu gateway

The gateway uses the Feishu platform from [public cc-connect at 4105ea7](https://github.com/chenhg5/cc-connect/tree/4105ea7920a59da6de14f034214597d065a886f9). The upstream client handles authentication, WebSocket recovery, Markdown parsing, native table construction, CardKit and media operations. This project provides layout rules, same-chat quotation checks, bounded history reads, file staging and a durable inbox. The Python relay retains the Home Chat binding and command semantics. The paired Node client performs native Orca owner actions. No cc-connect Engine or ACP process is started.

## Build

Use Go 1.26, Python 3.11+, Git and tar. Run from the repository root. By default the build fetches only the pinned public commit. A local clone containing that exact commit may be supplied as the first positional argument. Git downloads the source and Go resolves dependencies using the upstream go.mod and go.sum. The script extracts the required packages, applies checked event and receipt hooks in a temporary tree, and runs gateway tests before compiling. A missing or ambiguous hook aborts the build. The original checkout is unchanged.

```sh
SRC="$PWD"
INSTANCE="$HOME/.local/state/orca-feishu/demo"
install -d -m 700 "$INSTANCE/bin"
python3 gateway/build.py "$INSTANCE/bin/cc-feishu-gateway.new"
"$INSTANCE/bin/cc-feishu-gateway.new" --version
```

The native build targets the build machine. For Linux x86-64 cross-compilation, add `--linux` and run the version check on the destination host. Add `--all-tests` to include the upstream Feishu platform tests. Live replay fixtures and separate CLI binary tests are opt-in upstream.

## Upgrade an existing instance

1. Keep the original instance directory and pairing. Check the current app, tenant, owner, DM and Home Chat. Preserve the configured group policy. Wait for the inbox to drain before stopping its service.
2. Keep a private backup of the configuration, executable, unit and SQLite database. Never restore an older event ledger during a normal rollback.
3. Install the staged file with `mv "$INSTANCE/bin/cc-feishu-gateway.new" "$INSTANCE/bin/cc-feishu-gateway"`. For an existing Go instance the working directory and entry point are unchanged. For a Node receiver, configure the additional fields below and change the service entry point to `cc_relay.py`.
4. Run the local check below while stopped. Start a single receiver. A successful gateway startup waits for the SDK's WebSocket-ready event. Verify the original binding and follow cursor. Avoid sending /connect to a deliberately detached instance.
5. For rollback, stop the new receiver and restore the previous executable, configuration and service definition. Keep the current database so already accepted commands remain deduplicated.

## Pairing and menu setup

1. Use one private instance directory per application. For a new QR pairing install the public cc-connect CLI as `bin/cc-connect` under the instance directory or on PATH. To use manually configured credentials skip the QR command and configure the relay directly.
2. From the instance directory run `python3 "$SRC/pair_feishu.py"` and scan `auth/qr.png` with the intended account. The QR flow uses the cc-connect project named `binding`. Existing credentials in that file are reused. Never send the configuration, QR image or log to other users.
3. After enrollment the helper verifies the app, lists native commands and creates only missing canonical entries. It checks the final list and never renames or removes an existing command. Grant and publish `application:app_slash_command:read` and `application:app_slash_command:write` for this app. For missing permissions or a partial registration, keep the credentials and rerun `python3 "$SRC/pair_feishu.py" --existing-only` after correcting the issue.
4. Use the generated app and owner credentials in the relay's private configuration below. QR enrollment alone does not choose a Home Chat or start the service. Both receivers check the menu once on the first verified binding, so manually provisioned apps also receive the commands. The local `--check` remains offline. Menu errors leave ordinary chat available and do not trigger another registration attempt on every message.

## Configure an isolated instance

1. Follow the [base setup](../README.md) and [paired client setup](native-answers.md). Use one dedicated application, one Orca Bot, one Home Chat and a private working directory. Install the staged binary as described in step 3 above. Do not run two receivers on one application. Subscribe to message receipt and card callbacks.
2. In the private config.toml add the following values to the indicated existing sections. Obtain IDs from the target app and trusted tenant records. The owner chat is the app's private conversation with the specified owner. Create the attachment directory with mode 0700 in the dedicated Bot workspace.
3. Enable runtime.enabled for images and owner controls. Group routing is off until you create groups.enabled. Setting test_group restricts routing to that private group with one human and one bot. If test_group is omitted, enabling groups.enabled accepts owner mentions in all internal groups in the same tenant. The gateway checks eligibility on admission and before replying. Group content may share context with the Home Chat.
4. From the instance directory run `python3 -B "$SRC/cc_relay.py" --check`, then `python3 -Bu "$SRC/cc_relay.py"`. Use the same working directory and entrypoint with a user service. The check acquires the instance lock. Only use it while the service is stopped.
5. Open the owner chat, send /connect and /panel, and tap an item. Start with synthetic data. A connection or auth failure must be resolved before switching any other app.

```toml
[feishu]
# ... app_id, app_secret, owner_open_id ...
tenant = "REPLACE"
owner_chat = "oc_REPLACE"
test_group = "oc_REPLACE"

[orca]
# ... label, bot, home ...
attachment_dir = "/path/to/dedicated/bot/received"
```

## Behavior

| Input | Result |
| --- | --- |
| Ordinary DM, slash commands, control cards | Existing routing, identity checks and native actions. Only ordinary messages and explicit steering deliver conversational input. Commands and controls never become plain chat prompts. |
| Private image or rich post | Image bytes from the source message are validated, then uploaded using the paired Orca client. |
| Private file, Opus audio or video | The gateway accepts up to 512 MiB per file with a five-minute download deadline. On a server supporting Range it writes chunks of at most 2 MiB to a private temporary file, then publishes a randomized path only after checking the length. The Relay verifies SHA-256 and sends the name, byte count and path to Orca for acknowledgment. The same limit does not apply to inline images. This is file transport. It does not include a speech recognizer or video transcription service. |
| /media | Return the most recent non-image file (up to 30 MiB) to the same DM within one hour if its digest still matches. Return the original safe display name when available. The name on disk is always generated locally. Downloaded files stay in the private folder until the operator removes them. |
| Explicit quote | Read the selected message only in the source chat. In a pinned private conversation, a direct reply to an image or image-bearing post from the owner or the bot includes the original image bytes. Fetch each image with the ID of the message that owns it. Newly attached and quoted images share the same limits (six images, 10 MiB each, 20 MiB total). Group quotations and history remain text-only. Control commands are excluded. |
| [history] followed by a space and a question | In the DM, request bounded context and exclude command rows. In a group, only re-read up to three previously addressed owner mentions from the last hour in this topic. No group history request is made. Empty or inaccessible context blocks dispatch. |
| Owner @ in test group | No group follow. Only a verified result may be sent once to the original message in its thread. See [group routing](groups.md). |

Only the owner can access the staging directory. The relay does not mount or launch files. The Feishu client and service may have additional file limits. Slow transfers can delay subsequent actions. For an over-limit or failed download, the DM shows an attachment-specific notice and no chat prompt is sent.

The gateway shares a private Unix socket pair with its parent. Inbound events are durably written to the private inbox before acknowledgment. The router persists per-message tickets, Home Chat cursors and CardKit sequence numbers. A missing CardKit entity before message creation falls back to an inline card. A missing delivery acknowledgment is never a reason to issue a second Orca prompt. Rich replies use cc-connect formatting. Panel and form content preserves the Orca action names and original Feishu component types.

## Context and limits

Replies can quote a message from the same chat. Private history only reads the pinned owner’s earlier messages in that DM or thread. It deduplicates pages, omits the trigger and slash commands, bounds the result to 12 messages and 6,000 characters, and shortens older messages. No external summarizer is involved. Group context uses only explicit quotations and stored references to eligible owner mentions. It does not request a list of all group messages.

The Linux service uses the same working directory and private user as the Orca host. The compiled gateway gets its configuration through an inherited socket. Do not run it directly except for `--version`. Its send receipts distinguish upload keys from message-bound resource keys. Keep application secrets, pairing material and the instance's database outside this checkout.

## Operations

Stop the dedicated test service to disable it. A return to the standard receiver requires the app, owner, Home Chat and DM to be rechecked, particularly if test-group restrictions must be preserved. The standard receiver does not implement this lab's single-group allowlist. Do not enable group forwarding on another receiver without reviewing its eligibility policy.
