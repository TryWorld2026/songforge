# Linux deployment

NVIDIA uses vLLM, AMD uses ROCm vLLM (or nanovllm), and other GPUs or a plain CPU use the cpp backend.

## NVIDIA

```sh
curl -fsSL https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.sh | sh

# install.sh installs acemusic; songforge uses it as the engine and copies it as its own entry point
mkdir -p "$HOME/.local/bin" && cp "$(command -v acemusic)" "$HOME/.local/bin/songforge"

export ACEMUSIC_RUNTIME_DIR="$HOME/.local/share/acemusic/runtime"
songforge setup            # uv + Python 3.13 + vLLM
songforge download --source modelscope   # mainland China; use huggingface elsewhere
songforge service start
```

With 10–11 GB of VRAM add `ACEMUSIC_LOW_VRAM=1` (INT8). With 8 GB add `--staged` and set `ACEMUSIC_AUDIO_VRAM_GIB` to 6.5.

## AMD (ROCm)

`songforge setup` stops on AMD on purpose; this is by design. Prepare the ROCm environment by hand:

1. Create a Python 3.14 venv (the Windows ROCm wheels need 3.14)
2. Install the ROCm build of PyTorch (take the version from the current PyTorch site; do not write it down from memory)
3. Install the dependencies from the upstream `requirements`
4. `export ACEMUSIC_PYTHON=<venv>/bin/python`
5. `songforge service start --lm-backend vllm`

AMD on Windows has no ROCm vLLM; use `--lm-backend nanovllm` there (4 bit, no C++ compilation).

For the exact wheel versions see the upstream `docs/INSTALL.md`; it is updated faster than this document.

## CPU only / other GPUs

```sh
songforge serve --backend cpp --lm-backend cpp
```

It makes songs, but a 2-minute song takes hours. Use it only when the user explicitly accepts that, and say so in the report.

## Service and ports

The service binds to loopback only, on port 23765 by default; if that is taken it moves up to 23784 and writes the address to `service.json`, which the clients read.

```sh
songforge service start --port 8776
ACEMUSIC_HOST=http://127.0.0.1:8776 songforge service stop
```
