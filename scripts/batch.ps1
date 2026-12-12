<#
songforge · 批量出歌
从 JSONL 清单逐行生成，自动保存 flac 母版 + mp3 分享版，并写一份结果清单。

用法:
  powershell -ExecutionPolicy Bypass -File batch.ps1 -Manifest prompts.jsonl -OutDir D:\AI\music

清单每行一个 JSON 对象（空行和 # 开头的行忽略）:
  {"description":"solo piano, 72 BPM","duration":120,"seed":123,"name":"piano-01"}
  {"description":"synthwave","lyrics":"[Verse]\n...","duration":180,"name":"synth-01"}

可选字段: description / caption / prompt、lyrics、duration、seed、name
输出:
  <OutDir>\<name>.flac   母版
  <OutDir>\<name>.mp3    320k 分享版
  <OutDir>\results.jsonl 每行一首歌的结果（含 id、时长、seed、错误）
#>
param(
    [Parameter(Mandatory = $true)][string]$Manifest,
    [string]$OutDir = ".",
    [string]$Results = "",
    [double]$Duration = 0,
    [switch]$NoShare,
    [switch]$StopOnError
)

$ErrorActionPreference = 'Continue'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Resolve-Exe {
    $cmd = Get-Command songforge -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cmd = Get-Command acemusic -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "找不到 songforge（也不在 PATH 里的 acemusic）"
}

if (-not (Test-Path $Manifest)) { throw "清单不存在: $Manifest" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
if (-not $Results) { $Results = Join-Path $OutDir 'results.jsonl' }
[IO.File]::WriteAllText($Results, "", $utf8)

$exe = Resolve-Exe
$lines = Get-Content $Manifest -Encoding UTF8
$index = 0
$ok = 0
$failed = 0

foreach ($line in $lines) {
    $text = $line.Trim()
    if (-not $text -or $text.StartsWith('#')) { continue }
    $index++
    $name = "track-{0:D2}" -f $index
    $record = [ordered]@{
        index = $index; name = $name; status = 'error'; id = $null
        description = $null; title = $null; seconds = $null
        file = $null; share = $null; seed = $null; error = $null
    }
    $lyricsFile = $null
    try {
        $item = $text | ConvertFrom-Json
        $description = $item.description
        if (-not $description) { $description = $item.caption }
        if (-not $description) { $description = $item.prompt }
        if (-not $description) { throw "缺少 description / caption / prompt" }
        if ($item.name) { $name = [string]$item.name }
        $name = ($name -replace '[\\/:*?"<>|]', ' ').Trim()
        if (-not $name) { $name = "track-{0:D2}" -f $index }
        $record.name = $name
        $record.description = $description

        $out = Join-Path $OutDir ($name + '.flac')
        $cli = @('run', $description, '--json', '-o', $out)
        $duration = if ($item.duration) { [double]$item.duration } else { $Duration }
        if ($duration -gt 0) { $cli += @('--duration', [string]$duration) }
        if ($item.seed -ne $null) { $record.seed = [int64]$item.seed; $cli += @('--seed', [string]$item.seed) }
        if ($NoShare) { $cli += '--no-share' }
        if ($item.lyrics) {
            $lyricsFile = Join-Path $OutDir ('.lyrics-' + $name + '.txt')
            [IO.File]::WriteAllText($lyricsFile, [string]$item.lyrics, $utf8)
            $cli += @('--lyrics-file', $lyricsFile)
        }

        Write-Host ("[{0}] {1} ..." -f $index, $name)
        $json = & $exe @cli 2>$null
        if ($LASTEXITCODE -ne 0) { throw "songforge run 退出码 $LASTEXITCODE" }
        $result = ($json -join "`n") | ConvertFrom-Json
        $record.status = 'complete'
        $record.id = $result.id
        $record.title = $result.title
        $record.seconds = $result.seconds
        $record.file = $result.file
        $record.share = $result.share
        $record.seed = $result.seed
        if ($result.file) {
            $mb = [math]::Round((Get-Item $result.file).Length / 1MB, 2)
            Write-Host ("     OK  {0} MB  {1}" -f $mb, $result.file)
        }
        $ok++
    }
    catch {
        $record.error = $_.Exception.Message
        $failed++
        Write-Host ("     ERROR  {0}" -f $record.error) -ForegroundColor Yellow
        if ($StopOnError) {
            [IO.File]::AppendAllText($Results, (($record | ConvertTo-Json -Compress) + "`n"), $utf8)
            throw
        }
    }
    finally {
        if ($lyricsFile -and (Test-Path $lyricsFile)) { Remove-Item $lyricsFile -Force -ErrorAction SilentlyContinue }
    }
    [IO.File]::AppendAllText($Results, (($record | ConvertTo-Json -Compress) + "`n"), $utf8)
}

Write-Host ""
Write-Host ("完成: {0} 首成功, {1} 首失败" -f $ok, $failed) -ForegroundColor Green
Write-Host ("结果清单: {0}" -f $Results)
