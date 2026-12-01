#!/usr/bin/env bash
# Smoke test for the academic-language-polish skill.
#
# Runs the full chain on the synthetic example draft and asserts behaviour,
# without storing any polished text or result JSON as a fixture:
#   1. analysis finds issues and polishing reduces them
#   2. a legitimate edit passes the semantic guard with 0 FAIL
#   3. an edit that drops a hedge/citation is caught by the guard (FAIL > 0)
#   4. result.json carries case_id and output_contract fields
#   5. guard FAIL downgrades status from success to partial
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/output"

cp "$ROOT/examples/case.txt" "$WORK/draft.txt"

python "$ROOT/scripts/build_glossary.py" "$WORK/draft.txt" -o "$WORK/glossary.json" >/dev/null
python "$ROOT/scripts/analyze_style.py" "$WORK/draft.txt" \
  -o "$WORK/before.json" --glossary "$WORK/glossary.json" >/dev/null

python "$ROOT/scripts/apply_polish.py" \
  --original "$WORK/draft.txt" --edits "$ROOT/examples/edits_example.json" \
  -o "$WORK/output/polished.txt" --changelog "$WORK/changelog.json" \
  --recheck --guard "$WORK/guard.json" >/dev/null

python "$ROOT/scripts/build_report.py" \
  --before "$WORK/before.json" --after "$WORK/output/polished_report.json" \
  --changelog "$WORK/changelog.json" --glossary "$WORK/glossary.json" \
  --guard "$WORK/guard.json" --original "$WORK/draft.txt" --polished "$WORK/output/polished.txt" \
  -o "$WORK/output/report.md" --html "$WORK/output/report.html" >/dev/null

# A deliberately destructive edit: drops a hedge and a citation.
cat > "$WORK/bad_edits.json" <<'JSON'
[{"id":"bad","type":"长句拆分",
  "old":"These results suggest that Nb addition may reduce the corrosion current density by up to 53% at 298 K [12].",
  "new":"These results show that Nb addition reduces the corrosion current density by 53% at 298 K.",
  "reason":"compress","occurrence":1}]
JSON
printf 'These results suggest that Nb addition may reduce the corrosion current density by up to 53%% at 298 K [12].\n' > "$WORK/en.txt"
python "$ROOT/scripts/guard_edits.py" --original "$WORK/en.txt" \
  --edits "$WORK/bad_edits.json" -o "$WORK/guard_bad.json" >/dev/null

cat > "$WORK/case.json" <<'JSON'
{"case_id":"SMOKE-001",
 "output_contract":{"polished_text":"润色后的完整文本","edits":"逐条修改说明"}}
JSON
python - "$WORK" <<'PY'
import json, os, sys
work = sys.argv[1]
before = json.load(open(os.path.join(work, "before.json"), encoding="utf-8"))["summary"]["total"]
after = json.load(open(os.path.join(work, "output", "polished_report.json"), encoding="utf-8"))["summary"]["total"]
guard = json.load(open(os.path.join(work, "guard.json"), encoding="utf-8"))["summary"]
guard_bad = json.load(open(os.path.join(work, "guard_bad.json"), encoding="utf-8"))["summary"]
changelog = json.load(open(os.path.join(work, "changelog.json"), encoding="utf-8"))
main = {"polished_text": open(os.path.join(work, "output", "polished.txt"), encoding="utf-8").read(),
        "edits": changelog["changes"]}
json.dump(main, open(os.path.join(work, "main.json"), "w", encoding="utf-8"), ensure_ascii=False)
json.dump([{"claim": "示例修改位置", "locator": {"paragraph": 1, "offset": 0}}],
          open(os.path.join(work, "ev.json"), "w", encoding="utf-8"), ensure_ascii=False)
json.dump({}, open(os.path.join(work, "unc.json"), "w", encoding="utf-8"))

assert before > 0, "example draft should produce issues"
assert after < before, f"issues did not decrease: {before} -> {after}"
assert guard["FAIL"] == 0, f"legitimate edits should pass the guard: {guard}"
assert guard_bad["FAIL"] > 0, "destructive edit must be caught by the guard"
assert changelog["applied"] == changelog["requested"], "example edits should all apply"
assert changelog["by_type"], "changelog should record modification types"
print(f"draft ok: {before} -> {after} issues, {changelog['applied']} edits, guard FAIL={guard['FAIL']}")
print(f"guard ok: destructive edit FAIL={guard_bad['FAIL']} {guard_bad['by_class']}")
PY

run_result() {
  python "$ROOT/scripts/make_result.py" --skill academic-language-polish \
    --input "$WORK/draft.txt" --case "$WORK/case.json" \
    --main "$WORK/main.json" --evidence "$WORK/ev.json" \
    --uncertainty "$WORK/unc.json" --guard "$1" --status success \
    --output "$WORK/result.json" >/dev/null
  python - "$WORK" <<'PY'
import json, os, sys
work = sys.argv[1]
d = json.load(open(os.path.join(work, "result.json"), encoding="utf-8"))
status, case_id = d["run_status"]["state"], d.get("case_id")
assert case_id == "SMOKE-001", f"case_id not carried: {case_id!r}"
assert "polished_text" in d and "edits" in d, "output_contract fields not carried to top level"
assert "output_contract" in d, "output_contract block missing"
print(f"result ok: status={status} case_id={case_id}")
PY
}

run_result "$WORK/guard.json"
run_result "$WORK/guard_bad.json"
python - "$WORK" <<'PY'
import json, os, sys
work = sys.argv[1]
d = json.load(open(os.path.join(work, "result.json"), encoding="utf-8"))
assert d["run_status"]["state"] == "partial", "guard FAIL must downgrade success to partial"
assert "语义守卫" in d["run_status"]["reason"], "partial reason should mention the guard"
print("downgrade ok: guard FAIL -> partial with reason")
PY

echo "SMOKE PASS"
