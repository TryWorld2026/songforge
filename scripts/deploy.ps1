<#
songforge · 部署（Windows + NVIDIA）
按体检结果适配安装：装 CLI → 选模型源 → 下模型 → 装环境（卡住自动换 PyTorch 镜像）→ 写配置 → 验证。

用法:
  powershell -ExecutionPolicy Bypass -File deploy.ps1 -InstallDir D:\AI\acemusic
  ... -Source modelscope -SkipModels -SkipVerify
#>
param(
    [string]$InstallDir = "D:\AI\acemusic",
    [ValidateSet('auto', 'modelscope', 'huggingface')][string]$Source = 'auto',
    [int]$SetupTimeoutMinutes = 30,
    [switch]$SkipModels,
    [switch]$SkipSetup,
    [switch]$SkipVerify,
    [string]$ForkBinary = ''
)

# 原生程序（uv / acemusic）会往 stderr 写进度，Stop 会把它当致命错误
$ErrorActionPreference = 'Continue'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$ProgressPreference = 'SilentlyContinue'

$exe     = Join-Path $InstallDir 'bin\songforge.exe'
$models  = Join-Path $InstallDir 'models'
$runtime = Join-Path $InstallDir 'runtime'
$outputs = Join-Path $InstallDir 'outputs'
$drive   = (Split-Path -Qualifier $InstallDir).TrimEnd(':')
$shortCache = $drive + ':\amc'

function Step($msg) { Write-Host ''; Write-Host "== $msg" -ForegroundColor Cyan }
function Info($msg) { Write-Host "   $msg" }

function Test-Speed([string]$Url) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $o = & curl.exe -sL -o NUL -w "%{speed_download}" --max-time 10 -r 0-50000000 --noproxy "*" $Url 2>$null
    $ErrorActionPreference = $prev
    $v = 0.0
    if ($o) { [void][double]::TryParse(($o -join ''), [ref]$v) }
    return [math]::Round($v / 1MB, 2)
}

function Install-OwnRelease {
    # 装 songforge 自己的发布包；没有发布包时返回 $false，交给上游回退。
    $base = if ($env:SONGFORGE_RELEASE_BASE_URL) { $env:SONGFORGE_RELEASE_BASE_URL } else { 'https://github.com/TryWorld2026/songforge/releases/latest/download' }
    $asset = 'songforge-windows-x86_64.zip'
    $dl = Join-Path $InstallDir 'dl'
    $zip = Join-Path $dl $asset
    $sha = Join-Path $dl "$asset.sha256"
    & curl.exe -fsSL --retry 3 -o $zip "$base/$asset" 2>$null
    $gotZip = $LASTEXITCODE
    & curl.exe -fsSL --retry 3 -o $sha "$base/$asset.sha256" 2>$null
    $gotSha = $LASTEXITCODE
    if ($gotZip -ne 0 -or $gotSha -ne 0) { return $false }
    $expect = ((Get-Content $sha -TotalCount 1) -split '\s+')[0].ToUpper()
    $actual = (Get-FileHash $zip -Algorithm SHA256).Hash
    if ($expect -ne $actual) { throw "songforge release checksum mismatch: $expect vs $actual" }
    $stage = Join-Path $dl 'songforge-release'
    Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive -Force $zip -DestinationPath $stage
    $built = Join-Path $stage 'songforge.exe'
    if (-not (Test-Path $built)) { return $false }
    Copy-Item $built $exe -Force
    return $true
}

Step "计划"
Info "安装目录 $InstallDir"
Info "模型目录 $models"
Info "环境目录 $runtime"
Info "编译缓存 $shortCache"

# ---------- 1. CLI ----------
Step "1/6 安装 CLI"
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir 'bin'), (Join-Path $InstallDir 'dl'), $models, $outputs | Out-Null

if (Test-Path $exe) {
    Info "已存在：$(& $exe --version)"
} else {
    # 本地 fork 构建 > songforge 自己的发布包 > 上游发布包改名。
    $localFork = if ($ForkBinary) { $ForkBinary } else { Join-Path $PSScriptRoot '..\vendor\ace-music\target\release\songforge.exe' }
    if ($localFork -and (Test-Path $localFork)) {
        Copy-Item $localFork $exe -Force
        Info "已安装 fork 构建 $(& $exe --version)"
    } elseif (Install-OwnRelease) {
        Info "已安装 songforge 发布构建 $(& $exe --version)"
    } else {
        $dl = Join-Path $InstallDir 'dl'
        $zip = Join-Path $dl 'acemusic.zip'
        $sha = Join-Path $dl 'acemusic.zip.sha256'
        $base = 'https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download'
        & curl.exe -sSL -o $zip "$base/acemusic-windows-amd64.zip"
        & curl.exe -sSL -o $sha "$base/acemusic-windows-amd64.zip.sha256"
        $expect = ((Get-Content $sha -TotalCount 1) -split '\s+')[0].ToUpper()
        $actual = (Get-FileHash $zip -Algorithm SHA256).Hash
        if ($expect -ne $actual) { throw "checksum mismatch: $expect vs $actual" }
        Expand-Archive -Force $zip -DestinationPath (Join-Path $InstallDir 'bin')
        $upstream = Join-Path $InstallDir 'bin\acemusic.exe'
        if ((Test-Path $upstream) -and -not (Test-Path $exe)) { Copy-Item $upstream $exe -Force }
        Info "已安装上游引擎构建（没有 songforge 发布包，显示名仍是 ACE Music）：$(& $exe --version)"
    }
}

