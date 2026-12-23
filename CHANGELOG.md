# Changelog

**English** · [简体中文](CHANGELOG.zh-CN.md) · [README](README.md)

## [0.3.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.3.0) · 2026-12-23

- Register review threads from Codex and Claude Code with either automatic or explicit submission receipts.
- See open items alongside subtasks on progress cards and in `/status`. Status icons now match `/panel`.
- Compare alternatives in separate shaded blocks. Expanded answer lists put the recommended choice first and mark it with a star. No answer is preselected.
- Watch the 18-second Feishu walkthrough in either README and see where each component runs in the deployment diagram.

Run `npx orca-feishu@0.3.0 --no-setup` to update the files, then [restart each bot](README.md#upgrade-an-existing-installation). Review handoff remains opt-in.

## [0.2.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.2.0) · 2026-12-22

### Added

- [Review thread handoff](docs/review.md) can notify the originating Orca chat or its coordinator about late Feishu feedback. It recognizes confirmed submission receipts and accepts explicit receipts from other workflows.
- The optional systemd timer follows each registered thread for 14 days. It records existing replies as a baseline, groups edits and new replies, and holds uncertain deliveries for inspection.
- Botmux replies from the sending app require matching thread and delivery evidence. Group text stays out of the notification.

### Upgrade notes

Run `npx orca-feishu@0.2.0 --no-setup` to upgrade the local files. Existing installations keep their current behavior. Review handoff requires a separate private configuration, an authenticated Lark CLI profile, and zstd. Preview the binding before starting the timer.

## [0.1.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.1.0) · 2026-12-16

- Added guided Linux installation and Feishu pairing.
