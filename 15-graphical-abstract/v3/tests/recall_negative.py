#!/usr/bin/env python3
"""v3 漏抽召回负控：候选账本存在但 spec 漏掉/改坏时，source_recall_complete 必须 FAIL。"""
from __future__ import annotations
import copy, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from run_ga import run  # noqa: E402
from verify_ga import check  # noqa: E402


def failed_ids(chk):
    return [c["id"] for c in chk if c["status"] == "fail"]


def load(out):
    res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    spec = json.load(open(os.path.join(out, "panel_map.json"), encoding="utf-8"))
    meta = json.load(open(os.path.join(out, "render_meta.json"), encoding="utf-8"))
    svg = open(os.path.join(out, "graphical_abstract.svg"), encoding="utf-8").read()
    exp = dict(res.get("exports", {}))
    exp.update({"png_path": os.path.join(out, "graphical_abstract.png"),
                "pdf_path": os.path.join(out, "graphical_abstract.pdf"),
                "svg_path": os.path.join(out, "graphical_abstract.svg"),
                "dpi": 300, "expected_px": exp.get("png_px")})
    return spec, meta, svg, exp


def main() -> int:
    out = tempfile.mkdtemp(prefix="ga-recall-")
    run(os.path.join(ROOT, "examples", "case_full.json"), out)
    spec, meta, svg, exp = load(out)
    source = open(os.path.join(ROOT, "examples", "full.txt"), encoding="utf-8").read()
    base = check(spec, svg, meta, source, svg, exports=exp)
    base_fail = failed_ids(base)
    results = []

    # 1) 删除一个实体（候选账本仍有该实体）
    s = copy.deepcopy(spec)
    victim = s["entities"][0]["label"]
    s["entities"] = s["entities"][1:]
    for p in s["panels"]:
        p["entities"] = [x for x in p["entities"] if x != victim]
        p["entity_ids"] = [x for x in p["entity_ids"] if x != s["entities"][0]["id"] if s["entities"]]
    f = failed_ids(check(s, svg, meta, source, svg, exports=exp))
    results.append({"name": "drop_entity", "caught": "source_recall_complete" in f,
                    "failed": f, "detail": f"删除实体 {victim}"})

    # 2) 删除一个关系
    s = copy.deepcopy(spec)
    victim_r = s["relations"][0]["id"]
    s["relations"] = s["relations"][1:]
    for p in s["panels"]:
        p["relations"] = [x for x in p["relations"] if x["id"] != victim_r]
    f = failed_ids(check(s, svg, meta, source, svg, exports=exp))
    results.append({"name": "drop_relation", "caught": "source_recall_complete" in f,
                    "failed": f, "detail": f"删除关系 {victim_r}"})

    # 3) 删除一个可画数值
    s = copy.deepcopy(spec)
    victim_v = next(v["id"] for v in s["values"] if v["status"] == "ok")
    s["values"] = [x for x in s["values"] if x["id"] != victim_v]
    for p in s["panels"]:
        p["values"] = [x for x in p["values"] if x["id"] != victim_v]
    f = failed_ids(check(s, svg, meta, source, svg, exports=exp))
    results.append({"name": "drop_value", "caught": "source_recall_complete" in f,
                    "failed": f, "detail": f"删除数值 {victim_v}"})

    # 4) 候选账本里出现一个未绑定候选（候选出现但解析漏抽）
    s = copy.deepcopy(spec)
    s["candidates"]["entities"].append({"label": "未绑定候选实体", "line": 2,
                                        "quote": "肿瘤微环境限制药物渗透", "bound": False})
    f = failed_ids(check(s, svg, meta, source, svg, exports=exp))
    results.append({"name": "inject_unbound_candidate", "caught": "source_recall_complete" in f,
                    "failed": f, "detail": "注入未绑定候选实体"})

    # 5) 改坏实体标签（候选账本仍指向原 label）
    s = copy.deepcopy(spec)
    s["entities"][0]["label"] = s["entities"][0]["label"] + "X"
    for p in s["panels"]:
        p["entities"] = [x + "X" if x == spec["entities"][0]["label"] else x for x in p["entities"]]
    f = failed_ids(check(s, svg, meta, source, svg, exports=exp))
    results.append({"name": "relabel_entity", "caught": "source_recall_complete" in f,
                    "failed": f, "detail": "实体标签改成不在来源中的文本"})

    # 6) 删除候选账本本身：没有账本就不能宣称召回完整
    s = copy.deepcopy(spec)
    s.pop("candidates", None)
    f = failed_ids(check(s, svg, meta, source, svg, exports=exp))
    results.append({"name": "drop_candidate_ledger", "caught": "source_recall_complete" in f,
                    "failed": f, "detail": "删除 candidates 账本"})

    caught = sum(1 for r in results if r["caught"])
    ok = not base_fail and caught == len(results)
    report = {"baseline_fail": base_fail, "baseline_pass": sum(1 for c in base if c["status"] == "pass"),
              "caught": caught, "total": len(results), "controls": results,
              "status": "PASS" if ok else "FAIL"}
    json.dump(report, open(os.path.join(HERE, "recall_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    lines = ["# v3 漏抽召回负控", "",
             f"- 基线：pass {report['baseline_pass']} / fail {len(base_fail)}",
             f"- 捕获：{caught}/{len(results)}", "",
             "| 负控 | 捕获 | source_recall_complete FAIL | 说明 |", "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['name']} | {'是' if r['caught'] else '否'} | {'是' if 'source_recall_complete' in r['failed'] else '否'} | {r['detail']} |")
    lines += ["", f"结论：**{'PASS' if ok else 'FAIL'}**", ""]
    open(os.path.join(HERE, "recall_negative.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
