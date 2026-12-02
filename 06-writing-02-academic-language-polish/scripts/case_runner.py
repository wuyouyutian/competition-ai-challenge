#!/usr/bin/env python3
"""One-command entry: read /input/case.json, polish the draft, write result.json.

Usage:
    python case_runner.py --case /input/case.json --out /app/output --work /app/work

链路（全部可离线、只用标准库）：

    doc_extract（按需）→ analyze_style → auto_edits → apply_polish(+guard)
                       → build_report → make_result

为什么需要它：这条链路原来要求执行模型先写 `edits.json` 才能继续，
没有模型介入时脚本只能停在一份"问题清单"上，平台上跑一次拿不到润色稿。
`auto_edits.py` 补的正是这一步——只做确定性、且经过受保护项预检的最小编辑。

状态口径：
  success       守卫 0 FAIL 且至少落地一条编辑
  partial       守卫有 FAIL（编辑动了受保护项，需作者确认）、或没有任何可落地的编辑（no-change）
  undetermined  材料读不出、或原文为空
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = "academic-language-polish"


def run(script: str, argv: list[str]) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(HERE / script), *argv],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def find_material(case_path: Path, case: dict) -> Path | None:
    """按 case.json 里的路径找草稿；找不到就扫案例目录里的 txt/md/docx/pdf。"""
    base = case_path.parent
    cands: list[Path] = []

    def walk(node):
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, str):
            p = Path(node)
            cands.append(p if p.is_absolute() else base / node)

    walk(case)
    for p in cands:
        if p.is_file() and p.suffix.lower() in {".txt", ".md", ".docx", ".pdf", ".tex"}:
            return p
    for p in sorted(base.iterdir()) if base.exists() else []:
        if p.is_file() and p.suffix.lower() in {".txt", ".md"} and p.name != "case.json":
            return p
    return None


def read_text(path: Path, work: Path) -> str:
    """txt/md 直读；其它格式先过 doc_extract。读不出就返回空串，由上层判 undetermined。"""
    if path.suffix.lower() in {".txt", ".md", ".tex"}:
        return path.read_text(encoding="utf-8", errors="replace")
    out = work / "extracted.txt"
    rc, log = run("doc_extract.py", [str(path), "-o", str(out), "--quiet"])
    if rc == 0 and out.exists():
        return out.read_text(encoding="utf-8", errors="replace")
    print(f"[case_runner] doc_extract 失败：{log.strip()[-200:]}")
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--max-edits", type=int, default=40)
    args = ap.parse_args()

    case = json.loads(args.case.read_text(encoding="utf-8")) if args.case.exists() else {}
    case_id = case.get("case_id") or case.get("id") or case.get("name")
    contract = case.get("output_contract") or {}
    if isinstance(contract, list):
        contract = {k: None for k in contract}
    args.out.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)

    material = find_material(args.case, case)

    def finish(status: str, reason: str, main: dict, evidence: list, uncertainty: dict,
               artifacts: list[str], guard: Path | None = None) -> int:
        (args.work / "main_result.json").write_text(
            json.dumps(main, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.work / "evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        (args.work / "uncertainty.json").write_text(
            json.dumps(uncertainty, ensure_ascii=False, indent=2), encoding="utf-8")
        argv = ["--skill", SKILL, "--input", str(material or args.case),
                "--case", str(args.case), "--status", status, "--reason", reason,
                "--main", str(args.work / "main_result.json"),
                "--evidence", str(args.work / "evidence.json"),
                "--uncertainty", str(args.work / "uncertainty.json"),
                "--output", str(args.out / "result.json")]
        if guard and guard.exists():
            argv += ["--guard", str(guard)]
        for a in artifacts:
            if (args.out / a).exists():
                argv += ["--artifact", a]
        rc, log = run("make_result.py", argv)
        sys.stdout.write(log)
        return rc

    if not material:
        rc = finish("undetermined", "案例目录里找不到草稿（txt/md/docx/pdf）", {}, [],
                    {"items": [{"kind": "missing_material",
                                "detail": "case.json 与案例目录都没有可用草稿"}],
                     "unreported": ["polished_text", "edits", "report"]}, ["result.json"])
        print("[case_runner] 状态 = undetermined（缺材料）")
        return rc or 2

    text = read_text(material, args.work)
    if not text.strip():
        rc = finish("undetermined", f"材料读不出文本：{material.name}", {}, [],
                    {"items": [{"kind": "empty_material",
                                "detail": "提取 0 字符；可能是扫描件或加密文档"}],
                     "unreported": ["polished_text", "edits", "report"]}, ["result.json"])
        print("[case_runner] 状态 = undetermined（无文本）")
        return rc or 2

    original = args.work / "original.txt"
    original.write_text(text, encoding="utf-8")

    issues = args.work / "issues.json"
    rc, log = run("analyze_style.py", [str(original), "-o", str(issues), "--lang", "auto"])
    if rc != 0 or not issues.exists():
        rc2 = finish("undetermined", "风格分析失败：" + log.strip()[-200:], {}, [],
                     {"items": [{"kind": "analyze_failed", "detail": log.strip()[-200:]}],
                      "unreported": ["polished_text", "edits"]}, ["result.json"])
        return rc2 or 2

    edits = args.work / "edits.json"
    run("auto_edits.py", [str(issues), "--original", str(original), "-o", str(edits)])
    meta_path = edits.with_suffix(edits.suffix + ".meta.json")
    edits_data = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {"skipped": []}
    raw_edits = json.loads(edits.read_text(encoding="utf-8")) if edits.exists() else []
    n_edits = len(raw_edits or [])

    polished = args.out / "润色稿.txt"
    changelog = args.work / "changelog.json"
    guard = args.work / "guard.json"
    rc, log = run("apply_polish.py", ["--original", str(original), "--edits", str(edits),
                                      "-o", str(polished), "--changelog", str(changelog),
                                      "--guard", str(guard), "--recheck"])
    if not polished.exists():
        rc2 = finish("undetermined", "应用编辑失败：" + log.strip()[-200:], {}, [],
                     {"items": [{"kind": "apply_failed", "detail": log.strip()[-200:]}],
                      "unreported": ["polished_text"]}, ["result.json"])
        return rc2 or 2

    # build_report 的 --before/--after 要的是 analyze_style 的 JSON（用 summary 对比问题数），
    # 不是纯文本；所以润色稿要再分析一次。
    after_issues = args.work / "issues_after.json"
    run("analyze_style.py", [str(polished), "-o", str(after_issues), "--lang", "auto"])

    report = args.out / "润色报告.md"
    argv_report = ["--before", str(issues), "--after", str(after_issues),
                   "--changelog", str(changelog), "--guard", str(guard),
                   "--original", str(original), "--polished", str(polished),
                   "-o", str(report)]
    rc_rep, log_rep = run("build_report.py", argv_report)
    if rc_rep != 0:
        print("[case_runner] 报告生成失败：" + log_rep.strip()[-200:])

    guard_summary = {}
    if guard.exists():
        guard_summary = (json.loads(guard.read_text(encoding="utf-8")) or {}).get("summary", {})
    fails = int(guard_summary.get("FAIL", 0) or 0)

    applied = json.loads(changelog.read_text(encoding="utf-8")) if changelog.exists() else {}
    applied_list = applied.get("edits") if isinstance(applied, dict) else applied
    applied_list = applied_list or raw_edits or []

    evidence = []
    for e in applied_list[:30]:
        loc = e.get("locator") or {}
        evidence.append({
            "claim": f"「{e.get('type', '润色')}」：{str(e.get('old'))[:40]} → {str(e.get('new'))[:40]}",
            "locator": {"offset": loc.get("offset", 0), "field": "edit"},
        })
    if not evidence:
        evidence.append({"claim": "本次未产生任何编辑（no-change）",
                         "locator": {"offset": 0, "field": "edit"}})

    items, unreported = [], []
    if fails:
        items.append({"kind": "guard_fail",
                      "detail": f"语义守卫 {fails} 处 FAIL（{guard_summary.get('by_class', {})}），"
                                f"编辑改动了受保护项，需作者逐条确认"})
    if n_edits == 0:
        items.append({"kind": "no_change",
                      "detail": "规则未命中任何可安全落地的编辑，润色稿与原文一致（no-change）"})
    skipped = edits_data.get("skipped") or []
    if skipped:
        items.append({"kind": "skipped_edits",
                      "detail": f"{len(skipped)} 条问题未被规则覆盖或预检拦下，"
                                f"列在 work/edits.json 的 skipped 里，需模型或人工接管"})
    items.append({"kind": "rule_mode",
                  "detail": "编辑来自规则表（extraction=rule），只做确定性替换；"
                            "语义改写仍需人工或模型确认"})

    status = "success" if (fails == 0 and n_edits > 0) else "partial"
    reason = "" if status == "success" else "；".join(
        i["detail"] for i in items if i["kind"] in ("guard_fail", "no_change")) or "需人工确认"

    main = {
        "polished_text": polished.name,
        "edits": "work/edits.json",
        "report": report.name if report.exists() else None,
        "count": n_edits,
        "edit_types": dict(sorted({e.get("type", ""): sum(1 for x in applied_list if x.get("type") == e.get("type"))
                                   for e in applied_list if e.get("type")}.items())),
        "guard": guard_summary,
        "skipped": len(skipped),
        "lang": edits_data.get("lang"),
        "input_chars": len(text),
        "mode": "rule",
    }

    artifacts = ["result.json"]
    for a in (polished.name, report.name):
        if (args.out / a).exists():
            artifacts.append(a)
    rc = finish(status, reason, main, evidence, {"items": items, "unreported": unreported},
                artifacts, guard)
    print(f"[case_runner] case_id={case_id}  编辑 {n_edits} 条  守卫 FAIL {fails}  状态 {status}")
    print(f"[case_runner] 结果 = {args.out / 'result.json'}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
