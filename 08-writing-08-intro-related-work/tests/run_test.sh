#!/usr/bin/env bash
# 自检：用包内自带素材跑完整链路，不需要任何外部文件。
#   bash tests/run_test.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"

# ---- 1. 修辞移动 + 大纲 + 草稿 ----
python "$ROOT/scripts/extract_moves.py" "$ROOT/tests/sample_chunks.json" -o "$OUT/moves.json" >/dev/null
python "$ROOT/scripts/build_outline.py" "$ROOT/tests/sample_plan.json" -o "$OUT/outline.md" --draft "$OUT/draft.md" >/dev/null

# ---- 2. 事实性核对（正例：数字都能在原文找到）----
python "$ROOT/scripts/ground_check.py" --draft "$OUT/draft.md" \
    --chunks "$ROOT/tests/sample_chunks.json" "$ROOT/tests/sample_source_wang.json" \
    -o "$OUT/grounding.md" --json "$OUT/grounding.json" >/dev/null

# ---- 3. 结构 + 引用 + 事实性 一并校验 ----
python "$ROOT/scripts/validate_draft.py" "$OUT/draft.md" --plan "$ROOT/tests/sample_plan.json" \
    --keys "$ROOT/tests/sample_keys.json" --chunks "$ROOT/tests/sample_chunks.json" \
    "$ROOT/tests/sample_source_wang.json" -o "$OUT/report.md" --json "$OUT/validation.json" >/dev/null

python - <<PY
import json
from pathlib import Path

out = Path(r"$OUT")
m = json.loads((out / "moves.json").read_text(encoding="utf-8"))
assert m["stats"]["sentences"] > 20
assert "M2_gap" in m["stats"]["by_move"], "no gap move detected"

g = json.loads((out / "grounding.json").read_text(encoding="utf-8"))["stats"]
assert g["units"] >= 3, g
assert g["fail"] == 0, f"正例不该有 FAIL：{g}"
assert g["ok"] >= 1, f"应有能被原文支撑的声明：{g}"

v = json.loads((out / "validation.json").read_text(encoding="utf-8"))
assert v["fail"] == 0, f"正例校验不该 FAIL：{v['findings']}"
print("moves:", m["stats"]["sentences"], "sentences;", len(m["stats"]["by_move"]), "move types")
print("grounding:", g["ok"], "OK /", g["weak"], "WEAK /", g["fail"], "FAIL;",
      "validation 0 FAIL /", v["warn"], "WARN")
PY

# ---- 4. 负例：编造数字必须被抓住 ----
python - <<PY
from pathlib import Path
draft = Path(r"$OUT/draft.md").read_text(encoding="utf-8")
Path(r"$OUT/draft_fab.md").write_text(
    draft + "\nWang 等证明 0.9 wt% Nb 添加可使腐蚀速率下降 90% [@wang2026mic]。\n", encoding="utf-8")
PY
python "$ROOT/scripts/ground_check.py" --draft "$OUT/draft_fab.md" \
    --chunks "$ROOT/tests/sample_chunks.json" "$ROOT/tests/sample_source_wang.json" \
    -o "$OUT/grounding_fab.md" --json "$OUT/grounding_fab.json" >/dev/null || true
python - <<PY
import json
from pathlib import Path
g = json.loads((Path(r"$OUT") / "grounding_fab.json").read_text(encoding="utf-8"))["stats"]
assert g["fail"] >= 1, f"编造的数字没有被抓住：{g}"
print("negative case caught:", g["fail"], "FAIL")
PY

