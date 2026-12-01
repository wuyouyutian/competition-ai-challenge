#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""case_runner.py —— 平台案例入口：读 /input/case.json，审计引用，写 /app/output/result.json

用法：
    python scripts/case_runner.py --case /input/case.json --out /app/output --work /app/work
    python scripts/case_runner.py --case case.json --no-fix     # 只审计，不生成改稿

行为：
  1. 读 case.json 的 case_id、output_contract，以及在材料字段里指到的 PDF / 文献库导出 / 正文；
  2. 对每篇稿件跑 ref_audit.run()（解析文献表 + 扫正文引用 + 重复检测）；
  3. 默认再生成编号重排稿与改稿说明（--no-fix 关闭）；
  4. 把契约字段按同名键回填到 result.json 顶层，缺的写进 uncertainty.unreported；
  5. 状态口径：有材料且审计完成 → success；文献表抽出但正文无数字引用 → partial；
     没有可用材料 / 解析不出条目 → undetermined。审计结论 FAIL 不算运行失败。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ref_audit as R  # noqa: E402

TEXT_REF_EXT = (".bib", ".ris", ".txt")
BODY_EXT = (".txt", ".md", ".tex")
VERDICT_RANK = {"PASS": 0, "WARN": 1, "FAIL": 2}


def scan_dir(root):
    """目录里找稿件（PDF）、文献库导出、正文文本。"""
    found = {"pdf": [], "refs": [], "body": []}
    if not root or not os.path.isdir(root):
        return found
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if not os.path.isfile(path):
            continue
        low = name.lower()
        if low.endswith(".pdf"):
            found["pdf"].append(path)
        elif low.endswith((".bib", ".ris")):
            found["refs"].append(path)
        elif low.endswith(".txt") and ("ref" in low or "bib" in low or "文献" in name):
            found["refs"].append(path)
        elif low.endswith(BODY_EXT):
            found["body"].append(path)
    return found


def pick(found):
    """优先文献库导出 + 正文（可控），其次最大的 PDF（正文最可能在这里）。"""
    pdf = max(found["pdf"], key=os.path.getsize) if found["pdf"] else None
    refs = found["refs"][0] if found["refs"] else None
    body = None
    for candidate in found["body"]:
        if refs and os.path.abspath(candidate) == os.path.abspath(refs):
            continue
        body = candidate
        break
    return pdf, refs, body


def main():
    ap = argparse.ArgumentParser(description="平台案例入口：case.json -> result.json")
    ap.add_argument("--case", required=True, help="case.json 路径")
    ap.add_argument("--out", default=None, help="输出目录，默认 /app/output")
    ap.add_argument("--work", default=None, help="中间产物目录，默认 /app/work")
    ap.add_argument("--no-fix", action="store_true", help="只审计，不生成编号重排稿")
    args = ap.parse_args()

    case_path = os.path.abspath(args.case)
    outdir = args.out or os.environ.get("SKILL_OUT_DIR", "/app/output")
    workdir = args.work or os.environ.get("SKILL_WORK_DIR", "/app/work")
    os.makedirs(outdir, exist_ok=True)
    os.makedirs(workdir, exist_ok=True)

    try:
        case_id, contract, contract_values, discovered = R.load_case(case_path)
    except Exception as exc:                      # case.json 读不了也要给结果
        R.write_case_result(outdir, "input", None, error="读不了 case.json：%s" % exc,
                            case_id=None, contract={})
        print("[case_runner] case.json 读取失败：%s" % exc)
        return 2

    roots = [os.path.dirname(case_path), "/input", workdir]
    found = {"pdf": [], "refs": [], "body": []}
    for root in roots:
        part = scan_dir(root)
        for key in found:
            found[key].extend(p for p in part[key] if p not in found[key])

    pdf = discovered.get("pdf") or pick(found)[0]
    refs = discovered.get("refs_file") or pick(found)[1]
    body = discovered.get("body_file") or pick(found)[2]

    if not pdf and not refs:
        R.write_case_result(outdir, case_id or "input", None,
                            error="case.json 与 /input 里都没有可读的稿件（PDF）或文献库导出（.bib/.ris/.txt）",
                            case_id=case_id, contract=contract)
        # 契约字段一个都没产出，逐项记进 unreported
        env = json.load(open(os.path.join(outdir, "result.json"), encoding="utf-8"))
        env["uncertainty"]["unreported"].extend("契约字段未产出：%s" % f for f in (contract or {}))
        with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as f:
            json.dump(env, f, ensure_ascii=False, indent=2)
        print("[case_runner] 状态 = undetermined　没有可用材料")
        return 2

    try:
        payload, _ = R.run(pdf=pdf, refs_file=None if pdf else refs, body_file=body,
                           outdir=outdir, input_id=case_id or None, fix=not args.no_fix,
                           case_id=case_id, contract=contract, contract_values=contract_values)
    except Exception as exc:
        R.write_case_result(outdir, case_id or "input", pdf or refs, error=exc,
                            case_id=case_id, contract=contract, contract_values=contract_values)
        print("[case_runner] 状态 = undetermined　%s" % exc)
        return 2

    envelope = json.load(open(os.path.join(outdir, "result.json"), encoding="utf-8"))
    missing = [f for f in (contract or {}) if f not in envelope]
    if missing:
        envelope["uncertainty"]["unreported"].extend("契约字段未产出：%s" % m for m in missing)
        if envelope["run_status"]["state"] == "success":
            envelope["run_status"].update(state="partial", label="部分完成",
                                          reason=envelope["run_status"]["reason"] +
                                          "；契约字段缺少 %s" % "、".join(missing))
        with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as f:
            json.dump(envelope, f, ensure_ascii=False, indent=2)

    fix = (payload.get("fix") or {})
    print("[case_runner] case_id = %s" % case_id)
    print("[case_runner] 材料    = %s" % os.path.basename(pdf or refs))
    print("[case_runner] 审计    = 文献 %d 条 / 正文引用 %d 处 / 结论 %s" % (
        payload["audit"]["ref_count"], payload["audit"]["cited_total"], payload["audit"]["verdict"]))
    if fix:
        print("[case_runner] 改稿    = 合并 %d 组、重写 %d 处引用标记" % (
            len(fix.get("merged") or []), fix.get("citations_rewritten", 0)))
    print("[case_runner] 状态    = %s　%s" % (envelope["run_status"]["state"],
                                              envelope["run_status"]["reason"]))
    print("[case_runner] 结果    = %s" % os.path.join(outdir, "result.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
