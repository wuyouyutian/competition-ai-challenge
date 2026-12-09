#!/usr/bin/env bash
# 全链自检：红线负例 → 三种材料出图 → 兜底扫描 → 包自查
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "== 1. 红线负例 =="
python "$ROOT/tests/check_spec.py" || { echo "红线测试未通过"; exit 1; }

echo "== 2. 三种材料出图 =="
for name in workorder_relation caption_figure3 chart_data chart_current; do
  ext=$(ls "$ROOT/examples/$name".* 2>/dev/null | head -1)
  [ -z "$ext" ] && { echo "缺示例 $name"; exit 1; }
  mkdir -p "$TMP/$name/in"
  cp "$ext" "$TMP/$name/in/"
  printf '{"case_id":"%s"}\n' "$name" > "$TMP/$name/in/case.json"
  python "$ROOT/scripts/case_runner.py" --case "$TMP/$name/in/case.json" \
    --out "$TMP/$name/out" --work "$TMP/$name/work" > "$TMP/$name/log" 2>&1
  python - "$TMP/$name" "$name" <<'PY'
import json, sys
from pathlib import Path
base, name = Path(sys.argv[1]), sys.argv[2]
res = json.loads((base / "out" / "result.json").read_text(encoding="utf-8"))
assert res["run_status"] == "success", f"{name}: 状态 {res['run_status']} {res['notes']}"
assert res["checks"]["FAIL"] == 0, f"{name}: FAIL {res['checks']}"
arts = res["artifacts"]
for key in ("svg", "png", "pdf", "report"):
    assert arts.get(key) and (base / "out" / arts[key]).exists(), f"{name}: 缺 {key}"
svg = (base / "out" / arts["svg"]).read_text(encoding="utf-8")
assert "<text" in svg and "layer-entities" in svg, f"{name}: SVG 结构不对"
print(f"  {name}: success | 实体 {res['counts']['entities']} | 关系 {res['counts']['relations']} | "
      f"类别 {res['counts']['categories']} | FAIL {res['checks']['FAIL']}")
PY
done

echo "== 3. 兜底扫描（case.json 给不存在的键）=="
mkdir -p "$TMP/fallback/in"
cp "$ROOT/examples/chart_data.csv" "$TMP/fallback/in/"
printf '{"case_id":"fallback-case","unexpected_key":"nope"}\n' > "$TMP/fallback/in/case.json"
python "$ROOT/scripts/case_runner.py" --case "$TMP/fallback/in/case.json" \
  --out "$TMP/fallback/out" --work "$TMP/fallback/work" > "$TMP/fallback/log" 2>&1
python - "$TMP/fallback/out/result.json" <<'PY'
import json, sys
res = json.load(open(sys.argv[1], encoding="utf-8"))
assert res["run_status"] == "success", res["notes"]
assert res["input"]["name"] == "chart_data.csv", res["input"]
print(f"  兜底识别到 {res['input']['name']}，图型 {res['figure_type']}")
PY

echo "== 4. 包自查 =="
python - "$ROOT" <<'PY'
import os, sys
from pathlib import Path
root = Path(sys.argv[1])
files = [p for p in root.rglob("*") if p.is_file()
         and "_t" not in p.parts and "__pycache__" not in p.parts]
bad = [p for p in files if p.suffix.lower() in {".pyc", ".log", ".out", ".ini", ".sample"}]
total = sum(p.stat().st_size for p in files)
big = max(files, key=lambda p: p.stat().st_size)
assert not bad, f"违规文件：{[str(p) for p in bad[:3]]}"
assert len(files) <= 50, f"文件数 {len(files)} 超过 50"
assert total <= 2 * 1024 * 1024, f"总量 {total} 超过 2MB"
assert big.stat().st_size <= 500 * 1024, f"单文件 {big} 超过 500KB"
print(f"  {len(files)} 个文件 / {total/1024:.0f} KB / 最大 {big.name} {big.stat().st_size/1024:.0f} KB")
PY

echo "TEST PASS"
