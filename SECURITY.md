# Security

**English** · [简体中文](SECURITY.zh-CN.md)  /  [Project home](README.md)

## Report a vulnerability

Submit a [private vulnerability report](https://github.com/lctm2005/orca-feishu/security/advisories/new) with affected versions, impact, and a reproduction using synthetic data. If private reporting is unavailable, open an issue asking for a private contact. Keep the details out of the public issue.

Never include credentials, pairing links, QR codes, configuration files, real identifiers, or transcripts in reports.

## Who can act as the bot

The bound Feishu owner can start work with the Orca agent’s permissions through an ordinary message. Use a dedicated bot, a least-privileged OS account, and an authorized tenant. Separate personal and work contexts into distinct apps, instances, bots, and Home Chats.

| Feature | Access and exposure |
| --- | --- |
| [Reply forwarding](docs/architecture.md) | Any new visible Home Chat reply can reach the owner’s DM, including work started elsewhere. The journal reader opens the database read-only, but the OS account may have broader access. |
| [Owner pairing](docs/native-answers.md) | The grant covers workspace access beyond answering questions. Protect `answer.link` as a credential. |
| [Live controls](docs/runtime.md) | A single tap can stop a task or approve a tool once. Queue previews and approval details may appear in local state and in Feishu. |
| [Group routing](docs/groups.md) | Off by default. Owner mentions can trigger replies across internal groups in the same tenant. A reply may reveal private Home Chat context even when delivered to the right thread. |
| [Go gateway](docs/cc-gateway.md) | The gateway reads a selected same-chat quote or explicitly requested history. Group history uses saved references to eligible mentions. Review upstream changes before changing the pinned revision. |

## Protect local state

The [floating menu](docs/floating-menu.md) lets the owner open pending items and send DM messages to a verified worker session. Tap **↩ Home** or send `/home` to return. Group requests keep using Home Chat. Task titles and status reach Feishu. Marking an item done or canceled closes it and may end its task.

1. Keep each instance outside the checkout. Set directory permissions to `0700` and configuration permissions to `0600`. Protect backups to the same standard.
2. Plan retention for the temporary inbox and plaintext SQLite records. These include bindings, cursors, event IDs, card snapshots, draft choices, and notes. Expiring a ticket does not erase its contents.
3. Account for the group ledger. It stores message IDs, a random tag, a prompt digest, and delivery metadata. Group input also enters Home Chat.
4. Treat downloaded files and their names as untrusted. Monitor disk space and remove files according to your retention policy. Files remain on disk after `/media` expires.

## Revoke access

**`/detach` only pauses forwarding.** Group requests and an existing device grant can remain active.

1. Stop the instance and restrict the app’s availability in Feishu.
2. Revoke or rotate the app credentials.
3. Revoke the paired device in Orca separately. Check for other instances using the same grant before revoking it.
4. Remove the revoked local link. To disable group routing independently, remove `groups.enabled` and restart the instance.
