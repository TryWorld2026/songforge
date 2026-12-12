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
OUT="$PREFIX/share/acemusic/outputs"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/acemusic"
SETTINGS="$CONFIG_DIR/settings.json"
ENV_FILE="$CONFIG_DIR/env.sh"

say() { printf '\n== %s\n' "$1"; }

# 上游 install.sh 不带参数会自己跑 setup 和 download（用它的默认目录），装完还要求
# ~/.local/bin 在 PATH 里；这里只取程序本身：下包、校验、解出可执行文件。
install_upstream() {
  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) asset=acemusic-darwin-arm64.tar.gz ;;
    Linux-x86_64) asset=acemusic-linux-x86_64.tar.gz ;;
    *)
      echo "上游没有 $(uname -s) $(uname -m) 的预编译程序；按 README 自己编译 fork" >&2
      return 1
      ;;
  esac
  base=https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download
  work=$(mktemp -d)
  for file in "$asset" "$asset.sha256"; do
    curl -fsSL --retry 3 -o "$work/$file" "$base/$file"
  done
  expected=$(awk 'NR == 1 { print $1 }' "$work/$asset.sha256")
  if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$work/$asset" | awk '{print $1}')
  else
    actual=$(shasum -a 256 "$work/$asset" | awk '{print $1}')
  fi
  if [ "$expected" != "$actual" ]; then
    rm -rf "$work"
    echo "上游包校验失败：$expected vs $actual" >&2
    return 1
  fi
  mkdir -p "$(dirname "$BIN")"
  tar -xzOf "$work/$asset" acemusic > "$BIN"
  chmod 755 "$BIN"
  rm -rf "$work"
}

# 新开的终端必须也能拿到 ACEMUSIC_RUNTIME_DIR，否则 songforge run 会在默认目录重装一套 runtime。
persist_env() {
  mkdir -p "$CONFIG_DIR"
  printf '# songforge\nexport ACEMUSIC_RUNTIME_DIR="%s"\n' "$RUNTIME" > "$ENV_FILE"
  found=0
  touched=""
  for rc in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.zshrc" "$HOME/.zprofile"; do
    if [ ! -f "$rc" ]; then continue; fi
    found=$((found + 1))
    if grep -q 'acemusic/env.sh' "$rc" 2>/dev/null; then continue; fi
    printf '\n# songforge\n[ -f "%s" ] && . "%s"\n' "$ENV_FILE" "$ENV_FILE" >> "$rc"
    touched="$touched $rc"
  done
  if [ "$found" -eq 0 ]; then
    shell_name="${SHELL:-sh}"
    shell_name="${shell_name##*/}"
    case "$shell_name" in
      zsh) rc="$HOME/.zshrc" ;;
      *) rc="$HOME/.profile" ;;
    esac
    printf '# songforge\n[ -f "%s" ] && . "%s"\n' "$ENV_FILE" "$ENV_FILE" > "$rc"
    touched=" $rc（新建）"
  fi
  if [ -n "$touched" ]; then
    echo "环境变量已写入 $ENV_FILE，并在以下启动文件追加加载行：$touched"
  else
    echo "环境变量已写入 $ENV_FILE；启动文件里已有加载行"
  fi
}

# 引擎对 8 GB 卡的自动方案是流式 + 音频预算 3.5 GB，这套会 OOM；这里按 Windows 部署的同一套覆盖。
detect_vram() {
  KIND="none"
  VRAM_GB=0
  if command -v nvidia-smi >/dev/null 2>&1; then
    KIND="nvidia"
    v=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 | awk '{printf "%.1f", $1/1024}')
  elif [ "$(uname -s)" = "Darwin" ]; then
    KIND="apple"
    v=$(awk -v b="$(sysctl -n hw.memsize 2>/dev/null || echo 0)" 'BEGIN{printf "%.1f", b/1073741824}')
  else
    v=""
  fi
  if [ -n "$v" ]; then VRAM_GB="$v"; fi
}

write_settings() {
  launch="$1"
  if command -v python3 >/dev/null 2>&1; then
    if python3 - "$SETTINGS" "$MODELS" "$OUT" "$launch" <<'PY'
import json
import pathlib
import sys

path, models, audio, launch = sys.argv[1:5]
file = pathlib.Path(path)
data = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
data.update(models=models, audio=audio, onboarded=True)
if launch:
    data["launch"] = json.loads(launch)
file.parent.mkdir(parents=True, exist_ok=True)
file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY
    then
      return 0
    fi
    echo "python3 合并 $SETTINGS 失败"
  fi
  if [ -f "$SETTINGS" ]; then
    echo "已有 $SETTINGS，无法合并；跳过写入，不覆盖现有设置"
    return 1
  fi
  mkdir -p "$CONFIG_DIR"
  {
    printf '{\n'
    printf '  "models": "%s",\n' "$MODELS"
    printf '  "audio": "%s",\n' "$OUT"
    printf '  "onboarded": true'
    if [ -n "$launch" ]; then printf ',\n  "launch": %s' "$launch"; fi
    printf '\n}\n'
  } > "$SETTINGS"
}

