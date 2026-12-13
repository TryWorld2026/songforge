# songforge (English)

This is the English translation of [SKILL.md](SKILL.md), the file a skill loader actually reads. If the two ever disagree, the Chinese one is authoritative. The English reference files live under `references/en/`.

Run ACE Music V1 Flash on this machine: one description → a full song. Melody, harmony, arrangement, vocals and mix are generated together.

**Scope: skill + CLI only.** The ACE Music web interface is never started or depended on, and no web preview page is produced; the deliverable is an audio file you open in the system player.

The engine is [ACE Music](https://acemusic.ai) V1 Flash (Apache-2.0); the model weights are governed by the ACE Music v1 Flash Community License, and the release package ships copies of both licences.

## Rules

- **Audit before acting.** No report, no downloads. The models are 8.5–13 GB; a wrong install is pure waste.
- **Never hard-code paths or parameters.** Directories, VRAM and network differ between machines; everything is derived from the audit.
- **Do not promise quality.** This is arrangement completeness, not mastering; the vocals can sing but are not a singer.
- **The model weights have their own licence** (ACE Music Community License). Let the user confirm the terms before commercial use; do not decide for them.
- **Which build gets installed depends on the platform.** A local fork build wins; otherwise Windows installs songforge's own release package (verified by sha256), while macOS / Linux fall back to the upstream ACE Music release, renamed — it still reports itself as ACE Music and embeds the web layer. Report what `songforge --version` actually prints.
- **Stay inside the verified scope.** The Windows release package, the install branch and song generation have been verified, and the release package has been checked on a clean CI runner (install, checksum, basic commands); the download → service → generation chain has not been run end to end on a fresh Windows machine. The macOS / Linux deploy scripts have only been exercised by CI stub tests. Answer "can it run?" within that scope; do not claim three verified platforms.

## Four phases

```
audit → report → [GO?] → deploy → verify → generate → deliver
                    ↓
                  [NO-GO] → report + alternatives, stop
```

---

## Phase 1 · Audit

**Look for an existing install first.** If any step hits, skip the rest of the deployment:

```sh
songforge --version        # installed?
songforge ps --json        # service running? readiness=ready → go straight to phase 3
```

If not, run the audit:

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts/audit.ps1 -TargetDrive D
```

```sh
# macOS / Linux
sh scripts/audit.sh --drive "$HOME"
```

The script produces two outputs: JSON (for programs) and Markdown (for people). Write the report file from `references/en/report-template.md` (default `songforge-report.md`) in the user's current directory.

The thresholds are in `references/en/audit.md`. Three verdicts:

| Verdict | Typical configuration | Deployment strategy |
|---|---|---|
| **GO** | NVIDIA ≥10 GB · Apple unified memory ≥18 GB · AMD ≥12 GB | Normal streaming deployment |
| **GO (staged)** | NVIDIA 8 GB · Apple 16 GB | Force `--staged`, raise the audio VRAM budget to 6–7 GB |
| **NO-GO** | VRAM <8 GB and not unified memory · disk <20 GB · RAM <16 GB | Report only; suggest the online version or another machine |

The report must answer four questions: **can it run / with what configuration / roughly how slow / where it gets stuck**.

---

## Phase 2 · Deploy

Read the document for the operating system and follow it; do not change parameters from memory:

- `references/en/deploy-windows.md`
- `references/en/deploy-macos.md`
- `references/en/deploy-linux.md`
- slow network, mirror choice, PyTorch wheels that will not download: `references/en/network.md`

One-command script (it re-measures speeds itself and writes `settings.json` from this machine's VRAM; it does not read the audit JSON):

```powershell
powershell -ExecutionPolicy Bypass -File scripts/deploy.ps1 -InstallDir D:\AI\acemusic
```

**After deploying, three things must be verified**, all of them:

```sh
songforge hardware --json     # 1. is the configuration what you expected
songforge service start       # 2. all three models load (Ready)
songforge run "solo piano, 60 BPM" --duration 10 -o smoke.flac   # 3. it really makes sound
```

If step 2 fails, read `references/en/troubleshooting.md` and match the error message; **do not repeat the same failing command**.

**When running commands in an agent or in a new terminal, first bring the deployment's variables into the current process.** The host process often has not inherited the User-level environment variables that were just written; missing them causes two failures:

```powershell
$env:PATH = [Environment]::GetEnvironmentVariable('PATH','User') + ';' + [Environment]::GetEnvironmentVariable('PATH','Machine')
$env:ACEMUSIC_RUNTIME_DIR = '<install dir>\runtime'
$env:VLLM_CACHE_ROOT = '<short path>'
$env:TORCHINDUCTOR_CACHE_DIR = '<short path>\inductor'
$env:TRITON_CACHE_DIR = '<short path>\triton'
```

- Missing cache variables → vLLM falls back to `%USERPROFILE%\.cache`, the compile cache path exceeds 260 characters and the service reports `readiness=failed` (`WinError 3 ... .cache\vllm` in `lm.log`)
- Missing `ACEMUSIC_RUNTIME_DIR` → `songforge run` reinstalls a runtime under `%LOCALAPPDATA%\acemusic`, which looks like a hang

On macOS / Linux, `deploy.sh` writes `ACEMUSIC_RUNTIME_DIR` into `~/.config/acemusic/env.sh` and appends a sourcing line to the shell startup files, so a new interactive terminal picks it up; an agent using a non-interactive shell still has to source it once: `. ~/.config/acemusic/env.sh`

---

## Phase 3 · Generate

The full method for writing prompts is in `references/en/prompting.md`. The smallest usable formula:

> style + instruments + vocals (or "instrumental") + mood and energy + production texture + BPM

```sh
songforge run "aggressive hybrid trailer, distorted synth bass, industrial percussion, 150 BPM, high energy" \
  --duration 120 -o track.flac
```

With vocals:

```sh
songforge run "warm mandarin indie pop, soft female vocal, fingerpicked guitar, 92 BPM" \
  --lyrics-file lyrics.txt --duration 180 -o song.flac
```

Lyrics use section tags:

```
[Verse 1 - Soft Female Vocal, Guitar Only]
...
[Chorus - Full Band, Stacked Harmonies]
...
```

Key parameters:

| Parameter | What it does | Default |
|---|---|---|
| `--duration` | Target seconds, 600 at most | The model decides |
| `--seed` | Reproduce / vary | Random |
| `--lyrics-file` | Lyrics file | None (instrumental) |
| `--cover SONG` | Keep an existing song's melody, change the style | — |
| `--abc` | Write the score first, then generate | Off |

**Batch generation**: write a JSONL manifest, one song per line; the script calls the CLI song by song, saves flac + mp3 and writes a result manifest.

```json
{"description":"solo piano, 72 BPM","duration":120,"seed":123,"name":"piano-01"}
{"description":"synthwave, 100 BPM","lyrics":"[Verse]\n...","duration":180,"name":"synth-01"}
```

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts/batch.ps1 -Manifest prompts.jsonl -OutDir D:\AI\music
```

```sh
# macOS / Linux
python scripts/batch.py prompts.jsonl --out-dir ~/music
```

Output: `<OutDir>\<name>.flac`, `<OutDir>\<name>.mp3`, `<OutDir>\results.jsonl`. The service runs songs serially and the script submits them in order; a failure is recorded in the result manifest and the script moves on to the next song.

---

## Phase 4 · Deliver

**Two files by default: a flac master and an mp3 share copy.** After generating, `songforge run` writes a 320k mp3 next to the master (`--no-share` turns it off); the `share` field in the JSON result is its path.

```sh
# One command, two files: track.flac + track.mp3
songforge run "..." --duration 120 -o track.flac
```

To set custom ID3 tags (title, artist), run ffmpeg on the master once more:

```sh
ffmpeg -i track.flac -c:a libmp3lame -b:a 320k -id3v2_version 3 \
  -metadata title="Title" -metadata artist="Artist" -metadata comment="songforge" \
  track.mp3
```

- A 3-minute 320k mp3 is about 7 MB, small enough for chat apps, email and cloud drives
- Without ffmpeg: run `songforge run ... -o track.mp3`, or `songforge export <id> -o track.mp3` (export from the library, no regeneration)
- No web preview page: give the user the file path and let them open it in the system player (Windows: `start track.mp3`, macOS: `open track.mp3`)
- **MP4 is an optional deliverable; never render it unprompted.** After delivering the audio, ask whether the user wants `songforge video <song>` to render a player-style MP4 (needs a fork build or a songforge release package; it takes a subset of the script's options, see the README). Run it only after they say yes.
- Tell the user: where the file is, how long it is, the BPM and key (`songforge show ID --json` has them), and how to change it
- To change one part, use `songforge retake ID --at <seconds>` instead of regenerating the whole song

---

## Common decisions

| The user says | What you do |
|---|---|
| "Make a song in XX style" | Phase 3; ask for duration and vocals first (default: 2 minutes, instrumental) |
| "Can my machine run it?" | Phase 1; report only, install nothing |
| "Install it" | Phase 1 → 2; after installing, run the three verifications |
| "Too slow" | Look at the bottleneck in the audit report; consider `--staged`, lower precision, a shorter duration |
| "It doesn't sound like it" | Change the concrete instruments and production words in the description; do not pile on adjectives; see prompting.md |

## Reference files

| File | Contents |
|---|---|
| `references/en/audit.md` | What the audit checks, thresholds, how the verdict is decided |
| `references/en/report-template.md` | Report template |
| `references/en/deploy-windows.md` | The full Windows flow and its pitfalls |
| `references/en/deploy-macos.md` | Apple silicon / MLX |
| `references/en/deploy-linux.md` | Linux / NVIDIA / AMD |
| `references/en/network.md` | Mirror choice, speed tests, PyTorch wheels, proxies |
| `references/en/prompting.md` | How to write prompts, section tags, parameter overrides |
| `references/en/troubleshooting.md` | Error → cause → fix |
