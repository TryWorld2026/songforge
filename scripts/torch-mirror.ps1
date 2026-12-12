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
if (-not (Test-Path $lock)) { throw "找不到 uv.lock（已查 $($project.FullName) 和其下的 project\）" }

$backup = "$lock.orig"
if (-not (Test-Path $backup)) { Copy-Item $lock $backup; Write-Host "已备份 lock -> $backup" }

$text = Get-Content $lock -Raw
$pattern = 'https://download-r2\.pytorch\.org/whl/[^"]+/(torch|torchvision|torchaudio)-([^"/]+)-' + [regex]::Escape($PyTag) + '[^"/]*win_amd64\.whl'
$matches = [regex]::Matches($text, $pattern) | ForEach-Object { $_.Value } | Select-Object -Unique

if (-not $matches) {
    Write-Host "lock 里没有 $PyTag 的 PyTorch 轮子，可能已改过或版本不同。"
    exit 0
}

Write-Host "找到 $($matches.Count) 个轮子："
foreach ($url in $matches) { Write-Host "  $url" }

$map = @{}
foreach ($url in $matches) {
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

foreach ($url in $map.Keys) {
    $text = $text.Replace($url, $map[$url])
}
Set-Content -Path $lock -Value $text -NoNewline -Encoding utf8

Write-Host ''
Write-Host "lock 已指向本地文件。重跑 setup："
Write-Host "  `$env:ACEMUSIC_RUNTIME_DIR='$RuntimeDir'"
Write-Host "  & '$InstallDir\bin\acemusic.exe' setup"