# Answer a pending Orca item from Feishu

This optional client targets **Orca 1.4.305** on a Linux host already bound to loopback. Without a local pairing file, forms remain previews. Only enable this for a dedicated, trusted owner and a bot whose tasks may be resumed by that person.

## What the owner sees

1. Open `/needs` and choose an item with a structured question. Older cards may only support preview. Open a fresh one.
2. Use the dropdown for every choice question, even a single yes/no question. Multi-select fields allow several choices. Recommended options are labeled but never preselected. Add an optional note in the same form, then tap **核对答案**.
3. Check the bot, item number, all answers and the note. **提交到原事项** authorizes one write and may resume the task. **修改草稿** reopens the question. Returning to the panel abandons the review.
4. Look for **已提交** with an Orca event ID. If the response is uncertain, check the original item before taking any further action. A review expires after 15 minutes.

This covers structured Needs you questions with up to five prompts. It does not resolve arbitrary worker gates, permissions, free-standing requests or automation approvals. No agent send, plain comment or manual status change is used for submission. Orca itself notifies the responsible chat when it records an answer.

## Build the optional client

The build imports the original [Orca client and reply formatter](https://github.com/stablyai/orca/tree/v1.4.305/src/shared) under the [upstream license](../native/orca-api.LICENSE). Use a clean, trusted source tree and Node 22.16+.

```sh
src="$HOME/.local/share/orca-feishu"
upstream="$HOME/.local/share/orca-answer-source"
git clone --filter=blob:none --sparse --depth 1 --branch v1.4.305 https://github.com/stablyai/orca.git "$upstream"
git -C "$upstream" sparse-checkout set src/shared src/main/bots src/main/sqlite src/main/native-chat/agent-session-attachments src/main/diagnostics
npm ci --prefix "$src/native" --ignore-scripts
bash "$src/native/test-store.sh" "$upstream"
```

The test exercises a disposable in-memory Orca store. It never opens your instance or sends a message.

## Pair on the Orca host

**The pairing grants workspace access beyond answering questions.** Anyone with the file can exercise the underlying grant. Protect the entire OS account. Use a dedicated pairing per trust boundary. The code accepts only a direct loopback endpoint and does not request desktop control. The server itself must be configured separately.

Check that the existing server has a fixed `--bind 127.0.0.1`. On other configurations, creating a link may widen the listener. Check `orca-ide pair devices --environment local` before pairing. Orca may reuse an unused offer. Never consume an offer intended for another person or service. Do not publish or paste an access link into a chat.

With operator authorization, in a private instance directory, pipe the offer directly to the client. Do not run the command with shell tracing or logging of pipeline contents.

```sh
cd "$HOME/.local/state/orca-feishu/demo"
umask 077
test ! -e answer.link && orca-ide pair --environment local --address 127.0.0.1 --json | node "$src/native/client.cjs" pair
```

An `ok` response means the client checked host capabilities and saved the link. Check the new device in Orca's active links. The running bridge detects the file when it builds a new card. To disable, stop the instance, revoke that specific device in Orca, and remove its local link. Restart without the link to restore preview mode. Pausing reply forwarding does not revoke the pairing.

## Assurance and limits

The bridge checks the owner, tenant, application and DM, the original message and a fresh callback reference. The draft stays on the host. Just before writing, it checks the item's assignment, chat, version and question digest. The paired client reads the original item again, formats answers using Orca's own rules and sends the original UID, question event ID and deterministic request ID to [the native owner endpoint](https://github.com/stablyai/orca/blob/v1.4.305/src/main/runtime/rpc/methods/bots-items-owner-comment.ts). Orca rejects a replaced question and deduplicates a repeated request. Missing receipts are reconciled against item activity where possible. Uncertain attempts remain blocked to prevent duplicate actions. Contact the owner through Orca if recovery is needed.
