# 字段字典

本文件定义 `nanopub-builder` 输出里每个字段的含义、取值与来源。字段名与 `nanopubs.json`、`result.json`、TriG 里的谓词一一对应。

## 一、断言层（`nanopubs.json` 的 `results[]`）

| 字段 | 类型 | 含义 | 来源 | 备注 |
|---|---|---|---|---|
| `line` | int | 断言行在 note.md 里的行号 | 解析 note | 回原文核对时的锚点 |
| `claim` | string | 断言原文（人写的结论句或 `{S\|P\|O}` 形式） | note.md | 一条只放一个可判断真假的主张 |
| `quote` | string | 完整证据原文片段，不在信封中截断 | note.md / paper-only 子句 | 必须是原文出现过的连续片段，可含 `…` 省略 |
| `sourceSentence` | string | paper-only 子句的完整父句 | 原句抽取器 | 拆分时仍保留完整上下文；未拆时与 claim 相同 |
| `atomicity` | object | paper-only 粒度审计 | 保守子句拆分器 | `split-clause` / `split-shared-subject` / `single-atomic` / `unsplit`；`unsplit` 含 `reason` 与 `reviewRequired=true` |
| `page` / `page2` | int | PDF 物理页码；`page2` 表示跨页 | note.md 的 `【pN】` / `【pN-M】` | 从 1 开始 |
| `spo.subject` | string | 断言主体 | 拆解规则或显式标注 | 空串表示没拆出来，见 `relationSource` |
| `spo.relation` | string | 断言关系 | 受控词表（见 `relation_vocabulary.md`） | `increases/decreases/causes/correlates/claims/is` 或显式关系名 |
| `spo.object` | string | 断言客体 | 同上 | 空串表示原文没写客体（不及物谓词） |
| `spo.condition` | string | 限定条件，如「随区熔速率升高」 | 从主体里剥出的「随…而」结构 | 没有则无此字段 |
| `spo.reportedBy` | string | 报道动词的执行者，如「相场模拟」「作者」 | 匹配「X 表明/显示/认为」 | 避免把方法与研究对象混为主体 |
| `spo.relationSource` | enum | 三元组是怎么来的 | 拆解器写入 | `explicit` / `correlate` / `keyword` / `keyword-intransitive` / `copula` / `passive-reversed` / `fallback` / `fallback-negated` / `fallback-passive` / `fallback-comparative` / `fallback-conditional` / `fallback-modal` / `fallback-compound` / `fallback-mixed-relations` / `fallback-report-*` |
| `spo.reviewRequired` | boolean | SPO 是否需要人工复核 | 规则审计 | 与证据匹配分独立；不是语义概率 |
| `spo.extractionWarnings` | string[] | 保守降级或无法拆解的机器可读原因 | 规则审计 | 如 `negation`、`passive-voice`、`comparison`、`conditional` |
| `confidence.method` | string | 证据核对方法标识 | 核对器 | `exact-substring`、`page-bounds`、`min-length`、`offset-recovery` |
| `confidence.score` | float | 证据字符串匹配结果 | 核对器 | 命中 1.00，失败 0.00；**不是**语义正确概率，即使 SPO fallback，匹配分也可为 1.00 |
| `confidence.detail` | string | 人可读的判定说明 | 核对器 | 明确说明分数只描述字符串匹配 |
| `confidence.charStart` / `charEnd` | int | 引文首个有效证据段在所标页范围拼接文本中的原字符偏移 | 核对器 | 规范化命中也恢复真实偏移；失败为 null |
| `confidence.sourceCharStart` / `sourceCharEnd` | int | paper-only 完整父句的原字符偏移 | 核对器 | 与子句证据偏移分开保存 |
| `status` | enum | 该条结论 | 核对器 + TriG 自查 | `PASS` / `FAIL` |
| `reason` | string | 结论原因 | 核对器 | 例「引文在 p3 查无：…」「页码越界：p9（全文 4 页）」 |
| `id` | string | 断言局部标识（16 位十六进制） | sha256(base+claim+quote+page+paper_uri) | 同一断言在同输入下稳定 |
| `uri` | IRI | nanopublication 的标识 | `base` + `/np/` + `id` | 未签名，发布前需换成 trusty URI |
| `trig` | string | 该条的四图 TriG | 生成器 | 仅 PASS 条目进入 `nanopubs.trig.txt` |

## 二、来源层（`nanopubs.json` 顶层与 pubInfo 图）

