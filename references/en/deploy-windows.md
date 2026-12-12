# Windows deployment

For Windows 10/11 x64 with an NVIDIA GPU. See the end of this document for AMD cards.

Below, `$I` is the install root (for example `D:\AI\acemusic`), `$M` is the models directory and `$R` is the Python environment directory. **Put them on a drive with plenty of space**; C: is usually not enough.

## 0. Prerequisites

- Disk: at least 25 GB free on the target drive
- NVIDIA driver: a recent one (`nvidia-smi` runs)
- No need to preinstall Python: the install brings its own 3.13

## 1. Install the CLI

Since v0.2.3 songforge ships a prebuilt Windows x86_64 release package (CLI-only, no embedded web layer); install that first:

```powershell
$I = "D:\AI\acemusic"
New-Item -ItemType Directory -Force -Path "$I\bin", "$I\dl" | Out-Null
cd "$I\dl"
curl.exe -sSL -o songforge.zip https://github.com/TryWorld2026/songforge/releases/latest/download/songforge-windows-x86_64.zip
curl.exe -sSL -o songforge.zip.sha256 https://github.com/TryWorld2026/songforge/releases/latest/download/songforge-windows-x86_64.zip.sha256
# Verify
$expect = (Get-Content .\songforge.zip.sha256 -TotalCount 1).Split(' ')[0].ToUpper()
$actual = (Get-FileHash .\songforge.zip -Algorithm SHA256).Hash
if ($expect -ne $actual) { throw "checksum mismatch" }
Expand-Archive -Force .\songforge.zip -DestinationPath "$I\bin"
& "$I\bin\songforge.exe" --version
```

Fallback (when the songforge release package is not reachable): download the upstream build and rename it to songforge — it still reports itself as ACE Music and still embeds the web layer.

```powershell
$I = "D:\AI\acemusic"
New-Item -ItemType Directory -Force -Path "$I\bin", "$I\dl" | Out-Null
cd "$I\dl"
curl.exe -sSL -o acemusic.zip https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/acemusic-windows-amd64.zip
curl.exe -sSL -o acemusic.zip.sha256 https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/acemusic-windows-amd64.zip.sha256
# Verify
$expect = (Get-Content .\acemusic.zip.sha256 -TotalCount 1).Split(' ')[0].ToUpper()
$actual = (Get-FileHash .\acemusic.zip -Algorithm SHA256).Hash
if ($expect -ne $actual) { throw "checksum mismatch" }
Expand-Archive -Force .\acemusic.zip -DestinationPath "$I\bin"
# The package contains acemusic.exe; songforge uses it as the engine and copies it as its own entry point
if ((Test-Path "$I\bin\acemusic.exe") -and -not (Test-Path "$I\bin\songforge.exe")) {
    Copy-Item "$I\bin\acemusic.exe" "$I\bin\songforge.exe"
}
& "$I\bin\songforge.exe" --version
```

## 2. Fix the directories (important)

By default everything lands on C: under `%LOCALAPPDATA%` and `~\.local\share`. **Change that explicitly**:

```powershell
$M = "$I\models"
$R = "$I\runtime"
[Environment]::SetEnvironmentVariable("ACEMUSIC_RUNTIME_DIR", $R, "User")
```

## 3. Pick a model source and download

Measure the speed first (10 seconds) and take the faster one:

```powershell
function Test-Speed($url) {
  $r = (& curl.exe -sS -o NUL -w "%{speed_download}" --max-time 10 -r 0-50000000 --noproxy "*" $url 2>$null)
  [double]$r / 1MB
}
$hf = Test-Speed "https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/resolve/main/dit/weights.safetensors"
$ms = Test-Speed "https://modelscope.cn/models/ACEMusic/ACE-Music-V1-Flash/resolve/master/dit/weights.safetensors"
$source = if ($ms -gt $hf) { "modelscope" } else { "huggingface" }
"source=$source hf=$([math]::Round($hf,1)) ms=$([math]::Round($ms,1)) MB/s"
```

Download (8.55 GB; resumable, rerunning continues):

```powershell
& "$I\bin\songforge.exe" download --source $source --models $M
```

This step writes the models directory into `settings.json`, so it does not have to be passed again later.

## 4. Install the Python environment

`songforge setup` uses uv to build a Python 3.13 environment with torch, vLLM and a pile of CUDA libraries.

**Measure the PyPI mirrors first**; from mainland China the official source is often only 0.3 MB/s:

