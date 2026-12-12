#!/usr/bin/env sh
# songforge · 文档引用的脚本必须存在（CI 用，也可以本地跑）
# 用法: sh scripts/check-doc-refs.sh    （在仓库根目录执行）
#
# 查两类漂移：文档点名了不存在的脚本；文档用 scripts/xxx.* 通配，但一个文件都匹配不到。

set -eu

DOCS="README.md README.en.md CONTRIBUTING.md CONTRIBUTING.en.md CHANGELOG.md SKILL.md SKILL.en.md"
for f in references/*.md references/en/*.md; do
  if [ -f "$f" ]; then DOCS="$DOCS $f"; fi
done

missing=0
report() {
  echo "::error file=$1::$2"
  missing=1
}

# shellcheck disable=SC2086
for ref in $(grep -ohE '(scripts|tests)/[A-Za-z0-9._-]+\.(ps1|sh|py)' $DOCS 2>/dev/null | sort -u || true); do
  if [ -f "$ref" ]; then
    echo "ok  $ref"
  else
    report "$ref" "文档引用了不存在的 $ref"
  fi
done

# shellcheck disable=SC2086
for ref in $(grep -ohE '(scripts|tests)/[A-Za-z0-9._-]+\.\*' $DOCS 2>/dev/null | sort -u || true); do
  # shellcheck disable=SC2086
  if ls $ref >/dev/null 2>&1; then
    echo "ok  $ref"
  else
    report "$ref" "文档里的通配引用 $ref 匹配不到任何文件"
  fi
done

if [ "$missing" -ne 0 ]; then
  exit 1
fi

echo "文档引用检查通过"
