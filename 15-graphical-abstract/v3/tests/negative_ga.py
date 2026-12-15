#!/usr/bin/env python3
"""负控：故意破坏一字节、错行号、错 quote、缺来源属性、字号自报、PDF 模式等，全部必须 FAIL。"""
from __future__ import annotations
import copy, hashlib, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from verify_ga import check  # noqa: E402

FILES = ["panel_map.json", "graphical_abstract.svg", "graphical_abstract.png", "graphical_abstract.pdf"]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def run_case(out):
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "run_ga.py"),
                    "--case", os.path.join(ROOT, "examples", "case_full.json"), "--out", out],
                   check=True, capture_output=True)


def source_text():
    return open(os.path.join(ROOT, "examples", "full.txt"), encoding="utf-8").read()


def load_dir(d):
    res = json.load(open(os.path.join(d, "result.json"), encoding="utf-8"))
    spec = json.load(open(os.path.join(d, "panel_map.json"), encoding="utf-8"))
    meta = json.load(open(os.path.join(d, "render_meta.json"), encoding="utf-8"))
    svg = open(os.path.join(d, "graphical_abstract.svg"), encoding="utf-8").read()
    text = source_text()
    exp = dict(res.get("exports", {}))
    exp.update({"png_path": os.path.join(d, "graphical_abstract.png"),
                "pdf_path": os.path.join(d, "graphical_abstract.pdf"),
                "svg_path": os.path.join(d, "graphical_abstract.svg"),
                "dpi": 300, "expected_px": exp.get("png_px")})
    return spec, meta, svg, text, exp


def failed_ids(chk):
    return [c["id"] for c in chk if c["status"] == "fail"]


def main() -> int:
    base = tempfile.mkdtemp(prefix="ga-neg-base-")
    run_case(base)
    spec, meta, svg, text, exp = load_dir(base)
    baseline = check(spec, svg, meta, text, svg2=None, exports=exp)
    base_fail = failed_ids(baseline)
    results = []

    # 1) 改一个字节：两个干净目录完整哈希比较必须不等。
    d1, d2 = tempfile.mkdtemp(prefix="ga-neg-a-"), tempfile.mkdtemp(prefix="ga-neg-b-")
    run_case(d1); run_case(d2)
    same_before = all(sha(os.path.join(d1, f)) == sha(os.path.join(d2, f)) for f in FILES)
    target = os.path.join(d2, "graphical_abstract.svg")
    data = open(target, "rb").read()
    open(target, "wb").write(data + b" ")
    same_after = all(sha(os.path.join(d1, f)) == sha(os.path.join(d2, f)) for f in FILES)
    results.append({"name": "changed_byte", "caught": same_before and not same_after,
                    "detail": f"same_before={same_before}, same_after={same_after}"})

    # 2) 错行号：实体来源行改成下一行（quote 不在该行）必须 source 检查 FAIL。
    s2 = copy.deepcopy(spec)
    s2["entities"][0]["source"]["line"] += 1
    f2 = failed_ids(check(s2, svg, meta, text, svg, exports=exp))
    results.append({"name": "wrong_line", "caught": "entity_source_line_quote" in f2,
                    "detail": f"failed={f2}"})

    # 3) 错 quote：数值 quote 改成不存在文本必须 FAIL。
    s3 = copy.deepcopy(spec)
    s3["values"][0]["source"]["quote"] = "___NOT_IN_SOURCE___"
    f3 = failed_ids(check(s3, svg, meta, text, svg, exports=exp))
    results.append({"name": "wrong_quote", "caught": "value_source_line_quote" in f3,
                    "detail": f"failed={f3}"})

    # 4) 缺实体来源属性：把第一个 data-entity 节点的 data-source 改为 canvas 必须 FAIL。
    def break_source(src, marker):
        m = re.search(r'<text[^>]*' + marker + r'[^>]*>', src)
        if not m:
            return src
        tag = re.sub(r'data-source="L\d+"', 'data-source="canvas"', m.group(0), count=1)
        return src[:m.start()] + tag + src[m.end():]
    svg4 = break_source(svg, 'data-entity=')
    f4 = failed_ids(check(spec, svg4, meta, text, svg4, exports=exp))
    results.append({"name": "missing_entity_source_attr",
                    "caught": "entity_render_match" in f4, "detail": f"failed={f4}"})

    # 5) 字号自报/实际几何：实际 SVG 字号降到 6 必须 FAIL（不靠 meta 自报）。
    svg5 = re.sub(r'font-size="[0-9.]+"', 'font-size="6.000"', svg, count=1)
    f5 = failed_ids(check(spec, svg5, meta, text, svg5, exports=exp))
    results.append({"name": "actual_font_under_8", "caught": "font_min" in f5,
                    "detail": f"failed={f5}"})

    # 6) 缺关系来源属性必须 FAIL。
    svg6 = break_source(svg, 'data-relation=')
    f6 = failed_ids(check(spec, svg6, meta, text, svg6, exports=exp))
    results.append({"name": "missing_relation_source_attr",
                    "caught": "relation_render_match" in f6, "detail": f"failed={f6}"})

    # 7) PDF 模式自报为 raster 时，不能通过“矢量模式”检查。
    exp7 = dict(exp); exp7["pdf_mode"] = "raster"
    f7 = failed_ids(check(spec, svg, meta, text, svg, exports=exp7))
    results.append({"name": "raster_not_vector",
                    "caught": "export_pdf_font_text_vector" in f7, "detail": f"failed={f7}"})

    all_caught = (not base_fail) and all(r["caught"] for r in results)
    report = {"baseline_fail": base_fail, "baseline_pass": sum(1 for c in baseline if c["status"] == "pass"),
              "negative_controls": results, "all_caught": all_caught,
              "status": "PASS" if all_caught else "FAIL"}
    json.dump(report, open(os.path.join(HERE, "negative_ga_report.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, sort_keys=True)
    lines = ["# 图形摘要负控", "", f"- 基线 fail：{base_fail}；基线 pass：{report['baseline_pass']}", "",
             "| 负控 | 是否捕获 | 说明 |", "|---|---|---|"]
    for r in results:
        lines.append(f"| {r['name']} | {'是' if r['caught'] else '否'} | {r['detail']} |")
    lines += ["", f"结论：**{report['status']}**（负控全 FAIL）" if all_caught else f"结论：**FAIL**", ""]
    open(os.path.join(HERE, "negative_ga.md"), "w", encoding="utf-8").write("\n".join(lines))
    print("\n".join(lines))
    return 0 if all_caught else 1


if __name__ == "__main__":
    sys.exit(main())
