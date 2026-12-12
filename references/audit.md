# 体检：查什么、怎么判

目标不是"能不能装"，而是**"用哪种配置、多慢、卡在哪"**。

## 检查项

| 项 | 怎么取 | 用途 |
|---|---|---|
| 系统 / 架构 | `[Environment]::OSVersion` / `uname -sm` | 选后端（MLX / vLLM / cpp） |
| GPU 型号 | `nvidia-smi --query-gpu=name` / `system_profiler` / `lspci` | 判断是否支持、选精度 |
| 显存 | `memory.total` | 决定 staged / 精度 / 音频预算 |
| 空闲显存 | `memory.free` | 有别的程序占着会 OOM |
| 内存 | 总物理内存 | 低于 16 GB 容易在加载时被换页拖死 |
| 磁盘 | 目标盘剩余 | 模型 8.5–13 GB + 环境 4–6 GB |
| Python | `python --version` | 只作参考，安装会自带 3.13 |
| 已有安装 | `songforge --version` | 命中就跳过部署 |
| 网络 | 各源 10 秒测速 | 决定用哪个镜像，预估下载时长 |

## 网络测速对象

每项拉 10 秒或 50 MB 取较小者，记录 MB/s。两个体检脚本测的源不一样：

Windows（`audit.ps1`）：

- `https://huggingface.co` — 模型官方源
- `https://modelscope.cn` — 模型国内源
- `https://mirror.nju.edu.cn/pypi/web/simple` — PyPI 镜像
- `https://mirrors.sdu.edu.cn/pypi/simple`
- `https://mirrors.cloud.tencent.com/pypi/simple`
- `https://download-r2.pytorch.org` — PyTorch cu130 轮子
- `https://mirror.sjtu.edu.cn/pytorch-wheels/cu130/` — PyTorch 镜像

macOS / Linux（`audit.sh`）只测两个模型源、`https://pypi.org` 和 SDU 镜像，**不测 PyTorch 轮子源**。

判定：
- 模型源 < 2 MB/s → 换源（`--source modelscope` 或反向）
- 两个模型源都 < 1 MB/s → 报告里写明"下载需要 N 小时"，让用户决定
- PyPI 官方 < 1 MB/s → 用测速最快的镜像
- PyTorch CDN < 2 MB/s，且 SJTU > 5 倍 CDN 且 SJTU > 2 MB/s → 走 `scripts/torch-mirror.ps1`（`audit.ps1` 的 `torch_mirror` 字段就是这个判定）。**只有 Windows 有这个脚本**；macOS / Linux 没有轮子替换脚本，torch 只能靠 PyPI 镜像，报告里要写明这个限制。

## 阈值表

| 显存 / 统一内存 | 结论 | 配置 |
|---|---|---|
| NVIDIA ≥ 12 GB | GO | 流式，fp8/bf16 按卡选，音频预算默认 |
| NVIDIA 10–11 GB | GO | 流式，INT8，`ACEMUSIC_LOW_VRAM=1` |
| NVIDIA 8–9 GB | GO (staged) | `--staged` + 音频预算 6.5 GB |
| NVIDIA < 8 GB | NO-GO | 会 OOM，不建议 |
| Apple ≥ 18 GB | GO | MLX，流式 |
| Apple 16 GB | GO (staged) | 磁盘需额外余量 |
| Apple < 16 GB | NO-GO | — |
| AMD ≥ 12 GB | GO | Linux: ROCm vLLM；Windows: nanovllm |
| AMD 8–11 GB | GO (staged) | 两个体检脚本都按 staged 判定；ROCm 环境仍需手工准备 |
| 纯 CPU | 勉强 | 能跑，但一首歌以小时计；只在用户明确接受时继续 |

硬门槛（任一不满足即 NO-GO）：磁盘可用 < 20 GB、内存 < 16 GB。

## 预估耗时

用上游的参考数据外推，不要瞎猜：

- 首音（time to first audio）：8 GB staged ≈ 4–6 倍于 RTX 5090 的 4.4 s
- 一首 3 分钟的歌：RTX 5090 约 55 s，8 GB 卡约 5–8 分钟
- 首次启动要编译 LM：1–20 分钟，之后 1–2 分钟

报告里给**区间**，不要给单点数字。

## 判定输出

脚本输出 JSON，agent 据此写报告。两个脚本字段不同，**以实际输出为准**，不要假设对方也有。

Windows（`audit.ps1 -Json`）：

```json
{
  "os": "windows", "arch": "AMD64", "ram_gb": 32,
  "gpu": {"vendor": "nvidia", "name": "RTX 4060", "vram_gb": 8, "free_gb": 7.8, "driver": "560.94", "backend": "vllm"},
  "disk": {"target": "D", "free_gb": 98},
  "python": "Python 3.12.10", "uv": "uv 0.5.14",
  "existing": {"songforge": "songforge 0.2.0"},
  "network": {"huggingface": 0.4, "modelscope": 16.4, "pytorch_cdn": 0.4, "pytorch_sjtu": 34, "pypi_sdu": 26, "pypi_tencent": 8, "pypi_nju": 38},
  "verdict": "go_staged",
  "model_source": "modelscope",
  "pypi_mirror": "sdu",
  "torch_mirror": true,
  "eta": {"models_minutes": 9, "first_song": "3-8 分钟"}
}
```

macOS / Linux（`audit.sh --json`）是子集：没有 `free_gb`、`driver`、`backend`、`python`、`uv`、`pypi_mirror`、`torch_mirror`、`eta`，网络只测四个源。

```json
{
  "os": "Linux", "arch": "x86_64", "ram_gb": 32,
  "gpu": {"vendor": "nvidia", "name": "NVIDIA GeForce RTX 4060", "vram_gb": 8},
  "disk": {"target": "/home/user", "free_gb": 98},
  "existing": {"songforge": "songforge 0.2.0"},
  "network": {"huggingface": 0.4, "modelscope": 16.4, "pypi": 0.9, "pypi_sdu": 26},
  "verdict": "go_staged",
  "model_source": "modelscope"
}
```

两点容易踩：

- **没有 `config` 字段。** "用什么配置"由 agent 按上面的阈值表和部署脚本的行为写进报告，体检 JSON 不给这个结论。
- **没有独显时两边判定不同。** `audit.ps1` 检不到显卡直接判 `no_go`；`audit.sh` 判 `marginal`（纯 CPU 勉强）。报告里按脚本的实际 `verdict` 写，不要互相套用。
