#!/usr/bin/env sh
# songforge · POSIX 部署冒烟测试（CI 用，也可以在 macOS / Linux 本地跑）
# 用法: sh tests/deploy-smoke.sh    （在仓库根目录执行）
#
# 用假的 songforge / nvidia-smi / curl 跑 scripts/deploy.sh，验证四件事：
# 低显存写 staged 配置并传 --staged；大显存不写 launch 块；
# 已有 settings.json 的键不被覆盖；没有 python3 时回退写入同样正确。
# 不下载任何东西，不碰真实安装。

set -u

SCRIPT="scripts/deploy.sh"
PASS=0
FAIL=0

ok() { PASS=$((PASS + 1)); echo "  ok    $1"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL  $1"; }
check() { if [ "$2" -eq 0 ]; then ok "$1"; else bad "$1"; fi; }

# 有些系统的 python3 是占位桩，探测到能真正执行的才算；记绝对路径，包装脚本要用。
PYBIN=""
for candidate in python3 python; do
  path=$(command -v "$candidate" 2>/dev/null || true)
  if [ -n "$path" ] && [ "$("$path" -c 'print("ok")' 2>/dev/null)" = "ok" ]; then
    PYBIN="$path"
    break
  fi
done
if [ -z "$PYBIN" ]; then
  echo "需要一个能用的 python3 来读 JSON，测试无法进行"
  exit 1
fi

# 断言读 JSON 的语义，不依赖缩进；期望值按 JSON 字面量经 stdin 传入。
jcheck() {
  printf '%s' "$3" | "$PYBIN" -c '
import json, sys
file, path = sys.argv[1:3]
node = json.load(open(file, encoding="utf-8"))
for part in path.split("."):
    node = node.get(part, "<missing>") if isinstance(node, dict) else "<missing>"
sys.exit(0 if node == json.loads(sys.stdin.read()) else 1)
' "$1" "$2"
}

jmissing() {
  "$PYBIN" -c '
import json, sys
file, path = sys.argv[1:3]
node = json.load(open(file, encoding="utf-8"))
for part in path.split("."):
    node = node.get(part, "<missing>") if isinstance(node, dict) else "<missing>"
sys.exit(0 if node == "<missing>" else 1)
' "$1" "$2"
}

# 路径只比后缀：Windows 下原生 python 会把 POSIX 路径改写成 Windows 形式。
jends() {
  printf '%s' "$3" | "$PYBIN" -c '
import json, sys
file, path = sys.argv[1:3]
node = json.load(open(file, encoding="utf-8"))
for part in path.split("."):
    node = node.get(part, "<missing>") if isinstance(node, dict) else "<missing>"
suffix = sys.stdin.read()
sys.exit(0 if isinstance(node, str) and node.replace("\\", "/").endswith(suffix) else 1)
' "$1" "$2"
}

ROOT=$(mktemp -d)
trap 'rm -rf "$ROOT"' EXIT

setup() {
  CASE="$ROOT/$1"
  VRAM="$2"
  PREFIX="$CASE/prefix"
  BIN="$PREFIX/bin/songforge"
  HOME_DIR="$CASE/home"
  FAKE="$CASE/fakebin"
  LOG="$CASE/calls.log"
  mkdir -p "$PREFIX/bin" "$HOME_DIR" "$FAKE"
  : > "$LOG"

  cat > "$PREFIX/bin/songforge" <<EOF
#!/usr/bin/env sh
printf '%s\n' "\$*" >> "$LOG"
if [ "\$1" = "--version" ]; then echo "songforge 0.2.0"; fi
exit 0
EOF
  chmod +x "$PREFIX/bin/songforge"

  cat > "$FAKE/curl" <<'EOF'
#!/usr/bin/env sh
echo 0
EOF
  chmod +x "$FAKE/curl"

  if [ -n "$VRAM" ]; then
    cat > "$FAKE/nvidia-smi" <<EOF
#!/usr/bin/env sh
echo "$VRAM"
EOF
    chmod +x "$FAKE/nvidia-smi"
  fi
}

RUN_SCRIPT="$SCRIPT"

run_deploy() {
  path="$1"
  shift
  env -i HOME="$HOME_DIR" PATH="$FAKE:$PREFIX/bin:$path" \
    sh "$RUN_SCRIPT" --prefix "$PREFIX" --skip-models "$@" > "$CASE/out.txt" 2>&1
}

# deploy.sh 用 command -v python3 决定走合并还是回退，这里给它一个确定的解释器，
# 否则结果取决于宿主机 python3 的状态。
with_python() {
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$PYBIN" > "$FAKE/python3"
  chmod +x "$FAKE/python3"
}

with_broken_python() {
  printf '#!/bin/sh\nexit 1\n' > "$FAKE/python3"
  chmod +x "$FAKE/python3"
}

echo "case 1: 8 GB 显卡写 staged 配置并传 --staged"
setup c1 8192
with_python
run_deploy /usr/bin:/bin
CFG="$HOME_DIR/.config/acemusic/settings.json"
if [ -f "$CFG" ]; then ok "settings.json 写出来了"; else bad "settings.json 写出来了"; fi
jends "$CFG" models /share/acemusic/models; check "models 指向部署目录" $?
jends "$CFG" audio /share/acemusic/outputs; check "audio 指向部署目录" $?
jcheck "$CFG" onboarded true; check "onboarded 已保存" $?
jcheck "$CFG" launch.staged true; check "launch.staged 为 true" $?
jcheck "$CFG" launch.audio_vram_gib 6.5; check "音频显存预算 6.5 GB" $?
grep -q '^service start --staged$' "$LOG"; check "service start 带了 --staged" $?
got=$(env -i HOME="$HOME_DIR" PATH=/usr/bin:/bin sh -lc 'printf %s "$ACEMUSIC_RUNTIME_DIR"')
if [ "$got" = "$PREFIX/share/acemusic/runtime" ]; then
  ok "新开的登录 shell 拿得到 ACEMUSIC_RUNTIME_DIR"
else
  bad "新开的登录 shell 拿得到 ACEMUSIC_RUNTIME_DIR（实际：${got:-空}）"
fi

echo "case 2: 16 GB 显卡不写 launch 块"
setup c2 16384
with_python
run_deploy /usr/bin:/bin
CFG="$HOME_DIR/.config/acemusic/settings.json"
if [ -f "$CFG" ]; then ok "settings.json 写出来了"; else bad "settings.json 写出来了"; fi
jcheck "$CFG" onboarded true; check "onboarded 已保存" $?
jmissing "$CFG" launch; check "没有 launch 块" $?
if grep -q -- '--staged' "$LOG"; then
  bad "service start 不该带 --staged"
else
  ok "service start 没带 --staged"
fi

echo "case 3: 已有 settings.json 时合并而不是覆盖"
setup c3 8192
with_python
mkdir -p "$HOME_DIR/.config/acemusic"
printf '%s\n' '{"check_updates": false}' > "$HOME_DIR/.config/acemusic/settings.json"
run_deploy /usr/bin:/bin
CFG="$HOME_DIR/.config/acemusic/settings.json"
jcheck "$CFG" check_updates false; check "原有键保留" $?
jcheck "$CFG" launch.staged true; check "launch 块补上了" $?

echo "case 4: 没有 python3 时走回退写入"
setup c4 8192
MINBIN="$CASE/minbin"
mkdir -p "$MINBIN"
# 用绝对路径的包装脚本而不是符号链接：搬动二进制会让某些运行时找不到自己的库。
for tool in awk grep head uname mkdir cp sh; do
  src=$(command -v "$tool" || true)
  if [ -n "$src" ]; then
    printf '#!/bin/sh\nexec "%s" "$@"\n' "$src" > "$MINBIN/$tool"
    chmod +x "$MINBIN/$tool"
  fi
done
run_deploy "$MINBIN"
CFG="$HOME_DIR/.config/acemusic/settings.json"
if [ -f "$CFG" ]; then ok "settings.json 写出来了"; else bad "settings.json 写出来了（见 $CASE/out.txt）"; fi
jends "$CFG" models /share/acemusic/models; check "models 指向部署目录" $?
jcheck "$CFG" launch.staged true; check "launch.staged 为 true" $?
jcheck "$CFG" launch.audio_vram_gib 6.5; check "音频显存预算 6.5 GB" $?

echo "case 5: python3 存在但失败时，不谎报写入、不覆盖已有设置"
setup c5 8192
with_broken_python
mkdir -p "$HOME_DIR/.config/acemusic"
printf '%s\n' '{"check_updates": false}' > "$HOME_DIR/.config/acemusic/settings.json"
run_deploy /usr/bin:/bin
CFG="$HOME_DIR/.config/acemusic/settings.json"
jcheck "$CFG" check_updates false; check "原有键保留" $?
jmissing "$CFG" launch; check "没有谎报写入 launch 块" $?
grep -q '没有写进' "$CASE/out.txt"; check "输出了没写进去的警告" $?

echo "case 6: 回退安装只取上游程序，不执行 install.sh，也不依赖 PATH"
setup c6 ""
rm -f "$PREFIX/bin/songforge"
mkdir -p "$CASE/scripts" "$CASE/fixture/src"
cp "$SCRIPT" "$CASE/scripts/deploy.sh"
RUN_SCRIPT="$CASE/scripts/deploy.sh"

printf '#!/bin/sh\ncase "$1" in\n  -s) echo Linux ;;\n  -m) echo x86_64 ;;\n  *) echo Linux ;;\nesac\n' > "$FAKE/uname"
chmod +x "$FAKE/uname"

printf '#!/bin/sh\necho "fixture-upstream 9.9.9"\n' > "$CASE/fixture/src/acemusic"
chmod +x "$CASE/fixture/src/acemusic"
tar -czf "$CASE/fixture/acemusic-linux-x86_64.tar.gz" -C "$CASE/fixture/src" acemusic
( cd "$CASE/fixture" && sha256sum acemusic-linux-x86_64.tar.gz > acemusic-linux-x86_64.tar.gz.sha256 )

CURL_LOG="$CASE/curl.log"
: > "$CURL_LOG"
cat > "$FAKE/curl" <<EOF
#!/usr/bin/env sh
out=""
url=""
speed=0
while [ \$# -gt 0 ]; do
  case "\$1" in
    -o) out="\$2"; shift 2 ;;
    -w) speed=1; shift 2 ;;
    --max-time|-r|--retry) shift 2 ;;
    -*) shift ;;
    *) url="\$1"; shift ;;
  esac
done
printf '%s\n' "\$url" >> "$CURL_LOG"
if [ "\$speed" = 1 ]; then echo 0; exit 0; fi
case "\$url" in
  *.sha256) cp "$CASE/fixture/\$(basename "\$url")" "\$out" ;;
  *.tar.gz) cp "$CASE/fixture/\$(basename "\$url")" "\$out" ;;
  *) exit 1 ;;
esac
EOF
chmod +x "$FAKE/curl"

run_deploy /usr/bin:/bin --skip-verify

if [ -x "$BIN" ]; then ok "回退装出了可执行文件"; else bad "回退装出了可执行文件（见 $CASE/out.txt）"; fi
got=$("$BIN" --version 2>&1 || true)
if [ "$got" = "fixture-upstream 9.9.9" ]; then
  ok "装的是包里的程序"
else
  bad "装的是包里的程序（实际：$got）"
fi
if grep -q 'install.sh' "$CURL_LOG"; then
  bad "没有请求上游 install.sh"
else
  ok "没有请求上游 install.sh"
fi

echo
echo "$PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
