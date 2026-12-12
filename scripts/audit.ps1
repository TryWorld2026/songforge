<#
songforge · 体检
输出：Markdown 报告（默认）或 JSON（-Json）。只读，不安装任何东西。

用法:
  powershell -ExecutionPolicy Bypass -File audit.ps1 -TargetDrive D
  powershell -ExecutionPolicy Bypass -File audit.ps1 -TargetDrive D -Json
#>
param(
    [string]$TargetDrive = "",
    [switch]$Json
)

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'

function Get-Speed([string]$Url) {
    $o = & curl.exe -sSL -o NUL -w "%{speed_download}" --max-time 10 -r 0-50000000 --noproxy "*" $Url 2>$null
    $v = 0.0
    if ($o) { [void][double]::TryParse(($o -join ''), [ref]$v) }
    return [math]::Round($v / 1MB, 2)
}

function Get-Gpu {
    $smi = & nvidia-smi --query-gpu=name,memory.total,memory.free,driver_version --format=csv,noheader,nounits 2>$null
    if ($smi) {
        $p = @(($smi | Select-Object -First 1) -split ',') | ForEach-Object { $_.Trim() }
        return [pscustomobject]@{
            vendor = 'nvidia'; name = $p[0]
            vram_gb = [math]::Round([double]$p[1] / 1024, 1)
            free_gb = [math]::Round([double]$p[2] / 1024, 1)
            driver = $p[3]; backend = 'vllm'
        }
    }
    $vc = Get-CimInstance Win32_VideoController | Where-Object { $_.Name -notmatch 'Microsoft Basic|Remote|Parsec' } | Select-Object -First 1
    if ($vc) {
        $vendor = 'other'
        if ($vc.Name -match 'AMD|Radeon') { $vendor = 'amd' }
        elseif ($vc.Name -match 'Intel') { $vendor = 'intel' }
        $backend = 'cpp'
        if ($vendor -eq 'amd') { $backend = 'nanovllm' }
        return [pscustomobject]@{
            vendor = $vendor; name = $vc.Name
            vram_gb = [math]::Round([double]$vc.AdapterRAM / 1GB, 1)
            free_gb = $null; driver = $vc.DriverVersion; backend = $backend
        }
    }
    return $null
}

function Get-Verdict($gpu, [double]$ramGb, [double]$freeGb) {
    if ($freeGb -lt 20) { return 'no_go' }
    if ($ramGb -lt 16) { return 'no_go' }
    if (-not $gpu) { return 'no_go' }
    if ($gpu.vendor -eq 'nvidia') {
        if ($gpu.vram_gb -ge 12) { return 'go' }
        if ($gpu.vram_gb -ge 10) { return 'go_lowvram' }
        if ($gpu.vram_gb -ge 8)  { return 'go_staged' }
        return 'no_go'
    }
    if ($gpu.vendor -eq 'amd') {
        if ($gpu.vram_gb -ge 12) { return 'go' }
        if ($gpu.vram_gb -ge 8)  { return 'go_staged' }
        return 'no_go'
    }
    return 'marginal'
}

# ---------- 采集 ----------
$os = [Environment]::OSVersion.VersionString
$arch = $env:PROCESSOR_ARCHITECTURE
$ramGb = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
if (-not $TargetDrive) { $TargetDrive = $env:SystemDrive.TrimEnd(':') }
$drive = Get-PSDrive -Name $TargetDrive -ErrorAction SilentlyContinue
$freeGb = 0
if ($drive) { $freeGb = [math]::Round($drive.Free / 1GB, 1) }

$gpu = Get-Gpu

$existing = $null
$candidates = @()
$cmd = Get-Command songforge -ErrorAction SilentlyContinue
if (-not $cmd) { $cmd = Get-Command acemusic -ErrorAction SilentlyContinue }
if ($cmd) { $candidates += $cmd.Source }
$userPath = [Environment]::GetEnvironmentVariable('PATH', 'User')
if ($userPath) {
    foreach ($seg in ($userPath -split ';')) {
        foreach ($name in @('songforge.exe', 'acemusic.exe')) {
            if ($seg -and (Test-Path (Join-Path $seg $name))) { $candidates += (Join-Path $seg $name) }
        }
    }
}
$candidates += (Join-Path $env:LOCALAPPDATA 'Programs\acemusic\acemusic.exe')
foreach ($c in ($candidates | Select-Object -Unique)) {
    if ($c -and (Test-Path $c)) {
        $existing = (& $c --version 2>$null | Select-Object -First 1)
        if ($existing) { break }
    }
}

$py = (& python --version 2>&1 | Select-Object -First 1)
$uv = (& uv --version 2>&1 | Select-Object -First 1)

