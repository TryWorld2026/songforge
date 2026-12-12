# Network: mirrors, speed tests, pitfalls

Principle: **choose a source by measuring it, not by reputation.** The same mirror can differ by 100× between networks.

## How to measure

Measuring the index page is useless — **a fast index does not mean a fast large file**. Measure a real large file:

```powershell
# Windows: pull 50 MB and read the speed
& curl.exe -sS -o NUL -w "%{speed_download}" --max-time 10 -r 0-50000000 --noproxy "*" <URL>
```

```sh
# macOS / Linux
curl -sS -o /dev/null -w "%{speed_download}" --max-time 10 -r 0-50000000 <URL>
```

Reading it: >10 MB/s is good; 2–10 is acceptable; <1 means switch source.

## Model sources

| Source | Command | Notes |
|---|---|---|
| Hugging Face | `--source huggingface` | Official; fast outside China |
| ModelScope | `--source modelscope` | Fast in mainland China; measured 40 MB/s |
| auto (default) | `--source auto` | Hugging Face if it is reachable, otherwise ModelScope |

Measured comparison (China Telecom, 2026-12): HF 0.4 MB/s, ModelScope 16–44 MB/s.

Downloads resume: after an interruption, rerun the same command; finished files are skipped by size and SHA-256.

## PyPI mirrors

| Mirror | Short test | Large files | Notes |
|---|---|---|---|
| Nanjing University | 38 MB/s | drops | Long connections are unstable |
| Shandong University | 26 MB/s | stable | Recommended |
| Tencent Cloud | 7–9 MB/s | stable | Backup |
| Aliyun | fast index | **0.4 MB/s** | Throttles large PyTorch packages |
| Tsinghua | 403 | — | Refused outright on some networks |

Setting them:

```powershell
$env:UV_DEFAULT_INDEX = "https://mirrors.sdu.edu.cn/pypi/simple"
$env:UV_INDEX_URL     = "https://mirrors.sdu.edu.cn/pypi/simple"
```

## PyTorch wheels (the biggest pitfall)

The Windows cu130 wheels for torch / torchvision / torchaudio are **not on PyPI**; they live on `download-r2.pytorch.org`. From mainland China that is 0.4 MB/s, and the torch package alone is 1.9 GB.

A usable mirror: `https://mirror.sjtu.edu.cn/pytorch-wheels/cu130/` (measured 34 MB/s; the files match the official ones).

**However**, `uv sync --frozen` uses the URLs in the lock file directly and `--find-links` has no effect. Two ways out:

1. Patch the lock (`scripts/torch-mirror.ps1` does this automatically): point the three packages' urls at local `file:///...` paths
2. Download by hand and use `UV_FIND_LINKS` with a non-frozen sync (it recomputes dependencies; riskier)

Back up the lock before patching: `uv.lock` → `uv.lock.orig`. Upgrading the client rebuilds the lock, so the patch has to be redone.

macOS / Linux have no equivalent script: there torch comes from PyPI, and `deploy.sh` simply picks the fastest mirror by measurement; no wheel replacement is done.

## Proxies

- The Windows system proxy (`HKCU\...\Internet Settings`) is partly inherited by uv and curl
- Mirrors inside China should **not** go through a proxy; the detour only makes them slower
- Usage: `NO_PROXY="*"` or `NO_PROXY="mirror.sdu.edu.cn,modelscope.cn"`
- The service itself only talks to loopback and needs no proxy; `localhost` / `127.0.0.1` are bypassed automatically

## Check the disk before downloading

`songforge download` checks the free space first and refuses outright when it is not enough; it never writes half a file. Do the same check in your own scripts:

Models 8.5–13 GB (depending on precision) + environment 4–6 GB + some GB of output.
