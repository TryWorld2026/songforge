#!/usr/bin/env sh
# songforge · 部署（macOS / Linux）
# 用法:
#   sh deploy.sh --prefix "$HOME/.local"
#   sh deploy.sh --source modelscope --skip-verify

set -eu

PREFIX="${HOME}/.local"
SOURCE="auto"
SKIP_MODELS=0
SKIP_VERIFY=0

while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX="$2"; shift 2 ;;
    --source) SOURCE="$2"; shift 2 ;;
    --skip-models) SKIP_MODELS=1; shift ;;
    --skip-verify) SKIP_VERIFY=1; shift ;;
    *) shift ;;
  esac
done

BIN="$PREFIX/bin/songforge"
RUNTIME="$PREFIX/share/acemusic/runtime"
MODELS="$PREFIX/share/acemusic/models"

say() { printf '\n== %s\n' "$1"; }

speed() {
  out=$(curl -sSL -o /dev/null -w '%{speed_download}' --max-time 10 -r 0-50000000 "$1" 2>/dev/null)
  [ -z "$out" ] && out=0
  awk -v v="$out" 'BEGIN{printf "%.2f", v/1048576}'
}

say "1/5 安装程序"
if [ -x "$BIN" ]; then
  echo "已存在: $("$BIN" --version)"
else
  FORK="$(cd "$(dirname "$0")/.." && pwd)/vendor/ace-music/target/release/songforge"
  if [ -x "$FORK" ]; then
    mkdir -p "$(dirname "$BIN")"
    cp "$FORK" "$BIN"
    echo "已安装 fork 构建: $("$BIN" --version)"
  else
    curl -fsSL https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.sh | sh
    SRC="$(command -v acemusic || true)"
    if [ -n "$SRC" ]; then
      mkdir -p "$(dirname "$BIN")"
      cp "$SRC" "$BIN"
    fi
    echo "已安装上游引擎构建（显示名仍是 ACE Music）: $("$BIN" --version)"
  fi
fi

say "2/5 目录"
mkdir -p "$RUNTIME" "$MODELS"
export ACEMUSIC_RUNTIME_DIR="$RUNTIME"
echo "runtime=$RUNTIME"
echo "models=$MODELS"

if [ "$SKIP_MODELS" = "0" ]; then
  say "3/5 下载模型"
  if [ "$SOURCE" = "auto" ]; then
    HF=$(speed 'https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/resolve/main/dit/weights.safetensors')
    MS=$(speed 'https://modelscope.cn/models/ACEMusic/ACE-Music-V1-Flash/resolve/master/dit/weights.safetensors')
    echo "huggingface $HF MB/s · modelscope $MS MB/s"
    if awk -v a="$MS" -v b="$HF" 'BEGIN{exit !(a>b)}'; then SOURCE="modelscope"; else SOURCE="huggingface"; fi
  fi
  echo "使用 $SOURCE"
  "$BIN" download --source "$SOURCE" --models "$MODELS"
else
  say "3/5 跳过模型"
fi

say "4/5 安装 Python 环境"
SDU=$(speed 'https://mirrors.sdu.edu.cn/pypi/simple/pip/')
if awk -v s="$SDU" 'BEGIN{exit !(s>1)}'; then
  export UV_DEFAULT_INDEX="https://mirrors.sdu.edu.cn/pypi/simple"
  export UV_INDEX_URL="$UV_DEFAULT_INDEX"
  echo "PyPI 镜像 $UV_DEFAULT_INDEX"
fi
"$BIN" setup

if [ "$SKIP_VERIFY" = "0" ]; then
  say "5/5 验证"
  "$BIN" service start || true
  OUT="$PREFIX/share/acemusic/outputs"
  mkdir -p "$OUT"
  "$BIN" run "solo piano, 60 BPM" --duration 10 -o "$OUT/smoke.flac"
  echo "测试曲 -> $OUT/smoke.flac"
else
  say "5/5 跳过验证"
fi

echo
echo "完成。试一首："
echo "  songforge run \"warm jazz piano, 84 BPM\" --duration 120 -o track.flac"