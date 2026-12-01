# -*- coding: utf-8 -*-
"""methods-extractor selftest：用一段人造"实验方法"文本跑通抽取、草稿、缺项。"""
import os, sys, json, tempfile, shutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + os.sep + "scripts")
import methods_extract as M

TEXT = """2 实验设备与实验方法
2.1 实验设备
本实验采用电子束熔炼设备（EBM-300）进行提纯，设备由真空系统、电子枪和冷却系统组成。
2.2 实验材料与过程
原料为5N 级钨粉，钨棒尺寸为50×590 mm，烧结温度为1500~2200℃，熔炼室真空度为2.5×10-3 Pa，气氛为高纯氢气。
熔炼功率为70 kW，进料速率为5 kg/h，拉锭速率为1.7 mm/min，每组实验测试3 个样品。
采用ICP-MS（Agilent 7800）与XRD（Bruker D8 Advance）对杂质和结构进行表征。
"""


def main():
    tmp = tempfile.mkdtemp(prefix="methods_selftest_")
    checks = []
    try:
        tf = os.path.join(tmp, "section.txt")
        with open(tf, "w", encoding="utf-8") as f:
            f.write(TEXT)
        payload, outdir = M.run(text_file=tf, outdir=os.path.join(tmp, "out"))
        rows = payload["params"]
        cats = {r["category"] for r in rows}
        checks.append(("识别章节", "实验设备与实验方法" in payload["section"]))
        checks.append(("抽出温度 1500~2200℃", any(r["category"] == "温度" and r["value"] == "1500~2200" for r in rows)))
        checks.append(("抽出真空 2.5×10-3 Pa", any(r["category"] == "压力/真空" and r["value"] == "2.5×10-3" and r["unit"] == "Pa" for r in rows)))
        checks.append(("抽出速率 5 kg/h 与 1.7 mm/min", any(r["unit"] == "kg/h" for r in rows) and any(r["unit"] == "mm/min" for r in rows)))
        checks.append(("抽出设备 ICP-MS 与 XRD", any("ICP-MS" in r["value"] for r in rows) and any("XRD" in r["value"] for r in rows)))
        checks.append(("抽出气氛 高纯氢气", any(r["category"] == "气氛" and "氢" in r["value"] for r in rows)))
        checks.append(("识别重复 3 个样品", not any("重复次数" in m for m in payload["missing"])))
        checks.append(("缺项含时间", any("时间" in m for m in payload["missing"])))
        md = open(os.path.join(outdir, "methods_draft.md"), encoding="utf-8").read()
        checks.append(("草稿带页码【p1】", "【p1】" in md))
        checks.append(("CSV 写出", os.path.exists(os.path.join(outdir, "methods.csv"))))
        # ---- 六要素覆盖 / 数字回溯 / 契约回填 ----
        cov = {c["element"]: c["status"] for c in payload["coverage"]}
        checks.append(("六要素覆盖表 6 项且参数为 covered",
                       len(cov) == 6 and cov.get("参数") == "covered"))
        checks.append(("数字回溯：草稿数字都能回原文",
                       payload["grounding"]["ok"] and not payload["grounding"]["unmatched"]))
        payload2, outdir2 = M.run(text_file=tf, outdir=os.path.join(tmp, "out2"),
                                  case_id="selftest-case",
                                  contract={"draft": "方法章节成稿", "param_table": "参数表"})
        env = json.load(open(os.path.join(outdir2, "result.json"), encoding="utf-8"))
        checks.append(("信封：case_id 与契约字段回填",
                       env.get("case_id") == "selftest-case"
                       and env.get("draft") == "methods_draft.md"
                       and isinstance(env.get("param_table"), int)))
        cr = open(os.path.join(outdir2, "change_report.md"), encoding="utf-8").read()
        checks.append(("修改记录含六要素与数字可追溯性",
                       "六要素覆盖" in cr and "数字可追溯性" in cr))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p in checks if p)
    for name, p in checks:
        print(("[PASS] " if p else "[FAIL] ") + name)
    print("\n%d/%d 项通过" % (ok, len(checks)))
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
