# 故障速查

按**错误信息**找，不要按猜测找。每次失败先看日志再动手。

日志位置：
- 服务日志：`~/.config/acemusic/service.log`（Windows：`C:\Users\<用户>\.config\acemusic\service.log`）
- 模型 worker：`<输出目录>/logs/lm.log`、`dit.log`、`decoder.log`

| 现象 | 原因 | 修法 |
|---|---|---|
| `Engine core initialization failed` | 只是外壳，真因在 `lm.log` | 打开 `lm.log` 找最后一个 `Error`/`Traceback` |
| `FileNotFoundError: [WinError 3] ... .tmp` | vLLM 编译缓存路径超 MAX_PATH | 把 `VLLM_CACHE_ROOT` 设成短路径（`D:\amc`），见 deploy-windows.md 第 6 节 |
| 服务 `readiness=failed`，`lm.log` 出现 `AOTAutograd cache unable to serialize ... WinError 3` 或路径指向 `\.cache\vllm` | 当前进程没拿到 `VLLM_CACHE_ROOT`（新终端/agent shell 不会继承 User 变量） | 在同一条命令里显式设置 `VLLM_CACHE_ROOT` / `TORCHINDUCTOR_CACHE_DIR` / `TRITON_CACHE_DIR`，再 `acemusic service start --staged` |
| `acemusic run` 长时间无输出，`acemusic ps` 是 `running:false`，进程里多一个 `uv sync` 在 `%LOCALAPPDATA%\acemusic` | 客户端没拿到 `ACEMUSIC_RUNTIME_DIR`，在默认目录重装 runtime | 结束那个 `uv` 进程；带上 `ACEMUSIC_RUNTIME_DIR` 重跑 |
| 服务 Ready，但生成的文件不在 `out` 目录，跑到了 `%USERPROFILE%\.local\share\acemusic\outputs` | settings.json 只有 `audio` 没有 `out`，引擎退回默认输出目录 | 补 `"out": "<输出目录>"`（无 BOM 写入），重启服务 |
| `CUDA out of memory` 在 Audio decoder | 音频模型预算不够 | `--staged` + `ACEMUSIC_AUDIO_VRAM_GIB=6.5` |
| `CUDA out of memory` 在 LM | 精度太高或显存被占 | 换 `--precision int8`；关掉别的吃显存程序；8 GB 必须 staged |
| setup 卡在 `Downloading torch (1.9GiB)` 很久 | PyTorch CDN 国内限速 | `scripts/torch-mirror.ps1` |
| `另一个程序已锁定文件的一部分 (os error 33)` | 上一个 setup 进程还活着或锁没释放 | 结束残留 `acemusic`/`uv` 进程，删 `<runtime>\setup.lock`，重跑 |
| `No interpreter found for Python 3.13 in managed installations` | `--offline` 或镜像里没有解释器 | 去掉 `--offline`，或直接指定 `--python <runtime>\python\cpython-3.13.*\python.exe` |
| `acemusic: 无法将"acemusic"项识别为...` | 没在 PATH | 用全路径，或把 `<install>\bin` 加进用户 PATH |
| 服务起不来但端口没占用 | 上一个服务没退干净 | `acemusic service stop`，等端口释放；仍不行就杀 `acemusic` 进程 |
| `port 23765 in use` | 别的程序占了 | 换 `--port 8776`，客户端用 `ACEMUSIC_HOST` 指过去 |
| macOS：`"ACE Music" is damaged` | 未签名 | `xattr -cr "/Applications/ACE Music.app"` |
| AMD 卡 `acemusic setup` 主动停止 | 设计如此：没有 ROCm vLLM 的自动安装 | 手工准备环境，`ACEMUSIC_PYTHON` 指过去 |
| 模型下载停住 | 45 秒无数据会自动重连，4 次后停 | 重跑同一条命令，断点续传 |
| 生成很慢但没报错 | 8 GB 卡 staged，正常 | 缩短 `--duration`；或接受 |
| 人声咬字不清 | 模型能力边界 | 换更短的句子、更简单的词；不要指望歌手级 |
| 结果和描述不符 | 描述里有矛盾或太抽象 | 去掉形容词堆砌，写具体乐器和制作词 |
| 歌结束得比要求早 | 模型自己决定收尾 | 正常；用 `retake --at` 补，或加 "full structure, no early fade" |
| JSONDecodeError: Unexpected UTF-8 BOM | settings.json 被带 BOM 写入（PowerShell 5.1 的 -Encoding utf8 默认加 BOM），Python 端按 utf-8 读 | 用无 BOM 重写：[IO.File]::WriteAllText($p, $json, (New-Object Text.UTF8Encoding($false))) |
| 改了 uv.lock 又被还原 | acemusic setup 每次都会重建项目并覆盖 lock | 补丁后直接跑 uv sync --frozen，装完再跑 setup 只做验证 |
| 卸载/迁移时目录删不掉，报"系统找不到指定的路径" | vllm 的部分配置文件名超 260 字符，超过 MAX_PATH | 用 robocopy 镜像空目录再删：robocopy 空目录 目标目录 /MIR /R:0 /W:0，然后删掉目标 |
| 歌生成到了 ~/.local/share/acemusic/outputs | settings.json 的键名必须是 audio，不是 out | 改成 "audio": "你的目录" |
| 改了用户环境变量但当前终端不生效 | Windows 已运行的进程不会重读注册表 | 开新终端，或在当前 shell 里显式 $env:VLLM_CACHE_ROOT=... |

## 排查顺序

1. **服务层**：`acemusic ps --json` → `running` / `readiness`
2. **模型层**：`<out>/logs/*.log` 里最后一次失败
3. **环境层**：`acemusic hardware --json` 看配置是否和预期一致
4. **依赖层**：`<runtime>/<hash>/venv/Scripts/python.exe -c "import torch, vllm"`

不要重复同一条失败的命令。同一个错误第二次出现，就换假设。
