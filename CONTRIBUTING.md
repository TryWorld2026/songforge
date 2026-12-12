# 贡献指南 · Contributing

**English summary** — fork and branch, keep changes small, and run `sh scripts/check-doc-refs.sh` and `sh tests/deploy-smoke.sh` before opening a PR. Never run `tests/deploy-windows-smoke.ps1` on a machine that already has songforge installed: it calls `deploy.ps1`, which writes User-level environment variables. `vendor/ace-music` is an upstream subtree, so touch it sparingly and record every change in `NOTICE`. Contributions are licensed under Apache-2.0.

## 范围

songforge 只做 **skill + CLI**：体检与可行性报告、按机器适配的部署、批量出歌、交付。引擎在 `vendor/ace-music`（上游子树），改它要克制。

## 本地准备

```sh
git clone https://github.com/TryWorld2026/songforge.git
cd songforge
```

只有改引擎才需要编译：

```sh
cd vendor/ace-music
cargo build --release --locked   # Rust 1.89+，Windows 需要 VS Build Tools
```

只改文档或脚本不需要编译。

## 提交前跑这些

| 命令 | 作用 | 能本地跑吗 |
|---|---|---|
| `sh scripts/check-doc-refs.sh` | 文档里引用的脚本必须存在 | 可以 |
| `sh tests/deploy-smoke.sh` | POSIX 部署冒烟（桩二进制 + 临时目录，不碰真实安装） | 可以 |
| `tests/deploy-windows-smoke.ps1` | Windows 发布包安装冒烟 | **不要在已装 songforge 的机器上跑**：它会调用 `deploy.ps1`，后者会写 User 级环境变量。只在 CI 或干净机器上跑 |

CI（`.github/workflows/lint.yml`）会跑：shell 语法与 shellcheck（error 级）、PowerShell 解析与 UTF-8 BOM、Python 语法、文档引用检查、两个部署冒烟。

## 改 vendor/ace-music 时

- 它是上游的 git subtree，同步用 `git subtree pull --prefix vendor/ace-music upstream main --squash`；我们改过的文件在同步时可能冲突。
- 每改一处，都要在 `NOTICE` 的改动清单里记一笔（Apache-2.0 第 4 条要求标明改过的文件）。
- 改了 Rust 之后重新编译，并跑 `cargo test --locked`。

## 提交信息与 PR

- 提交信息用中文，带前缀：`feat:` / `fix:` / `docs:` / `ci:` / `chore:`。
- PR 保持小而聚焦，说明改了什么、为什么、怎么验证的。
- 版本号：crate 版本与 release tag 对齐；`SKILL.md` frontmatter 里的 version 是 skill 自己的版本。

## 许可

本仓库代码是 Apache-2.0。按 Apache-2.0 第 5 条，贡献默认以同一许可授权。
