# Linux 部署

NVIDIA 走 vLLM，AMD 走 ROCm vLLM（或 nanovllm），其他显卡/纯 CPU 走 cpp 后端。

## NVIDIA

```sh
curl -fsSL https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.sh | sh

export ACEMUSIC_RUNTIME_DIR="$HOME/.local/share/acemusic/runtime"
acemusic setup            # uv + Python 3.13 + vLLM
acemusic download --source modelscope   # 国内；国外用 huggingface
acemusic service start
```

10–11 GB 显存加 `ACEMUSIC_LOW_VRAM=1`（INT8）。8 GB 加 `--staged` 并把 `ACEMUSIC_AUDIO_VRAM_GIB` 调到 6.5。

## AMD（ROCm）

`acemusic setup` 在 AMD 上会主动停下，这是设计。需要手工准备 ROCm 环境：

1. 建一个 Python 3.14 的 venv（Windows ROCm 轮子需要 3.14）
2. 装 ROCm 版 PyTorch（版本以 PyTorch 官网当前 ROCm 轮子为准，不要凭记忆写死）
3. 装上游 `requirements` 里的依赖
4. `export ACEMUSIC_PYTHON=<venv>/bin/python`
5. `acemusic service start --lm-backend vllm`

Windows 上的 AMD 没有 ROCm vLLM，用 `--lm-backend nanovllm`（4 bit，无需 C++ 编译）。

具体轮子版本见上游 `docs/INSTALL.md`，那边更新得比这里快。

## 纯 CPU / 其他显卡

```sh
acemusic serve --backend cpp --lm-backend cpp
```

能出歌，但一首 2 分钟的歌以小时计。只在用户明确接受时使用，并在报告里写清楚。

## 服务与端口

服务只绑 loopback，默认 23765，被占就顺延到 23784，地址写在 `service.json` 里，客户端自己读。

```sh
acemusic service start --port 8776
ACEMUSIC_HOST=http://127.0.0.1:8776 acemusic service stop
```
