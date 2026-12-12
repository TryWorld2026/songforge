<#
songforge · PyTorch 轮子镜像（Windows）
uv sync --frozen 会忽略 --find-links，直接用 lock 里的 URL。
这个脚本从 SJTU 镜像下载 torch/torchvision/torchaudio，再把 lock 里的 url 改成本地 file://。

用法:
  powershell -ExecutionPolicy Bypass -File torch-mirror.ps1 -InstallDir D:\AI\acemusic
#>
param(
    [string]$InstallDir = "D:\AI\acemusic",
    [string]$RuntimeDir = "",
    [string]$Base = "https://mirror.sjtu.edu.cn/pytorch-wheels/cu130",
    [string]$PyTag = "cp313"
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

if (-not $RuntimeDir) { $RuntimeDir = Join-Path $InstallDir 'runtime' }
$wheels = Join-Path $InstallDir 'wheels'
New-Item -ItemType Directory -Force -Path $wheels | Out-Null

$project = Get-ChildItem $RuntimeDir -Directory -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '^[0-9a-f]{64}$' } |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

if (-not $project) {
    throw "没找到 runtime 项目目录。先跑一次 'acemusic setup'（它会失败在 torch 上），再执行本脚本。"
}

$lock = Join-Path $project.FullName 'uv.lock'
if (-not (Test-Path $lock)) { $lock = Join-Path $project.FullName 'project\uv.lock' }
if (-not (Test-Path $lock)) { throw "找不到 uv.lock（已查项目目录及其下的 project\）" }

$backup = "$lock.orig"
if (-not (Test-Path $backup)) { Copy-Item $lock $backup; Write-Host "已备份 lock -> $backup" }

$text = Get-Content $lock -Raw
$pattern = 'https://download-r2\.pytorch\.org/whl/[^"]+/(torch|torchvision|torchaudio)-([^"/]+)-' + [regex]::Escape($PyTag) + '[^"/]*win_amd64\.whl'
$found = [regex]::Matches($text, $pattern) | ForEach-Object { $_.Value } | Select-Object -Unique

if (-not $found) {
    Write-Host "lock 里没有 $PyTag 的 PyTorch 轮子，可能已改过或版本不同。"
    exit 0
}

Write-Host "找到 $($found.Count) 个轮子："
foreach ($url in $found) { Write-Host "  $url" }

$map = @{}
foreach ($url in $found) {
    $seg = ($url -split '/')[-1]
    $name = [uri]::UnescapeDataString($seg)
    $dest = Join-Path $wheels $name
    if ((Test-Path $dest) -and (Get-Item $dest).Length -gt 1MB) {
        Write-Host "已存在: $name"
    } else {
        $remote = $Base + '/' + ($name -replace '\+', '%2B')
        Write-Host "下载 $name ..."
        & curl.exe -sSL --noproxy "*" -o $dest --max-time 3600 $remote
        if (-not (Test-Path $dest)) { throw "下载失败: $remote" }
    }
    $sizeMb = [math]::Round((Get-Item $dest).Length / 1MB, 1)
    Write-Host "  $name  $sizeMb MB"
    $encoded = $name -replace '\+', '%2B'
    $map[$url] = 'file:///' + ((Join-Path $wheels $encoded) -replace '\\', '/')
}

foreach ($url in $map.Keys) { $text = $text.Replace($url, $map[$url]) }
Set-Content -Path $lock -Value $text -NoNewline -Encoding utf8

$venv = Join-Path $project.FullName 'venv'
$uv = Join-Path $RuntimeDir 'tools\uv.exe'
$py = $null
$pyRoot = Join-Path $RuntimeDir 'python'
if (Test-Path $pyRoot) {
    $hit = Get-ChildItem $pyRoot -Recurse -Filter python.exe | Select-Object -First 1
    if ($hit) { $py = $hit.FullName }
}

Write-Host ''
Write-Host "lock 已指向本地文件。"
Write-Host ''
Write-Host "重要：不要再跑 acemusic setup —— 它会重建项目并覆盖 uv.lock。直接跑 uv sync："
Write-Host "  `$env:UV_PROJECT_ENVIRONMENT='$venv'"
Write-Host "  cd '$($project.FullName)\project'"
Write-Host "  & '$uv' sync --python '$py' --no-dev --no-editable --frozen --extra vllm"
Write-Host ''
Write-Host "装完再跑一次 acemusic setup 做验证（此时它只会检查并标记 ready）。"