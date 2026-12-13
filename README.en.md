# songforge

**English** · [中文](README.md)

[![release](https://img.shields.io/github/v/release/TryWorld2026/songforge)](https://github.com/TryWorld2026/songforge/releases/latest)
[![license](https://img.shields.io/github/license/TryWorld2026/songforge)](LICENSE)
[![lint](https://github.com/TryWorld2026/songforge/actions/workflows/lint.yml/badge.svg)](https://github.com/TryWorld2026/songforge/actions/workflows/lint.yml)
[![platform](https://img.shields.io/badge/platform-Windows%20x86__64%20prebuilt-2EA44F)](https://github.com/TryWorld2026/songforge/releases/latest)

![songforge](./docs/social-preview.png)

**Turn one sentence into a full song — on your own machine.**

songforge is an agent skill + CLI for local music generation: it audits your machine, reports what is feasible, adapts the install to your hardware, then makes songs from plain language. The engine is [ACE Music](https://acemusic.ai) V1 Flash (Apache-2.0); the product, CLI and delivery flow are songforge's own.

> 48 kHz stereo · up to 10 minutes · vocals in 30 languages · fully local inference

Skill and CLI only: the ACE Music web interface is never started, no web preview page is produced, and you get audio files.

## Quick start

1. **Install it as a skill** (Claude Code, Codex and OpenCode all read SKILL.md)

   ```sh
   git clone https://github.com/TryWorld2026/songforge.git ~/.agents/skills/songforge
   ```

2. **Audit** — ask your agent:

   > Can this machine run a local music model?

3. **Make a song**

   > Install it, then make a cyberpunk track.

Prebuilt Windows x86_64 binaries, which `deploy.ps1` installs first (the latest release, verified by sha256); macOS and Linux have no prebuilt build yet, so the deploy scripts fall back to the upstream build.

---

## Why it exists

The upstream project [ACE-Music-V1-Flash](https://github.com/ACE-Music/ACE-Music-V1-Flash) is complete on its own, but it runs into walls on real machines:

- An 8 GB GPU **OOMs** with the default configuration; it needs `--staged` and a higher audio VRAM budget.
- On Windows the vLLM compile cache path can exceed **MAX_PATH**, and the engine exits.
- From mainland China Hugging Face serves about 0.4 MB/s, and so do the PyTorch cu130 wheels; a 13 GB model can take a day.
- `uv sync --frozen` ignores `--find-links` and downloads from the URLs in the lock file, so switching mirrors has no effect.

songforge turns these into **conditionally triggered adaptation**: it acts only when the audit finds the problem, so machines with a fast network and plenty of VRAM are unaffected.

## Manual use

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts/audit.ps1 -TargetDrive D
powershell -ExecutionPolicy Bypass -File scripts/deploy.ps1 -InstallDir D:\AI\acemusic
```

```sh
# macOS / Linux
sh scripts/audit.sh --drive "$HOME"
sh scripts/deploy.sh --prefix "$HOME/.local"
```

## Hardware requirements

| Configuration | Verdict | Notes |
|---|---|---|
| NVIDIA ≥ 10 GB | GO | Streaming: audio plays while it is being written |
| NVIDIA 8 GB | GO (staged) | The models take turns on the GPU; slower, but it makes songs |
| Apple unified memory ≥ 18 GB | GO | MLX backend |
| Apple 16 GB | GO (staged) | Needs more free disk |
| AMD ≥ 12 GB | GO | ROCm vLLM on Linux, nanovllm on Windows |
| CPU only | Marginal | A cpp backend exists, but it is too slow to be practical |
| VRAM < 8 GB | NO-GO | Report only; suggest the online version |

Disk: 8.5–13 GB of models, about 20 GB with the environment. 16 GB of RAM or more is recommended.

## Repository layout

```
SKILL.md                     the main flow an agent reads (four phases)
SKILL.en.md                  English translation (the loader reads SKILL.md)
CONTRIBUTING.md              how to contribute
CONTRIBUTING.en.md           English translation
CHANGELOG.md                 version history
references/
  audit.md                   what the audit checks and its thresholds
  report-template.md         feasibility report template
  deploy-windows.md          the full Windows flow and its pitfalls
  deploy-macos.md            Apple silicon / MLX
  deploy-linux.md            Linux / NVIDIA / AMD
  network.md                 mirrors, speed tests, PyTorch wheels, proxies
  prompting.md               how to write prompts
  troubleshooting.md         error → cause → fix
  en/                        English reference files
scripts/
  audit.ps1 / audit.sh       audit; prints JSON + Markdown
  deploy.ps1 / deploy.sh     deploy with the source and VRAM settings measured on the machine
  batch.ps1 / batch.py       batch generation from a JSONL manifest
  torch-mirror.ps1           switch the PyTorch wheel source on slow networks (Windows only)
  check-doc-refs.sh          every script a document mentions must exist (CI)
  render-video.py            render a song into a player-style MP4
tests/
  deploy-smoke.sh            POSIX deploy smoke test (CI)
  deploy-windows-smoke.ps1   Windows release-package install smoke test (CI)
  render-video-smoke.py      video render smoke test (CI)
docs/
  social-preview.png         README banner
vendor/
  ace-music/                 upstream source (Apache-2.0, git subtree, embedded web layer removed)
```

## Source and rebuilding

**Prebuilt songforge binaries exist for Windows x86_64** ([release](https://github.com/TryWorld2026/songforge/releases/latest), verified by sha256), and `deploy.ps1` installs them first. There is no prebuilt build for macOS or Linux, so the scripts fall back to the upstream ACE Music release and rename it to `songforge`: it still reports itself as ACE Music and still embeds the web layer (the skill only uses the CLI and never starts it). To get the CLI-only build, compile it yourself as below.

Verification scope: the Windows release package, the install branch and song generation have been verified, and the release package has been checked on a clean CI runner (install, checksum, basic commands); the download → service → generation chain has still not been run end to end on a fresh Windows machine. The macOS / Linux deploy scripts have only been exercised by CI stub tests, with no evidence from a real machine.

The modified code lives in the upstream subtree, not in a separate repository:

```sh
# Build the CLI (Rust 1.89+; Windows needs VS Build Tools)
cd vendor/ace-music
cargo build --release --locked
# Output: vendor/ace-music/target/release/songforge.exe

# Pull upstream updates
git subtree pull --prefix vendor/ace-music upstream main --squash
```

How this fork differs from upstream: `daemon/web_files.rs` no longer compiles the web assets into the binary, so the service only serves the HTTP API. After changing it, rebuild and run `cargo test --locked`.

Note: the runtime is stored per revision of the embedded Python sources (runtime/<hash>/venv). Changing only Rust reuses the existing runtime; changing Python or the dependency lock under acemusic/ changes the revision, so the next start rebuilds an environment of about 4 GB.

## Command line

```sh
# One command, two files: track.flac master + track.mp3 (320k share copy)
songforge run "solo piano, 72 BPM, melancholic" --duration 120 -o track.flac

songforge ps --json
songforge service start --staged
```

For batch work, write a JSONL manifest with one song per line:

```json
{"description":"solo piano, 72 BPM","duration":120,"seed":123,"name":"piano-01"}
{"description":"synthwave, 100 BPM","duration":180,"name":"synth-01"}
```

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts/batch.ps1 -Manifest prompts.jsonl -OutDir D:\AI\music
```

```sh
# macOS / Linux
python scripts/batch.py prompts.jsonl --out-dir ~/music
```

Each song is saved as flac + mp3, and the outcome goes to `results.jsonl` (id, duration, seed, paths, error).

Internally the upstream Python package name and the `ACEMUSIC_*` environment variables are kept, so model loading, the vLLM plugin and existing runtimes keep working; every command, help text and version string a user sees says songforge.

### Render a video

Render a song from the library into a player-style MP4 (title card, fingerprint ring, round cover, lyrics or song info, progress bar):

```sh
python scripts/render-video.py <song id, prefix or exact title> -o out.mp4
```

It needs numpy, Pillow and ffmpeg; the songforge runtime already has the first two.

Every visual parameter is derived from the song itself: tempo sets the number and thickness of the fingerprint bars (48 at 60 BPM, 141 at 188 BPM), brightness sets the density of the background waves and the bar highlights, the round cover is cropped onto the subject of the cover, the palette and the logo waveform come from the cover and audio, and the background waves follow the spectrum every frame. So every video looks different, not just a different colour. `--draft` renders a 1280x720, 15 fps preview so you can check a long song before the full render.

The engine does not provide per-line lyric timestamps, so subtitle timing is an estimate based on line length. For exact alignment, put a `lyrics.lrc` in the library folder `versions/<song id>/` (or pass `--lrc FILE`); `--export-lrc out.lrc` writes the estimate as an LRC you can correct by hand and feed back with `--lrc`.

The songforge build in this repo also has a `songforge video <song>` subcommand that takes a subset of the script's options: `--output`, `--fps`, `--size`, `--title-card`, `--still`.

## License

The code in this repository is **Apache-2.0**, the same licence as the upstream code in `vendor/ace-music`.

The ACE Music V1 Flash **model weights** have their own licence ([ACE Music Community License](https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/blob/main/LICENSE)). They are not in this repository or in the release package; they are downloaded by the user during deployment. Confirm the terms yourself before commercial use.

## Credits

The model and the upstream program come from [ACE-Music](https://github.com/ACE-Music/ACE-Music-V1-Flash): a looped transformer (Qwen3.5 2B), the DSpark drafter model, and a DiT with a convolutional decoder.

---

If this translation and the Chinese README ever disagree, the Chinese one is authoritative.
