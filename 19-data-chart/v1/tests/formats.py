#!/usr/bin/env python3
"""四种输入：CSV / XLSX / PDF 文本表 / PNG 截图。"""
from __future__ import annotations
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from ingest import probe  # noqa: E402


def base_case(case_id: str, table_path: str, fmt: str) -> dict:
    return {"case_id": case_id,
            "tables": [{"name": "data", "path": table_path, "format": fmt,
                        "columns": [{"name": "group", "role": "category"},
                                    {"name": "value", "role": "value", "raw_unit": "", "plot_unit": ""}]}],
            "figure": {"figure_id": case_id, "canvas": {"width_px": 800, "height_px": 600},
                       "panels": [{"pane_id": "a", "label": "a", "rect_px": [60, 60, 680, 460],
                                   "axis_id": "ax_a", "share": {"x": None, "y": None, "clim": None}}],
                       "axes": [{"axis_id": "ax_a", "pane_id": "a", "table": "data",
                                 "x": {"field": "group", "kind": "category", "unit": "", "scale": "linear"},
                                 "y": {"field": "value", "kind": "numeric", "scale": "linear",
                                       "limits": [0, 1], "unit": "", "baseline": 0}}],
                       "series": [{"series_id": "s1", "label": "value", "field": "", "value": "",
                                   "pane_id": "a", "color": "#1F4E79", "order": 0, "legend_id": "lg"}],
                       "legends": [{"legend_id": "lg", "pane_id": "a",
                                    "entries": [{"series_id": "s1", "label": "value", "order": 0}]}],
                       "marks": [{"pane_id": "a", "axis_id": "ax_a", "table": "data", "mark": "bar",
                                  "x_field": "group", "y_field": "value", "stack": False}]}}


def make_xlsx(path: str):
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "Data"
    ws["A1"], ws["B1"], ws["C1"] = "group", "value", "sd"
    ws.merge_cells("A2:A3"); ws["A2"] = "G1"
    ws["B2"] = "=0.6+0.084"; ws["C2"] = 0.05
    ws["B3"] = 0.55; ws["C3"] = 0.04
    ws["A4"] = "G2"; ws["B4"] = 0.68; ws["C4"] = 0.05
    wb.create_sheet("Notes")["A1"] = "merged header, formula cached"
    wb.save(path)


def make_pdf(path: str):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_pdf import PdfPages
    import matplotlib.pyplot as plt
    with PdfPages(path) as pdf:
        fig = plt.figure(figsize=(4, 2)); fig.text(0.05, 0.85, "group   value   sd", family="monospace")
        fig.text(0.05, 0.65, "G1      0.684   0.050", family="monospace")
        fig.text(0.05, 0.45, "G2      0.550   0.040", family="monospace")
        fig.text(0.05, 0.25, "G3      0.610   0.030", family="monospace")
        pdf.savefig(fig); plt.close(fig)


def make_png(path: str):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (600, 300), "white"); d = ImageDraw.Draw(im)
    for i, line in enumerate(["group   value   sd", "G1      0.684   0.050", "G2      0.550   0.040"]):
        d.text((20, 30 + i * 40), line, fill="black")
    im.save(path)


def main() -> int:
    d = tempfile.mkdtemp(prefix="fmt-")
    csv_path = os.path.join(d, "clean.csv")
    open(csv_path, "w", encoding="utf-8").write("group,value,sd\nG1,0.684,0.05\nG2,0.550,0.04\nG3,0.610,0.03\n")
    xlsx = os.path.join(d, "data.xlsx"); make_xlsx(xlsx)
    # LibreOffice 重算，写入公式 cached value
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx", "--outdir", os.path.join(d, "recalc"), xlsx],
                   check=True, capture_output=True, timeout=120)
    xlsx = os.path.join(d, "recalc", "data.xlsx")
    pdf = os.path.join(d, "data.pdf"); make_pdf(pdf)
    png = os.path.join(d, "data.png"); make_png(png)
    rows = []
    for cid, path, fmt in (("CSV", csv_path, "csv"), ("XLSX", xlsx, "xlsx"),
                           ("PDF", pdf, "pdf"), ("PNG", png, "image")):
        case = base_case(cid, path, fmt)
        cj = os.path.join(d, f"case_{cid}.json")
        json.dump(case, open(cj, "w", encoding="utf-8"), ensure_ascii=False)
        out = os.path.join(d, f"ds_{cid}.json")
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "extract_table.py"), cj,
                        "--base", d, "--out", out], check=True, capture_output=True)
        ds = json.load(open(out, encoding="utf-8"))
        t = ds["tables"][0]
        rows.append({"case": cid, "probe": probe(path), "status": ds["status"],
                     "rows": len(t["rows"]), "columns": len(t["columns"]),
                     "missing": len(ds["missing"]),
                     "merged": t.get("ingest", {}).get("merged_ranges"),
                     "sheet": t.get("ingest", {}).get("sheet_used"),
                     "reason": t.get("ingest", {}).get("reason")})
        print(json.dumps(rows[-1], ensure_ascii=False))
        if cid == "XLSX":
            vals = [(r["row_id"], r["values"]) for r in t["rows"]]
            print("XLSX sample:", json.dumps(vals[:2], ensure_ascii=False))
    json.dump(rows, open(os.path.join(HERE, "formats.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
