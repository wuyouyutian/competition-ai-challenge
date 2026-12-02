#!/usr/bin/env bash
# 一条命令跑完整链路：守卫红线 → 一键入口 → 产物与契约 → 重复运行一致
#   bash tests/run_test.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"
mkdir -p "$OUT/work" "$OUT/out"

# ---- 1. 守卫红线：该拦的必须拦，不该拦的不能拦 ----
python "$ROOT/tests/check_guard.py"

# ---- 2. 一键入口：case.json -> result.json ----
python "$ROOT/scripts/case_runner.py" --case "$ROOT/examples/case.json" \
  --out "$OUT/out" --work "$OUT/work" >"$OUT/runner.log" 2>&1 || {
    cat "$OUT/runner.log"; echo "case_runner 失败"; exit 1; }

python - <<PY
import json
from pathlib import Path

out = Path(r"$OUT/out")
res = json.loads((out / "result.json").read_text(encoding="utf-8"))
assert res["case_id"] == "example-polish-01", res.get("case_id")
assert res["run_status"]["state"] == "success", res["run_status"]
main = res["main_result"]
assert main["count"] >= 3, main["count"]
assert not main["guard"].get("FAIL"), main["guard"]
# 契约字段逐个回填到顶层
contract = res.get("output_contract") or {}
missing = [k for k in contract if res.get(k) is None]
assert not missing, f"契约字段未回填：{missing}"
# 证据必须带 locator
items = res["evidence"]["items"]
assert items and all(i.get("locator") for i in items), "证据缺 locator"
# 产物齐全
for name in ("润色稿.txt", "润色报告.md"):
    assert (out / name).exists(), name
print("一键入口：编辑 %d 条、守卫 0 FAIL、契约 %d 项、证据 %d 条、状态 %s"
      % (main["count"], len(contract), len(items), res["run_status"]["state"]))
PY

# ---- 3. 润色稿没有动数字：原文里的数值必须一个不少 ----
python - <<PY
import json, re
from pathlib import Path

work = Path(r"$OUT/work")
original = (work / "original.txt").read_text(encoding="utf-8")
polished = (Path(r"$OUT/out") / "润色稿.txt").read_text(encoding="utf-8")
num = re.compile(r"\d+(?:\.\d+)?\s*(?:%|wt%|°C|V|mV|h|min|μA|MPa|GPa)?")
o = sorted(num.findall(original))
p = sorted(num.findall(polished))
assert o == p, f"数值集合被改动：{set(o) ^ set(p)}"
print("数值保全：%d 个数值原文与润色稿一致" % len(o))
PY

# ---- 4. 原有手工路径不回归：用包内示例 edits_example.json 仍能跑通 ----
python "$ROOT/scripts/apply_polish.py" --original "$ROOT/examples/case.txt" \
  --edits "$ROOT/examples/edits_example.json" -o "$OUT/out/manual.txt" \
  --changelog "$OUT/work/manual.json" --guard "$OUT/work/manual_guard.json" --recheck \
  >"$OUT/manual.log" 2>&1 || { cat "$OUT/manual.log"; echo "手工路径回归失败"; exit 1; }
python - <<PY
import json
from pathlib import Path
g = json.loads(Path(r"$OUT/work/manual_guard.json").read_text(encoding="utf-8"))
s = g.get("summary") or {}
assert int(s.get("FAIL", 0) or 0) == 0, f"示例 edits 触发守卫 FAIL：{s}"
print("手工路径：示例 edits 应用成功，守卫 0 FAIL")
PY

# ---- 5. 重复运行一致：同一 work 目录连跑两次不能因残留崩掉 ----
REP="$(mktemp -d)"
for i in 1 2; do
  python "$ROOT/scripts/case_runner.py" --case "$ROOT/examples/case.json" \
    --out "$REP/out$i" --work "$REP/work" >"$REP/run$i.log" 2>&1
done
python - <<PY
import json
from pathlib import Path
a = json.loads(Path(r"$REP/out1/result.json").read_text(encoding="utf-8"))
b = json.loads(Path(r"$REP/out2/result.json").read_text(encoding="utf-8"))
assert a["main_result"]["count"] == b["main_result"]["count"]
assert a["run_status"]["state"] == b["run_status"]["state"]
print("重复运行：两次编辑数与状态一致（%d / %s）"
      % (a["main_result"]["count"], a["run_status"]["state"]))
PY

echo "TEST PASS -> $OUT"
