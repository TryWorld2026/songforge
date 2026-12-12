# macOS 部署（Apple silicon）

只支持 Apple silicon（M 系列）。Intel Mac 走 Linux 那套的 cpp 后端，很慢，不建议。

## 内存与磁盘

| 统一内存 | 结论 |
|---|---|
| ≥ 32 GB | 舒服 |
| 18–31 GB | GO |
| 16 GB | GO (staged)，磁盘要多留 |
| < 16 GB | NO-GO |

磁盘：模型 8.5 GB 左右（含 drafter），加环境约 18 GB。

## 安装

```sh
curl -fsSL https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.sh | sh
```

或者用桌面版 dmg（未签名，首次打开会提示"已损坏"）：

```sh
xattr -cr "/Applications/ACE Music.app"
```

## 环境

MLX 后端不需要 vLLM，setup 会装 MLX 和 PyTorch：

```sh
export ACEMUSIC_RUNTIME_DIR="$HOME/Library/Application Support/acemusic/runtime"
songforge setup
```

国内网络下同样先测 ModelScope 和 Hugging Face，取快的：

```sh
songforge download --source modelscope
```

## 启动

```sh
songforge service start
songforge ps --json
```

16 GB 机器加 `--staged`：LM 写完歌再卸载，音频模型单独加载。

## 已知问题

- **"ACE Music is damaged"**：未签名，`xattr -cr` 即可
- **内存压力**：MLX 的 buffer cache 会让 DiT + 解码器占到 17 GB，16 GB 机器要靠 swap，会很慢
- **磁盘**：`~/Library/Application Support/acemusic` 默认在系统盘，空间不够时用 `ACEMUSIC_RUNTIME_DIR` 挪到外置盘
