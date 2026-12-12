# 网络：镜像、测速、绕坑

原则：**用测量结果选源，不用口碑选源。** 同一个镜像在不同网络下可能差 100 倍。

## 测速方法

只测索引页没用——**索引快不代表大文件快**。要测真实大文件：

```powershell
# Windows：拉 50 MB 看速度
& curl.exe -sS -o NUL -w "%{speed_download}" --max-time 10 -r 0-50000000 --noproxy "*" <URL>
```

```sh
# macOS / Linux
curl -sS -o /dev/null -w "%{speed_download}" --max-time 10 -r 0-50000000 <URL>
```

判读：>10 MB/s 好；2–10 可接受；<1 要换源。

## 模型源

| 源 | 命令 | 说明 |
|---|---|---|
| Hugging Face | `--source huggingface` | 官方，国外快 |
| ModelScope | `--source modelscope` | 国内快，实测 40 MB/s |
| auto（默认） | `--source auto` | HF 能通就用 HF，否则 ModelScope |

实测对比（中国电信，2026-12）：HF 0.4 MB/s，ModelScope 16–44 MB/s。

下载支持断点续传：中断后重跑同一条命令即可，已完成的文件按大小和 SHA-256 跳过。

## PyPI 镜像

| 镜像 | 短测 | 大文件 | 备注 |
|---|---|---|---|
| 南京大学 | 38 MB/s | 会掉 | 长连接不稳定 |
| 山东大学 | 26 MB/s | 稳定 | 推荐 |
| 腾讯云 | 7–9 MB/s | 稳定 | 备选 |
| 阿里云 | 索引快 | **0.4 MB/s** | 对 PyTorch 大包限速 |
| 清华 | 403 | — | 部分网络直接拒 |

设置：

```powershell
$env:UV_DEFAULT_INDEX = "https://mirrors.sdu.edu.cn/pypi/simple"
$env:UV_INDEX_URL     = "https://mirrors.sdu.edu.cn/pypi/simple"
```

## PyTorch 轮子（最大的坑）

torch / torchvision / torchaudio 的 Windows cu130 轮子**不在 PyPI**，在 `download-r2.pytorch.org`。国内 0.4 MB/s，torch 一个包 1.9 GB。

可用的镜像：`https://mirror.sjtu.edu.cn/pytorch-wheels/cu130/`（实测 34 MB/s，文件与官方一致）。

**但是** `uv sync --frozen` 会直接用 lock 里的 URL，`--find-links` 不生效。两条路：

1. 改 lock（`scripts/torch-mirror.ps1` 自动做）：把三个包的 url 换成 `file:///...` 本地路径
2. 手工下载后用 `UV_FIND_LINKS` + 非 frozen 的 sync（会重算依赖，风险更高）

改 lock 前先备份：`uv.lock` → `uv.lock.orig`。升级客户端后 lock 会被重建，需要重做一次。

macOS / Linux 没有对应脚本：那边 torch 走 PyPI，`deploy.sh` 按测速选镜像即可，不做轮子替换。

## 代理

- Windows 的系统代理（`HKCU\...\Internet Settings`）会被 uv/curl 部分继承
- 国内镜像**不应该**走代理，否则绕一圈更慢
- 用法：`NO_PROXY="*"` 或 `NO_PROXY="mirror.sdu.edu.cn,modelscope.cn"`
- 服务本身只连 loopback，不需要代理；`localhost`/`127.0.0.1` 自动绕过

## 下载前先看盘

`songforge download` 会先检查剩余空间，不够会直接拒绝，不会写一半。自己写脚本时也要先判断：

模型 8.5–13 GB（按精度）+ 环境 4–6 GB + 输出若干 GB。
