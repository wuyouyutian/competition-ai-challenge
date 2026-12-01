# 关系受控词表

`spo.relation` 的取值只有六种（或显式标注时用自由关系名）。词表窄是刻意的：可枚举才能被下游程序稳定消费，也才能让"关系类型错误"这类问题被检出。

## 一、取值

| 关系 | 含义 | TriG 里的形式 | 典型原句 |
|---|---|---|---|
| `increases` | 主体使客体增加/提高/增强/改善 | `npx:relation npx:increases` | "Zn addition increases the corrosion resistance" |
| `decreases` | 主体使客体减少/降低/抑制 | `npx:relation npx:decreases` | "The (012) preferred orientation lowers impurity adsorption" |
| `causes` | 因果 | `npx:relation npx:causes` | "晶粒竞争导致取向转变" |
| `correlates` | 相关/关联/对应，不含因果方向 | `npx:relation npx:correlates` | "提纯效率的提升与 (012) 择优取向有关" |
| `claims` | 兜底：原文有主张但拆不出三元组 | `npx:relation npx:claims` | 整段结论句 |
| `is` | 系表结构（是/为/属于） | `npx:relation npx:is` | "区熔实验的原料是市售 5N 碲" |

显式写法 `{钨基体|hasProperty|高熔点}` 时关系名原样使用（`npx:hasProperty`），`relationSource=explicit`。

## 二、判定顺序与 fail-closed

`derive_spo()` 依次尝试，命中即返回：

1. **显式标注**：行首 `{S|P|O}` → `relationSource=explicit`。显式只豁免启发式拆解，不豁免证据引文核对。
2. **高风险结构拦截**：否定 → `fallback-negated`；比较/条件/情态 → `fallback-comparative / fallback-conditional / fallback-modal`。这里表示“不能安全给方向”，**不表示原命题为假**。被动句单独处理：`X is/was increased/reduced/... by Y` 且 Y 为明确实体（非 `by 50%`、非 `by annealing` 这类数量/方法）时反转为主动三元组 `Y increases/decreases X`，`relationSource=passive-reversed`；无 `by` 或 `by` 后是数量/方法时仍 `fallback-passive`。
3. **报道动词剥离**：「X 表明/显示/证明/指出/发现/报告 Y」先把 X 记入 `reportedBy`，再对 Y 判关系；`It was reported that Y` 等无明确报道者结构不伪造报道者。若 Y 没有可拆命题，退为 `fallback-report-content`，避免把报道者当科学主体。
4. **切从属小句**：「，因为/由于/从而/因此/所以」之后的解释不参与关系判定，避免把解释句的谓词当主谓词。
5. **并列与混合拦截**：连接词两侧出现多个方向谓词 → `fallback-compound`；相关与方向/因果谓词并列混合 → `fallback-mixed-relations`。不以“最后一个词”掩盖多个主张。
6. **相关结构**：「A 与 B 有关/相关/关联/对应」以及 `A is associated/correlated with B`、`A is related to B`、`correlation/association between A and B` → `correlates`，`relationSource=correlate`。相关关系不含因果方向。
7. **关键词取最靠后的一个**：仅在没有上述歧义时生效。中文常把主谓倒装，「A 随 B 升高而下降」真正的谓词是「下降」，所以比较所有关系词的位置，`relationSource=keyword`。
8. **不及物**：谓词在句尾、客体原文没写（"…而下降"）→ 客体留空，`relationSource=keyword-intransitive`，TriG 写 `npx:relationNote "object-not-stated"`。
9. **系表**：「A 是/为 B」→ `is`，`relationSource=copula`。
10. **兜底**：都不中 → `claims`，主体留空、客体保留完整原句，`relationSource=fallback`。

所有 `fallback*` 均写 `reviewRequired=true` 和机器可读的 `extractionWarnings`，在信封中产生 `spo_review`。这是独立的规则审计标记，不是语义概率。主体文本不强制做“名词性实体”硬分类；paper-only 的谓词前文本检查仅是防共享主语误拆的弱校验。

条件与主体分离：「随…而」结构里的「随 X 升高」写入 `spo.condition`（TriG 里是 `npx:condition`），不塞进主体；完整 `if/unless/如果` 条件句则按第 2 条保守降级。

共享主语复合谓词（`X verb1 obj1 and/并 verb2 obj2`）在 paper-only 的句子层（`_atomic_units`）先拆成两条、补回共享主语，再各自走 `derive_spo`；只有 note.md 显式给出一条复合 claim 时，`derive_spo` 才按第 5 条 `fallback-compound` 保守保留。补主语只发生在共享主语明确出现于原句左侧时，不凭空造主语。

## 三、关键词表

| 关系 | 中文 | 英文 |
|---|---|---|
| `decreases` | 降低、下降、减少、减弱、抑制 | decrease(s/d)、reduce(s/d)、lower(s/ed)、inhibit(s/ed)、suppress(es/ed) |
| `increases` | 提高、升高、增加、提升、增强、改善 | increase(s/d)、enhance(s/d)、improve(s/d)、raise(s/d) |
| `causes` | 导致、引起、造成、使得 | cause(s/d)、lead to、result(s/ed) in |
| `correlates` | 有关、相关、关联、对应 | correlat\*、associat\* |
| `claims` | 表明、证明、说明、认为、提出、显示 | show(s/ed)、demonstrat\*、suggest\*、indicat\*、reveal\*、report\* |

`decreases` 与 `increases` 在无并列歧义的条件句「随…升高而下降」中，由"最靠后"规则决定；若由 and/而/并且等连接两个独立方向谓词，则优先 `fallback-compound`，不选边。

## 四、什么不算合格的关系

- 关系词在句中但主体或客体为空，且不属于第 6 条（不及物）→ 应改写成显式 `{S|P|O}`。
- `fallback*` 条目：可能是高风险语法，也可能只是没有命中模板；都需要人复核。fallback 的 `claims` 不是对原句真假的判断。
- 方向错误：规则已挡住常见否定/被动/并列反转，但不能覆盖所有语言现象。`verification.txt` 与 `confidence` 只保证引文字符串存在；关系方向仍需人工确认，这是本工具的已知边界之一。
- 负例：`X does not increase Y` 不得输出 `increases`；`Y is increased by X` 应反转为 `X increases Y`，不得输出 `Y increases X`；`Y is increased by 50%` 或 `by annealing` 不得反转为 `50%/annealing increases Y`（仍 `fallback-passive`）；`X is associated with Y` 只能输出 `correlates`；`X causes more Y than Z`、`if X increases, Y decreases` 均不得猜成无条件方向三元组。

## 五、扩展方式

需要新增关系（例如 `inhibits` 单独成项）时，改两处：`RELATION_RULES` 加词表项，本文件加一行说明。不要绕过词表在 TriG 里直接造新谓词，否则下游按词表过滤时会漏。
