---
name: nanopub-builder
description: 把「结论 + 页码 + 原文引文」的笔记逐条回原文核对，通过的转成四图结构 nanopublication（TriG + JSON）；对不上的不生成，并说明理由。适用于从论文段落构建可追溯科研断言、为每条断言绑定最小证据片段与定位、导出可被下游程序直接解析的结构化知识单元。
---

# nanopub-builder

**一句话**：结论先回原文验明正身，再变成 nanopublication；验不过的不发布。

对应赛题：**Nanopublication**。难点不在三元组语法，而在可信——一条结论如果引文对不上原文，发布出去就是一条无法追溯的断言。

## 一、解决什么问题

Nanopublication 的价值在「拆得细、对得上、追得回、读得懂」。手工做有四件苦差：

1. 笔记里每条结论带页码和引文，几十条要逐条翻 PDF 核对；
2. 四张图（Head / Assertion / Provenance / PublicationInfo）容易写漏，URI 容易拼错；
3. 引文里有省略号、跨页、连字符断行、弯引号、破折号，直接字符串比对会对不上；
4. 段落是一整句话，塞进一个字段就不叫断言；拆成三元组又容易把主体和关系搞反。

`nanopub-builder` 做六件事：解析笔记 → 逐条回原文核对 → 拆主体/关系/客体 → 绑定证据位置与来源元数据 → 只为通过项生成四图 TriG → 自查结构并输出平台结果信封。

## 二、输入

| 输入 | 说明 |
|---|---|
| `note.md` | 可选；每行 `- 结论【pN】"引文"`。省略时进入 paper-only 模式：从摘要/结论页抽原句；分号/独立子句按原文拆分，共享主语复合谓词拆两条并补回主语，其余保留整句。claim 是原子断言、quote 是原文证据，不做概括或凭空补词 |
| `--pdf 论文.pdf` | 论文原件；也可用 `--text-file` 给分页文本（页间 `\f`） |
| `--case case.json` | 平台案例：读 `case_id`、`output_contract`、材料路径与论文元数据（DOI/标题/年份/作者） |
| `--base` | nanopub URI 前缀，默认 `https://example.org/nanopub/` |
| `--license` / `--agent` | 默认 CC0 1.0 / `https://example.org/agent/doubao` |

断言行还可以显式给三元组：`- {钨基体|hasProperty|高熔点}【p3】"引文"`。不给时按受控词表自动拆，并在 `relationSource` 里标明是显式还是推断。

**适用条件**：PDF 有文本层（扫描件先 OCR）；引文必须是原文出现过的子串；paper-only 模式只适合有摘要/结论的正常论文。

## 三、输出

| 文件 | 内容 |
|---|---|
| `nanopubs.json` | 每条：行号、claim、quote、page、status、reason、id、uri、`spo`（主体/关系/客体/条件/报道动词/复核标记）、`confidence`（证据匹配方法与字符偏移）、完整 TriG；paper-only 另有完整 `sourceSentence` 与 `atomicity`；顶层另有 `paper_uri`、`paper_meta` |
| `nanopubs.trig.txt` | 仅 PASS 条目的 TriG，可被 rdflib / Jena / GraphDB 读取。后缀用 `.trig.txt` 是因为平台的 Skill 资源白名单不认裸 `.trig`，内容仍是标准 TriG |
| `verification.txt` | 逐条 `[PASS]/[FAIL]` + 原因（页码越界、引文查无、引文过短、TriG 结构失败） |
| `report.txt` | 条目数、PASS/FAIL、TriG 个数、论文标识 |
| `auto_note.md` | 仅 paper-only 模式：自动抽出的原句清单（需人工审） |
| `result.json` | 平台结果信封：`case_id`、`output_contract` 回填、`run_status` 四态、`main_result`、`evidence`、`uncertainty`、`artifacts` |

### 3.1 四图结构

```
<NP> {                       # Head：指向三张图
  <NP> a np:Nanopublication ;
    np:hasAssertion <NP#assertion> ;
    np:hasProvenance <NP#provenance> ;
    np:hasPublicationInfo <NP#pubInfo> .
}
<NP#assertion> {             # Assertion：结构化三元组 + 原文句子 + 页码
  <NP#assertion> a np:Assertion ;
    npx:subject "提纯效率的提升" ;
    npx:relation npx:correlates ;
    npx:object "(012) 择优取向" ;
    npx:relationSource "correlate" ;
    rdfs:label "断言原文" ;
    prov:value "引文原文" ;
    dcterms:source <paper#page=1> ;
    npx:page "1"^^xsd:integer .
}
<NP#provenance> {            # Provenance：断言来自哪一页、由哪个 activity 产生
  <NP#assertion> prov:wasDerivedFrom <paper#page=1> ;
    prov:wasGeneratedBy <NP#activity> .
  <NP#activity> a prov:Activity ; prov:used <paper> ; prov:endedAtTime ... .
}
<NP#pubInfo> {               # PublicationInfo：来源元数据、许可证、校验结果、置信度依据
  dcterms:title "…" ; dcterms:identifier <https://doi.org/…> ;
    dcterms:issued "2025"^^xsd:gYear ; npx:paperSha256 "…" ;
  <NP> prov:generatedAtTime ... ; prov:wasAttributedTo <agent> ;
    dcterms:license <license> ; npx:verifiedAgainst <paper#page=1> ;
    npx:verification "PASS" ; npx:confidence "1.00"^^xsd:decimal ;
    npx:confidenceMethod "exact-substring" ; npx:evidenceQuote "引文原文" .
}
```

