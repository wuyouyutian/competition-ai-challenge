# v5 验收报告（本地回归，不代表官方得分）

对象：`18-ppt-template/v5`  
原则：保留 v4 的可见保真四项指标，只增加“真实输入双分支”一根杠杆，以及“页级证据契约”“3×3 矩阵 + 跨进程哈希”两道门禁。

## 1. 双分支实测

### source_generate（无 starting deck）

| 材料 | 页数 | placeholder blue | 字号违规 | 内容对账 | 证据门禁 | 模板/导出 |
|---|---:|---:|---:|---|---|---|
| lab_7min | 6 | 0 | 0 | PASS | PASS | PASS / PASS |
| defense_12min | 9 | 0 | 0 | PASS | PASS | PASS / PASS |
| review_5min | 5 | 0 | 0 | PASS | PASS | PASS / PASS |
| **合计** | **20** | **0** | **0** | **20/20** | **20/20** | **全 PASS** |

### starting_deck（真实起始 deck 改造）

`tests/v5_matrix_report.json` 的三个 starting_deck 单元格均 PASS：

- 页序、标题、正文、notes 与旧 deck 逐页相等；页数分别为 6、9、5，未重排、未重生成。
- 每份起始 deck 的旧页 3 同时含原生表格和第二张图片；适配保留原生表格，并把不能同时挂载的图片写入 `dropped_content`：
  `{"page": 3, "type": "image", "count": 1, "reason": "page retained native table; picture not attached to same page"}`
- `notes_filled` 均为空，说明原有 notes 被保留而非补写。
- 每条页级证据（claim/body/numbers/refs/notes）均通过 `line + quote` 检查。
- 额外页序测试 `tests/input_order_v5.py` 将旧 deck 的 `p:sldIdLst` 反转后适配；输出 6 页标题顺序与 `sldIdLst` 完全一致，证明按 presentation 顺序而非 slide 文件名保留页序。

### 输入角色探测

`tests/input_order_v5.py` 全部通过：

- 非默认名：`brand_master.pptx` 识别为 template，`aaa_starting_deck.pptx` 识别为 starting deck；
- 显式字段：`template_path` 与 `old_deck` 正确解析；
- 两个无显式模板候选 `a.pptx`/`b.pptx` 报 `template_not_explicit_or_ambiguous`，没有按排序取第一个；
- `starting_deck` 与 `template` 同时存在时不会误把起始 deck 当模板。

### 模板缺 layout / fallback

- 3×3 矩阵的 `missing_layout_fallback` 三个材料均 PASS：移除 body/subTitle/obj 后仍产出有效 deck，`layout_fallback` 明确记录 `no standard title+body layout; fallback to ...`，`free_placeholders` 分别为 6/9/5，可见/证据/模板/导出门禁均通过。
- 额外组合测试：`starting_deck` + `fallback`（lab_7min）也返回 PASS，`free_placeholders=6`，`dropped_content` 仍记录页 3 图片，证据门禁 PASS（`tests/v5_fallback_adapt_report.json`）。

## 2. 门禁 1：页级证据契约与负控

每条绑定格式：`{text, line, quote}`，要求 `quote` 是 `source` 第 `line` 行的精确子串；`source_identity` 要求 source SHA-256 一致。每页拆为 `claim/body/numbers/refs/notes` 五类逐项检查，check ID：

`source_identity`, `claim_line_quote`, `body_line_quote`, `number_line_quote`, `ref_type_id`, `ref_line_quote`, `notes_present`, `notes_line_quote`

`tests/negative_v5.py` 结果（base PASS，全部 caught）：

| 负控 | 期望失败 check ID | caught |
|---|---|---:|
| alter_claim（改 claim 文本） | `claim_line_quote` | true |
| wrong_line（错行号） | `claim_line_quote` | true |
| wrong_quote（错 quote） | `claim_line_quote` | true |
| swap_figure_table（调换图/表引用） | `ref_type_id` | true |
| delete_notes（删除 notes） | `notes_present` | true |
| forge_source（伪造 source SHA） | `source_identity` | true |
| body_wrong_quote（正文错 quote） | `body_line_quote` | true |
| notes_wrong_line（notes 错行号） | `notes_line_quote` | true |

`tests/negative_v5_report.json` 记录了每项的失败页、行号、quote 与 check 详情。

