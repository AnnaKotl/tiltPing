# Contributing to tiltPing

English and Ukrainian are welcome. You can help by reproducing a bug, improving
a setup step, adding an offline test or sending a focused code change.

## Start with the right channel

- [Report a bug](https://github.com/AnnaKotl/tiltPing/issues/new?template=01-bug.yml)
  with your version, platform, steps and expected result.
- [Propose a feature](https://github.com/AnnaKotl/tiltPing/issues/new?template=02-feature.yml)
  by describing a task and what would make it easier.
- [Ask a question](https://github.com/AnnaKotl/tiltPing/issues/new?template=03-question.yml)
  if [Setup](SETUP.md) leaves something unclear.
- [Report security or privacy risks privately](SECURITY.md). Keep them out of issues and pull requests.

Search [existing issues](https://github.com/AnnaKotl/tiltPing/issues) first.
For a new marketplace, data collection, storage change or large redesign,
discuss the proposal before investing in implementation. Small fixes can go
straight to a pull request.

## Send a change

1. Fork the repository, clone your fork and create a branch from current upstream
   `main`. You do not need write access to tiltPing.
2. Keep one problem per change. Add a regression test for a bug and update the
   instructions if behavior changes. Use English for technical documentation.
3. Use fictional searches, sellers and messages. Use `watch.example.json` as a
   reference. Keep credentials, sessions, local databases, real chat content,
   personal configuration, logs and generated builds out of Git and attachments.
4. Run relevant checks below. Inspect `git diff --cached` before committing.
   Push your branch to your fork and open a pull request against `AnnaKotl/tiltPing:main`.
5. Describe what changed, how you tested it and what remains unverified. Link
   the issue when available. For visual changes, include a screenshot with
   synthetic data and check Ukrainian and English in both themes.

## Run checks

Use Python 3.13 and separate virtual environments. The shared tests are in
`tests/`, Desktop checks in `desktop/checks/` and the scheduler test in
`scheduler/test.mjs`. Install dependencies first. The tests use temporary state, mock
services and local connections. No live account, deployment or notification
is needed.

For shared code, run from the repository root in a POSIX shell with Node.js.

```sh
python -m pip install -r requirements.txt ruff==0.17.8
python -m pip check
python -m ruff check --isolated --select E9,F .
python -B -m unittest -q
node scheduler/test.mjs
sh -n start.sh && bash -n .github/railway.sh
```

For Desktop use the [build environment](SETUP.md#build-and-verify) on Windows
x64 or Apple Silicon macOS. Stop before downloading upstream sources or
packaging unless your change needs those steps.

```sh
python -m desktop.checks -q
python -m unittest -q desktop.checks.distribution_checks
python desktop_app.py --smoke-test
```

For a dependency change, verify upstream versions and hashes. Check both
platforms, the bootstrap and build pins, third-party notices and the
[corresponding sources](DISTRIBUTION.md) before proposing a release.

## Review and licensing

The [contribution workflow](.github/workflows/contributions.yml) tests pull
requests without a production environment. External workflows need maintainer
approval to run. Approval to run tests does not imply acceptance. The owner
decides which changes to merge and may ask for revisions or close a proposal.
Changes to service files can deploy after they reach `main`.

Submit only work you have the right to contribute. Your original code and
technical documentation contributions are licensed under [AGPL-3.0-only](LICENSE).
Identify third-party material and its terms. See [artwork and brand rights](NOTICE.md)
and the [code of conduct](CODE_OF_CONDUCT.md).
