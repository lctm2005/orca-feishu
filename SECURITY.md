# Security

Treat the approved Feishu identity as a remote operator of the connected agent. An ordinary message can trigger whatever the agent is allowed to do. Use a dedicated bot, a least-privileged OS account and an authorized tenant. Keep personal and work traffic separate. Do not point instances from different trust domains at the same Home Chat.

- Keep credentials and the instance directory outside the checkout. Use mode 0600 for configuration and 0700 for the directory. Never include real identifiers, transcripts, pairing URLs or config files in issues.
- The inbox temporarily stores inbound messages. SQLite stores the binding, cursors, event IDs and card snapshots, which can include sensitive text. They are local plaintext and may persist after a ticket expires. Protect backups and plan retention.
- The local journal is opened read-only. The OS account has wider access than the query. The optional [owner pairing](docs/native-answers.md) grants workspace access. Protect answer.link as a credential and revoke it separately. Review tickets contain draft choices and optional notes. Expiry stops use, not storage.
- To revoke access, stop the service, revoke or rotate the app credentials and restrict app visibility. `/detach` pauses forwarding only.

Report vulnerabilities privately via [GitHub security advisories](https://github.com/lctm2005/orca-feishu/security/advisories/new). Use synthetic examples. If private reporting is unavailable, open an issue requesting a private contact without disclosing details.

With [runtime controls](docs/runtime.md) enabled, an authorized owner can stop work and act on once-only tool approvals in one tap. The client retrieves message images with the bot token from the official resource endpoint and accepts only supported image formats. Treat the working directory as private. Local state and the Feishu DM may contain approval details and queue previews.

[Group routing](docs/groups.md) is disabled by default. Enabling it authorizes automatic replies to the owner's mentions in every same-tenant internal group the bot joins. Group tasks share Home Chat context. Routing checks cannot detect every private fact in model output. Only enable this for a shared trust boundary. The group task ledger stores message identifiers, a random tag, a prompt digest and delivery metadata locally. Group inputs are also visible to the Home Chat. Removing the marker disables group handling independently of DM forwarding.

The [cc-connect gateway](docs/cc-gateway.md) reads only a selected same-chat quotation or an explicit history request. Its group history is limited to stored references to eligible mentions. File transfers use a private directory. Treat all contents and filenames as untrusted input. The receiver keeps downloaded files after /media expires. Monitor free space, apply your own retention policy and protect backups. Review upstream changes before updating the pinned Git commit.
