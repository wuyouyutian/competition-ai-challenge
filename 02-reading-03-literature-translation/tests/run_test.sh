#!/usr/bin/env bash
# Self-contained regression test using an excerpt of a real paper:
# Di et al., "Improved corrosion resistance of laser directed energy deposited
# AlCoCrFeNi2.1 eutectic high-entropy alloy ...", Corrosion Science 266 (2026) 113836.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"
python "$ROOT/scripts/build_bilingual.py" \
  --source "$ROOT/tests/sample_chunks.json" \
  --translations "$ROOT/tests/sample_translations.json" \
  --glossary "$ROOT/tests/sample_glossary.json" \
  -o "$OUT/bilingual.md" --html "$OUT/bilingual.html"
python "$ROOT/scripts/qa_translation.py" \
  --source "$ROOT/tests/sample_chunks.json" \
  --translations "$ROOT/tests/sample_translations.json" \
  --glossary "$ROOT/tests/sample_glossary.json" \
  -o "$OUT/qa.md" --strict
cat "$OUT/qa.md"
# Structured result envelope
python "$ROOT/scripts/make_result.py" --skill literature-translation   --input "$ROOT/tests/sample_chunks.json"   --main "$ROOT/tests/result_main.json"   --evidence "$ROOT/tests/result_evidence.json"   --uncertainty "$ROOT/tests/result_uncertainty.json"   --status success --output "$OUT/result.json"
python - <<PYCHK
import json
d = json.load(open(r"$OUT/result.json", encoding="utf-8"))
assert d["schema_version"] == "1.0" and d["run_status"]["state"] == "success"
assert "sha256" in d["input"] and d["evidence"]["count"] >= 1
print("result.json: success, evidence", d["evidence"]["count"])
PYCHK

echo "TEST PASS -> $OUT"
