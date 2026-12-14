# SUBMISSION

> 状态：v3 工作稿，**未提交**。下面先记 v2 的可复跑证据，再记 v3 新增的受众层；v3 尚未替换正式提交包。

## v3 受众层（未提交工作）

v2 的六个导出检查、页序和模板继承保留；v3 新增的是页面级**证据取舍**，不是把同一句压短：

1. `scripts/plan_deck.py` 为每页收集三条源文候选，按 `mentor`/`reviewer`/`peer` 选两条留在页面，第三条进 `dropped_points` 和 notes；每条都有 `line:N` 和删除原因。
2. `build_v2.build` 的正文改为两条 `selected_points`，不再只放一句 claim；notes 同时保存被删原文、行号和原因。
3. `tests/audience_matrix.py`：3 个自造案例 × 3 个受众，逐页检查 3 选 2、删项留痕、页面 claim 三方不同；最近结果 **440 PASS / 0 FAIL**。
4. `tests/audience_build.py`：9 份 deck 实际构建，检查正文含两条保留项、notes 含被删项、模板链 PASS；最近结果 **PASS**。
5. `tests/audience_diff.py`：第 3 页 v2→v3 diff，保留/删除项都是完整源句，删除项有 `line:N` 且在 notes；最近结果 **PASS**（导师/评审/同行各 6 项）。
6. `tests/e2e_v2.py` 仍为 3 份 deck 全 PASS：页数、六项导出、模板链、两次构建/渲染字节一致；`tests/version_e2e.py` 与 `tests/picture_optional.py` 也 PASS。

页面级 before/after 示例（`lab-7min` 第 3 页，`关键结果`）：

- v2：一句 claim「流式结果显示……p=0.008」，正文只有这一句 + 证据；notes 没有“被删内容”。
- v3 导师：保留流式结果（p=0.008）+ 终点肿瘤重量（p=0.021）；把随机化/给药方法句移入 notes `[line:7]`，理由是该点判断价值低于两条数据。
- v3 评审：保留流式结果 + 样本量限制；把机制性结论句移入 notes `[line:14]`，理由是不改变证据强度判断。
- v3 同行：保留流式结果 + IL-6 促 MDSC 机制句；把随机化/给药方法句移入 notes `[line:7]`，理由是不服务于机制/复现判断。

三份案例是自造合成材料；没有官方案例分数和 baseline 对照。受众层只做证据取舍，**语言切换和 CN/EN 术语一致性检查尚未实现**，留到下一步。


## 好任务

第七题的真实问题是：给定论文材料、固定听众/时长/页数和一个实际 PPTX 模板，生成一版能讲、能编辑、能复核的学术 deck。难点不在“把段落搬进页面”，而在页序取舍、每页叙事角色、模板 placeholder 继承，以及导出后是否仍能打开、不丢字体、不溢出、不裁图。v1 已有版本快照、逐页 diff、母版 sha 保护、回退 sha 和交付版唯一性；v2 补上 v1 缺的三层：页序规划、实际模板继承、导出与渲染检查。

## 好作品

v2 的流程是四段，全部规则化、无 LLM：

1. `scripts/plan_deck.py`：读 `case.json` 的 audience/time/slide_count，按听众选页序，每页给 `role`（question/method/result/boundary/conclusion）、claim、`evidence_refs`、`source_locator` 和秒数；页数与总时长是硬约束。
2. `scripts/build_v2.py`：读实际 `.pptx` 的 Content layout，只填 `title`/`body` placeholder；`pic` placeholder 存在时在 result 页插入运行时图表，不存在时记 `picture_not_available` 并继续出 deck；加 notes；不新建文本框。`scripts/template_chain.py` 从 deck 反查 slide→layout→master，缺 title/body 抛 `template_conflict`。
3. `scripts/export_deck.py`：`soffice` 生成 PDF，`pdftoppm` 生成 300-dpi PNG；PDF 元数据固定化，重复导出字节一致。
4. `scripts/verify_export.py`：六项检查——PDF 页数、字体嵌入、页尺寸、文字溢出、图片裁切、PNG DPI。

三份自造案例的输入、输出和运行记录：

| 案例 | audience | minutes | slide_count | 页序（role） | deck/PDF/PNG |
|---|---|---:|---:|---|---|
| `lab-7min` | lab | 7 | 6 | question → method → result ×2 → boundary → conclusion | 6/6/6 |
| `defense-12min` | defense | 12 | 9 | question → method ×2 → result ×4 → boundary → conclusion | 9/9/9 |
| `review-5min` | review | 5 | 5 | question → method → result → boundary → conclusion | 5/5/5 |

