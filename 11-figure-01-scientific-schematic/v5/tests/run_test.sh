#!/usr/bin/env bash
# 一条命令跑通三份示例 + 负例断言。
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONDONTWRITEBYTECODE=1
TMP="$(mktemp -d "${TMPDIR:-/tmp}/figure-forge-XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

echo "== 示例 1/3：关系描述工作单"
python "$ROOT/scripts/case_runner.py" --case "$ROOT/examples/case.json" \
  --out "$TMP/out1" --work "$TMP/work1" || exit 1

echo "== 示例 2/3：文献图注"
python "$ROOT/scripts/case_runner.py" --case "$ROOT/examples/case_caption.json" \
  --out "$TMP/out2" --work "$TMP/work2" || exit 1

echo "== 示例 3/3：数据表"
python "$ROOT/scripts/case_runner.py" --case "$ROOT/examples/case_chart.json" \
  --out "$TMP/out3" --work "$TMP/work3" || exit 1

for d in 1 2 3; do
  for f in figure.svg figure.png figure.pdf result.json verify_report.md; do
    [ -s "$TMP/out$d/$f" ] || { echo "MISSING $TMP/out$d/$f"; exit 1; }
  done
done

echo "== 统一硬门禁（固定 check ID + 全部旧/新套件）"
python "$ROOT/tests/check.py" || exit 1

echo "TEST PASS"