speed() {
  out=$(curl -sSL -o /dev/null -w '%{speed_download}' --max-time 10 -r 0-50000000 "$1" 2>/dev/null)
  [ -z "$out" ] && out=0
  awk -v v="$out" 'BEGIN{printf "%.2f", v/1048576}'
}

say "1/6 安装程序"
if [ -x "$BIN" ]; then
  echo "已存在: $("$BIN" --version)"
else
  FORK="$(cd "$(dirname "$0")/.." && pwd)/vendor/ace-music/target/release/songforge"
  if [ -x "$FORK" ]; then
    mkdir -p "$(dirname "$BIN")"
    cp "$FORK" "$BIN"
    echo "已安装 fork 构建: $("$BIN" --version)"
  else
    install_upstream
    echo "已安装上游引擎构建（显示名仍是 ACE Music，且内嵌网页层）: $("$BIN" --version)"
  fi
fi

say "2/6 目录与环境变量"
mkdir -p "$RUNTIME" "$MODELS" "$OUT"
export ACEMUSIC_RUNTIME_DIR="$RUNTIME"
echo "runtime=$RUNTIME"
echo "models=$MODELS"
echo "outputs=$OUT"
persist_env

if [ "$SKIP_MODELS" = "0" ]; then
  say "3/6 下载模型"
  if [ "$SOURCE" = "auto" ]; then
    HF=$(speed 'https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/resolve/main/dit/weights.safetensors')
    MS=$(speed 'https://modelscope.cn/models/ACEMusic/ACE-Music-V1-Flash/resolve/master/dit/weights.safetensors')
    echo "huggingface $HF MB/s · modelscope $MS MB/s"
    if awk -v a="$MS" -v b="$HF" 'BEGIN{exit !(a>b)}'; then SOURCE="modelscope"; else SOURCE="huggingface"; fi
  fi
  echo "使用 $SOURCE"
  "$BIN" download --source "$SOURCE" --models "$MODELS"
else
  say "3/6 跳过模型"
fi

say "4/6 安装 Python 环境"
SDU=$(speed 'https://mirrors.sdu.edu.cn/pypi/simple/pip/')
if awk -v s="$SDU" 'BEGIN{exit !(s>1)}'; then
  export UV_DEFAULT_INDEX="https://mirrors.sdu.edu.cn/pypi/simple"
  export UV_INDEX_URL="$UV_DEFAULT_INDEX"
  echo "PyPI 镜像 $UV_DEFAULT_INDEX"
fi
"$BIN" setup

say "5/6 写配置"
detect_vram
STAGED=0
LAUNCH=""
if [ "$KIND" = "nvidia" ] && awk -v v="$VRAM_GB" 'BEGIN{exit !(v>0 && v<9.5)}'; then
  STAGED=1
  LAUNCH='{"mode":"manual","staged":true,"low_vram":true,"split_vocab":true,"decoder_half":true,"audio_vram_gib":6.5,"kv_cache_memory_bytes":536870912,"gpu_memory_utilization":0.3}'
  echo "显存 $VRAM_GB GB -> staged + 音频预算 6.5 GB"
elif [ "$KIND" = "apple" ] && awk -v v="$VRAM_GB" 'BEGIN{exit !(v>0 && v<18)}'; then
  STAGED=1
  LAUNCH='{"mode":"manual","staged":true}'
  echo "统一内存 $VRAM_GB GB -> staged"
else
  echo "显存 $VRAM_GB GB（$KIND）-> 沿用引擎自动配置"
fi
if write_settings "$LAUNCH"; then
  echo "写入 $SETTINGS"
elif [ -n "$LAUNCH" ]; then
  echo "警告：staged 配置没有写进 $SETTINGS，小显存机器可能 OOM，请手工检查"
fi

if [ "$SKIP_VERIFY" = "0" ]; then
  say "6/6 验证"
  if [ "$STAGED" = "1" ]; then
    "$BIN" service start --staged || true
  else
    "$BIN" service start || true
  fi
  "$BIN" run "solo piano, 60 BPM" --duration 10 -o "$OUT/smoke.flac"
  echo "测试曲 -> $OUT/smoke.flac"
else
  say "6/6 跳过验证"
fi

echo
echo "完成。试一首："
echo "  songforge run \"warm jazz piano, 84 BPM\" --duration 120 -o track.flac"