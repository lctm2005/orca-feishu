# Answer a pending Orca item from Feishu

**English** · [简体中文](native-answers.zh-CN.md)  /  [Project home](../README.md)

Use this guide for structured questions in `/needs` with up to five prompts. Forms open in preview mode until you pair an owner client. For questions from a running session or tool approvals, see [Live controls](runtime.md).

## Reading the choices

Each alternative, such as P0 or P1, has its own shaded block. Collapsing the comparison leaves the closing note and answers visible. The dropdown contains the actual answers. Longer choices and lists of three to eight options appear in full above the dropdown, with the recommended answer starred and listed first. Choose the matching letter in the dropdown. Nothing is preselected. Larger sets or cards near the size limit use a compact layout.

## What the owner sees

1. Send `/needs` and open a fresh item card. Older cards may support preview only.
2. Choose an answer or select **其他（自填）** (Other) and type directly below that question. A multi-select question accepts listed options plus one custom answer. No option is preselected.
3. Add a note if needed. The final note applies to the entire form and never replaces an answer.
4. Tap **提交到原事项** (Submit to original item) once. This can resume work. Older **核对答案** (Review answers) cards require a separate confirmation.
5. Look for **已提交** (Submitted) and an Orca event ID. If the receipt is missing, inspect the original item before taking further action.

## Build the optional client

Use the Linux host running Orca **1.4.305**, Node.js 22.16+, and a clean source tree. The build imports the [Orca client and reply formatter](https://github.com/stablyai/orca/tree/v1.4.305/src/shared) under the [upstream license](../native/orca-api.LICENSE).

```sh
src="$HOME/.local/share/orca-feishu"
upstream="$HOME/.local/share/orca-answer-source"
git clone --filter=blob:none --sparse --depth 1 --branch v1.4.305 https://github.com/stablyai/orca.git "$upstream"
git -C "$upstream" sparse-checkout set src/shared src/main/bots src/main/sqlite src/main/native-chat/agent-session-attachments src/main/diagnostics
npm ci --prefix "$src/native" --ignore-scripts
bash "$src/native/test-store.sh" "$upstream"
```

The script builds the client and tests an in-memory store. It leaves the running instance untouched and sends no messages.

## Pair on the Orca host

> [!WARNING]
> **The device grant includes workspace access.** Anyone holding `answer.link` can use that grant. Protect the OS account, use a separate pairing for each trust boundary, and keep links out of logs and chat.

Confirm the server is already bound to `--bind 127.0.0.1`. Creating a link with other settings may broaden the listener. The client accepts a direct loopback connection only and requests no desktop control.

Run `orca-ide pair devices --environment local` first. Orca can reuse an unused offer. If one belongs to another user or service, leave it untouched. With the operator’s authorization, disable shell tracing and pipe the offer directly into the client from the private instance directory.

```sh
(
  set -e
  cd "$HOME/.local/state/orca-feishu/demo"
  umask 077
  test ! -e answer.link
  orca-ide pair --environment local --address 127.0.0.1 --json |
    node "$src/native/client.cjs" pair
)
```

After an `ok` response, verify the device in Orca’s active links. The receiver detects the saved file when it creates the next card. Open `/needs` again to check the submit button.

## Disable pairing

Stop the instance, revoke the specific device in Orca, and remove its local `answer.link`. Restart the instance and open a new card to verify preview mode. Sending `/detach` leaves the grant in place.

## Assurance and limits

| Stage | Checks |
| --- | --- |
| Card callback | Validate app, tenant, owner, DM, original message, and fresh card reference. Map opaque option values back to the original labels. |
| Before submission | Recheck assignment, chat, version, and question digest. The client rereads the item and uses Orca’s own answer formatter. |
| Write and receipt | Send the item UID, question event ID, and deterministic request ID to the [native owner endpoint](https://github.com/stablyai/orca/blob/v1.4.305/src/main/runtime/rpc/methods/bots-items-owner-comment.ts). Orca rejects replaced questions and deduplicates repeated requests. |

The service checks item activity for missing receipts when possible. If the outcome remains uncertain, it blocks another attempt. Ask the owner to inspect the original item in Orca.