# ---------- 2. 环境变量 ----------
Step "2/6 写入环境变量"
[Environment]::SetEnvironmentVariable('ACEMUSIC_RUNTIME_DIR', $runtime, 'User')
[Environment]::SetEnvironmentVariable('VLLM_CACHE_ROOT', $shortCache, 'User')
[Environment]::SetEnvironmentVariable('TORCHINDUCTOR_CACHE_DIR', "$shortCache\inductor", 'User')
[Environment]::SetEnvironmentVariable('TRITON_CACHE_DIR', "$shortCache\triton", 'User')
New-Item -ItemType Directory -Force -Path "$shortCache\inductor", "$shortCache\triton" | Out-Null
$env:ACEMUSIC_RUNTIME_DIR = $runtime
$env:VLLM_CACHE_ROOT = $shortCache
$env:TORCHINDUCTOR_CACHE_DIR = "$shortCache\inductor"
$env:TRITON_CACHE_DIR = "$shortCache\triton"
$env:NO_PROXY = '*'
$userPath = [Environment]::GetEnvironmentVariable('PATH', 'User')
$binDir = Join-Path $InstallDir 'bin'
if ($userPath -notlike "*$binDir*") {
    [Environment]::SetEnvironmentVariable('PATH', $binDir + ';' + $userPath, 'User')
    Info "已加入 PATH"
}
Info "ACEMUSIC_RUNTIME_DIR=$runtime"
Info "VLLM_CACHE_ROOT=$shortCache（短路径，避免 Windows MAX_PATH）"

# ---------- 3. 模型 ----------
if (-not $SkipModels) {
    Step "3/6 下载模型"
    if ($Source -eq 'auto') {
        $hf = Test-Speed 'https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/resolve/main/dit/weights.safetensors'
        $ms = Test-Speed 'https://modelscope.cn/models/ACEMusic/ACE-Music-V1-Flash/resolve/master/dit/weights.safetensors'
        Info "huggingface $hf MB/s · modelscope $ms MB/s"
        if ($ms -gt $hf) { $Source = 'modelscope' } else { $Source = 'huggingface' }
    }
    Info "使用 $Source"
    & $exe download --source $Source --models $models
    if ($LASTEXITCODE -ne 0) { throw "模型下载失败（exit $LASTEXITCODE），重跑本脚本会断点续传" }
} else {
    Step "3/6 跳过模型下载"
}

