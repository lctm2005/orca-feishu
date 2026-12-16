# Contributing

**English** · [简体中文](CONTRIBUTING.zh-CN.md)  /  [Project home](README.md)

Use synthetic data for tests, examples, and screenshots. The offline suite runs without an Orca account or Feishu credentials.

## Run the offline tests

From the repository root, use Node.js 22 and Python 3.11 or 3.13 to match the [CI workflow](.github/workflows/test.yml).

```sh
npm ci --ignore-scripts
python3 -B -m unittest discover
node --test test_receive.cjs
```

For changes to the paired client, also run the [native store tests](docs/native-answers.md#build-the-optional-client). Use an isolated bot and test tenant for any live checks.

## Prepare a pull request

1. Describe the problem, the expected behavior, and how to reproduce it. Keep each pull request focused on one change.
2. Add a regression test. For card callbacks, verify that a stale card, a different owner, or a forged action cannot send a prompt. For forwarding, cover retries and the point at which the cursor advances.
3. Include the commands you ran and their results. For documentation changes, update both language versions and check their links.
4. Review the diff for credentials, real identifiers, transcripts, and private paths.

Use [private reporting](SECURITY.md#report-a-vulnerability) for security issues. Contributions are distributed under the [MIT license](LICENSE).
