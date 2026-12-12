# Troubleshooting quick reference

Look things up by **error message**, not by guessing. After every failure, read the log before acting.

Log locations:

- Service log: `~/.config/acemusic/service.log` (Windows: `C:\Users\<user>\.config\acemusic\service.log`)
- Model workers: `<output dir>/logs/lm.log`, `dit.log`, `decoder.log`

| Symptom | Cause | Fix |
|---|---|---|
| `Engine core initialization failed` | Only the shell; the real cause is in `lm.log` | Open `lm.log` and find the last `Error` / `Traceback` |
| `FileNotFoundError: [WinError 3] ... .tmp` | The vLLM compile cache path exceeds MAX_PATH | Set `VLLM_CACHE_ROOT` to a short path (`D:\amc`); see section 6 of deploy-windows.md |
| Service `readiness=failed`, `lm.log` shows `AOTAutograd cache unable to serialize ... WinError 3` or a path under `\.cache\vllm` | The current process never got `VLLM_CACHE_ROOT` (a new terminal or agent shell does not inherit User variables) | Set `VLLM_CACHE_ROOT` / `TORCHINDUCTOR_CACHE_DIR` / `TRITON_CACHE_DIR` explicitly in the same command, then `songforge service start --staged` |
| `songforge run` prints nothing for a long time, `songforge ps` says `running:false`, and an extra `uv sync` is running in `%LOCALAPPDATA%\acemusic` | The client never got `ACEMUSIC_RUNTIME_DIR` and is reinstalling a runtime in the default directory | Kill that `uv` process; rerun with `ACEMUSIC_RUNTIME_DIR` set |
| `CUDA out of memory` in the audio decoder | The audio model budget is too small | `--staged` + `ACEMUSIC_AUDIO_VRAM_GIB=6.5` |
| `CUDA out of memory` in the LM | Precision too high, or VRAM is taken | Switch to `--precision int8`; close other VRAM-hungry programs; 8 GB must be staged |
| setup stuck on `Downloading torch (1.9GiB)` for a long time | The PyTorch CDN is throttled from mainland China | `scripts/torch-mirror.ps1` |
| `另一个程序已锁定文件的一部分 (os error 33)` | The previous setup process is still alive, or the lock was not released | Kill leftover `songforge` / `uv` processes, delete `<runtime>\setup.lock`, rerun |
| `No interpreter found for Python 3.13 in managed installations` | `--offline`, or the mirror has no interpreter | Drop `--offline`, or point at `--python <runtime>\python\cpython-3.13.*\python.exe` |
| `songforge: 无法将"songforge"项识别为...` | Not on PATH | Use the full path, or add `<install>\bin` to the user PATH |
| The service will not start but the port is free | The previous service did not exit cleanly | `songforge service stop` and wait for the port; if it still fails, kill the `songforge` process |
| `port 23765 in use` | Another program holds it | Use `--port 8776` and point the client at it with `ACEMUSIC_HOST` |
| macOS: `"ACE Music" is damaged` | Unsigned | `xattr -cr "/Applications/ACE Music.app"` |
| `songforge setup` stops on an AMD card | By design: there is no automatic ROCm vLLM install | Prepare the environment by hand and point `ACEMUSIC_PYTHON` at it |
| The model download stalls | It reconnects after 45 seconds without data and stops after 4 attempts | Rerun the same command; it resumes |
| Generation is slow but there is no error | Staged on an 8 GB card, which is normal | Shorten `--duration`, or accept it |
| Vocals are indistinct | The limit of the model | Use shorter lines and simpler words; do not expect singer-level diction |
| The result does not match the description | The description is contradictory or too abstract | Drop the piled-up adjectives; write concrete instruments and production words |
| The song ends earlier than asked | The model decides its own ending | Normal; fill in with `retake --at`, or add "full structure, no early fade" |
| `JSONDecodeError: Unexpected UTF-8 BOM` | `settings.json` was written with a BOM (PowerShell 5.1's `-Encoding utf8` adds one) while the Python side reads it as utf-8 | Rewrite it without a BOM: `[IO.File]::WriteAllText($p, $json, (New-Object Text.UTF8Encoding($false)))` |
| A patched `uv.lock` gets reverted | `songforge setup` rebuilds the project and overwrites the lock every time | After patching, run `uv sync --frozen` directly; run setup afterwards only to verify |
| A directory cannot be deleted when uninstalling or moving, with "the system cannot find the path specified" | Some vLLM config file names exceed 260 characters (MAX_PATH) | Mirror an empty directory over it with robocopy and then delete: `robocopy <empty dir> <target> /MIR /R:0 /W:0`, then delete the target |
| Songs end up in `~/.local/share/acemusic/outputs` | The key in `settings.json` must be `audio`, not `out` | Change it to `"audio": "<your directory>"` |
| A user environment variable was changed but the current terminal does not see it | Running Windows processes do not re-read the registry | Open a new terminal, or set it explicitly in the current shell: `$env:VLLM_CACHE_ROOT=...` |

## Order of investigation

1. **Service layer**: `songforge ps --json` → `running` / `readiness`
2. **Model layer**: the last failure in `<out>/logs/*.log`
3. **Environment layer**: `songforge hardware --json` to see whether the configuration is what you expected
4. **Dependency layer**: `<runtime>/<hash>/venv/Scripts/python.exe -c "import torch, vllm"`

Do not repeat the same failing command. When the same error appears a second time, change your hypothesis.
