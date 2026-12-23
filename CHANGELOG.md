# Changelog

**English** · [简体中文](CHANGELOG.zh-CN.md) · [README](README.md)

## Unreleased

- [Review handoff](docs/review.md#verify-registration) recognizes Codex `shell` entries for both automatic and explicit receipts alongside Claude Code `Bash` entries.

## [0.2.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.2.0) · 2026-12-22

### Added

- [Review thread handoff](docs/review.md) can notify the originating Orca chat or its coordinator about late Feishu feedback. It recognizes confirmed submission receipts and accepts explicit receipts from other workflows.
- The optional systemd timer follows each registered thread for 14 days. It records existing replies as a baseline, groups edits and new replies, and holds uncertain deliveries for inspection.
- Botmux replies from the sending app require matching thread and delivery evidence. Group text stays out of the notification.

### Upgrade notes

Run `npx orca-feishu@0.2.0 --no-setup` to upgrade the local files. Existing installations keep their current behavior. Review handoff requires a separate private configuration, an authenticated Lark CLI profile, and zstd. Preview the binding before starting the timer.

## [0.1.0](https://github.com/lctm2005/orca-feishu/releases/tag/v0.1.0) · 2026-12-16

- Added guided Linux installation and Feishu pairing.
