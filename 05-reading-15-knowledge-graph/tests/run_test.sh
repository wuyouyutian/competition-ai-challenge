#!/usr/bin/env bash
# 一条命令跑完整链路：摄取 → 候选 → 自动构图 → 构图 → 校验 → 查询 → 渲染 → 结果信封
#   bash tests/run_test.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"
mkdir -p "$OUT/work" "$OUT/out"

# ---- 1. 分步链路（等价于 run_case 内部做的七步）----
python "$ROOT/scripts/ingest_corpus.py" --manifest "$ROOT/examples/corpus-manifest.json" \
  --primary "$ROOT/examples/primary-material.json" \
  --secondary "$ROOT/examples/secondary-material.json" \
  -o "$OUT/work/chunks.json" >/dev/null

python "$ROOT/scripts/extract_candidates.py" "$OUT/work/chunks.json" \
  -o "$OUT/work/candidates.json" >/dev/null

python "$ROOT/scripts/auto_graph.py" "$OUT/work/candidates.json" \
  -o "$OUT/work/graph_input.json" --chunks "$OUT/work/chunks.json" >/dev/null

python "$ROOT/scripts/build_graph.py" "$OUT/work/graph_input.json" \
  -o "$OUT/work/graph.json" >/dev/null

python "$ROOT/scripts/validate_graph.py" "$OUT/work/graph.json" \
  -o "$OUT/work/validation.md" --json "$OUT/work/validation.json" >/dev/null

python "$ROOT/scripts/query_graph.py" "$OUT/work/graph.json" \
  --spec "$ROOT/examples/queries_spec.json" -o "$OUT/work/queries.json" >/dev/null

python "$ROOT/scripts/render_graph.py" "$OUT/work/graph.json" \
  -o "$OUT/work/graph.html" --svg "$OUT/work/graph.svg" >/dev/null

python - <<PY
import json
from pathlib import Path

out = Path(r"$OUT")
g = json.loads((out / "work/graph.json").read_text(encoding="utf-8"))
assert g["nodes"], "图为空"
assert g["edges"], "没有任何关系"
# 每条边都要能回到原文：段落 ID + 短引
for e in g["edges"]:
    assert e.get("paragraph_id"), e
    assert e.get("quote"), e
v = json.loads((out / "work/validation.json").read_text(encoding="utf-8"))
assert v["fail"] == 0, v["findings"]
q = json.loads((out / "work/queries.json").read_text(encoding="utf-8"))["queries"]
assert len(q) == 3, len(q)
assert any(x.get("found") for x in q), "三条查询全部未命中"
assert (out / "work/graph.html").exists() and (out / "work/graph.svg").exists()
print("分步链路：节点 %d / 边 %d / 校验 0 FAIL / 查询命中 %d"
      % (len(g["nodes"]), len(g["edges"]), sum(1 for x in q if x.get("found"))))
PY

# ---- 2. 一键入口：case.json -> result.json ----
python "$ROOT/scripts/run_case.py" --case "$ROOT/examples/case.json" \
  --out "$OUT/out" --work "$OUT/work2" >/dev/null

python - <<PY
import json
from pathlib import Path

res = json.loads(Path(r"$OUT/out/result.json").read_text(encoding="utf-8"))
assert res["case_id"] == "example-kg-01", res.get("case_id")
assert res["run_status"]["state"] in {"success", "partial"}, res["run_status"]
main = res["main_result"]
assert main["node_count"] > 0 and main["edge_count"] > 0, main
assert main["query_hit"], main
# 契约字段逐个回填到顶层
contract = res.get("output_contract") or {}
missing = [k for k in contract if res.get(k) is None]
assert not missing, f"契约字段未回填：{missing}"
items = res["evidence"]["items"]
assert items and all(i.get("locator") for i in items), "证据缺 locator"
for name in ("graph.json", "图谱校验报告.md", "知识图谱.html"):
    assert (Path(r"$OUT/out") / name).exists(), name
print("一键入口：case_id 回填、契约 %d 项、证据 %d 条、状态 %s"
      % (len(contract), len(evidence_items := items), res["run_status"]["state"]))
PY

# ---- 3. 红线测试：谓词映射 / 丢弃规则 / 跨篇不合并 / 别名 ----
python "$ROOT/tests/check_graph.py"

# ---- 4. 重复运行一致：同一工作目录连跑两次不能因残留崩掉 ----
REP="$(mktemp -d)"
for i in 1 2; do
  python "$ROOT/scripts/run_case.py" --case "$ROOT/examples/case.json" \
    --out "$REP/out$i" --work "$REP/work" >"$REP/run$i.log" 2>&1
done
python - <<PY
import json
from pathlib import Path
a = json.loads(Path(r"$REP/out1/result.json").read_text(encoding="utf-8"))
b = json.loads(Path(r"$REP/out2/result.json").read_text(encoding="utf-8"))
assert a["main_result"]["node_count"] == b["main_result"]["node_count"]
assert a["main_result"]["edge_count"] == b["main_result"]["edge_count"]
assert a["run_status"]["state"] == b["run_status"]["state"]
print("重复运行：两次节点/边/状态一致（%d / %d / %s）"
      % (a["main_result"]["node_count"], a["main_result"]["edge_count"], a["run_status"]["state"]))
PY

echo "TEST PASS -> $OUT"
