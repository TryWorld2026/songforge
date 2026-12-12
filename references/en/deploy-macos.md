# macOS deployment (Apple silicon)

Only Apple silicon (M-series) is supported. Intel Macs follow the Linux route with the cpp backend; it is very slow and not recommended.

## Memory and disk

| Unified memory | Verdict |
|---|---|
| ≥ 32 GB | Comfortable |
| 18–31 GB | GO |
| 16 GB | GO (staged); leave more disk free |
| < 16 GB | NO-GO |

Disk: about 8.5 GB of models (including the drafter), plus about 18 GB with the environment.

## Install

```sh
curl -fsSL https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.sh | sh
```

Or use the desktop dmg (unsigned; the first launch says the app "is damaged"):

```sh
xattr -cr "/Applications/ACE Music.app"
```

## Environment

The MLX backend does not need vLLM; setup installs MLX and PyTorch:

```sh
export ACEMUSIC_RUNTIME_DIR="$HOME/Library/Application Support/acemusic/runtime"
songforge setup
```

On a slow network, measure ModelScope and Hugging Face first and take the faster one:

```sh
songforge download --source modelscope
```

## Start

```sh
songforge service start
songforge ps --json
```

On a 16 GB machine add `--staged`: the LM writes the whole song first and unloads before the audio models load.

## Known issues

- **"ACE Music is damaged"**: the app is unsigned; `xattr -cr` fixes it
- **Memory pressure**: MLX's buffer cache lets the DiT and the decoder reach 17 GB, so a 16 GB machine swaps and gets very slow
- **Disk**: `~/Library/Application Support/acemusic` is on the system drive by default; when space is tight, move it with `ACEMUSIC_RUNTIME_DIR`
