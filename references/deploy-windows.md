# Windows 部署

适用于 Windows 10/11 x64 + NVIDIA 显卡。AMD 显卡见文末。

下面用 `$I` 表示安装根目录（例：`D:\AI\acemusic`），`$M` 表示模型目录，`$R` 表示 Python 环境目录。**放在空间大的盘上**，C 盘通常不够。

## 0. 前置

- 磁盘：目标盘 ≥ 25 GB 空闲
- NVIDIA 驱动：新版（`nvidia-smi` 能跑）
- 不需要预装 Python：安装会自带 3.13

## 1. 装 CLI

songforge 自 v0.2.3 起有 Windows x86_64 的预编译发布包（CLI-only，不内嵌网页层），优先装它：

```powershell
$I = "D:\AI\acemusic"
New-Item -ItemType Directory -Force -Path "$I\bin", "$I\dl" | Out-Null
cd "$I\dl"
curl.exe -sSL -o songforge.zip https://github.com/TryWorld2026/songforge/releases/latest/download/songforge-windows-x86_64.zip
curl.exe -sSL -o songforge.zip.sha256 https://github.com/TryWorld2026/songforge/releases/latest/download/songforge-windows-x86_64.zip.sha256
# 校验
$expect = (Get-Content .\songforge.zip.sha256 -TotalCount 1).Split(' ')[0].ToUpper()
$actual = (Get-FileHash .\songforge.zip -Algorithm SHA256).Hash
if ($expect -ne $actual) { throw "checksum mismatch" }
Expand-Archive -Force .\songforge.zip -DestinationPath "$I\bin"
& "$I\bin\songforge.exe" --version
```

回退路径（拿不到自有发布包时）：下载上游构建并改名成 songforge——它显示名仍是 ACE Music，且内嵌网页层。

```powershell
$I = "D:\AI\acemusic"
New-Item -ItemType Directory -Force -Path "$I\bin", "$I\dl" | Out-Null
cd "$I\dl"
curl.exe -sSL -o acemusic.zip https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/acemusic-windows-amd64.zip
curl.exe -sSL -o acemusic.zip.sha256 https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/acemusic-windows-amd64.zip.sha256
# 校验
$expect = (Get-Content .\acemusic.zip.sha256 -TotalCount 1).Split(' ')[0].ToUpper()
$actual = (Get-FileHash .\acemusic.zip -Algorithm SHA256).Hash
if ($expect -ne $actual) { throw "checksum mismatch" }
Expand-Archive -Force .\acemusic.zip -DestinationPath "$I\bin"
# 发布包里是 acemusic.exe；songforge 用它作为引擎，复制一份改成自己的入口
if ((Test-Path "$I\bin\acemusic.exe") -and -not (Test-Path "$I\bin\songforge.exe")) {
    Copy-Item "$I\bin\acemusic.exe" "$I\bin\songforge.exe"
}
& "$I\bin\songforge.exe" --version
```

## 2. 定目录（重要）

默认全在 C 盘 `%LOCALAPPDATA%` 和 `~\.local\share`。**显式改掉**：

```powershell
$M = "$I\models"
$R = "$I\runtime"
[Environment]::SetEnvironmentVariable("ACEMUSIC_RUNTIME_DIR", $R, "User")
```

## 3. 选模型源并下载

先测速（10 秒），取快的那个：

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

下载（8.55 GB，支持断点续传，重跑即续）：

```powershell
& "$I\bin\songforge.exe" download --source $source --models $M
```

这一步会把模型目录写进 `settings.json`，后续不用再指定。

## 4. 装 Python 环境

`songforge setup` 会用 uv 建一个 Python 3.13 环境，装 torch + vLLM + 一堆 CUDA 库。

**先测 PyPI 镜像**，官方源在国内经常只有 0.3 MB/s：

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

> 注意：**索引页快不代表大文件快**。阿里云对 PyTorch 大包限速到 0.4 MB/s，而 NJU 短测很快但长连接会掉。以实际下载为准，见 `network.md`。

然后跑 setup：

```powershell
$env:ACEMUSIC_RUNTIME_DIR = $R
$env:UV_DEFAULT_INDEX = "<选中的镜像>"
$env:UV_CACHE_DIR = "$I\uv-cache"
$env:NO_PROXY = "*"
& "$I\bin\songforge.exe" setup
```

### 4.1 如果卡在 torch（最常见的坑）

torch 的 Windows 轮子**不在 PyPI**，来自 `download-r2.pytorch.org`，国内常只有 0.4 MB/s，1.9 GB 要下 1 小时以上，而且每次中断都从头来。

`uv sync --frozen` **忽略 `--find-links`**，只认 lock 里的 URL。所以要直接改 lock：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/torch-mirror.ps1 -InstallDir $I
```

脚本会：从 SJTU 镜像下三个包到 `$I\wheels` → 把 `$R\<hash>\project\uv.lock` 里对应的 url 改成 `file:///` → 重跑 setup。

## 5. 定启动参数（8 GB 显卡必做）

自动配置给 8 GB 卡的音频预算是 3.5 GB，**加载音频解码器时会 OOM**。写进 `settings.json`：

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

位置：`C:\Users\<用户>\.config\acemusic\settings.json`。

≥12 GB 显存不需要 `staged`，可以留空让程序自动选。

## 6. 缓存路径（第二个必踩的坑）

vLLM 默认把编译缓存放在 `%USERPROFILE%\.cache\vllm\torch_compile_cache\...`，路径长度接近 260 字符，Windows 会截断，报：

```
FileNotFoundError: [WinError 3] ... .tmp -> ... 
```

解决：把缓存根目录放到**短路径**：

```powershell
[Environment]::SetEnvironmentVariable("VLLM_CACHE_ROOT", "D:\amc", "User")
[Environment]::SetEnvironmentVariable("TORCHINDUCTOR_CACHE_DIR", "D:\amc\inductor", "User")
[Environment]::SetEnvironmentVariable("TRITON_CACHE_DIR", "D:\amc\triton", "User")
New-Item -ItemType Directory -Force -Path "D:\amc\inductor", "D:\amc\triton" | Out-Null
```

路径越短越好，不要用带空格的目录名。

## 7. 启动与验证

```powershell
& "$I\bin\songforge.exe" service start --staged
& "$I\bin\songforge.exe" ps --json
& "$I\bin\songforge.exe" run "solo piano, 60 BPM" --duration 10 -o "$I\outputs\smoke.flac"
```

看到 `Ready` 和 flac 文件即成功。首次启动会编译 LM，1–20 分钟。

## 8. 收尾

```powershell
# 加进 PATH
$p = [Environment]::GetEnvironmentVariable("PATH", "User")
if ($p -notlike "*$I\bin*") { [Environment]::SetEnvironmentVariable("PATH", "$I\bin;" + $p, "User") }
```

## AMD 显卡

Windows 上没有 ROCm 的 vLLM 构建，服务会固定用 `--lm-backend nanovllm`（4 bit，不需要 C++ 编译）。需要手工准备 ROCm 版 PyTorch 环境，然后：

```powershell
$env:ACEMUSIC_PYTHON = "<rocm 环境的 python.exe>"
& "$I\bin\songforge.exe" service start
```

`songforge setup` 在 AMD 卡上会主动停下，这是预期行为，不是坏了。
