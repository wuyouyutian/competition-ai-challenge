# SUBMISSION（v4）

## 好任务
学术汇报内容组织要同时满足：页面论断能回到源材料、页数和取舍服务指定听众与时长、从源材料到成稿的过程可复核。v4 在不回退 v3 回归的前提下，补齐题面要求的真实输入：实际 master/layout 模板、已有 starting deck 改造、约束表/数据传输，以及角色化叙事顺序。

## 好作品
主入口：
```bash
python scripts/run_l6.py examples/lab_10min --out /tmp/out-lab --dpi 150
```
显式起始 deck 或模板：
```bash
python scripts/run_l6.py <case_dir> --out <out> --starting-deck starting_deck.pptx
python scripts/run_l6.py <case_dir> --out <out> --template template.pptx
```

新增/改造：
- `input_select.py`：显式字段、已知文件名、结构探测选择 template / starting_deck / source_only；候选不唯一直接报 `InputSelectionError`。
- `deck_edit.py`：重写起始 deck 改造；按 `p:sldIdLst` 保留顺序，只更新目标页标题/正文占位符与 notes，保留未修改页 XML、notes、图片、原生表格、图表、主题；输出 `preserved_pages`、`edited_pages`、`dropped_content`、`change_records`。
- `fill_template.py` / `build_deck.py`：按 placeholder 结构选择 title+body layout，不写死 `"Content"`；无合适 layout 返回 `template_conflict`/partial；保留模板 master/layout/font。
- `data_intake.py` + `l1_intake.py`：约束别名归一化、`constraints_file`、`data_files` / `tables`；CSV/TSV/JSON（可用时 XLSX/DOCX）；记录文件、sheet、行、列、单元格 locator；缺列/空表/类型错/冲突进 uncertainty。
- `l4_planner.py`：删除 `lab_10min` / `defense_15min` / `review_8min` 固定页型；角色化顺序、`conclusion_first` 真实重排、minutes 影响预算和页型取舍、slide_limit 始终硬上限。
- `audience_content.py`：`source_claim` 不截断；`evidence_refs` 保存完整 quote、locator、source hash；页面标题可短但 contract 保留完整 source claim。
- `run_l6.py`：`result.json` 增加 `version`、`input_mode`、`input_branch`、`source_tables`、`preserved_pages`、`edited_pages`、`dropped_content`、`change_records`、`template_used`、`starting_deck_used`、`artifact_hashes`。

## 本地验收数字（v4 自测，不是官方分数）
- A 双分支：真模板非 `"Content"` layout 被结构选中，模板 13/13；starting deck 编辑 1 页，`preserved_pages=3`、未修改 slide/notes/text 各 3/3、图片/表格保留、PDF 第 2 页文本变化、PNG 第 2 页 9976 像素变化、`change_records=1`、`dropped_content=1`；歧义 rc=2，缺模板/仅模板/仅起始 deck 均有明确 mode/uncertainty，无 body layout 返回 `template_conflict`。
- B 受众：`case-unknown-01` 三角色页型序列 3 种不同；共同 unit=6，claim/support/notes 6/6 不同；page_trace/include 8/8；5 vs 15 min 预算 150s vs 750s 且页型变化；slide_limit 4 vs 8 页数 4 vs 8。
- C 数据：`constraints.csv` 4 个字段行/列 source_ref；`data.csv` 2 行→2 data units、2 数据页、结果页引用 2 个数据行；Control=100/Treatment=60 与源表一致；缺列/空表/类型错均进 `table_uncertainty`，无假数据。
- D quote：模板 4/4、数据 6/6 页 source_claim 可回到完整源句/行和 locator；18/18 evidence refs 带 quote+source_hash；starting deck 修改记录含旧值/新值/目标页/来源/操作者。
- E 回归冻结：3 案例 verify 39/39；cross-process 9/9 哈希；render 26/26 页、78/78 pair-page 变化；3/3 负控捕获；时间矩阵 42/42；l45/claim/same-source/ledger/notes/qna/calibrate/wording 均 PASS。

## 边界
- 三份 `examples/` 与 `tests/calibration/` 是自造校准材料，不是官方案例或分数。
- 不静默重建起始 deck；超出 `slide_limit` 的旧页进入 `dropped_content`/uncertainty。
- 真实模板无 title/body placeholder 时显式 `template_conflict`，不随便取第一个 layout。
- 数据表错误不补造数值；XLSX/DOCX 依赖环境包，不可用时记录错误。
- 本轮未打包、未提交、未推送 GitHub。