## 3. 门禁 2：3×3 矩阵 + 跨进程哈希

矩阵维度：3 类材料（`lab_7min`、`defense_12min`、`review_5min`）× 3 输入模式（`source_generate`、`starting_deck`、`missing_layout_fallback`）。9/9 单元格通过；每格都检查：

- 可见保真：placeholder blue = 0、字号违规 = 0；
- 来源绑定：证据审计 PASS；
- 模板/导出：`verify_template`、`verify_export` 均 PASS；
- 负例：把该格合同页 1 claim 改成“原 claim + 虚构”，`claim_line_quote` 必须 FAIL；9/9 caught；
- 起始 deck 格额外检查页序/标题正文/notes 保留与 `dropped_content`；fallback 格额外检查 `layout_fallback` 与 `free_placeholders`。

### 跨进程归一化哈希

`tests/repro_v5.py` 对每个模式使用两个独立 `run_case.py` 子进程、两个干净输出目录，比较归一化后：

- `deck.pptx`：按 ZIP 内部件排序，规范化 core 时间戳后哈希；
- PDF：统一 Producer/Creator 与文件 ID 后哈希；
- PNG：按解码后 RGB 像素 + 尺寸哈希，并比较逐页；
- 审计 JSON：递归替换输入/输出/临时绝对路径后 canonical JSON 哈希（包含 `content_audit`、`evidence_audit`、`font_audit`、`visual_audit`、`verify_template`、`verify_export`、`result`、`storyboard`、`build_meta`）。

| 模式 | deck.pptx | PDF | PNG combined | audit JSON |
|---|---|---|---|---|
| source_generate | `42458841abd5d0db30561571bbc9eaf5deb18d43b2a3b20f1c64beef215d33d0` | `31ad0962bc66b512ccfc96dd22da51ee8698507801fbaddb096b0efc245c19ef` | `03cd19c6436f07f264afcc257b663d597a13ef3550eaf53e8543944362abd161` | `277c176a1dda6c1c30b0723015b7594bf762645e7ef67e0cc807fea41a5d6c1a` |
| starting_deck | `92252797c93eef3ab4e7843c782b6fc9b50ad770c5fdc2c6ba5ea09cf2f250ab` | `769434adc90f0e13929460140eccbec81aa9f4ba8c895950cba6e3cde93a523b` | `4d29c7d909ae73e19e4c518043a22702117b8c74470a948c72f3da8be15a7e5d` | `50316998526508661024547ba5ba3c08d3ba37fbd8e6a9f448052d4c89101bfe` |
| missing_layout_fallback | `9e911265309376397a5cf3e3174ae9b99628663d3eb1c2144ecfc59635cd5c63` | `8dd90d318a0ff39b87dbbd5fcfa1433e15bc22bf536224f58199f5e9c6009279` | `87158db9d0deafc09286ef3f432226590393ff7180e048a31eedaafd5aa43af4` | `1dfe3bb81b0d277851f1a7c0aa57d4b3264557a32cd2c979ac253bffba169051` |

三个模式两进程全部相等（`all_equal=true`）。

## 4. v4 可见保真冻结回归

| 指标 | 回归值 | 证据 |
|---|---|---|
| placeholder_blue_pixels | 0（20 页合计） | 三材料源生成结果 |
| font violations | 0（20 页） | `font_audit` |
| 内容对账 | 20/20 PASS | `content_audit`，并同时满足 `evidence_pass` |
| run_case.py 入口 | PASS | 两分支及子进程调用均成功 |

v4 的 `tests/e2e_v4.py` 与 `tests/fallback_v4.py` 也均 PASS；`run_case.py --input ... --output ...` 仍是唯一主入口。

## 5. 复现命令与文件

```bash
cd 18-ppt-template/v5
python tests/negative_v5.py
python tests/input_order_v5.py
python tests/matrix_v5.py
python tests/repro_v5.py
python tests/fallback_adapt_v5.py
python tests/e2e_v4.py
python tests/fallback_v4.py
```

报告文件：
- `tests/negative_v5_report.json`
- `tests/v5_input_order_report.json`
- `tests/v5_matrix_report.json`
- `tests/v5_repro_report.json`
- `tests/v5_fallback_adapt_report.json`

说明：以上均为本地回归材料和合成起始 deck，不是组织方官方案例或官方得分；没有提交。