## 好效果（实测，非官方评分）

`tests/e2e_v2.py` 的三份案例全部 PASS：

- 每份 deck 页数 = PDF 页数 = `slide_limit`（6/9/5）。
- 每页有 role、claim、`evidence_refs` 和 `source_locator`。
- 六项导出检查三份全部 PASS：pages / fonts / page_size / text_overflow / image_crop / png_dpi。
- 模板链三份全部 PASS：每页 `slide → slideLayout1/2.xml → slideMaster1.xml`；title/body 全部使用；result 页使用 Content layout 的 picture placeholder（有则用，无则记 `picture_not_available`）。
- 两次构建与渲染：deck 字节一致、PDF 字节一致、每页 PNG 字节一致。
- 硬负控：删掉 Content layout 的 body placeholder 后，`build_v2` 抛 `template_conflict`，没有静默新建文本框。
- 图片正负控：有 `pic` placeholder 时 `picture_status=used`、`image_crop=PASS`；无 `pic` 时 `picture_status=picture_not_available`、deck 继续生成、六项检查中 `image_crop=not_applicable`，其余五项 PASS。
- 版本层回归：在 v2 deck 上重跑压缩、拆条、母版 sha、回退 sha、交付版唯一性，全部 PASS。

完整机器可读结果：`tests/e2e_v2_report.json`；三份运行产物在仓库外的 `bohrium/17-pptx-edit/v2-runtime/`，包内只保留文本。

## 自述 → 代码对照

| 自述 | 可运行证据 |
|---|---|
| 页数等于给定值，页序按 audience/time/slide_count 规划 | `scripts/plan_deck.py`；`tests/e2e_v2.py` 校验 `page_count == slide_limit` |
| 每页有 role 和 evidence_refs | `scripts/plan_deck.py` 输出；`tests/e2e_v2_report.json` 的 `pages` |
| 只填模板 placeholder，不新建文本框 | `scripts/build_v2.py` 调 `fill_template.build_deck`；`scripts/template_chain.py` 反查 layout/master |
| 缺 title/body 抛 `template_conflict` | `scripts/build_v2.py`；`tests/template_conflict.py` |
| 缺 `pic` 不硬失败，记 `picture_not_available` | `scripts/build_v2.py`；`tests/picture_optional.py`；`tests/picture_optional_report.json` |
| 版本、回退、母版保护在 v2 deck 上仍有效 | `tests/version_e2e.py`；`tests/version_e2e_report.json` |
| PDF/PNG 导出 | `scripts/export_deck.py` |
| 页数/字体/页尺寸/文字溢出/图片裁切/PNG DPI 六项 | `scripts/verify_export.py`；`tests/e2e_v2_report.json` 的 `export.checks` |
| 两次渲染字节一致 | `tests/e2e_v2.py` 的 `determinism`（deck/PDF/PNG 分别比较） |
| notes 写入 deck | `scripts/build_v2.py` 的 `add_notes`；e2e 产物含 `ppt/notesSlides/notesSlideN.xml` |

## 没有代码支撑的自述

以下内容没有写成“已实现”，也不应当作得分依据：

- **官方三案例成绩 / baseline 增益**：没有官方案例运行结果，也没有基础 Agent 对照；三份案例是自造合成材料，只能证明流程可跑通。
- **视觉审美和“可直接上台”质量**：六项检查是技术检查，不做逐像素审美判断；页面的学术叙事质量仍需人工评审。
- **任意真实模板的泛化**：只验证了自造模板；真实模板若没有 title/body placeholder，会明确报 `template_conflict`；没有 pic 则降级为 `picture_not_available`，不会自动适配版式。
- **所有字体的完整覆盖**：只检查 PDF 字体是否嵌入；不保证目标机器装有同名字体。
- **效率提升数字**：没有计时对照，不声称节省了多少分钟或多少轮返工。

v1 的 `SUBMISSION.md` 曾写“插入第 9 页的 deck 经 LibreOffice 转 PDF 为 9 页”，但 v1 包内没有 export 脚本或产物，该自述不可复跑；v2 已用 `export_deck.py` 和 `verify_export.py` 替换为可运行证据。
