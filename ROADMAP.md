# Roadmap

| Priority | Work | Completion criterion |
| --- | --- | --- |
| 1 | Clean installation | A second operator can configure a fresh instance, open a panel, receive a formatted reply and stop following using the README. |
| 2 | Orca compatibility | Test journal fixtures from each supported version, fail closed on schema drift and prefer public read APIs when they expose stable cursors. |
| 3 | Decision handoff | Validate a separately authorized owner client or an upstream scoped API. Require explicit confirmation, original question ID, idempotency, stale rejection and a verified receipt. Keep preview as the default. |
| 4 | Operations | Add configurable retention for expired tickets, a credential-free health command and a redacted diagnostics bundle. |
| 5 | Optional plugin | Prototype a status and configuration panel with revocable access to one instance. Keep background delivery independent of laptop uptime. |

## Release checklist

- Run offline tests on supported Python and Node versions. Inspect the lockfile and review dependency advisories.
- Verify on an isolated test tenant with a disposable bot. Check formatting, duplicate events, reconnection and stale cards.
- Review the complete Git diff for private paths, logs, identifiers and secrets. Document compatibility and breaking changes.
- Tag a release only after the smoke test. Publish installation, upgrade and rollback notes with the tested matrix.
