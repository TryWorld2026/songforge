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

每项拉 10 秒或 50 MB 取较小者，记录 MB/s：

- `https://huggingface.co` — 模型官方源
- `https://modelscope.cn` — 模型国内源
- `https://mirror.nju.edu.cn/pypi/web/simple` — PyPI 镜像
- `https://mirrors.sdu.edu.cn/pypi/simple`
- `https://mirrors.cloud.tencent.com/pypi/simple`
- `https://pypi.org` — 官方 PyPI
- `https://download-r2.pytorch.org` — PyTorch cu130 轮子
- `https://mirror.sjtu.edu.cn/pytorch-wheels/cu130/` — PyTorch 镜像

判定：
- 模型源 < 2 MB/s → 换源（`--source modelscope` 或反向）
- 两个模型源都 < 1 MB/s → 报告里写明"下载需要 N 小时"，让用户决定
- PyPI 官方 < 1 MB/s → 用测速最快的镜像
- PyTorch CDN < 2 MB/s 且 SJTU > 10 MB/s → 走 `scripts/torch-mirror.*`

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
| 纯 CPU | 勉强 | 能跑，但一首歌以小时计；只在用户明确接受时继续 |

硬门槛（任一不满足即 NO-GO）：磁盘可用 < 20 GB、内存 < 16 GB。

## 预估耗时

用上游的参考数据外推，不要瞎猜：

- 首音（time to first audio）：8 GB staged ≈ 4–6 倍于 RTX 5090 的 4.4 s
- 一首 3 分钟的歌：RTX 5090 约 55 s，8 GB 卡约 5–8 分钟
- 首次启动要编译 LM：1–20 分钟，之后 1–2 分钟

报告里给**区间**，不要给单点数字。

## 判定输出

脚本输出 JSON，agent 据此写报告。JSON 字段：

```json
{
  "os": "windows", "arch": "x86_64", "ram_gb": 32,
  "gpu": {"vendor": "nvidia", "name": "RTX 4060", "vram_gb": 8, "free_gb": 7.8},
  "disk": {"target": "D", "free_gb": 98},
  "network": {"huggingface": 0.4, "modelscope": 16.4, "pypi_nju": 38, "pytorch": 0.4, "pytorch_sjtu": 34},
  "existing": {"acemusic": "0.1.0"},
  "verdict": "go_staged",
  "config": {"staged": true, "precision": "fp8", "audio_vram_gib": 6.5},
  "eta": {"models_minutes": 15, "first_song_minutes": "3-6"}
}
```
