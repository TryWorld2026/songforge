# songforge

**中文** · [English](README.en.md)

[![release](https://img.shields.io/github/v/release/TryWorld2026/songforge)](https://github.com/TryWorld2026/songforge/releases/latest)
[![license](https://img.shields.io/github/license/TryWorld2026/songforge)](LICENSE)
[![lint](https://github.com/TryWorld2026/songforge/actions/workflows/lint.yml/badge.svg)](https://github.com/TryWorld2026/songforge/actions/workflows/lint.yml)
[![platform](https://img.shields.io/badge/platform-Windows%20x86__64%20prebuilt-2EA44F)](https://github.com/TryWorld2026/songforge/releases/latest)

![songforge](./docs/social-preview.png)

**把一句话变成本机生成的整首歌。**

songforge 是给 AI agent 用的本地音乐生成 skill + CLI：先体检你的机器、出可行性报告，能跑就按硬件适配部署，然后用自然语言出歌。引擎是 [ACE Music](https://acemusic.ai) V1 Flash（Apache-2.0），产品、CLI 和交付流程是 songforge 自己的。

> 48 kHz 立体声 · 最长 10 分钟 · 30 种语言演唱 · 纯本地推理

只做 **skill + CLI**：不启用 ACE Music 自带的网页界面，也不生成网页试听页，交付的是音频文件。

## 三步上手

1. **装成 skill**（Claude Code / Codex / OpenCode 都认 SKILL.md）

   ```sh
   git clone https://github.com/TryWorld2026/songforge.git ~/.agents/skills/songforge
   ```

2. **体检** — 对 agent 说：

   > 帮我看看这台电脑能不能跑本地音乐模型

3. **出歌**

   > 装一下，然后做一首赛博朋克风的

Windows x86_64 有预编译包，`deploy.ps1` 会优先装它（装的是最新发布，校验 sha256）；macOS / Linux 暂无预编译，部署会回落上游构建。

---

## 为什么需要它

上游项目 [ACE-Music-V1-Flash](https://github.com/ACE-Music/ACE-Music-V1-Flash) 本身很完整，但在真实机器上落地会撞上几堵墙：

- 8 GB 显卡按默认配置会 **OOM**，必须开 `--staged` 并调高音频显存预算
- Windows 上 vLLM 的编译缓存路径会 **超过 MAX_PATH**，引擎直接退出
- 国内网络下 Hugging Face 只有 0.4 MB/s，PyTorch 的 cu130 轮子也一样，13 GB 模型能下一天
- `uv sync --frozen` 会忽略 `--find-links`，直接按 lock 里的 URL 下载，换源无效

songforge 把这些做成**条件触发的适配逻辑**：体检测出来才处理，网络好、显存大的机器完全不受影响。

## 手动用（不走 agent）

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts/audit.ps1 -TargetDrive D
powershell -ExecutionPolicy Bypass -File scripts/deploy.ps1 -InstallDir D:\AI\acemusic
```

```sh
# macOS / Linux
sh scripts/audit.sh --drive "$HOME"
sh scripts/deploy.sh --prefix "$HOME/.local"
```

## 硬件门槛

| 配置 | 结论 | 说明 |
|---|---|---|
| NVIDIA ≥ 10 GB | GO | 流式，边写边播 |
| NVIDIA 8 GB | GO (staged) | 模型轮流上显存，慢一些但能出歌 |
| Apple 统一内存 ≥ 18 GB | GO | MLX 后端 |
| Apple 16 GB | GO (staged) | 需要更多磁盘余量 |
| AMD ≥ 12 GB | GO | Linux 走 ROCm vLLM，Windows 走 nanovllm |
| 纯 CPU | 勉强 | 有 cpp 后端，但慢到不实用 |
| 显存 < 8 GB | NO-GO | 出报告，建议在线版 |

磁盘：模型 8.5–13 GB，加环境约 20 GB。内存建议 ≥ 16 GB。

## 仓库结构

```
SKILL.md                     agent 读的主流程（四阶段）
SKILL.en.md                  英文版（agent 实际加载的是 SKILL.md）
CONTRIBUTING.md              贡献指南
CONTRIBUTING.en.md           英文版
CHANGELOG.md                 版本变化
references/
  audit.md                   体检项与阈值
  report-template.md         可行性报告模板
  deploy-windows.md          Windows 全流程 + 坑
  deploy-macos.md            Apple silicon / MLX
  deploy-linux.md            Linux / NVIDIA / AMD
  network.md                 镜像、测速、PyTorch 轮子、代理
  prompting.md               提示词写法
  troubleshooting.md         错误 → 原因 → 修法
  en/                        英文版参考文件
scripts/
  audit.ps1 / audit.sh       体检，输出 JSON + Markdown
  deploy.ps1 / deploy.sh     按本机实测的源与显存选参数部署
  batch.ps1 / batch.py       JSONL 清单批量出歌
  torch-mirror.ps1           国内网络下换 PyTorch 轮子源（仅 Windows）
  check-doc-refs.sh          文档引用的脚本必须存在（CI 用）
  render-video.py            把一首歌渲染成播放器风格的 MP4
tests/
  deploy-smoke.sh            POSIX 部署冒烟（CI 用）
  deploy-windows-smoke.ps1   Windows 发布包安装冒烟（CI 用）
  render-video-smoke.py      视频渲染冒烟（CI 用）
docs/
  social-preview.png         README 首图
vendor/
  ace-music/                 上游源码（Apache-2.0，git subtree，已移除内嵌网页层）
```

## 源码与重编译

**Windows x86_64 有预编译的 songforge**（[release](https://github.com/TryWorld2026/songforge/releases/latest)，校验 sha256），`deploy.ps1` 会优先装它。macOS / Linux 没有预编译构建，脚本会回落到上游 ACE Music 的发布包并改名成 `songforge`：显示名仍是 ACE Music，该构建也内嵌网页层（skill 只用 CLI，不会启动它）。要拿到 CLI-only 的构建，按下面自己编译。

验证范围：Windows 的发布包、安装分支和出歌都验证过，其中发布包还在干净的 CI runner 上验证了安装、校验和与基本命令；但下模型 → 起服务 → 出歌这条链路还没有在全新的 Windows 机器上跑一遍。macOS / Linux 的部署脚本只在 CI 的桩测试里验证过逻辑，没有真机证据。

二次开发的代码在上游源码的子树里，不是另开的仓库：

```sh
# 编译 CLI（Rust 1.89+，Windows 需要 VS Build Tools）
cd vendor/ace-music
cargo build --release --locked
# 产物：vendor/ace-music/target/release/songforge.exe

# 同步官方更新
git subtree pull --prefix vendor/ace-music upstream main --squash
```

本 fork 与上游的差异：`daemon/web_files.rs` 不再把网页资源编进二进制，服务只提供 HTTP API。改这里之后要重新编译，并跑 `cargo test --locked`。

注意：运行时会按内嵌 Python 源码的 revision 分目录（runtime/<hash>/venv）。只改 Rust 复用现有运行时；改了 acemusic/ 下的 Python 或依赖锁，revision 会变，下次启动要重建一套约 4 GB 的环境。

## 命令行

```sh
# 一条命令出两个文件：track.flac 母版 + track.mp3（320k 分享版）
songforge run "solo piano, 72 BPM, melancholic" --duration 120 -o track.flac

songforge ps --json
songforge service start --staged
```

批量出歌用 JSONL 清单，一行一首：

```json
{"description":"solo piano, 72 BPM","duration":120,"seed":123,"name":"piano-01"}
{"description":"synthwave, 100 BPM","duration":180,"name":"synth-01"}
```

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts/batch.ps1 -Manifest prompts.jsonl -OutDir D:\AI\music
```

```sh
# macOS / Linux
python scripts/batch.py prompts.jsonl --out-dir ~/music
```

每首保存 flac + mp3，结果写 `results.jsonl`（id、时长、seed、路径、错误）。

内部仍沿用上游的 Python 包名和 `ACEMUSIC_*` 环境变量，这是为了不破坏模型加载、vLLM 插件和已有运行时；用户可见的命令、帮助和版本都是 songforge。

### 渲染成视频

把曲库里的一首歌渲染成播放器风格的 MP4（标题卡、环形声纹、圆形封面、歌词或歌曲信息、进度条）：

```sh
python scripts/render-video.py <歌曲 ID、前缀或完整标题> -o out.mp4
```

需要 numpy、Pillow 和 ffmpeg；songforge 自带的 Python 环境里前两者都有。

画面参数都从这首歌自己的数据推出来：速度决定声纹环的柱子数和粗细（60 BPM 48 根、188 BPM 141 根），亮度决定背景波纹的密度和柱子高光，圆封面跟着封面的主体裁，配色和 logo 里的波形取自封面与音频，背景波纹每帧跟着频谱变。所以每首歌的视频都不一样，不只是换个颜色。`--draft` 出 1280×720、15 fps 的预览档，长歌先看效果再出正式档。

引擎不提供逐行歌词时间，字幕时间是按字数估算的。要精确对齐：在曲库目录 `versions/<歌曲 ID>/` 放一个 `lyrics.lrc`（或用 `--lrc FILE`）；`--export-lrc out.lrc` 会把估算值写成 LRC，手改后再用 `--lrc` 渲染。

仓库构建的 songforge 还有 `songforge video <歌曲>` 子命令，参数是脚本的子集：`--output`、`--fps`、`--size`、`--title-card`、`--still`。

## 许可证

本仓库代码 **Apache-2.0**（与 `vendor/ace-music` 里的上游代码相同）。

ACE Music V1 Flash 的**模型权重**另有许可证（[ACE Music Community License](https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/blob/main/LICENSE)），不在仓库和发布包里，部署时由用户自行下载。商用前请自行确认。

## 致谢

模型与上游程序来自 [ACE-Music](https://github.com/ACE-Music/ACE-Music-V1-Flash)：looped transformer（Qwen3.5 2B）、DSpark 草稿模型、DiT + 卷积解码器。