# ---------- 4. 环境 ----------
if (-not $SkipSetup) {
    Step "4/6 安装 Python 环境"
    $mirrors = [ordered]@{
        sdu     = @{ index = 'https://mirrors.sdu.edu.cn/pypi/simple'; probe = 'https://mirrors.sdu.edu.cn/pypi/packages/a6/47/c7843d69d6de8938c1cbb1eba426b1d48ddf375f101473d3e31a5fc52b74/torch-2.9.1-cp313-cp313-win_amd64.whl' }
        tencent = @{ index = 'https://mirrors.cloud.tencent.com/pypi/simple'; probe = 'https://mirrors.cloud.tencent.com/pypi/packages/a6/47/c7843d69d6de8938c1cbb1eba426b1d48ddf375f101473d3e31a5fc52b74/torch-2.9.1-cp313-cp313-win_amd64.whl' }
        nju     = @{ index = 'https://mirror.nju.edu.cn/pypi/web/simple'; probe = 'https://mirror.nju.edu.cn/pypi/web/packages/a6/47/c7843d69d6de8938c1cbb1eba426b1d48ddf375f101473d3e31a5fc52b74/torch-2.9.1-cp313-cp313-win_amd64.whl' }
    }
    $best = $null; $bestSpeed = 0.5
    foreach ($k in $mirrors.Keys) {
        $s = Test-Speed $mirrors[$k].probe
        Info "镜像 $k $s MB/s"
        if ($s -gt $bestSpeed) { $bestSpeed = $s; $best = $mirrors[$k].index }
    }
    if ($best) {
        $env:UV_DEFAULT_INDEX = $best
        $env:UV_INDEX_URL = $best
        Info "PyPI 镜像 $best"
    }
    $env:UV_CACHE_DIR = Join-Path $InstallDir 'uv-cache'

    $proc = Start-Process -FilePath $exe -ArgumentList 'setup' -PassThru -NoNewWindow
    $done = $proc.WaitForExit($SetupTimeoutMinutes * 60 * 1000)
    if (-not $done) {
        Write-Host "   setup 超时（多半卡在 torch），切换 PyTorch 镜像后重试" -ForegroundColor Yellow
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        Get-Process uv -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 3
        Remove-Item (Join-Path $runtime 'setup.lock') -Force -ErrorAction SilentlyContinue

        & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'torch-mirror.ps1') -InstallDir $InstallDir

        # acemusic setup 会重建项目并覆盖 uv.lock，所以补丁后必须直接跑 uv sync
        $proj = Get-ChildItem $runtime -Directory | Where-Object { $_.Name -match '^[0-9a-f]{64}$' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        $uvExe = Join-Path $runtime 'tools\uv.exe'
        $pyExe = $null
        $pyRoot = Join-Path $runtime 'python'
        if (Test-Path $pyRoot) {
            $found = Get-ChildItem $pyRoot -Recurse -Filter python.exe | Select-Object -First 1
            if ($found) { $pyExe = $found.FullName }
        }
        if ($proj -and (Test-Path $uvExe) -and $pyExe) {
            $env:UV_PROJECT_ENVIRONMENT = Join-Path $proj.FullName 'venv'
            Push-Location (Join-Path $proj.FullName 'project')
            & $uvExe sync --python $pyExe --no-dev --no-editable --frozen --extra vllm
            $syncCode = $LASTEXITCODE
            Pop-Location
            if ($syncCode -ne 0) { throw "uv sync 失败（exit $syncCode），看 references/troubleshooting.md" }
        }
        & $exe setup
        if ($LASTEXITCODE -ne 0) { throw "setup 验证失败（exit $LASTEXITCODE），看 references/troubleshooting.md" }
    } elseif ($proc.ExitCode -ne 0) {
        throw "setup 失败（exit $($proc.ExitCode)），看 references/troubleshooting.md"
    }
} else {
    Step "4/6 跳过环境安装"
}

# ---------- 5. 配置 ----------
Step "5/6 写配置"
$hw = & $exe hardware --json | ConvertFrom-Json
$vram = [double]$hw.hardware.gpus[0].total_bytes / 1GB
$cfgPath = Join-Path $env:USERPROFILE '.config\acemusic\settings.json'
New-Item -ItemType Directory -Force -Path (Split-Path $cfgPath) | Out-Null
$cfg = $null
if (Test-Path $cfgPath) {
    try { $cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json } catch { $cfg = $null }
}
if (-not $cfg) { $cfg = New-Object psobject }
$cfg | Add-Member -NotePropertyName models -NotePropertyValue $models -Force
$cfg | Add-Member -NotePropertyName audio -NotePropertyValue $outputs -Force
$cfg | Add-Member -NotePropertyName onboarded -NotePropertyValue $true -Force
if ($vram -lt 9.5) {
    $launch = @{
        mode = 'manual'; staged = $true; low_vram = $true; split_vocab = $true
        decoder_half = $true; audio_vram_gib = 6.5
        kv_cache_memory_bytes = 536870912; gpu_memory_utilization = 0.3
    }
    $cfg | Add-Member -NotePropertyName launch -NotePropertyValue $launch -Force
    Info "显存 $([math]::Round($vram,1)) GB -> staged + 音频预算 6.5 GB"
} else {
    Info "显存 $([math]::Round($vram,1)) GB -> 自动配置"
}
# 必须无 BOM：Python 端用 utf-8 读，带 BOM 会 JSONDecodeError
$json = $cfg | ConvertTo-Json -Depth 6
[System.IO.File]::WriteAllText($cfgPath, $json, (New-Object System.Text.UTF8Encoding($false)))
Info "写入 $cfgPath"

# ---------- 6. 验证 ----------
if (-not $SkipVerify) {
    Step "6/6 验证"
    $startArgs = @('service', 'start')
    if ($vram -lt 9.5) { $startArgs += '--staged' }
    & $exe @startArgs
    if ($LASTEXITCODE -ne 0) { throw "服务启动失败，看 references/troubleshooting.md" }
    $smoke = Join-Path $outputs 'smoke.flac'
    & $exe run 'solo piano, 60 BPM' --duration 10 -o $smoke
    if ($LASTEXITCODE -ne 0) { throw "测试曲失败" }
    $size = [math]::Round((Get-Item $smoke).Length / 1MB, 2)
    Info "测试曲 $size MB -> $smoke"
} else {
    Step "6/6 跳过验证"
}

Write-Host ''
Write-Host "完成。直接用：" -ForegroundColor Green
Write-Host '  songforge run "warm jazz piano, 84 BPM" --duration 120 -o track.flac'
Write-Host '  songforge ps --json'