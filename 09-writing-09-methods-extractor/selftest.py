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

        # ---- 材料一致性核对 / 复现清单 ----
        cfg = os.path.join(tmp, "config.json")
        with open(cfg, "w", encoding="utf-8") as f:
            f.write('{"process": {"feed_rate": 4, "vacuum_pa": 2.5e-3},'
                    ' "seed": 42, "commit": "abc123", "python": "3.11.9"}')
        payload3, outdir3 = M.run(text_file=tf, outdir=os.path.join(tmp, "out3"),
                                  materials=[cfg])
        al = payload3["alignment"]
        checks.append(("材料解析：嵌套键拍平为 process.feed_rate",
                       bool(al.get("available")) and
                       any(i["key"] == "process.feed_rate" for i in al["items"])))
        checks.append(("对齐：配置 feed_rate=4 与正文 5 kg/h 判冲突",
                       any(i["status"] == "conflict" and "feed_rate" in i["key"] for i in al["items"])))
        checks.append(("对齐：配置 2.5e-3 与正文 2.5×10-3 Pa 判一致",
                       any(i["status"] == "consistent" and "vacuum" in i["key"] for i in al["items"])))
        rep = {r["item"]: r["status"] for r in payload3["repro"]}
        checks.append(("复现清单：seed 已获取、数据版本标缺失",
                       rep.get("seed") == "found" and rep.get("数据版本") == "missing"))
        checks.append(("无材料时明确标不可用，不假装核对",
                       payload["alignment"]["available"] is False))
        env3 = json.load(open(os.path.join(outdir3, "result.json"), encoding="utf-8"))
        checks.append(("冲突时状态降为 partial 并写入 uncertainty",
                       env3["run_status"]["state"] == "partial"
                       and any(i["kind"] == "param_conflict"
                               for i in env3["uncertainty"]["items"])))
        # ---- 三处误判的回归（曾把真冲突吞成「漏写」、把字符串判成「冲突」） ----
        import material_align as A
        checks.append(("类别判定只看叶键：charge.material 不被父键 charge 带偏",
                       A.categorize("charge.material") is None
                       and A.categorize("process.pressure_pa") == "压力"))
        checks.append(("正文类目名归一：压力/真空 与材料侧 压力 同类",
                       A.norm_category("压力/真空") == "压力"))
        checks.append(("区间/乘积拆分：50×590 拆成 50 与 590，10−3 不拆",
                       A.text_values("50×590") == [50.0, 590.0]
                       and A.text_values("10−3") == [0.001]))
        cfg2 = os.path.join(tmp, "process_config.json")
        with open(cfg2, "w", encoding="utf-8") as f:
            f.write('{"chamber": {"vacuum_pa": 5e-4}, "furnace": {"length_mm": 590, "passes": 3},'
                    ' "charge": {"material": "W"}}')
        payload4, _ = M.run(text_file=tf, outdir=os.path.join(tmp, "out4"), materials=[cfg2])
        it4 = {i["key"]: i for i in payload4["alignment"]["items"]}
        checks.append(("真冲突没被吞：配置 5e-4 与正文 2.5×10-3 Pa 判冲突",
                       it4.get("chamber.vacuum_pa", {}).get("status") == "conflict"))
        checks.append(("字符串材质不判冲突，只提示人工确认",
                       it4.get("charge.material", {}).get("status") == "text_missing"
                       and "人工确认" in it4["charge.material"]["detail"]))
        checks.append(("区间型尺寸 590 与正文 50×590 mm 判一致",
                       it4.get("furnace.length_mm", {}).get("status") == "consistent"))
        checks.append(("passes=3 与正文「3 个样品」判一致，不误报漏写",
                       it4.get("furnace.passes", {}).get("status") == "consistent"))
        # 平台预检不收 .log，运行日志改以 .txt 交付；仍要能认出它是日志而非正文
        checks.append(("run_log.txt 按文件名识别为日志材料",
                       A.kind_of("examples/input/run_log.txt") == "log"
                       and A.kind_of("examples/input/section.txt") is None))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p in checks if p)
    for name, p in checks:
        print(("[PASS] " if p else "[FAIL] ") + name)
    print("\n%d/%d 项通过" % (ok, len(checks)))
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
