# -*- coding: utf-8 -*-
"""nanopub-builder selftest：用两页人造文本 + 三条 note，验证 PASS/FAIL/页码越界与 TriG 结构。"""
import os, sys, json, shlex, tempfile, shutil, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "scripts"))
PARSE = os.path.join(HERE, "scripts", "nanopub.py")
import nanopub as N

PAGE1 = "Grain refinement improves purity by reducing impurity content in the melt."
PAGE2 = "The measured purity reached 99.9999% after three passes."

NOTE = """# test note
- 晶粒细化能提高纯度【p1】"Grain refinement improves purity by reducing impurity content"
- 这句话原文里没有【p1】"this sentence is absent from the source text"
- 页码越界【p9】"Grain refinement improves purity"
"""


def main():
    tmp = tempfile.mkdtemp(prefix="nanopub_selftest_")
    checks = []
    try:
        tf = os.path.join(tmp, "pages.txt")
        nf = os.path.join(tmp, "note.md")
        with open(tf, "w", encoding="utf-8") as f:
            f.write(PAGE1 + "\f" + PAGE2)
        with open(nf, "w", encoding="utf-8") as f:
            f.write(NOTE)
        res = N.run(nf, text_file=tf, outdir=os.path.join(tmp, "out"))
        rs = res["results"]
        checks.append(("条目=3", len(rs) == 3))
        checks.append(("PASS=1", res["passed"] == 1))
        checks.append(("引文查无判 FAIL", rs[1]["status"] == "FAIL" and "查无" in rs[1]["reason"]))
        checks.append(("页码越界判 FAIL", rs[2]["status"] == "FAIL" and "越界" in rs[2]["reason"]))
        checks.append(("只为 PASS 生成 TriG", res["passed"] == 1 and rs[0]["trig"].count("np:Nanopublication") == 1))
        checks.append(("四图齐全", all(k in rs[0]["trig"] for k in ("np:hasAssertion", "np:hasProvenance", "np:hasPublicationInfo", "a np:Assertion"))))
        checks.append(("URI 以 base 开头", rs[0]["uri"].startswith("https://example.org/nanopub/np/")))
        trig = open(os.path.join(tmp, "out", "nanopubs.trig.txt"), encoding="utf-8").read()
        checks.append(("TriG 只含 1 个 nanopub", trig.count("a np:Nanopublication") == 1 and trig.count("{") == 4))
        checks.append(("verification.txt 有 FAIL 记录", "查无" in open(os.path.join(tmp, "out", "verification.txt"), encoding="utf-8").read()))
        # ---- 本轮新增：三元组、置信度、来源 URI、契约 ----
        r0 = rs[0]
        spo = r0.get("spo") or {}
        checks.append(("断言拆成 主体—关系—客体",
                       bool(spo.get("relation")) and "npx:subject" in trig and "npx:relation" in trig))
        checks.append(("置信度依据写入 RDF", "npx:confidence" in trig and r0["confidence"]["score"] == 1.0))
        checks.append(("论文 URI 不用本机 file://",
                       not res["paper_uri"].startswith("file:")
                       and res["paper_uri_kind"] in ("doi", "sha256-urn", "placeholder")))
        checks.append(("证据位置带字符偏移",
                       r0["confidence"].get("charStart") is not None))
        res2 = N.run(nf, text_file=tf, outdir=os.path.join(tmp, "out2"),
                     case_id="selftest-case",
                     contract={"trig": "TriG 文件", "count": "断言条数"})
        env = json.load(open(os.path.join(tmp, "out2", "result.json"), encoding="utf-8"))
        checks.append(("信封：case_id 与契约字段回填",
                       env.get("case_id") == "selftest-case"
                       and env.get("trig") == "nanopubs.trig.txt"
                       and env.get("count") == 1))
        checks.append(("信封：四态 run_status", env["run_status"]["state"] in
                       ("success", "partial", "undetermined", "refused")))

        # ---- 关系拆解单元用例（受控词表） ----
        rel_cases = [
            ("提纯效率的提升与 (012) 择优取向有关", "correlates"),
            ("相场模拟表明界面结构与晶粒竞争导致取向转变", "causes"),
            ("杂质含量随区熔速率升高而下降", "decreases"),
            ("区熔实验的原料是市售 5N 碲", "is"),
            ("Zn addition increases the corrosion resistance", "increases"),
        ]
        bad = [(c, N.derive_spo(c, "")["relation"], want) for c, want in rel_cases
               if N.derive_spo(c, "")["relation"] != want]
        checks.append(("五类关系判定正确", not bad))
        spo_intrans = N.derive_spo("杂质含量随区熔速率升高而下降", "")
        checks.append(("条件与主体分离",
                       spo_intrans.get("condition", "").startswith("随")
                       and spo_intrans["subject"] == "杂质含量"))
        spo_rep = N.derive_spo("相场模拟表明界面结构与晶粒竞争导致取向转变", "")
        checks.append(("报道动词不混入主体", spo_rep.get("reportedBy") == "相场模拟"))

        # ---- paper-only：独立子句与共享主语复合谓词都拆成原子断言 ----
        paper_text = ("Abstract\n"
                      "Alloy alpha increases electrical conductivity; Alloy beta decreases open porosity.\n"
                      "Alloy gamma increases hardness and decreases ductility during rapid solidification.")
        parent2 = paper_text.splitlines()[2]
        paper_tf = os.path.join(tmp, "paper_only.txt")
        with open(paper_tf, "w", encoding="utf-8") as f:
            f.write(paper_text)
        paper_res = N.run(None, text_file=paper_tf, outdir=os.path.join(tmp, "paper_only_out"))
        prs = paper_res["results"]
        checks.append(("paper-only 拆成独立子句 + 共享主语复合谓词",
                       len(prs) == 4 and all(r["status"] == "PASS" for r in prs)
                       and [r["atomicity"]["status"] for r in prs[:2]] == ["split-clause"] * 2
                       and [r["atomicity"]["status"] for r in prs[2:]] == ["split-shared-subject"] * 2))
        checks.append(("独立子句 claim=quote=原文；共享主语 claim 为补回主语的复原句",
                       prs[0]["claim"] == prs[0]["quote"]
                       and prs[0]["claim"].rstrip(".") == "Alloy alpha increases electrical conductivity"
                       and prs[1]["claim"] == prs[1]["quote"]
                       and prs[1]["claim"].rstrip(".") == "Alloy beta decreases open porosity"
                       and prs[2]["claim"] == "Alloy gamma increases hardness"
                       and prs[3]["claim"] == "Alloy gamma decreases ductility during rapid solidification."
                       and prs[2]["quote"] == prs[3]["quote"] == parent2
                       and prs[2]["sourceSentence"] == prs[3]["sourceSentence"] == parent2))
        checks.append(("共享主语拆出的两条 SPO 方向正确",
                       prs[2]["spo"]["subject"] == "Alloy gamma"
                       and prs[2]["spo"]["relation"] == "increases"
                       and prs[3]["spo"]["subject"] == "Alloy gamma"
                       and prs[3]["spo"]["relation"] == "decreases"))
        checks.append(("paper-only 证据及父句偏移完整",
                       all(r["confidence"].get("charStart") is not None
                           and r["confidence"].get("charEnd") > r["confidence"]["charStart"]
                           and r["confidence"].get("sourceCharStart") is not None
                           and r["confidence"].get("sourceCharEnd") is not None for r in prs)))
        paper_env = json.load(open(os.path.join(tmp, "paper_only_out", "result.json"), encoding="utf-8"))
        checks.append(("paper-only 信封保留完整 quote/sourceSentence",
                       all(item["quote"] == prs[i]["quote"]
                           and item["sourceSentence"] == prs[i]["sourceSentence"]
                           for i, item in enumerate(paper_env["evidence"]["items"]))))
        auto_note = open(os.path.join(tmp, "paper_only_out", "auto_note.md"), encoding="utf-8").read()
        checks.append(("auto_note 记录共享主语复原后的原子断言",
                       "Alloy gamma increases hardness" in auto_note
                       and "Alloy gamma decreases ductility during rapid solidification." in auto_note))
        # 单一干净子句是原子断言、不再误标复核；复合谓词拆不开才保留整句并标记复核
        checks.append(("单一子句不再误标复核，复合仍保守保留",
                       N._atomic_units("Alloy A increases conductivity.")[0]["atomicity"]["status"] == "single-atomic"
                       and not N._atomic_units("Alloy A increases conductivity.")[0]["atomicity"]["reviewRequired"]
                       and N._atomic_units("提高硬度并降低塑性")[0]["atomicity"]["status"] == "unsplit"
                       and N._atomic_units("提高硬度并降低塑性")[0]["atomicity"]["reviewRequired"]))

        # ---- SPO 高风险结构：证据可 PASS，但语义拆解必须 fail-closed ----
        guard_cases = [
            ("Alloy A does not increase conductivity.", "fallback-negated", "claims"),
            ("Conductivity is increased by alloy A.", "passive-reversed", "increases"),
            ("Alloy A is associated with conductivity.", "correlate", "correlates"),
            ("Alloy A is not associated with conductivity.", "fallback-negated", "claims"),
            ("The study reports that alloy A causes grain refinement.", "keyword", "causes"),
            ("Alloy A causes more grain refinement than alloy B.", "fallback-comparative", "claims"),
            ("If alloy A increases, conductivity decreases.", "fallback-conditional", "claims"),
            ("Conductivity decreases if alloy A increases.", "fallback-conditional", "claims"),
            ("Alloy A increases conductivity and decreases porosity.", "fallback-compound", "claims"),
            ("Alloy A is associated with hardness and causes grain refinement.", "fallback-mixed-relations", "claims"),
            ("Alloy A increases conductivity.", "keyword", "increases"),
        ]
        guard_tf = os.path.join(tmp, "guards.txt")
        guard_nf = os.path.join(tmp, "guards.md")
        with open(guard_tf, "w", encoding="utf-8") as f:
            f.write("\n".join(c[0] for c in guard_cases))
        with open(guard_nf, "w", encoding="utf-8") as f:
            for text, _source, _rel in guard_cases:
                f.write('- %s【p1】"%s"\n' % (text, text))
        guard_res = N.run(guard_nf, text_file=guard_tf, outdir=os.path.join(tmp, "guard_out"))
        grs = guard_res["results"]
        checks.append(("高风险结构按规则处理（被动反转、其余降级）",
                       all(r["status"] == "PASS" for r in grs)
                       and all(r["spo"]["relationSource"] == source and r["spo"]["relation"] == rel
                               for r, (_text, source, rel) in zip(grs, guard_cases))))
        checks.append(("否定不生成方向性 SPO，被动已反转",
                       all(not grs[i]["spo"]["subject"] and grs[i]["spo"]["reviewRequired"]
                           and "npx:relation npx:claims" in grs[i]["trig"]
                           and "npx:reviewRequired" in grs[i]["trig"] for i in (0, 3))
                       and grs[1]["spo"]["subject"] == "alloy A"
                       and grs[1]["spo"]["relation"] == "increases"
                       and grs[1]["spo"]["object"] == "Conductivity"
                       and grs[1]["spo"]["relationSource"] == "passive-reversed"
                       and not grs[1]["spo"]["reviewRequired"]))
        checks.append(("证据匹配分与 SPO 语义复核标记独立",
                       grs[0]["confidence"]["score"] == 1.0
                       and grs[0]["spo"]["relation"] == "claims"
                       and "不表示语义正确概率" in grs[0]["confidence"]["detail"]))
        checks.append(("相关不升级为因果且主客体不反转",
                       grs[2]["spo"]["subject"] == "Alloy A"
                       and grs[2]["spo"]["object"] == "conductivity"
                       and grs[2]["spo"]["relation"] == "correlates"))
        checks.append(("报道动词剥离后解析内层命题",
                       grs[4]["spo"].get("reportedBy") == "The study"
                       and grs[4]["spo"]["subject"] == "alloy A"
                       and grs[4]["spo"]["relation"] == "causes"))

        # ---- 被动反转只发生在 by+实体；数量/方法仍 fail-closed ----
        passive_extra = [
            ("Conductivity was increased by 50%.", "fallback-passive", "claims"),
            ("Conductivity is increased by annealing.", "fallback-passive", "claims"),
            ("The corrosion rate was reduced by the addition of Nb.", "passive-reversed", "decreases"),
            ("Conductivity is increased by alloy A and decreased by alloy B.", "fallback-compound", "claims"),
        ]
        pe_bad = [(t, N.derive_spo(t, "")["relationSource"], N.derive_spo(t, "")["relation"], want_s, want_r)
                  for t, want_s, want_r in passive_extra
                  if N.derive_spo(t, "")["relationSource"] != want_s
                  or N.derive_spo(t, "")["relation"] != want_r]
        checks.append(("被动只反转 by+实体，数量/方法仍降级", not pe_bad))
        rev_nb = N.derive_spo("The corrosion rate was reduced by the addition of Nb.", "")
        checks.append(("by+实体 反转后主客体与方向正确",
                       rev_nb["subject"] == "the addition of Nb"
                       and rev_nb["relation"] == "decreases"
                       and rev_nb["object"] == "The corrosion rate"))

        # ---- 规范化命中必须恢复真实偏移；无有效证据段必须运行时 FAIL ----
        offset_nf = os.path.join(tmp, "offset.md")
        with open(offset_nf, "w", encoding="utf-8") as f:
            f.write('- 规范化空白【p1】"Grain refinement   improves purity"\n')
        offset_res = N.run(offset_nf, text_file=tf, outdir=os.path.join(tmp, "offset_out"))
        offset_r = offset_res["results"][0]
        checks.append(("规范化证据命中恢复原字符偏移",
                       offset_r["status"] == "PASS" and offset_r["confidence"]["charStart"] == 0
                       and PAGE1[offset_r["confidence"]["charStart"]:offset_r["confidence"]["charEnd"]]
                       == "Grain refinement improves purity"))
        empty_nf = os.path.join(tmp, "empty_evidence.md")
        with open(empty_nf, "w", encoding="utf-8") as f:
            f.write('- 无有效证据【p1】"........"\n')
        empty_res = N.run(empty_nf, text_file=tf, outdir=os.path.join(tmp, "empty_out"))
        checks.append(("省略号空证据运行时 FAIL 且不发布 TriG",
                       empty_res["passed"] == 0 and empty_res["results"][0]["status"] == "FAIL"
                       and not open(os.path.join(tmp, "empty_out", "nanopubs.trig.txt"), encoding="utf-8").read()))

        # ---- case.json 端到端 ----
        case_dir = os.path.join(tmp, "case")
        os.makedirs(case_dir, exist_ok=True)
        shutil.copy(nf, os.path.join(case_dir, "note.md"))
        shutil.copy(tf, os.path.join(case_dir, "pages.txt"))
        with open(os.path.join(case_dir, "case.json"), "w", encoding="utf-8") as f:
            json.dump({"case_id": "case-from-json", "title": "合成示例论文", "year": "2026",
                       "doi": "10.1000/selftest.001", "note": "note.md", "text": "pages.txt",
                       "output_contract": {"trig": "TriG 文件", "count": "断言条数"}}, f,
                      ensure_ascii=False)
        proc = subprocess.run([sys.executable, PARSE, "--case", "case.json", "-o", "out3"],
                              cwd=case_dir, capture_output=True, text=True)
        rc = proc.returncode
        env3 = json.load(open(os.path.join(case_dir, "out3", "result.json"), encoding="utf-8"))
        checks.append(("case.json：case_id/契约/DOI 都接上",
                       rc == 0 and env3["case_id"] == "case-from-json"
                       and env3.get("count") == 1
                       and env3["main_result"]["paper_uri"] == "https://doi.org/10.1000/selftest.001"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, p in checks if p)
    for name, p in checks:
        print(("[PASS] " if p else "[FAIL] ") + name)
    print("\n%d/%d 项通过" % (ok, len(checks)))
    return 0 if ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
