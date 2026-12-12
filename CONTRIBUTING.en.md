# Contributing

**English** · [中文](CONTRIBUTING.md)

## Scope

songforge is **skill + CLI** only: the audit and feasibility report, deployment adapted to the machine, batch generation and delivery. The engine lives in `vendor/ace-music` (an upstream subtree); touch it sparingly.

## Local setup

```sh
git clone https://github.com/TryWorld2026/songforge.git
cd songforge
```

Only engine changes need a build:

```sh
cd vendor/ace-music
cargo build --release --locked   # Rust 1.89+; Windows needs VS Build Tools
```

Documentation and script changes need no build.

## Run these before opening a PR

| Command | What it does | Safe to run locally? |
|---|---|---|
| `sh scripts/check-doc-refs.sh` | Every script a document mentions must exist | Yes |
| `sh tests/deploy-smoke.sh` | POSIX deploy smoke test (stub binaries and a temporary directory; never touches a real install) | Yes |
| `tests/deploy-windows-smoke.ps1` | Windows release-package install smoke test | **Do not run it on a machine that already has songforge installed**: it calls `deploy.ps1`, which writes User-level environment variables. CI or a clean machine only |

CI (`.github/workflows/lint.yml`) runs: shell syntax and shellcheck (error level), PowerShell parsing and UTF-8 BOM, Python syntax, the document-reference check, and both deploy smoke tests.

## When you change vendor/ace-music

- It is an upstream git subtree; sync it with `git subtree pull --prefix vendor/ace-music upstream main --squash`. Files we changed may conflict during a sync.
- Record every change in the modification list in `NOTICE` (Apache-2.0 clause 4 requires modified files to be marked).
- After changing Rust, rebuild and run `cargo test --locked`.

## Commit messages and PRs

- Commit messages are in Chinese with a prefix: `feat:` / `fix:` / `docs:` / `ci:` / `chore:`.
- Keep PRs small and focused; say what changed, why, and how it was verified.
- Versions: the crate version matches the release tag; the `version` in the SKILL.md frontmatter is the skill's own version.

## Licence

The code in this repository is Apache-2.0. Under Apache-2.0 clause 5, contributions are licensed under the same terms by default.