# ---------- 网络 ----------
$probes = [ordered]@{
    huggingface  = 'https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/resolve/main/dit/weights.safetensors'
    modelscope   = 'https://modelscope.cn/models/ACEMusic/ACE-Music-V1-Flash/resolve/master/dit/weights.safetensors'
    pytorch_cdn  = 'https://download-r2.pytorch.org/whl/cu130/torch-2.14.0%2Bcu130-cp313-cp313-win_amd64.whl'
    pytorch_sjtu = 'https://mirror.sjtu.edu.cn/pytorch-wheels/cu130/torch-2.14.0%2Bcu130-cp313-cp313-win_amd64.whl'
    pypi_sdu     = 'https://mirrors.sdu.edu.cn/pypi/packages/a6/47/c7843d69d6de8938c1cbb1eba426b1d48ddf375f101473d3e31a5fc52b74/torch-2.9.1-cp313-cp313-win_amd64.whl'
    pypi_tencent = 'https://mirrors.cloud.tencent.com/pypi/packages/a6/47/c7843d69d6de8938c1cbb1eba426b1d48ddf375f101473d3e31a5fc52b74/torch-2.9.1-cp313-cp313-win_amd64.whl'
    pypi_nju     = 'https://mirror.nju.edu.cn/pypi/web/packages/a6/47/c7843d69d6de8938c1cbb1eba426b1d48ddf375f101473d3e31a5fc52b74/torch-2.9.1-cp313-cp313-win_amd64.whl'
}
$net = [ordered]@{}
foreach ($k in $probes.Keys) { $net[$k] = Get-Speed $probes[$k] }

$verdict = Get-Verdict $gpu $ramGb $freeGb

$modelSource = 'huggingface'
if ($net.modelscope -gt $net.huggingface) { $modelSource = 'modelscope' }
$pypiBest = 'default'
$best = 0.5
foreach ($k in @('pypi_sdu', 'pypi_tencent', 'pypi_nju')) {
    if ($net[$k] -gt $best) { $best = $net[$k]; $pypiBest = ($k -replace 'pypi_', '') }
}
$needTorchMirror = $false
if ($net.pytorch_cdn -lt 2 -and $net.pytorch_sjtu -gt ($net.pytorch_cdn * 5) -and $net.pytorch_sjtu -gt 2) { $needTorchMirror = $true }

$modelGb = 13.0
if ($gpu -and $gpu.vendor -eq 'nvidia') { $modelGb = 8.6 }
$downMin = $null
if ($net.$modelSource -gt 0.1) { $downMin = [math]::Round($modelGb * 1024 / $net.$modelSource / 60, 0) }

$result = [ordered]@{
    os = 'windows'; arch = $arch; ram_gb = $ramGb
    gpu = $gpu
    disk = [ordered]@{ target = $TargetDrive; free_gb = $freeGb }
    python = $py; uv = $uv
    existing = [ordered]@{ songforge = $existing }
    network = $net
    verdict = $verdict
    model_source = $modelSource
    pypi_mirror = $pypiBest
    torch_mirror = $needTorchMirror
    eta = [ordered]@{ models_minutes = $downMin; first_song = '3-8 分钟' }
}

if ($Json) {
    $result | ConvertTo-Json -Depth 6
    exit 0
}

# ---------- Markdown ----------
$L = New-Object System.Collections.Generic.List[string]
$L.Add('# 本机音乐生成可行性报告')
$L.Add('')
$L.Add('## 机器画像')
$L.Add('')
$L.Add('| 项 | 值 |')
$L.Add('| --- | --- |')
$L.Add("| 系统 | $os |")
if ($gpu) {
    $L.Add("| GPU | $($gpu.name) · $($gpu.vram_gb) GB · 驱动 $($gpu.driver) |")
} else {
    $L.Add('| GPU | 未检测到独立显卡 |')
}
$L.Add("| 内存 | $ramGb GB |")
$L.Add("| 目标盘剩余 | $freeGb GB |")
if ($py) { $L.Add("| Python | $py |") } else { $L.Add('| Python | 未安装（安装会自带 3.13） |') }
if ($existing) { $L.Add("| 已有 songforge | $existing |") } else { $L.Add('| 已有 songforge | 无 |') }
$L.Add('')
$L.Add('## 网络实测（MB/s）')
$L.Add('')
$L.Add('| 源 | 速度 |')
$L.Add('| --- | --- |')
foreach ($k in $net.Keys) { $L.Add("| $k | $($net[$k]) |") }
$L.Add('')
$L.Add('## 结论')
$L.Add('')
switch ($verdict) {
    'go'         { $L.Add('**GO** — 可以直接部署，全速流式。') }
    'go_lowvram' { $L.Add('**GO** — 10–11 GB 显存，用 INT8 + ACEMUSIC_LOW_VRAM=1。') }
    'go_staged'  { $L.Add('**GO (staged)** — 显存偏小，必须 --staged，音频显存预算调到 6.5 GB。') }
    'marginal'   { $L.Add('**勉强** — 只有 CPU 或核显，能跑但一首歌以小时计。') }
    default      { $L.Add('**NO-GO** — 显存、内存或磁盘不满足门槛，建议用在线版。') }
}
$L.Add('')
$L.Add('## 建议配置')
$L.Add('')
$L.Add('| 项 | 值 |')
$L.Add('| --- | --- |')
$L.Add("| 模型源 | $modelSource |")
$L.Add("| PyPI 镜像 | $pypiBest |")
if ($needTorchMirror) { $L.Add('| PyTorch 轮子 | 需要 SJTU 镜像（官方 CDN 太慢） |') } else { $L.Add('| PyTorch 轮子 | 官方 CDN 可用 |') }
if ($downMin) { $L.Add("| 预计下载模型 | $downMin 分钟 |") } else { $L.Add('| 预计下载模型 | 无法估算 |') }
$L.Add('')
$L.Add('## 下一步')
$L.Add('')
if ($verdict -eq 'go' -or $verdict -eq 'go_lowvram' -or $verdict -eq 'go_staged') {
    $L.Add('确认后按 references/deploy-windows.md 部署。')
} else {
    $L.Add('不建议在本机部署。')
}
$L -join [Environment]::NewLine