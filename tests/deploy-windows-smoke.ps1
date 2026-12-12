# songforge · Windows 部署冒烟（CI 用）
# 用本地造的发布包跑 deploy.ps1 的安装步骤，验证它优先装 songforge 自有 release，
# 校验和不匹配时不安装。不下载模型、不跑 setup、不起服务。
#
# 只在 CI runner 上跑：deploy.ps1 会写 User 级环境变量，不要在已有安装的机器上跑。

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$deploy = Join-Path $repo 'scripts\deploy.ps1'
$fixtureExe = Join-Path $env:SystemRoot 'System32\whoami.exe'
$asset = 'songforge-windows-x86_64.zip'

$pass = 0
$fail = 0
function Ok($msg) { $script:pass++; Write-Host "  ok    $msg" }
function Bad($msg) { $script:fail++; Write-Host "  FAIL  $msg" }

function New-FixtureRelease {
    param([string]$Dir, [string]$Sha)
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null
    $stage = Join-Path $Dir 'stage'
    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    Copy-Item $fixtureExe (Join-Path $stage 'songforge.exe') -Force
    $zip = Join-Path $Dir $asset
    Compress-Archive -Force -Path (Join-Path $stage 'songforge.exe') -DestinationPath $zip
    $hash = if ($Sha) { $Sha } else { (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() }
    "$hash  $asset" | Set-Content -Path "$zip.sha256" -Encoding ASCII
}

function Invoke-Deploy {
    param([string]$InstallDir, [string]$BaseUrl, [string]$Root)
    $env:SONGFORGE_RELEASE_BASE_URL = $BaseUrl
    # 指一个不存在的本地构建，强制走发布包分支，不管这台机器有没有编过 fork。
    $out = & powershell -NoProfile -ExecutionPolicy Bypass -File $deploy `
        -InstallDir $InstallDir -SkipModels -SkipSetup -SkipVerify `
        -ForkBinary (Join-Path $Root 'no-such-fork.exe') 2>&1 | Out-String
    return [pscustomobject]@{ Code = $LASTEXITCODE; Output = $out }
}

$root = Join-Path ([System.IO.Path]::GetTempPath()) ("sf-smoke-" + [guid]::NewGuid().ToString('N'))
try {
    Write-Host 'case 1: 有 songforge 发布包时装它'
    $rel = Join-Path $root 'release'
    New-FixtureRelease -Dir $rel
    $install = Join-Path $root 'install1'
    $r = Invoke-Deploy -InstallDir $install -BaseUrl ("file:///" + ($rel -replace '\\', '/')) -Root $root
    $exe = Join-Path $install 'bin\songforge.exe'
    if (Test-Path $exe) { Ok '装出了 songforge.exe' } else { Bad "装出了 songforge.exe`n$($r.Output)" }
    if ((Test-Path $exe) -and
        ((Get-FileHash $exe -Algorithm SHA256).Hash -eq (Get-FileHash $fixtureExe -Algorithm SHA256).Hash)) {
        Ok '装的是发布包里的程序'
    } else {
        Bad '装的是发布包里的程序'
    }
    if ($r.Output -match '已安装 songforge 发布构建') { Ok '走的是自有发布分支' } else { Bad "走的是自有发布分支`n$($r.Output)" }

    Write-Host 'case 2: 校验和不匹配时不安装'
    $relBad = Join-Path $root 'release-bad'
    New-FixtureRelease -Dir $relBad -Sha ('0' * 64)
    $installBad = Join-Path $root 'install2'
    $rBad = Invoke-Deploy -InstallDir $installBad -BaseUrl ("file:///" + ($relBad -replace '\\', '/')) -Root $root
    $exeBad = Join-Path $installBad 'bin\songforge.exe'
    if (-not (Test-Path $exeBad)) { Ok '没有装上' } else { Bad '没有装上' }
    if ($rBad.Output -match 'checksum mismatch') { Ok '报了校验和不匹配' } else { Bad "报了校验和不匹配`n$($rBad.Output)" }
}
finally {
    Remove-Item $root -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item Env:SONGFORGE_RELEASE_BASE_URL -ErrorAction SilentlyContinue
}

Write-Host ''
Write-Host "$pass passed, $fail failed"
if ($fail -ne 0) { exit 1 }
