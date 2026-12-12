# Audit: what to check and how to decide

The goal is not "can it be installed" but **"which configuration, how slow, where it gets stuck"**.

## What is checked

| Item | How it is read | What it is used for |
|---|---|---|
| System / architecture | `[Environment]::OSVersion` / `uname -sm` | Choosing the backend (MLX / vLLM / cpp) |
| GPU model | `nvidia-smi --query-gpu=name` / `system_profiler` / `lspci` | Whether it is supported, and the precision |
| VRAM | `memory.total` | Decides staged / precision / audio budget |
| Free VRAM | `memory.free` | Another program holding it causes OOM |
| RAM | Total physical memory | Below 16 GB the loader gets dragged down by paging |
| Disk | Free space on the target drive | 8.5–13 GB of models + 4–6 GB of environment |
| Python | `python --version` | Reference only; the install brings its own 3.13 |
| Existing install | `songforge --version` | If it answers, skip the deployment |
| Network | 10-second speed test per source | Decides the mirror and estimates the download time |

## What the speed test measures

Each probe pulls 10 seconds or 50 MB, whichever comes first, and records MB/s. The two audit scripts measure different sources:

Windows (`audit.ps1`):

- `https://huggingface.co` — the official model source
- `https://modelscope.cn` — the model source for mainland China
- `https://mirror.nju.edu.cn/pypi/web/simple` — PyPI mirror
- `https://mirrors.sdu.edu.cn/pypi/simple`
- `https://mirrors.cloud.tencent.com/pypi/simple`
- `https://download-r2.pytorch.org` — PyTorch cu130 wheels
- `https://mirror.sjtu.edu.cn/pytorch-wheels/cu130/` — PyTorch mirror

macOS / Linux (`audit.sh`) measures only the two model sources, `https://pypi.org` and the SDU mirror; it **does not measure the PyTorch wheel sources**.

Decisions:

- Model source < 2 MB/s → switch source (`--source modelscope`, or the other way round)
- Both model sources < 1 MB/s → write "the download takes N hours" in the report and let the user decide
- Official PyPI < 1 MB/s → use the fastest mirror
- PyTorch CDN < 2 MB/s, and SJTU > 5× the CDN and SJTU > 2 MB/s → use `scripts/torch-mirror.ps1` (this is exactly what the `torch_mirror` field of `audit.ps1` reports). **Only Windows has this script**; macOS / Linux have no wheel-replacement script, so torch can only rely on a PyPI mirror — say so in the report.

## Thresholds

| VRAM / unified memory | Verdict | Configuration |
|---|---|---|
| NVIDIA ≥ 12 GB | GO | Streaming; fp8/bf16 by card; default audio budget |
| NVIDIA 10–11 GB | GO | Streaming, INT8, `ACEMUSIC_LOW_VRAM=1` |
| NVIDIA 8–9 GB | GO (staged) | `--staged` + audio budget 6.5 GB |
| NVIDIA < 8 GB | NO-GO | It will OOM; not recommended |
| Apple ≥ 18 GB | GO | MLX, streaming |
| Apple 16 GB | GO (staged) | Needs extra free disk |
| Apple < 16 GB | NO-GO | — |
| AMD ≥ 12 GB | GO | Linux: ROCm vLLM; Windows: nanovllm |
| AMD 8–11 GB | GO (staged) | Both audit scripts decide staged; the ROCm environment still has to be prepared by hand |
| CPU only | Marginal | It runs, but a song takes hours; continue only if the user explicitly accepts it |

Hard limits (any one of them unmet means NO-GO): free disk < 20 GB, RAM < 16 GB.

## Estimated time

Extrapolate from the upstream reference figures; do not guess:

- Time to first audio: 8 GB staged ≈ 4–6× the 4.4 s of an RTX 5090
- A 3-minute song: about 55 s on an RTX 5090, about 5–8 minutes on an 8 GB card
- The first start compiles the LM: 1–20 minutes, then 1–2 minutes

Give a **range** in the report, not a single number.

## Output

The scripts print JSON and the agent writes the report from it. The two scripts emit different fields: **go by what was actually printed**, never assume the other one has them too.

Windows (`audit.ps1 -Json`):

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

macOS / Linux (`audit.sh --json`) is a subset: no `free_gb`, `driver`, `backend`, `python`, `uv`, `pypi_mirror`, `torch_mirror` or `eta`, and only four network sources.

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

Two traps:

- **There is no `config` field.** "Which configuration" is written into the report by the agent from the threshold table above and from what the deploy scripts do; the audit JSON does not give that conclusion.
- **Without a discrete GPU the two scripts disagree.** `audit.ps1` returns `no_go` when it finds no GPU; `audit.sh` returns `marginal` (CPU only). Write the verdict the script actually printed; do not borrow the other one's.