```powershell
$mirrors = @{
  "nju"     = "https://mirror.nju.edu.cn/pypi/web/simple"
  "sdu"     = "https://mirrors.sdu.edu.cn/pypi/simple"
  "tencent" = "https://mirrors.cloud.tencent.com/pypi/simple"
  "aliyun"  = "https://mirrors.aliyun.com/pypi/simple"
}
foreach ($k in $mirrors.Keys) {
  $r = (& curl.exe -sS -o NUL -w "%{http_code} %{speed_download}" --max-time 8 --noproxy "*" -A "pip/25.3" ($mirrors[$k] + "/torch/") 2>$null) -split ' '
  "$k code=$($r[0]) $([math]::Round([double]$r[1]/1MB,1)) MB/s"
}
```

> Note: **a fast index page does not mean a fast large file**. Aliyun throttles large PyTorch packages to 0.4 MB/s, while NJU tests fast but drops on long connections. Go by the actual download; see `network.md`.

Then run setup:

```powershell
$env:ACEMUSIC_RUNTIME_DIR = $R
$env:UV_DEFAULT_INDEX = "<the mirror you picked>"
$env:UV_CACHE_DIR = "$I\uv-cache"
$env:NO_PROXY = "*"
& "$I\bin\songforge.exe" setup
```

### 4.1 If it gets stuck on torch (the most common pitfall)

The Windows wheels for torch are **not on PyPI**; they come from `download-r2.pytorch.org`, which is often 0.4 MB/s from mainland China. 1.9 GB takes more than an hour, and every interruption starts over.

`uv sync --frozen` **ignores `--find-links`** and only honours the URLs in the lock file. So patch the lock directly:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/torch-mirror.ps1 -InstallDir $I
```

The script: downloads the three packages from the SJTU mirror into `$I\wheels` → rewrites the matching urls in `$R\<hash>\project\uv.lock` to `file:///` → reruns setup.

## 5. Fix the launch parameters (mandatory on 8 GB cards)

The automatic configuration gives an 8 GB card an audio budget of 3.5 GB, and **loading the audio decoder OOMs**. Write this into `settings.json`:

```json
{
  "models": "D:\\AI\\acemusic\\models",
  "audio": "D:\\AI\\acemusic\\outputs",
  "onboarded": true,
  "launch": {
    "mode": "manual",
    "staged": true,
    "low_vram": true,
    "split_vocab": true,
    "decoder_half": true,
    "audio_vram_gib": 6.5,
    "kv_cache_memory_bytes": 536870912,
    "gpu_memory_utilization": 0.3
  }
}
```

Location: `C:\Users\<user>\.config\acemusic\settings.json`.

12 GB of VRAM or more does not need `staged`; leave it out and let the program choose.

## 6. Cache paths (the second pitfall you will hit)

By default vLLM puts its compile cache under `%USERPROFILE%\.cache\vllm\torch_compile_cache\...`. The path is close to 260 characters, Windows truncates it and you get:

```
FileNotFoundError: [WinError 3] ... .tmp -> ... 
```

Fix: put the cache root on a **short path**:

```powershell
[Environment]::SetEnvironmentVariable("VLLM_CACHE_ROOT", "D:\amc", "User")
[Environment]::SetEnvironmentVariable("TORCHINDUCTOR_CACHE_DIR", "D:\amc\inductor", "User")
[Environment]::SetEnvironmentVariable("TRITON_CACHE_DIR", "D:\amc\triton", "User")
New-Item -ItemType Directory -Force -Path "D:\amc\inductor", "D:\amc\triton" | Out-Null
```

The shorter the better; avoid directory names with spaces.

## 7. Start and verify

```powershell
& "$I\bin\songforge.exe" service start --staged
& "$I\bin\songforge.exe" ps --json
& "$I\bin\songforge.exe" run "solo piano, 60 BPM" --duration 10 -o "$I\outputs\smoke.flac"
```

Seeing `Ready` and a flac file means it worked. The first start compiles the LM and takes 1–20 minutes.

## 8. Finish

```powershell
# Add to PATH
$p = [Environment]::GetEnvironmentVariable("PATH", "User")
if ($p -notlike "*$I\bin*") { [Environment]::SetEnvironmentVariable("PATH", "$I\bin;" + $p, "User") }
```

## AMD cards

Windows has no ROCm build of vLLM, so the service always uses `--lm-backend nanovllm` (4 bit, no C++ compilation). Prepare a ROCm PyTorch environment by hand, then:

```powershell
$env:ACEMUSIC_PYTHON = "<python.exe of the ROCm environment>"
& "$I\bin\songforge.exe" service start
```

`songforge setup` stops on an AMD card on purpose; that is expected behaviour, not a failure.
