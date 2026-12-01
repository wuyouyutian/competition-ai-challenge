#!/usr/bin/env bash
# Regression test using an excerpt of a real paper:
# Wang et al., Corrosion Science (2026) — Nb microalloying S32205 DSS MIC.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"

python "$ROOT/scripts/extract_summary.py" "$ROOT/tests/sample_chunks.json" -o "$OUT/candidates.json"
python "$ROOT/scripts/build_notes.py" "$ROOT/tests/sample_notes.json" -o "$OUT/notes.md" --html "$OUT/notes.html"
python "$ROOT/scripts/validate_notes.py" "$ROOT/tests/sample_notes.json" -o "$OUT/validation.md" --strict

cat "$OUT/validation.md"

# Structured result envelope
python "$ROOT/scripts/make_result.py" --skill literature-structured-notes \
  --input "$ROOT/tests/sample_chunks.json" \
  --main "$ROOT/tests/result_main.json" \
  --evidence "$ROOT/tests/result_evidence.json" \
  --uncertainty "$ROOT/tests/result_uncertainty.json" \
  --status success --output "$OUT/result.json"
python - <<PYCHK
import json
d = json.load(open(r"$OUT/result.json", encoding="utf-8"))
assert d["run_status"]["state"] == "success" and d["evidence"]["count"] >= 1
assert "sha256" in d["input"]
assert "findings" in d["main_result"]["structured"]
print("result.json: success, evidence", d["evidence"]["count"])
PYCHK

# ---- 平台入口 run_case.py：章节对齐 / 页码 / 覆盖表 / 契约回填 ----
CASE="$(mktemp -d)"
cp "$ROOT/examples/paper_full.txt" "$CASE/paper.txt"
cp "$ROOT/examples/case_full.json" "$CASE/case.json"
python "$ROOT/scripts/run_case.py" --case "$CASE/case.json" \
  --out "$CASE/out" --work "$CASE/work" >"$CASE/run.log" 2>&1 || {
    cat "$CASE/run.log"; echo "run_case 失败"; exit 1; }

python - <<PYCHK2
import json
d = json.load(open(r"$CASE/out/result.json", encoding="utf-8"))
sections = [s["name"] for s in d["main_result"]["sections"]]
assert d["case_id"] == "example-full-01", d["case_id"]
assert len(sections) >= 5, sections
assert any("引言" in s for s in sections) and any("方法" in s for s in sections), sections
assert all(s.get("page") for s in d["main_result"]["sections"]), "章节缺页码"
assert d["run_status"]["state"] == "partial", d["run_status"]["state"]
assert d.get("notes") == "结构化笔记.md", d.get("notes")
assert d["main_result"]["missing_elements"] == [], d["main_result"]["missing_elements"]
print("run_case: 章节", len(sections), "页码齐全，契约回填", d.get("notes"), "状态 partial（草稿）")
PYCHK2

# ---- 抽取式字段填充：填进去的每句都必须在原文里 ----
python "$ROOT/tests/check_fields.py"

# ---- 完整论文：字段填充率与 provenance ----
python - <<PYCHK3
import json
d = json.load(open(r"$CASE/out/notes.json", encoding="utf-8"))
st = d["structured"]
prov = d.get("provenance") or {}
assert st["research_question"], "研究问题为空"
assert st["method"], "方法为空"
assert len(st["findings"]) >= 2, len(st["findings"])
assert st["metrics"], "数值指标为空"
for name in ("research_question", "method", "findings"):
    assert (prov.get(name) or {}).get("extraction") == "sentence-select", name
cov = d.get("field_coverage") or {}
assert cov.get("filled", 0) >= 3, cov
print("字段填充", cov.get("filled"), "/", cov.get("total"),
      "；发现", len(st["findings"]), "条；指标", len(st["metrics"]), "项")
PYCHK3

echo "TEST PASS -> $OUT"
