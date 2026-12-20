#!/usr/bin/env python3
"""Local smoke check: run the bundled exporter on TIFF/PDF/EPS examples."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    script = root / "scripts" / "export_artwork.py"
    examples = root / "examples" / "minimal"
    figure = examples / "figure_script.py"
    failures = []
    with tempfile.TemporaryDirectory(prefix="s06-self-check-") as td:
        for fmt in ("tiff", "pdf", "eps"):
            req = examples / f"requirements_{fmt}.json"
            outdir = Path(td) / fmt
            proc = subprocess.run([sys.executable, str(script), str(req), str(figure), str(outdir)],
                                  capture_output=True, text=True, timeout=180)
            pf_path = outdir / "preflight.json"
            rs_path = outdir / "result.json"
            ok = proc.returncode == 0 and pf_path.exists() and rs_path.exists()
            if ok:
                pf = json.loads(pf_path.read_text(encoding="utf-8"))
                rs = json.loads(rs_path.read_text(encoding="utf-8"))
                ok = (pf.get("all_pass") is True and pf.get("pass_all") is True
                      and rs.get("status") == "ok" and rs.get("file", {}).get("bytes", 0) > 0)
                print(f"{fmt}: all_pass={pf.get('all_pass')} status={rs.get('status')} "
                      f"bytes={rs.get('file', {}).get('bytes')}")
            else:
                print(f"{fmt}: FAILED rc={proc.returncode} stdout={proc.stdout[-200:]} stderr={proc.stderr[-200:]}")
            if not ok:
                failures.append(fmt)

        # Honest failure: an EPS request with a transparent background must not be
        # reported as supporting standard EPS transparency.
        bad = json.loads((examples / "requirements_eps.json").read_text(encoding="utf-8"))
        bad["file_name"] = "transparent.eps"
        bad["transparent"] = True
        bad_req = Path(td) / "transparent_eps.json"
        bad_req.write_text(json.dumps(bad), encoding="utf-8")
        bad_out = Path(td) / "transparent_eps"
        subprocess.run([sys.executable, str(script), str(bad_req), str(figure), str(bad_out)],
                       capture_output=True, text=True, timeout=180)
        bad_pf_path = bad_out / "preflight.json"
        if bad_pf_path.exists():
            bad_pf = json.loads(bad_pf_path.read_text(encoding="utf-8"))
            bad_check = next((c for c in bad_pf.get("checks", [])
                              if c.get("name") == "transparency"), None)
            if not (bad_pf.get("all_pass") is False and bad_check and bad_check.get("pass") is False):
                failures.append("transparent-eps-honesty")
            print(f"transparent-eps: all_pass={bad_pf.get('all_pass')} "
                  f"transparency_pass={bad_check.get('pass') if bad_check else None}")
        else:
            failures.append("transparent-eps-no-preflight")
            print("transparent-eps: FAILED no preflight.json")

        # Missing make_figure() must produce a failed result rather than a fake pass.
        bad_script = Path(td) / "missing_make_figure.py"
        bad_script.write_text("x = 1\n", encoding="utf-8")
        fail_out = Path(td) / "missing_make_figure"
        proc = subprocess.run([sys.executable, str(script), str(examples / "requirements_tiff.json"),
                               str(bad_script), str(fail_out)],
                              capture_output=True, text=True, timeout=60)
        fail_rs = fail_out / "result.json"
        if fail_rs.exists():
            rs = json.loads(fail_rs.read_text(encoding="utf-8"))
            if rs.get("status") != "failed" or proc.returncode == 0:
                failures.append("missing-make_figure")
            print(f"missing-make_figure: status={rs.get('status')} rc={proc.returncode}")
        else:
            failures.append("missing-make_figure-no-result")
            print("missing-make_figure: FAILED no result.json")

    if failures:
        print("SELF-CHECK FAILED:", ", ".join(failures))
        return 1
    print("SELF-CHECK PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
