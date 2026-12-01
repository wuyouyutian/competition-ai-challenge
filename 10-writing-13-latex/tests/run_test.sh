#!/usr/bin/env bash
# 自检：用包内自带素材跑完整链路，不需要任何外部文件。
#   bash tests/run_test.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"
mkdir -p "$OUT/work" "$OUT/output"

# ---- 1. 转换 + 文献库 ----
python "$ROOT/scripts/md_to_latex.py" "$ROOT/tests/sample_draft.md" -o "$OUT/work/main.tex" >/dev/null
python "$ROOT/scripts/make_bib.py" "$ROOT/tests/sample_refs.json" -o "$OUT/work/refs.bib" >/dev/null

# ---- 2. 静态检查 ----
python "$ROOT/scripts/lint_tex.py" "$OUT/work/main.tex" --bib "$OUT/work/refs.bib" \
    -o "$OUT/output/lint_report.md" --json "$OUT/work/lint.json" >/dev/null

# ---- 3. 编译（含 bibtex 轮次）----
python "$ROOT/scripts/compile.py" "$OUT/work/main.tex" -o "$OUT/output/compile_report.md" \
    --json "$OUT/work/compile.json" >/dev/null

# ---- 4. 结构预览 ----
python "$ROOT/scripts/render_preview.py" "$ROOT/tests/sample_draft.md" -o "$OUT/output/preview.html" >/dev/null

python - <<PY
import json
from pathlib import Path

out = Path(r"$OUT")
lint = out / "output/lint_report.md"
assert "0 FAIL / 0 WARN" in lint.read_text(encoding="utf-8"), lint.read_text()[:400]

tex = (out / "work/main.tex").read_text(encoding="utf-8")
assert "\\\\cite{wang2026mic}" in tex
assert "\\\\begin{tabular}" in tex
assert "\\\\usepackage[UTF8]{ctex}" in tex

comp = json.loads((out / "work/compile.json").read_text(encoding="utf-8"))
assert comp["state"] in {"SUCCESS", "ENGINE_NOT_FOUND"}, comp
if comp["state"] == "SUCCESS":
    # 关键回归：有 bib 且正文有 \cite 时，引号里不该再有未解析引用
    assert comp["undefined_citations"] == [], comp["undefined_citations"]
    assert comp["bib_ok"] is True, comp
    pdf = Path(comp["pdf"])
    assert pdf.exists()
    import shutil, subprocess
    if shutil.which("pdftotext"):
        text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
        assert text.count("?") == 0, "PDF 里仍有未解析引用占位符 '?'"
else:
    assert not (out / "work/main.pdf").exists(), "没有引擎却出现了 PDF"

assert (out / "output/preview.html").exists()
print("latex: 0 FAIL / 0 WARN; cite/table/ctex OK; compile =", comp["state"])
PY

# ---- 5. 案例入口：case.json -> result.json（case_id + output_contract）----
python "$ROOT/scripts/case_runner.py" --case "$ROOT/tests/sample_case.json" \
    --out "$OUT/case/out" --work "$OUT/case/work" >/dev/null

python - <<PYCHK
import json
from pathlib import Path

res = json.loads(Path(r"$OUT/case/out/result.json").read_text(encoding="utf-8"))
assert res["case_id"] == "selftest-case", res.get("case_id")
assert res["run_status"]["state"] in {"success", "partial"}, res["run_status"]
contract = res["output_contract"]
assert contract, "output_contract 未被读取"
missing = [k for k in contract if res.get(k) is None]
if res["run_status"]["state"] == "success":
    assert not missing, f"success 但契约字段为空：{missing}"
assert res["input"]["identifier"] == "sample_draft.md"
change = Path(r"$OUT/case/out/change_report.md")
assert change.exists(), "缺少修改记录 change_report.md"
assert "改了什么" in change.read_text(encoding="utf-8")
assert res["main_result"]["change_report"] == "change_report.md"
assert (Path(r"$OUT/case/out") / "main.tex").exists()
print("case_runner: case_id=selftest-case state=%s contract=%d 缺 %d"
      % (res["run_status"]["state"], len(contract), len(missing)))
PYCHK

# ---- 6. 旧接口：直接调 make_result 仍可用 ----
python "$ROOT/scripts/make_result.py" --skill latex-writing-compilation \
    --input "$ROOT/tests/sample_draft.md" \
    --main "$ROOT/tests/result_main.json" \
    --evidence "$ROOT/tests/result_evidence.json" \
    --uncertainty "$ROOT/tests/result_uncertainty.json" \
    --status partial --reason "示例：未编译" --output "$OUT/output/result_direct.json" >/dev/null
python - <<PYOLD
import json
d = json.load(open(r"$OUT/output/result_direct.json", encoding="utf-8"))
assert d["run_status"]["state"] == "partial" and d["run_status"]["human_takeover"]
assert d["case_id"] is None  # 没给 --case 时不编造 case_id
print("make_result（旧接口）: partial, case_id=None")
PYOLD

# ---- 重复运行一致性：同一个 work 目录连跑两次，第二次不能因残留产物崩溃 ----
REP="$(mktemp -d)"
for i in 1 2; do
  python "$ROOT/scripts/case_runner.py" --case "$ROOT/examples/case.json" \
    --out "$REP/out$i" --work "$REP/work" >"$REP/run$i.log" 2>&1
done
python "$ROOT/tests/check_repeat.py" "$REP"

# ---- 压力用例：换行公式 / 代码块 / 缺图 / 字典形式参考文献 ----
STR="$(mktemp -d)"
python "$ROOT/scripts/case_runner.py" --case "$ROOT/tests/stress/case.json" \
  --out "$STR/out" --work "$STR/work" >"$STR/run.log" 2>&1 || { cat "$STR/run.log"; exit 1; }
python "$ROOT/tests/check_stress.py" "$STR"
python "$ROOT/tests/check_template.py" "$ROOT"

# ---- 编译分支（无 TeX 也能跑：用假引擎驱动失败/成功/部分成功三条路径）----
python "$ROOT/tests/check_engine.py"

# ---- 静态检查负例（表格列数 / 公式 label / 宏包顺序）----
python "$ROOT/tests/check_lint.py"

echo "TEST PASS -> $OUT"
