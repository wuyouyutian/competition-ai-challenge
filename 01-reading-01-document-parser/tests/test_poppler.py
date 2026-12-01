#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Poppler 降级的可复现回归测试；PDF 在临时目录生成，包内不放二进制。

运行：python -m unittest discover -s tests -p 'test_*.py' -v
依赖：系统 pdftotext；测试本身只需要 Python 标准库。
"""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(HERE, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import mp_parse as P  # noqa: E402


def make_test_pdf(path, pages):
    """只用标准库写 Helvetica 文本 PDF；pages 是 [(text,x,baseline,size)] 列表。"""
    def esc(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    streams = []
    for lines in pages:
        commands = []
        for text, x, baseline, size in lines:
            commands.extend([
                "BT", "1 0 0 1 %s %s Tm" % (x, baseline),
                "/F1 %s Tf" % size, "(%s) Tj" % esc(text), "ET",
            ])
        streams.append("\n".join(commands).encode("latin-1"))

    count = len(pages)
    font_no = 3 + 2 * count
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: ("<< /Type /Pages /Kids [%s] /Count %d >>" % (
            " ".join("%d 0 R" % (3 + 2 * i) for i in range(count)), count)).encode(),
        font_no: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    for i, stream in enumerate(streams):
        page_no = 3 + 2 * i
        objects[page_no] = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            "/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
            % (font_no, page_no + 1)).encode()
        objects[page_no + 1] = (
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")

    data = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in range(1, font_no + 1):
        offsets[number] = len(data)
        data += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (font_no + 1)
    for number in range(1, font_no + 1):
        data += b"%010d 00000 n \n" % offsets[number]
    data += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
             % (font_no + 1, xref))
    with open(path, "wb") as handle:
        handle.write(data)


TWO_COLUMN_PAGES = [
    [
        ("1. Introduction and a cross column heading used by the parser test", 50, 790, 15),
        ("Left column first sentence.", 50, 750, 11),
        ("Left column second sentence.", 50, 725, 11),
        ("Figure 1. Left caption.", 50, 700, 10),
        ("Right column first sentence.", 330, 750, 11),
        ("Right column second sentence.", 330, 725, 11),
    ],
    [
        ("2. Methods", 50, 790, 15),
        ("Second page body.", 50, 750, 11),
        ("Table 1. Candidate table.", 50, 725, 10),
    ],
]

requires_poppler = unittest.skipUnless(shutil.which("pdftotext"), "需要系统 pdftotext")


class PopplerFallbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="mpp_poppler_test_")
        self.addCleanup(self.tmp.cleanup)
        self.pdf = os.path.join(self.tmp.name, "columns.pdf")
        make_test_pdf(self.pdf, TWO_COLUMN_PAGES)

    def parse(self, name="out"):
        return P.parse_text_only(self.pdf, os.path.join(self.tmp.name, name), verbose=False)

    @requires_poppler
    def test_bbox_pages_reading_order_captions_and_result(self):
        help_result = subprocess.run(["pdftotext", "-h"], capture_output=True, text=True)
        if "-bbox-layout" not in help_result.stdout + help_result.stderr:
            self.skipTest("本机 pdftotext 不支持 -bbox-layout")
        payload = self.parse()
        self.assertEqual("pdftotext-bbox-layout", payload["engine"])
        self.assertEqual(2, payload["pages"])
        self.assertTrue(all(isinstance(b["bbox"], list) and len(b["bbox"]) == 4
                            for b in payload["blocks"]))
        for block in payload["blocks"]:
            x0, y0, x1, y1 = block["bbox"]
            self.assertTrue(all(math.isfinite(v) for v in block["bbox"]))
            self.assertGreaterEqual(x1, x0)
            self.assertGreaterEqual(y1, y0)

        page1 = [b["text"] for b in payload["blocks"] if b["page"] == 1]
        self.assertEqual([
            "1. Introduction and a cross column heading used by the parser test",
            "Left column first sentence.", "Left column second sentence.",
            "Figure 1. Left caption.", "Right column first sentence.",
            "Right column second sentence.",
        ], page1)
        self.assertEqual([0, 1, 1, 1, 2, 2],
                         [b["column"] for b in payload["blocks"] if b["page"] == 1])
        types = {b["text"]: b["type"] for b in payload["blocks"]}
        self.assertEqual("figure_caption", types["Figure 1. Left caption."])
        self.assertEqual("table_caption", types["Table 1. Candidate table."])
        self.assertEqual("section", types["2. Methods"])
        self.assertEqual(list(range(1, len(payload["blocks"]) + 1)),
                         [b["reading_order"] for b in payload["blocks"]])

        with open(payload["md_path"], encoding="utf-8") as handle:
            markdown = handle.read()
        self.assertIn("## [p1]", markdown)
        self.assertIn("## [p2]", markdown)
        self.assertIn("图注候选；图区未报告", markdown)
        self.assertEqual("unreported", payload["report"]["capabilities"]["figure_regions"])
        self.assertEqual("unreported", payload["report"]["capabilities"]["figure_cropping"])
        self.assertEqual("unreported", payload["report"]["capabilities"]["caption_matching"])

        with open(payload["result_path"], encoding="utf-8") as handle:
            result = json.load(handle)
        self.assertTrue({"input", "main_result", "evidence", "status", "uncertainty"}.issubset(result))
        self.assertEqual("partial", result["status"]["state"])
        self.assertIsNone(result["main_result"]["figures"])
        self.assertIsNone(result["main_result"]["figure_count"])
        self.assertEqual(2, len(result["main_result"]["caption_candidates"]))
        self.assertTrue(any(i["kind"] == "caption_candidate"
                            for i in result["evidence"]["items"]))
        self.assertTrue(any(i["kind"] == "capability_unreported"
                            and i.get("capability") == "figure_cropping"
                            for i in result["uncertainty"]["items"]))

    @requires_poppler
    def test_forced_poppler_case_runner_envelope_and_unreported(self):
        case_dir = os.path.join(self.tmp.name, "input")
        out_dir = os.path.join(self.tmp.name, "output")
        work_dir = os.path.join(self.tmp.name, "work")
        os.makedirs(case_dir)
        case_path = os.path.join(case_dir, "case.json")
        with open(case_path, "w", encoding="utf-8") as handle:
            json.dump({
                "case_id": "forced-poppler-e2e", "pdf": os.path.basename(self.pdf),
                "output_contract": {"markdown": "md", "figures": "figures",
                                    "pages": "pages", "tables": "tables"},
            }, handle)
        shutil.copyfile(self.pdf, os.path.join(case_dir, os.path.basename(self.pdf)))
        env = dict(os.environ, MPP_FORCE_POPPLER="1", MPP_NO_AUTOINSTALL="1",
                   PYTHONIOENCODING="utf-8")
        proc = subprocess.run([
            sys.executable, os.path.join(SCRIPTS, "mp_case_runner.py"),
            "--case", case_path, "--out", out_dir, "--work", work_dir,
        ], capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=240)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        with open(os.path.join(out_dir, "result.json"), encoding="utf-8") as handle:
            result = json.load(handle)
        self.assertEqual("forced-poppler-e2e", result["case_id"])
        self.assertEqual("partial", result["run_status"]["state"])
        self.assertEqual("partial", result["status"]["state"])
        self.assertIn("figures", result["uncertainty"]["unreported"])
        self.assertIn("tables", result["uncertainty"]["unreported"])
        self.assertNotIn("markdown", result["uncertainty"]["unreported"])
        self.assertNotIn("pages", result["uncertainty"]["unreported"])
        self.assertIsNone(result["main_result"]["figures"])
        self.assertTrue(os.path.isfile(os.path.join(
            out_dir, "parsed", "columns.md")))

    @requires_poppler
    def test_bbox_only_fallback_reconstructs_lines(self):
        help_result = subprocess.run(["pdftotext", "-h"], capture_output=True, text=True)
        if "-bbox" not in help_result.stdout + help_result.stderr:
            self.skipTest("本机 pdftotext 不支持 -bbox")
        original = P._pdftotext_bbox_pages

        def bbox_only(path, mode="-bbox-layout"):
            if mode == "-bbox-layout":
                return None, "模拟 -bbox-layout 不可用"
            return original(path, mode)

        with mock.patch.object(P, "_pdftotext_bbox_pages", side_effect=bbox_only):
            payload = self.parse("bbox_only_out")
        self.assertEqual("pdftotext-bbox", payload["engine"])
        self.assertTrue(all(b["bbox"] is not None for b in payload["blocks"]))
        self.assertEqual([
            "1. Introduction and a cross column heading used by the parser test",
            "Left column first sentence.", "Left column second sentence.",
            "Figure 1. Left caption.", "Right column first sentence.",
            "Right column second sentence.",
        ], [b["text"] for b in payload["blocks"] if b["page"] == 1])

    @requires_poppler
    def test_layout_only_fallback_remains_usable(self):
        def no_bbox(_path, mode="-bbox-layout"):
            return None, "模拟 %s 不可用" % mode

        with mock.patch.object(P, "_pdftotext_bbox_pages", side_effect=no_bbox):
            payload = self.parse("layout_out")
        self.assertEqual("pdftotext-layout", payload["engine"])
        self.assertEqual(2, payload["pages"])
        self.assertTrue(payload["blocks"])
        self.assertTrue(all(b["bbox"] is None for b in payload["blocks"]))
        self.assertEqual("unreported", payload["report"]["capabilities"]["bbox"])
        self.assertEqual("layout_only", payload["report"]["capabilities"]["reading_order"])
        self.assertTrue(any("模拟 -bbox-layout 不可用" in w
                            for w in payload["report"]["warnings"]))
        with open(payload["result_path"], encoding="utf-8") as handle:
            result = json.load(handle)
        self.assertEqual("partial", result["status"]["state"])

    def test_all_external_commands_fail_without_fake_empty_result(self):
        with mock.patch.object(P, "_run_pdftotext", return_value=(None, "模拟外部命令失败")):
            with self.assertRaises(SystemExit) as caught:
                self.parse("failed_out")
        self.assertEqual(2, caught.exception.code)
        self.assertIn("模拟外部命令失败", P.LAST_ERROR)
        self.assertFalse(os.path.exists(os.path.join(
            self.tmp.name, "failed_out", "columns.result.json")))

    @requires_poppler
    def test_blank_page_is_unreadable_not_success(self):
        blank = os.path.join(self.tmp.name, "blank.pdf")
        make_test_pdf(blank, [[]])
        payload = P.parse_text_only(blank, os.path.join(self.tmp.name, "blank_out"), verbose=False)
        self.assertEqual(1, payload["pages"])
        self.assertEqual([], payload["blocks"])
        self.assertEqual([1], payload["report"]["no_text_pages"])
        with open(payload["result_path"], encoding="utf-8") as handle:
            result = json.load(handle)
        self.assertEqual("unreadable", result["status"]["state"])
        self.assertIn("不能把空正文当作解析成功", result["status"]["note"])

    def test_normal_envelope_keeps_zero_figures_semantics(self):
        report = {"no_text_pages": [], "ocr_pages": [], "captions_unmatched": [],
                  "tables": [], "warnings": []}
        blocks = [{"page": 1, "bbox": [1, 2, 3, 4], "type": "text", "text": "body"}]
        result = P.build_case_result(self.pdf, 1, blocks, [], report, "paper.md")
        self.assertEqual("success", result["status"]["state"])
        self.assertEqual(0, result["main_result"]["figure_count"])
        self.assertEqual([], result["main_result"]["figures"])
        self.assertEqual(0, result["main_result"]["table_candidates"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
