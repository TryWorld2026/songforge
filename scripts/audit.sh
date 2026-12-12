#!/usr/bin/env sh
# songforge · 体检（macOS / Linux）
# 只读，不安装。输出 Markdown 报告，加 --json 输出 JSON。
#
# 用法:
#   sh audit.sh --drive "$HOME"
#   sh audit.sh --drive /Volumes/Data --json

set -u

TARGET=""
JSON=0
while [ $# -gt 0 ]; do
  case "$1" in
    --drive) TARGET="$2"; shift 2 ;;
    --json) JSON=1; shift ;;
    *) shift ;;
  esac
done
[ -z "$TARGET" ] && TARGET="$HOME"

OS="$(uname -s)"
ARCH="$(uname -m)"

speed() {
  # $1 = url ; prints MB/s
  out=$(curl -sSL -o /dev/null -w '%{speed_download}' --max-time 10 -r 0-50000000 "$1" 2>/dev/null)
  [ -z "$out" ] && out=0
  awk -v v="$out" 'BEGIN{printf "%.2f", v/1048576}'
}

# ---- 内存 ----
if [ "$OS" = "Darwin" ]; then
  RAM_GB=$(awk -v b="$(sysctl -n hw.memsize)" 'BEGIN{printf "%.1f", b/1073741824}')
else
  RAM_GB=$(awk '/MemTotal/{printf "%.1f", $2/1048576}' /proc/meminfo 2>/dev/null || echo 0)
fi

# ---- GPU ----
GPU_VENDOR="none"; GPU_NAME="none"; VRAM_GB=0
if command -v nvidia-smi >/dev/null 2>&1; then
  line=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>/dev/null | head -1)
  if [ -n "$line" ]; then
    GPU_VENDOR="nvidia"
    GPU_NAME=$(echo "$line" | cut -d, -f1 | sed 's/^ *//')
    VRAM_GB=$(echo "$line" | cut -d, -f2 | awk '{printf "%.1f", $1/1024}')
  fi
elif [ "$OS" = "Darwin" ]; then
  GPU_VENDOR="apple"
  GPU_NAME=$(system_profiler SPDisplaysDataType 2>/dev/null | awk -F': ' '/Chipset Model/{print $2; exit}')
  [ -z "$GPU_NAME" ] && GPU_NAME="Apple Silicon"
  VRAM_GB="$RAM_GB"   # 统一内存
elif command -v rocm-smi >/dev/null 2>&1; then
  GPU_VENDOR="amd"
  GPU_NAME=$(rocm-smi --showproductname 2>/dev/null | awk -F': ' '/Card series/{print $2; exit}')
  [ -z "$GPU_NAME" ] && GPU_NAME="AMD GPU"
  VRAM_GB=0
fi

# ---- 磁盘 ----
FREE_GB=$(df -Pk "$TARGET" 2>/dev/null | awk 'NR==2{printf "%.1f", $4/1048576}')
[ -z "$FREE_GB" ] && FREE_GB=0

# ---- 已有安装 ----
EXISTING=""
if command -v songforge >/dev/null 2>&1; then
  EXISTING=$(songforge --version 2>/dev/null | head -1)
elif command -v acemusic >/dev/null 2>&1; then
  EXISTING=$(acemusic --version 2>/dev/null | head -1)
fi

# ---- 网络 ----
HF=$(speed 'https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/resolve/main/dit/weights.safetensors')
MS=$(speed 'https://modelscope.cn/models/ACEMusic/ACE-Music-V1-Flash/resolve/master/dit/weights.safetensors')
PYPI=$(speed 'https://pypi.org/simple/pip/')
SDU=$(speed 'https://mirrors.sdu.edu.cn/pypi/simple/pip/')

# ---- 判定 ----
ge() { awk -v a="$1" -v b="$2" 'BEGIN{exit !(a>=b)}'; }
lt() { awk -v a="$1" -v b="$2" 'BEGIN{exit !(a<b)}'; }

VERDICT="no_go"
if lt "$FREE_GB" 20; then VERDICT="no_go"
elif lt "$RAM_GB" 16; then VERDICT="no_go"
else
  case "$GPU_VENDOR" in
    nvidia)
      if ge "$VRAM_GB" 12; then VERDICT="go"
      elif ge "$VRAM_GB" 10; then VERDICT="go_lowvram"
      elif ge "$VRAM_GB" 8; then VERDICT="go_staged"
      fi ;;
    apple)
      if ge "$VRAM_GB" 18; then VERDICT="go"
      elif ge "$VRAM_GB" 16; then VERDICT="go_staged"
      fi ;;
    amd)
      if ge "$VRAM_GB" 12; then VERDICT="go"
      elif ge "$VRAM_GB" 8; then VERDICT="go_staged"
      fi ;;
    *) VERDICT="marginal" ;;
  esac
fi

MODEL_SOURCE="huggingface"
if awk -v a="$MS" -v b="$HF" 'BEGIN{exit !(a>b)}'; then MODEL_SOURCE="modelscope"; fi

if [ "$JSON" = "1" ]; then
  cat <<JSON
{
  "os": "$OS", "arch": "$ARCH", "ram_gb": $RAM_GB,
  "gpu": { "vendor": "$GPU_VENDOR", "name": "$GPU_NAME", "vram_gb": $VRAM_GB },
  "disk": { "target": "$TARGET", "free_gb": $FREE_GB },
  "existing": { "songforge": "$EXISTING" },
  "network": { "huggingface": $HF, "modelscope": $MS, "pypi": $PYPI, "pypi_sdu": $SDU },
  "verdict": "$VERDICT",
  "model_source": "$MODEL_SOURCE"
}
JSON
  exit 0
fi

cat <<MD
# 本机音乐生成可行性报告

## 机器画像

| 项 | 值 |
| --- | --- |
| 系统 | $OS $ARCH |
| GPU | $GPU_NAME（$GPU_VENDOR，$VRAM_GB GB） |
| 内存 | $RAM_GB GB |
| 目标盘剩余 | $FREE_GB GB |
| 已有 songforge | ${EXISTING:-无} |

## 网络实测（MB/s）

| 源 | 速度 |
| --- | --- |
| huggingface | $HF |
| modelscope | $MS |
| pypi 官方 | $PYPI |
| pypi 镜像(sdu) | $SDU |

## 结论

$(case "$VERDICT" in
  go) echo "**GO** — 可以直接部署。";;
  go_lowvram) echo "**GO** — 10–11 GB 显存，用 INT8。";;
  go_staged) echo "**GO (staged)** — 显存偏小，必须 --staged。";;
  marginal) echo "**勉强** — 只有 CPU 或核显，很慢。";;
  *) echo "**NO-GO** — 显存、内存或磁盘不满足门槛。";;
esac)

## 建议

- 模型源：$MODEL_SOURCE
- 下一步见 references/deploy-macos.md 或 references/deploy-linux.md
MD