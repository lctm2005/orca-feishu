# Contributing

Use synthetic fixtures. Running the test suite requires neither an Orca account nor Feishu credentials.

```sh
npm ci --ignore-scripts
python3 -B -m unittest discover
node --test test_receive.cjs
```

Keep pull requests focused. Describe the failure, expected behavior and test coverage. Changes to callbacks must include a negative test showing that a stale card, changed owner or forged action cannot send a prompt. Changes to forwarding must test retries and cursor advancement. Test against an isolated bot before using live data.

Report security issues via [SECURITY.md](SECURITY.md). Contributions are distributed under the [MIT license](LICENSE).