| 字段 / 谓词 | 含义 | 来源 |
|---|---|---|
| `paper_uri` / `prov:wasDerivedFrom` | 论文标识：DOI 优先，否则内容哈希 URN | `paper_meta()` + `paper_uri_from()` |
| `paper_uri_kind` | `doi` / `sha256-urn` / `placeholder` | 同上 |
| `paper_meta.title` / `dcterms:title` | 论文标题 | `case.json` 优先，否则首页首行长文本 |
| `paper_meta.doi` / `dcterms:identifier` | DOI | `case.json` 或首页 `10.\d{4,9}/…` 匹配 |
| `paper_meta.year` / `dcterms:issued` | 发表年份 | `case.json` 或首页/末页四位年号 |
| `paper_meta.authors` | 作者串 | 仅 `case.json` 提供时填写；正文抽取不可靠，不猜 |
| `paper_meta.sha256` / `npx:paperSha256` | 论文文件哈希 | 对 PDF 或文本文件计算 |
| `paper_meta.source` | 元数据来自哪里 | `case.json` / `pdf-first-page` / `text-file` / `unknown` |
| `npx:page` | 证据所在物理页 | note 的 `【pN】` |
| `npx:verifiedAgainst` | 核对时使用的页 URI | 实际比对的那一页 |
| `npx:evidenceQuote` | 证据片段原文 | note 的引文 |
| `npx:confidence` / `npx:confidenceMethod` | 证据匹配取值与方法，不是语义概率 | 同 `confidence.score/method` |
| `npx:reviewRequired` / `npx:extractionWarning` | SPO 规则审计复核标记与原因 | 同 `spo.reviewRequired/extractionWarnings` |
| `npx:sourceSentence` / `npx:atomicity` / `npx:atomicityReview` | paper-only 完整父句与粒度审计 | 同 `sourceSentence/atomicity` |
| `npx:evidenceCharStart` / `npx:evidenceCharEnd` | TriG 中的证据原字符偏移 | 同 `confidence.charStart/charEnd` |
| `npx:sourceCharStart` / `npx:sourceCharEnd` | TriG 中的完整父句原字符偏移 | 同 `confidence.sourceCharStart/sourceCharEnd` |

## 三、运行层（`result.json`）

| 字段 | 含义 | 取值 |
|---|---|---|
| `schema_version` | 信封版本 | `1.0` |
| `skill` | 技能名 | `nanopub-builder` |
| `case_id` | 平台案例标识 | 来自 `/input/case.json` 的 `case_id` 或 `id` |
| `output_contract` | 平台声明的输出契约（原样回显） | 平台给定 |
| `<契约字段名>` | 契约字段的同名回填 | `trig`→文件名、`count`→PASS 条数、`uri`→论文标识、`json`→`nanopubs.json`、`verif`→`verification.txt` |
| `input` | 输入标识 | 只含文件名与哈希，不含本机绝对路径 |
| `run_status.state` | 运行状态 | `success` / `partial` / `undetermined` / `refused` |
| `run_status.label` | 状态中文名 | 成功 / 部分完成 / 无法判断 / 拒答 |
| `run_status.reason` | 为什么是这个状态 | 人可读 |
| `run_status.human_takeover` | 需要人工接手的位置 | 列表，成功时为空 |
| `run_status.legacy_status` | 旧口径 | `success` / `partial` / `unavailable` |
| `main_result` | 主结果 | 条目数、PASS/FAIL、TriG 数、`review_count`、论文标识 |
| `evidence.count` / `items[]` | 证据条目 | 每条含完整 `claim`、`quote`、`sourceSentence`、`atomicity`、`status`、`locator`、`spo` |
| `evidence.items[].locator` | 定位 | `page`、`charStart`、`charEnd`、`sourceCharStart`、`sourceCharEnd`、`line` |
| `uncertainty.items` | 不确定项 | 失败条目、`spo_review`、`atomicity_review`、跳过行、字符串级核对的限度 |
| `uncertainty.unreported` | 材料里没有、工具也不补的项 | 例：paper-only 模式自动抽句需人工审 |
| `artifacts` | 产物清单 | 相对输出目录的文件名 |

## 四、取值约定

1. 页码一律用 PDF 物理页（从 1 开始），不是期刊印刷页码。
2. 字符偏移基于所标页范围的 `pdftotext`/pymupdf 抽取文本（跨页用换行拼接），已去掉跨行连字符，可能与其他工具差几个字符，只作复核参考；空白/标点规范化命中会映射回原抽取文本，不能恢复时该条 FAIL。
3. 空串表示"原文没写"或"未安全拆出"，不等于"没有"；所有 `relationSource=fallback*` 条目均需人工复核，不能把 fallback 当成原命题为假。
4. 所有时间用 UTC，格式 `YYYY-MM-DDTHH:MM:SSZ`。
