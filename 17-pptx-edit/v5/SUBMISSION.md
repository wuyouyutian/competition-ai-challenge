# SUBMISSION（v5）

## 好任务

学术 PPT 生成与编辑的真实失败不只在“文案不换受众”：固定案例可能给出真实 template、真实 starting deck、固定受众/时长/页数。若把起始 deck 当模板覆盖，页序、notes、原图、原生表格和缓存图表都会丢；若来源绑定只检查“某句出现在源文任意位置”，数字、图号表号、notes 与 claim 的错位仍会混过去。

v5 同时解决两件事：真实输入区分 template 与 starting deck，有起始 deck 时保留既有页面/素材并做目标受众编辑；所有页面用严格 `line + quote` 证据契约审计。v4 的 3×3、跨进程 27 件哈希、受众四维、页序、可见 diff、语言/术语和三条负控全部保留为回归，不重复造同类矩阵。

## 好作品

唯一主入口：

```bash
python scripts/run_case.py --input /input --output /app/output
```

默认按 `case.json` 的固定 `audience.profile/role/decision` 输出一个受众；`--audiences mentor,reviewer,peer` 才运行 v4 三受众对照。

### 真实输入双分支

- `scripts/input_select.py`：显式字段（`template`/`template_path`/`starting_deck`/`old_deck` 等）、已知文件名、pptx 包结构三层探测；模板或起始 deck 有歧义时抛出 `template_not_explicit_or_ambiguous` / `starting_deck_ambiguous`，不按排序取第一个。
- `scripts/adapt_deck.py`（starting_deck）：按 `p:sldIdLst` 保留原页序；保留标题、正文、notes、图片、原生 `a:tbl` 表格和 `c:numCache` 缓存图表；按页面 role 映射目标受众，只替换允许的文本/证据/版式；表格优先于图片/图表，冲突记 `dropped_content`；缺 notes 才补并记 `notes_filled`。
- `scripts/plan_deck.py` + `build_v2.py`（source_generate）：只在没有起始 deck 时走 v4 的 source-to-deck；新增精确 `claim`，把 `audience_framing`/`decision_tail` 从 claim 分离；`body` 为逐条源文 quote；`one_sentence_claim` 保留为显示兼容字段。

### 页级证据门禁

`scripts/evidence_audit.py` 为每页绑定 `claim`、`body[]`、`numbers[]`、`refs[]`、`notes`，quote 必须是编号 source 行的精确子串；claim/body 文本必须等于 quote；claim/body 数字必须可在 quote 中核对；refs 检查 F/T 类型/编号/行号/caption；notes 必须存在；source SHA-256 固定。check ID：`source_identity`、`claim_line_quote`、`body_line_quote`、`number_line_quote`、`ref_type_id`、`ref_line_quote`、`notes_present`、`notes_line_quote`。

`tests/negative_v5.py` 覆盖 8 条必需负控（改 claim、错行号、错 quote、换图号表号、删 notes、伪造来源、正文 quote 错、notes 行号错）并追加数字 quote 负控；必须命中指定 check ID。

### 导出、版式与回归

- `export_deck.py`：LibreOffice PDF + 300-dpi PNG；`verify_export.py` 六项检查（页数、字体嵌入、页尺寸、文字溢出、图片裁切、PNG DPI）。
- `build_v2.py`：真实 placeholder 填充；表格用原生 `a:tbl`；缓存图表按数据渲染；缺 pic 记 `picture_not_available`；保留 v4 `styles.py` 的字号/几何四维。
- 回归保留：`tests/e2e_v4.py`（3×3，9 deck/60 页）、`tests/cross_process_v4.py`（27 件）、`tests/negative_v4.py`（3 条）、`tests/language_terms_v4.py`（3 受众英文/术语）。新增 `starting_deck_v5.py`、`dual_branch_v5.py`、`input_order_v5.py`、`repro_v5.py`。

## 好效果（本地合成材料，非官方评分）

- **双分支**：3 材料 × source/starting = 6/6 PASS。source 20 页、starting 20 页；固定受众单输出；所有 40 页 evidence PASS；token 检查 408 项、0 failure。
- **起始 deck fixture**：反序 `sldIdLst` 5 页原样保留；标题/正文/notes 5/5 相等；页 3 原生表格保留、同页额外图片进入 `dropped_content`；页 2 图片保留；页 4 缓存图表（`c:numCache` 22.2/45.8，源自源文结果句）按数据渲染；`native_table_count=1`；`notes_filled=[]`；单受众目录只有 `review/`；evidence 56 项 0 failure；导出 PASS。
- **门禁 1 负控**：9/9 caught（含 8 条必需项）；运行 `tests/negative_v5.py` 生成 `tests/negative_v5_report.json`。
- **跨进程**：起始 deck 两独立进程的 deck/PDF/PNG/audit 归一化哈希全相等（运行 `tests/repro_v5.py` 生成 `tests/repro_v5_report.json`）。
- **v4 回归**：3×3 9 deck/60 页 PASS；20/20 页三受众 claim distinct；60/60 页 style 不同；27 件跨进程字节一致；三条负控全部 caught；英文 3 受众术语锁 PASS。
- **输入探测**：`brand_master.pptx`/`aaa_starting_deck.pptx` 结构识别；显式 `template_path`/`old_deck` 通过；两个无显式模板候选抛 `template_not_explicit_or_ambiguous`；页序保留测试 PASS。

本地案例为合成材料，不是组织方固定案例；不声称官方得分。完整验收见 `V5_ACCEPTANCE.md`、`REPORT.md`；各测试运行后生成 `tests/*_report.json`。
