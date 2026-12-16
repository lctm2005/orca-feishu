# Roadmap

**English** · [简体中文](ROADMAP.zh-CN.md)  /  [Project home](README.md)

The priorities below describe planned work. For features available today, see the [setup guide](README.md#quick-start).

## Priorities

| Priority | Goal | How to verify it |
| --- | --- | --- |
| 1 | Reproducible installation | A second operator can follow the README on a clean host, open the panel, receive a formatted reply, and pause forwarding. |
| 2 | Orca compatibility | Test journal fixtures for each supported version. Suspend forwarding on an unexpected schema. Adopt a public read API once it provides stable cursors. |
| 3 | Item answers | Verify submission receipts in an isolated tenant. Pursue an upstream permission limited to answering questions. Keep preview as the default. |
| 4 | Operations | Let operators configure retention for expired tickets, check health without credentials, and export redacted diagnostics. |
| 5 | Optional Orca plugin | Prototype a settings and status panel with revocable access to one instance. Delivery must continue when the laptop is offline. |

## Release checklist

- [ ] Run the [offline suite](CONTRIBUTING.md#run-the-offline-tests) across supported versions. Review the lockfile and dependency advisories.
- [ ] Use a disposable bot in an isolated tenant to test formatting, duplicate events, reconnection, and stale cards.
- [ ] Inspect the full diff for private paths, logs, identifiers, and secrets. Document compatibility and breaking changes.
- [ ] Once the smoke test passes, tag the release and publish the tested versions, installation steps, upgrade procedure, and rollback instructions.
