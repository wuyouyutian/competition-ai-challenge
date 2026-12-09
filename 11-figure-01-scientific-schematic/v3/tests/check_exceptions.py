#!/usr/bin/env python3
"""异常与边界用例：空文件、关系成环、密集实体、仅引用图片。

每个用例只断言"可预期的行为"，不依赖外部网络。任何 FAIL 视为回归。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import case_runner  # noqa: E402

PASS, FAIL = 0, 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def run(tmp: str, tag: str, text: str) -> dict:
    d = os.path.join(tmp, tag)
    os.makedirs(d, exist_ok=True)
    mat = os.path.join(d, "material.txt")
    with open(mat, "w", encoding="utf-8") as fh:
        fh.write(text)
    case = os.path.join(d, "case.json")
    with open(case, "w", encoding="utf-8") as fh:
        json.dump({"case_id": f"exc-{tag}", "material_path": "material.txt"}, fh)
    return case_runner.run(case, os.path.join(d, "out"), os.path.join(d, "work"))


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="exc-")

    print("[1] 0 字节材料")
    r = run(tmp, "empty", "")
    check("empty -> undetermined", r["run_status"] == "undetermined", r["run_status"])
    check("empty 不产图", r["artifacts"] == {}, str(r["artifacts"]))
    check("empty 写明 material 缺失",
          any(m["field"] == "material" for m in r["missing"]), str(r["missing"]))

    print("\n[2] 关系成环 A->B->A")
    t0 = time.time()
    r = run(tmp, "cycle", "图 6 环路\nA 激活 B\nB 激活 A\n")
    dt = time.time() - t0
    check("cycle 不判 undetermined", r["run_status"] in ("success", "partial"), r["run_status"])
    check("cycle 无 FAIL", r["checks_summary"]["fail"] == 0, str(r["checks_summary"]))
    check("cycle 在 60s 内结束", dt < 60, f"{dt:.1f}s")
    spec = json.load(open(os.path.join(tmp, "cycle", "work", "spec.json"), encoding="utf-8"))
    check("cycle 保留两条反向关系",
          len(spec["relations"]) == 2 and {x["type"] for x in spec["relations"]} == {"activation"},
          str([(x["from"], x["to"]) for x in spec["relations"]]))

    print("\n[3] 34 个实体的密集图")
    lines = ["图 7 密集网络"] + [f"N{i} 促进 N{i + 1}" for i in range(1, 33)]
    lines += ["Hub 激活 N1", "Hub 激活 N16"]
    r = run(tmp, "dense", "\n".join(lines))
    check("dense 无 FAIL", r["checks_summary"]["fail"] == 0, str(r["checks_summary"]))
    spec = json.load(open(os.path.join(tmp, "dense", "work", "spec.json"), encoding="utf-8"))
    check("dense 实体 >= 30", len(spec["entities"]) >= 30, str(len(spec["entities"])))
    check("dense 画布自动加高", spec["figure"]["canvas"]["height"] > 800,
          str(spec["figure"]["canvas"]))
    check("dense 网格分列", spec["layout"].get("cols", 0) <= 6, str(spec["layout"]))

    print("\n[4] 材料只引用图片、无文字关系")
    r = run(tmp, "image", "图 8 机制示意\n机制见 figure8.png，正文未给出实体关系。\n")
    check("image -> partial", r["run_status"] == "partial", r["run_status"])
    check("image 明确声明缺图像内容",
          any(m["field"] == "image_material" for m in r["missing"]), str(r["missing"]))
    note = " ".join(m["reason"] for m in r["missing"] if m["field"] == "image_material")
    check("image 说明不做 OCR", "OCR" in note or "图像" in note, note[:80])

    print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