# ---- 4b. 负例：缺研究空白/贡献必须被判 FAIL ----
python - <<PYGEN
import json
from pathlib import Path
plan = json.loads(Path(r"$ROOT/tests/sample_plan.json").read_text(encoding="utf-8"))
plan["blocks"] = [b for b in plan["blocks"] if b["move"] in ("M1_territory", "M0_related_work")]
Path(r"$OUT/plan_gap.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
PYGEN
python "$ROOT/scripts/build_outline.py" "$OUT/plan_gap.json" -o "$OUT/outline_gap.md" \
    --draft "$OUT/draft_gap.md" >/dev/null
python "$ROOT/scripts/validate_draft.py" "$OUT/draft_gap.md" --plan "$OUT/plan_gap.json" \
    --keys "$ROOT/tests/sample_keys.json" -o "$OUT/report_gap.md" \
    --json "$OUT/validation_gap.json" >/dev/null || true
python - <<PYCHK4
import json
from pathlib import Path
v = json.loads((Path(r"$OUT") / "validation_gap.json").read_text(encoding="utf-8"))
assert v["fail"] >= 1, f"缺四要素没有被判 FAIL：{v}"
assert any("四要素" in f["message"] for f in v["findings"]), v["findings"]
print("four-part negative case caught:", v["fail"], "FAIL")
PYCHK4

# ---- 4c. 计划审计：分组 / 空白推导 / 贡献对齐 ----
python "$ROOT/scripts/plan_audit.py" "$ROOT/tests/sample_plan_grouped.json" \
    --chunks "$ROOT/tests/sample_chunks.json" "$ROOT/tests/sample_source_wang.json" \
    -o "$OUT/audit_ok.md" --json "$OUT/audit_ok.json" >/dev/null
python - <<PYAUD
import json
from pathlib import Path
a = json.loads((Path(r"$OUT") / "audit_ok.json").read_text(encoding="utf-8"))["stats"]
assert a["fail"] == 0, f"分组齐全的计划不该 FAIL：{a}"
assert a["groups"] >= 2, f"应识别出至少两个技术路线：{a}"
assert a["contributions"] >= 1, a
print("plan audit ok:", a["fail"], "FAIL /", a["warn"], "WARN; groups =", a["groups"],
      "contributions =", a["contributions"])
PYAUD

# ---- 4d. 负例：贡献既无引用也无锚点、且数字编造 -> 必须 FAIL ----
python - <<PYBAD
import json
from pathlib import Path
plan = json.loads(Path(r"$ROOT/tests/sample_plan_grouped.json").read_text(encoding="utf-8"))
plan["contributions"] = [{"text": "使腐蚀速率下降 87%"}]
Path(r"$OUT/plan_bad_contrib.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
PYBAD
python "$ROOT/scripts/plan_audit.py" "$OUT/plan_bad_contrib.json" \
    --chunks "$ROOT/tests/sample_chunks.json" "$ROOT/tests/sample_source_wang.json" \
    -o "$OUT/audit_bad.md" --json "$OUT/audit_bad.json" >/dev/null || true
python - <<PYCHKBAD
import json
from pathlib import Path
a = json.loads((Path(r"$OUT") / "audit_bad.json").read_text(encoding="utf-8"))
assert a["stats"]["fail"] >= 1, f"无依据的贡献没有被判 FAIL：{a['stats']}"
msgs = " ".join(f["message"] for f in a["findings"])
assert "没有" in msgs or "锚点" in msgs, msgs
print("contribution negative case caught:", a["stats"]["fail"], "FAIL")
PYCHKBAD

# ---- 5. 案例入口：case.json -> result.json ----
CASE="$OUT/case"
mkdir -p "$CASE"
python - <<PY
import json
from pathlib import Path
root = Path(r"$ROOT")
case = Path(r"$CASE")
wang = json.loads((root / "tests/sample_source_wang.json").read_text(encoding="utf-8"))
(case / "wang.md").write_text("\n\n".join(c["text"] for c in wang["chunks"]) + "\n", encoding="utf-8")
wei = json.loads((root / "tests/sample_chunks.json").read_text(encoding="utf-8"))
(case / "wei.md").write_text("\n\n".join(c["text"] for c in wei["chunks"]) + "\n", encoding="utf-8")
(case / "plan.json").write_text((root / "tests/sample_plan.json").read_text(encoding="utf-8"),
                                encoding="utf-8")
manifest = {
    "case_id": "selftest-case",
    "papers": [{"key": "wang2026mic", "path": "wang.md"},
               {"key": "wei2022micro", "path": "wei.md"}],
    "plan": "plan.json",
    "references": ["wang2026mic", "wei2022micro"],
    "output_contract": {"draft_path": "draft.md", "grounding": "grounding report",
                        "validation": "validation report"},
}
(case / "case.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
PY
python "$ROOT/scripts/case_runner.py" --case "$CASE/case.json" \
    --out "$OUT/case/out" --work "$OUT/case/work" >/dev/null

python - <<PYCHK
import json
from pathlib import Path

res = json.loads(Path(r"$OUT/case/out/result.json").read_text(encoding="utf-8"))
assert res["case_id"] == "selftest-case", res.get("case_id")
assert res["run_status"]["state"] in {"success", "partial"}, res["run_status"]
contract = res["output_contract"]
assert contract and all(res.get(k) is not None for k in contract), contract
assert res["evidence"]["count"] >= 3, res["evidence"]["count"]
assert res["main_result"].get("plan_audit") is not None, "缺 plan_audit 统计"
assert (Path(r"$OUT/case/out") / "plan_audit.md").exists(), "缺少计划审计报告"
draft_text = (Path(r"$OUT/case/out") / "draft.md").read_text(encoding="utf-8")
paras = [p for p in draft_text.split("\n\n")
         if p.strip() and not p.lstrip().startswith("#")]
assert len(paras) < 9, f"草稿应合并成段而不是一句一段：{len(paras)} 段"
assert (Path(r"$OUT/case/out") / "change_report.md").exists(), "缺少修改记录"
assert "改了什么" in (Path(r"$OUT/case/out") / "change_report.md").read_text(encoding="utf-8")
print("case_runner: case_id=selftest-case state=%s contract=%d evidence=%d"
      % (res["run_status"]["state"], len(contract), res["evidence"]["count"]))
PYCHK

# ---- 6. 结果信封（旧接口）----
python "$ROOT/scripts/make_result.py" --skill intro-related-work-writing \
    --input "$ROOT/tests/sample_chunks.json" \
    --main "$ROOT/tests/result_main.json" \
    --evidence "$ROOT/tests/result_evidence.json" \
    --uncertainty "$ROOT/tests/result_uncertainty.json" \
    --status success --output "$OUT/result.json" >/dev/null

python - <<PYOLD
import json
d = json.load(open(r"$OUT/result.json", encoding="utf-8"))
assert d["run_status"]["state"] == "success" and d["evidence"]["count"] >= 1
assert "sha256" in d["input"]
assert d["case_id"] is None      # 没给 --case 时不编造 case_id
print("result.json: success, evidence", d["evidence"]["count"], "case_id=None")
PYOLD

echo "TEST PASS -> $OUT"