`npx:` 是本工具的扩展命名空间（`https://example.org/ns/nanopub-extension#`），`np:/prov:/dcterms:/rdfs:/xsd:` 都是标准前缀。字段含义见 `references/field_dictionary.md`，关系取值见 `references/relation_vocabulary.md`。

### 3.2 论文标识：不用本机路径

`prov:wasDerivedFrom` 必须让**别人**也能回到原文，所以论文 URI 按此顺序取：

1. 有 DOI（`case.json` 提供或首页文本里匹配 `10.\d{4,9}/…`）→ `https://doi.org/<DOI>`，写入 `paper_uri_kind=doi`；
2. 没有 DOI → `urn:sha256:<文件哈希>`，`paper_uri_kind=sha256-urn`，并在 pubInfo 里同时给出 `dcterms:title`、`dcterms:issued`、`npx:paperSha256`，他人可用哈希比对同一份 PDF。

绝不使用 `file:///C:/Users/…` 这类本机路径：那样的 URI 对他人无效，属于假追溯。两样都拿不到时退回占位 URN 并在 `uncertainty` 里写明。

### 3.3 平台结果信封 `result.json`

```json
{
  "schema_version": "1.0",
  "skill": "nanopub-builder",
  "case_id": "case-01",
  "output_contract": {"trig": "TriG 文件", "count": "断言条数"},
  "trig": "nanopubs.trig.txt", "count": 17,
  "input": {"note": "note.md", "paper": "paper.pdf", "paper_sha256": "…"},
  "run_status": {"state": "partial", "label": "部分完成",
                 "reason": "3 条核对失败，未生成对应 TriG。",
                 "human_takeover": ["按 verification.txt 修正 FAIL 条目的页码或引文"],
                 "legacy_status": "partial"},
  "main_result": {"entry_count": 20, "pass_count": 17, "fail_count": 3,
                  "trig_count": 17, "paper_uri": "urn:sha256:…", "paper_uri_kind": "sha256-urn"},
  "evidence": {"count": 20, "items": [{"claim": "…", "quote": "…", "status": "PASS",
               "locator": {"page": 1, "charStart": 242, "charEnd": 338, "line": 4},
               "spo": {"subject": "…", "relation": "correlates", "object": "…"}}]},
  "uncertainty": {"items": [{"kind": "failed_assertion", "detail": "L22 …：引文在 p3 查无"}],
                  "unreported": []},
  "artifacts": ["nanopubs.json", "nanopubs.trig.txt", "report.txt", "result.json", "verification.txt"]
}
```

运行状态按平台四态，`legacy_status` 保留旧叫法：

| state | 含义 | 退出码 |
|---|---|---:|
| `success` | 全部断言行 PASS，逐条生成 TriG | 0 |
| `partial` | 有 FAIL 条目，只给 PASS 生成 TriG | 0 |
| `undetermined` | note 无可解析行、材料不可读、PDF 无文本层；`main_result` 为空并写原因 | 2 |
| `refused` | 明确不适用（例如整篇无可核对文本），当前由 `undetermined` 承载 | — |

### 3.4 异常处理与人工接管

| 情况 | 工具行为 | 人工接管 |
|---|---|---|
| note 没有标准行 | `undetermined`，退出 2，仍写 `result.json` | 按 `- 结论【pN】"引文"` 改 note |
| PDF 无文本层 / 缺 pymupdf 与 pdftotext | `undetermined` | 先 OCR，或用 `--text-file` 提供分页文本 |
| 引文查无 / 页码越界 | 该条 `FAIL`，不生成 TriG；整体 `partial`，退出 0 | 回原文核对页码与引文后重跑 |
| paper-only 长句无法安全拆 | 证据仍可通过；保留完整原句并写 `atomicity_review` / `human_takeover` | 按原文原子子句手工改 note，不补写原文没有的内容 |
| TriG 结构校验失败 | 该条降级 `FAIL` | 看 `verification.txt` 的结构错误 |
| 断言与证据冲突 | 判 `FAIL`，`reason` 写"引文在 pN 查无" | 修引文或改断言，不要绕开 |

## 四、调用方式

```bash
python scripts/nanopub.py --case /input/case.json -o /app/output     # 平台案例（推荐）
python scripts/nanopub.py note.md --pdf 论文.pdf --input-id case01 -o out/
python scripts/nanopub.py --pdf 论文.pdf -o out/                     # 只有论文，自动抽原句
python scripts/nanopub.py note.md --text-file pages.txt -o out/      # 无 PDF 时
python selftest.py                                                   # 自检，不需要 PDF
```

最小调用示例（**示意，合成数据，不是正式测评结果**，见 `examples/demo/`）：

