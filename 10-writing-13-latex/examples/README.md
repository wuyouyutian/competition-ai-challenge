# 最小调用示例（示意，非平台正式案例）

本目录是一组**示意输入与调用方式**；输出仅为示例，不是平台正式案例结果。平台会用固定的 3 个案例另行运行 Skill。

## 输入

`case.md` —— 含引用键与表格的短草稿；`refs.json` —— 两条参考文献。

## 案例清单

`case.json` —— 平台评测用的清单形状：`case_id`、材料路径（`draft` / `references` / `template`）、
排版元数据（`title` / `author` / `affiliation`）与 `output_contract`。`case_runner.py` 按它找材料并回填结果。

```bash
python scripts/case_runner.py --case examples/case.json --out output --work work
```

## 分步调用（在 Skill 根目录执行）

```bash
SK=.
mkdir -p work output
python $SK/scripts/md_to_latex.py case.md -o work/main.tex
python $SK/scripts/make_bib.py refs.json -o work/refs.bib
python $SK/scripts/lint_tex.py work/main.tex --bib work/refs.bib -o output/静态检查报告.md
python $SK/scripts/compile.py work/main.tex -o output/编译报告.md
python $SK/scripts/render_preview.py case.md -o output/结构预览.html
```

封装结构化结果：

```bash
python $SK/scripts/make_result.py --skill latex-writing-compilation --input case.md \
  --main work/main_result.json --evidence work/evidence.json \
  --uncertainty work/uncertainty.json --status partial \
  --reason "本机未检测到 TeX 引擎，未实际编译，run_status=partial" \
  --unreported "PDF 未生成" \
  --artifact work/main.tex --artifact work/refs.bib \
  --artifact output/结构预览.html --output output/result.json
```

## 示意输出（示例，非真实案例结果）

`main_result.json` 节选：

```json
{
  "tex_path": "work/main.tex", "bib_path": "work/refs.bib",
  "lint": {"fail": 0, "warn": 0},
  "compile": {"state": "ENGINE_NOT_FOUND", "pdf": false,
              "commands": ["xelatex -interaction=nonstopmode main.tex", "tectonic main.tex"]}
}
```

`evidence.json` 节选：

```json
[{"claim": "两条引用键均已在 refs.bib 定义", "locator": {"field": "refs.bib", "section": "引用检查"}}]
```

**不得伪造 PDF**：只有 `compile.state = SUCCESS` 且确有 PDF 文件时才可把状态写为 `success`；无引擎时如实标注 `partial` + 原因 + 人工接管命令。
