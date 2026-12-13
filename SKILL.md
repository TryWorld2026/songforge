---
name: songforge
description: 在本机部署并用 ACE Music V1 Flash 生成整首歌（48 kHz 立体声，最长 10 分钟）。当用户想在自己的电脑上做音乐、生成歌曲/配乐/游戏音乐/循环片段/纯器乐，或询问"我的电脑能不能跑本地音乐模型"时使用。包含硬件体检与可行性报告、按机器适配的安装部署、提示词编写、批量变体和成品交付。
metadata:
  version: "1.1.0"
  upstream: https://github.com/ACE-Music/ACE-Music-V1-Flash
  homepage: https://github.com/TryWorld2026/songforge
---

# songforge

在本机跑 ACE Music V1 Flash：一句描述 → 一整首歌。旋律、和声、编曲、人声、混音一起生成。

**范围：只用 skill + CLI。** 不启动、不依赖 ACE Music 自带的网页界面，也不生成网页试听页；交付物是音频文件，用系统播放器打开。

引擎是 [ACE Music](https://acemusic.ai) V1 Flash（Apache-2.0）；模型权重另受 ACE Music v1 Flash Community License 约束，发布包内附许可副本。

英文版：[SKILL.en.md](SKILL.en.md) 与 `references/en/`。skill 加载器读的是本文件，英文版供人和 agent 对照；两者不一致时以中文为准。

## 铁律

- **先体检再动手。** 没有报告就不下载任何东西。模型 8.5–13 GB，装错了是纯浪费。
- **不写死路径和参数。** 这台机器的目录、显存、网络和用户那台不一样，所有配置都从体检结果推出来。
- **不承诺质量。** 这是"编曲完成度"，不是母带完成度；人声能唱但不等于歌手。
- **模型权重有独立许可证**（ACE Music Community License），商用前让用户自己确认，不要替用户下结论。
- **装到的是哪个构建，取决于平台。** 本地有 fork 构建时优先用它；否则 Windows 装 songforge 自己的发布包（校验 sha256），macOS / Linux 回落上游 ACE Music 发布包并改名——显示名仍是 ACE Music，且内嵌网页层。交付时按 `songforge --version` 的实际输出说。
- **按验证范围说话。** Windows 的发布包、安装分支和出歌验证过，其中发布包还在干净的 CI runner 上验证了安装、校验和与基本命令；但下模型 → 起服务 → 出歌这条链路没有在全新的 Windows 机器上跑过一遍。macOS / Linux 的部署脚本只有 CI 桩测试，没有真机证据。用户问"能不能跑"时按这个范围答，不要说成三平台都验证过。

## 四个阶段

```
体检 → 报告 → [GO?] → 部署 → 验证 → 生成 → 交付
                  ↓
                [NO-GO] → 报告 + 替代方案，结束
```

---

## 阶段 1 · 体检

**先看有没有现成的。** 任何一步命中就跳过后续部署：

```sh
songforge --version        # 装了？
songforge ps --json        # 服务在跑？readiness=ready 就直接进阶段 3
```

没有就体检：

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts/audit.ps1 -TargetDrive D
```

```sh
# macOS / Linux
sh scripts/audit.sh --drive "$HOME"
```

脚本给两份输出：JSON（给程序）和 Markdown（给人）。按 `references/report-template.md` 写成报告文件（默认 `songforge-report.md`），放在用户当前目录。

判定阈值见 `references/audit.md`。三档：

| 结论 | 典型配置 | 部署策略 |
|---|---|---|
| **GO** | NVIDIA ≥10 GB · Apple 统一内存 ≥18 GB · AMD ≥12 GB | 正常流式部署 |
| **GO (staged)** | NVIDIA 8 GB · Apple 16 GB | 强制 `--staged`，音频显存预算调到 6–7 GB |
| **NO-GO** | 显存 <8 GB 且非统一内存 · 磁盘 <20 GB · 内存 <16 GB | 只出报告，给在线版或换机建议 |

报告必须回答四个问题：**能不能跑 / 用什么配置 / 大概多慢 / 卡在哪**。

---

## 阶段 2 · 部署

按操作系统读对应文档，照做，不要凭记忆改参数：

- `references/deploy-windows.md`
- `references/deploy-macos.md`
- `references/deploy-linux.md`
- 网络慢、镜像选择、PyTorch 轮子下不动：`references/network.md`

一键脚本（自己重新测速选源，并按本机显存写 `settings.json`；不读体检 JSON）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/deploy.ps1 -InstallDir D:\AI\acemusic
```

**部署完必须验证三件事**，缺一不可：

```sh
songforge hardware --json     # 1. 配置是否符合预期
songforge service start       # 2. 三个模型都能加载（Ready）
songforge run "solo piano, 60 BPM" --duration 10 -o smoke.flac   # 3. 真能出声
```

第 2 步失败就看 `references/troubleshooting.md`，按错误信息对照处理，**不要重复同一条失败命令**。

**在 agent / 新开的终端里跑命令，先把部署时的变量显式带进当前进程。** 宿主进程往往没继承刚写入的 User 级环境变量，漏掉就会踩两个坑：

```powershell
$env:PATH = [Environment]::GetEnvironmentVariable('PATH','User') + ';' + [Environment]::GetEnvironmentVariable('PATH','Machine')
$env:ACEMUSIC_RUNTIME_DIR = '<安装目录>\runtime'
$env:VLLM_CACHE_ROOT = '<短路径>'
$env:TORCHINDUCTOR_CACHE_DIR = '<短路径>\inductor'
$env:TRITON_CACHE_DIR = '<短路径>\triton'
```

- 漏缓存变量 → vLLM 退回 `%USERPROFILE%\.cache`，编译缓存超 260 字符，服务 `readiness=failed`（`lm.log` 里 `WinError 3 ... .cache\vllm`）
- 漏 `ACEMUSIC_RUNTIME_DIR` → `songforge run` 会在 `%LOCALAPPDATA%\acemusic` 重新装一套 runtime，看起来像卡住

macOS / Linux 上 `deploy.sh` 会把 `ACEMUSIC_RUNTIME_DIR` 写进 `~/.config/acemusic/env.sh` 并在启动文件里追加加载行，新开的交互终端会自动带上；agent 用非交互 shell 时仍要自己带一次：`. ~/.config/acemusic/env.sh`

---

## 阶段 3 · 生成

写提示词的完整方法在 `references/prompting.md`。最小可用公式：

> 风格 + 乐器 + 人声（或"instrumental"）+ 情绪能量 + 制作质感 + BPM

```sh
songforge run "aggressive hybrid trailer, distorted synth bass, industrial percussion, 150 BPM, high energy" \
  --duration 120 -o track.flac
```

带唱：

```sh
songforge run "warm mandarin indie pop, soft female vocal, fingerpicked guitar, 92 BPM" \
  --lyrics-file lyrics.txt --duration 180 -o song.flac
```

歌词用段落标签：

```
[Verse 1 - Soft Female Vocal, Guitar Only]
...
[Chorus - Full Band, Stacked Harmonies]
...
```

关键参数：

| 参数 | 作用 | 默认 |
|---|---|---|
| `--duration` | 目标秒数，上限 600 | 模型自定 |
| `--seed` | 复现/变体 | 随机 |
| `--lyrics-file` | 歌词文件 | 无（器乐） |
| `--cover SONG` | 用已有歌的旋律换风格 | — |
| `--abc` | 先写乐谱再生成 | 关 |

**批量出歌**：写 JSONL 清单，一行一首；脚本逐首调用 CLI，自动存 flac + mp3，并写结果清单。

```json
{"description":"solo piano, 72 BPM","duration":120,"seed":123,"name":"piano-01"}
{"description":"synthwave, 100 BPM","lyrics":"[Verse]\n...","duration":180,"name":"synth-01"}
```

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts/batch.ps1 -Manifest prompts.jsonl -OutDir D:\AI\music
```

```sh
# macOS / Linux
python scripts/batch.py prompts.jsonl --out-dir ~/music
```

输出：`<OutDir>\<name>.flac`、`<OutDir>\<name>.mp3`、`<OutDir>\results.jsonl`。服务串行执行，脚本按顺序提交；失败会记进结果清单并继续下一首。

---

## 阶段 4 · 交付

**默认交两份：flac 母版 + mp3 分享版。** `songforge run` 生成后会自动在母版旁边写一份 320k mp3（`--no-share` 关闭），JSON 结果里的 `share` 字段就是路径。

```sh
# 一条命令，两个文件：track.flac + track.mp3
songforge run "..." --duration 120 -o track.flac
```

需要自定义 ID3 标签（歌名、作者）时，再对母版跑一次 ffmpeg：

```sh
ffmpeg -i track.flac -c:a libmp3lame -b:a 320k -id3v2_version 3 \
  -metadata title="歌名" -metadata artist="作者" -metadata comment="songforge" \
  track.mp3
```

- 3 分钟的 320k mp3 约 7 MB，微信/邮件/网盘都能发
- 没有 ffmpeg 时：直接 `songforge run ... -o track.mp3`，或 `songforge export <id> -o track.mp3`（从曲库导，不重新生成）
- 不生成网页试听页；直接把文件路径给用户，用系统播放器打开（Windows：`start track.mp3`，macOS：`open track.mp3`）
- **MP4 是可选交付，不要擅自渲染。** 交付音频后问一句：要不要用 `songforge video <歌曲>` 把这首歌渲染成播放器风格的 MP4（需要 fork 构建或 songforge 发布包；参数是脚本的子集，见 README）？用户明确说要再跑。
- 告诉用户：文件位置、时长、BPM/调性（`songforge show ID --json` 里有）、以及怎么改
- 想改局部用 `songforge retake ID --at 秒数`，不要整首重来

---

## 常见判断

| 用户说 | 你要做的 |
|---|---|
| "做一首 XX 风格的" | 阶段 3，先问时长和人声（没说的话默认 2 分钟器乐） |
| "我电脑能跑吗" | 阶段 1，只出报告，不装 |
| "装一下" | 阶段 1 → 2，装完必须跑验证三件事 |
| "太慢了" | 看体检报告的瓶颈，考虑 `--staged`、降精度、缩短时长 |
| "不像" | 改描述里的具体乐器/制作词，别加形容词堆砌；见 prompting.md |

## 参考文件

| 文件 | 内容 |
|---|---|
| `references/audit.md` | 体检项、阈值、判定逻辑 |
| `references/report-template.md` | 报告模板 |
| `references/deploy-windows.md` | Windows 部署全流程与坑 |
| `references/deploy-macos.md` | Apple silicon / MLX |
| `references/deploy-linux.md` | Linux / NVIDIA / AMD |
| `references/network.md` | 镜像选择、测速、PyTorch 轮子、代理 |
| `references/prompting.md` | 提示词写法、段落标签、参数覆盖 |
| `references/troubleshooting.md` | 错误 → 原因 → 修法 |

英文版在 `references/en/`，入口是 `SKILL.en.md`。