```
输入：examples/demo/pages.txt（4 页合成文本）+ examples/demo/note.md（20 条断言行）
命令：python scripts/nanopub.py examples/demo/note.md \
        --text-file examples/demo/pages.txt -o out/demo
示意：条目 20，PASS 17，FAIL 3（三条故意写了原文没有的内容）
      paper_uri = urn:sha256:8d4f98a3…（无 DOI 时的内容哈希）
      输出 nanopubs.json / nanopubs.trig.txt / verification.txt / report.txt / result.json
```

`examples/demo/` 里存着这次运行的产物，20 条断言正好可当"断言样例集"看接口与字段。

## 五、字段与规则

- **断言粒度**：一条断言行只放一个可判断真假的主张。paper-only 在分号/独立子句处按原文拆分（`split-clause`），共享主语复合谓词拆两条并补回主语（`split-shared-subject`，补主语只在共享主语明确出现于原句时发生）；单一干净子句标 `single-atomic`，不再误标复核。从属片段或拆不开的复合谓词保留整句、`reviewRequired=true` 并写入 `uncertainty`。quote 是原文证据、`sourceSentence` 保留完整父句，证据与父句各有原抽取文本偏移。
- **关系受控词表**：`increases / decreases / causes / correlates / claims / is`，外加显式 `{S|P|O}` 时的自由关系名。取值依据与判定顺序见 `references/relation_vocabulary.md`。
- **SPO fail-closed + 可确定反转**：否定、比较、条件、情态、并列多谓词和相关/因果混合结构不猜方向，退为 `relation=claims`、空主体，`relationSource=fallback-*`，TriG 与 JSON 同时写 `reviewRequired/extractionWarnings`。被动句例外：`X is increased/reduced by Y` 且 Y 为明确实体时反转为 `Y increases/decreases X`（`relationSource=passive-reversed`）；`by 50%`、`by annealing` 等数量/方法仍 `fallback-passive`。英文 `associated with / correlated with / related to` 只产生 `correlates`，绝不升级为 `causes`。
- **限定条件**：「A 随 B 升高而下降」里的「随 B 升高」记入 `npx:condition`，不塞进主体；带 `if/unless/如果` 等完整条件句则保守降级，不擅自抽取条件因果。
- **报道动词**：「相场模拟表明 X 导致 Y」的主体是 X，「相场模拟」记入 `npx:reportedBy`；剥掉报道动词后没有可拆命题时退回 `claims`，避免把研究方法和研究对象混为一谈。
- **弱句法而非语义模型**：拆子句时的“谓词前文本”检查只防共享主语片段，不断言该文本必然是名词性实体，也不据此给语义置信度。所有推断 SPO 仍需人工复核。
- **置信度**：`npx:confidence` 是**证据字符串匹配结果**不是语义概率——`exact-substring` 命中记 1.00，查无记 0.00；`reviewRequired` 是独立规则审计标记。规范化空白、弯引号、破折号或连字后命中时，也会恢复原抽取文本的 `charStart/charEnd`，不再用 -1 冒充有效偏移。

## 六、已知限制（照实说）

1. **字符串级核对，不判断语义蕴含**：引文在原文里出现，不等于断言忠实于原文；夸大、以偏概全需要人看。工具会把这一点写进 `uncertainty`。
2. **不做签名**：真nanopublication 发布时需要 RSA/ECDSA 签名与 trusty URI，本工具产出的是**未签名草稿** + 结构完整的四图 TriG，签名请用 `nanopub` 官方客户端补。
3. **关系是启发式且有意识保守**：没有显式 `{S|P|O}` 时按关键词与句法模板判定；`fallback-*` 表示否定/比较/条件等高风险结构已放弃方向性拆解，而不是断言为假；确定可反转的被动句则给 `passive-reversed`。证据 PASS 与 SPO 可发布性是两件事，后者需看复核标记。
4. **paper-only 模式仍是兜底**：独立子句与共享主语复合谓词拆分覆盖分号/并列模板；其他动词结构可能不识别，保留整句并标 `unsplit`。未拆不等于原句不原子，已拆也不等于语义经过证明。
5. **PDF 文本层依赖**：无 pymupdf 时用 `pdftotext` 兜底，两者都没有就如实报 `undetermined`。

## 七、文件结构

```
SKILL.md                        本文件
scripts/nanopub.py              主脚本：解析 → 核对 → 拆三元组 → 建四图 → 写信封
selftest.py                     自检（合成文本，不需要 PDF）
requirements.txt                可选依赖
environment/resources.yaml      资源清单与依赖声明
references/field_dictionary.md  字段字典（每个字段的含义、取值、来源）
references/relation_vocabulary.md 关系受控词表与判定顺序
examples/demo/                  合成示例：输入 note.md / pages.txt 与示意输出
tests/test-log.md               实际自检与端到端验证记录
tests/case-paper-only/          可复现无 note 案例：case/pages 及实际输出
```

## 八、依赖

`python scripts/nanopub.py` 核心只用标准库。PDF 文本需要 `pymupdf`（`pip install pymupdf`）或系统 `pdftotext`；两者都没有时只能用 `--text-file`。TriG 的第三方校验可选 `rdflib`。
