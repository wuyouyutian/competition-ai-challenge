# 第二轮实测记录

记录日期：2026-11-29。以下均为本机实际执行结果；示例输入是包内合成材料，不是平台正式案例。

## 回归与压力测试

```bash
python3 -m py_compile scripts/md_to_latex.py scripts/case_runner.py \
  tests/check_template.py tests/check_stress.py
bash tests/run_test.sh
```

实际输出要点：

- 基础转换与静态检查：`0 FAIL / 0 WARN`，编译 `SUCCESS`。
- 案例入口：`case_id=selftest-case`，状态 `success`，5 个契约字段均回填。
- 旧版 `make_result.py` 接口：按输入如实生成 `partial`，未编造 `case_id`。
- 同一工作目录连续运行两次：两次均 `success`，编译状态一致。
- 压力用例：跨行公式、原生公式环境、`verbatim`、`lstlisting`、缺图占位、引用、表格列对齐、链接标签转义及脚注配对全部通过，状态 `success`。
- 模板分支：`amsmath/hyperref/listings` 按需补全，脚注配对及 `main.warnings.json` 写出均通过。

## 真实 PDF 编译

```bash
python3 scripts/case_runner.py \
  --case examples/case.json --out /tmp/w13-r2-verify --work /tmp/w13-r2-work
```

本机引擎为 `XeTeX 3.141592653-2.6-0.999995 (TeX Live 2023/Debian)`。实际结果：

| 检查项 | 实测值 |
|---|---|
| `run_status.state` / 编译状态 | `success` / `SUCCESS` |
| 新生成 PDF | 1 页，44,136 字节 |
| PDF SHA-256 | `27cb0c25ceb26eb52d8c12712436bc3f9042227ed64b90246485ccc584097799` |
| `pdftotext` 提取文本中的 `?` | 0 个 |

PDF 的哈希只用于复核这一次运行；正文或引擎变化后哈希会变化。PDF 是运行时产物，不随 Skill 资源包提交。

## 仍有限制

- 复杂跨页表格、嵌套列表与自定义宏仍需人工调整。
- 缺图与缺脚注定义只生成明确占位，不代表原内容已经补齐。
- 静态检查与 PDF 文本检查不能替代版式目检。

---

# 第三轮实测记录

记录日期：2026-12-01。本轮针对题面四个关注点里最弱的两项改造：**编译得通（报错定位）** 与 **复现得了**。

## 改了什么地方

| 位置 | 改动 | 为什么 |
|---|---|---|
| `scripts/compile.py` | 编译参数 `-interaction=nonstopmode -halt-on-error` → `-interaction=nonstopmode -file-line-error` | `-halt-on-error` 让引擎**停在第一条错误**上，作者只看得到症状：新增 `diagnose.py` 把全部错误连同行号提出来，按根因归并 |
| `scripts/compile.py` | `find_engine()` 返回**完整路径**（原返回命令名） | 编译时 cwd 切到 `.tex` 目录，只留命令名会找不到自己；顺带支持 `.bat/.cmd` 经 `COMSPEC` 转一手 |
| `scripts/compile.py` | 失败时不再贴 `out[-2500:]` | 那是输出尾巴，通常只剩最后一行，对定位没帮助 |
| `scripts/compile.py` | `SUCCESS` 判据增加"日志无 `!` 错误" | 去掉 `-halt-on-error` 后 nonstopmode 可能产出残缺 PDF，"有 PDF"不能等于成功 |
| `scripts/diagnose.py`（新增） | 日志分诊 + 根因归并 + 复现记录 | 题面原话："报错能否定位到具体文件、行号与根因，而不是停在第一条错误信息上" |
| `scripts/lint_tex.py` | 新增表格列数 vs `&` 数、公式编号缺 label、宏包顺序/冲突（ctex+inputenc、hyperref 位置） | 对应"改得对：表格数值与列宽、交叉引用、版式与模板必填项" |
| `scripts/case_runner.py` | 产物、`main_result`、`evidence`、`uncertainty` 接入两份新报告 | 让诊断与复现记录成为可核验证据，而不只是日志附件 |
| `tests/check_engine.py`（新增） | 假引擎驱动 失败/成功/部分成功 三条分支 | 本机没有 TeX，否则这三条路径永远测不到 |
| `tests/check_lint.py`（新增） | 静态检查负例 | 新加的检查项必须证明"真有问题时能报出来、正常文本不误报" |
| `tests/check_repeat.py`、`check_stress.py` | 去掉硬编码 `state == "success"` | 无引擎机器上必然失败；改为"两次一致 + 无引擎时必须是 partial 且不得有 pdf_path" |

## 实测结果

```bash
bash tests/run_test.sh
```

| 环节 | 结果 |
|---|---|
| 转换 + 静态检查 + 编译 + 预览 | `0 FAIL / 0 WARN`，编译 `ENGINE_NOT_FOUND`（本机无 TeX） |
| 案例入口 | `case_id=selftest-case`，`partial`，5 个契约字段回填、缺 1（`pdf_path`） |
| 重复运行 | 两次均 `partial`，编译状态一致，产物 10 个完全相同 |
| 压力用例 | 公式/代码块/缺图占位/引用/表格对齐全部通过 |
| 模板分支 | amsmath/hyperref/listings 按需补全、脚注配对、warnings.json 通过 |
| **编译分支（假引擎）** | **14/14**：失败→`FAILED`、有 PDF 但引用未解析→`PARTIAL`、干净日志→`SUCCESS` |
| **静态检查负例** | **7/7**：表格列数 FAIL、公式缺 label WARN、ctex+inputenc FAIL、hyperref 顺序 WARN、行号准确 |

## 诊断效果（用 `tests/logs/` 里的日志样本）

`tests/logs/filelineerror_log.txt`：6 条错误（`\toprule`、`\midrule`、`\bottomrule`、`\multirow`、
`tabularx` 环境、`Fatal error`），归并成 **4 个根因**：

| 根因 | 条数 | 位置 | 修复 |
|---|---:|---|---|
| 缺少宏包 `booktabs`：`\toprule`、`\midrule`、`\bottomrule` | 3 | main.tex:42、47、52 | `\usepackage{booktabs}` |
| 缺少宏包 `multirow`：`\multirow` | 1 | main.tex:60 | `\usepackage{multirow}` |
| 缺少宏包 `tabularx`：环境 `tabularx` | 1 | main.tex:71 | `\usepackage{tabularx}` |
| 未识别 | 1 | main.tex:96 | 人工判断（`Fatal error` 属派生） |

报告里会直接写"其中 5 条错误可由补上对应宏包一次性消除，不需要逐条改代码"。

`tests/logs/broken_log.txt`（无 `file-line-error` 前缀的旧式日志）：6 条错误 → 5 真 + 1 派生，
文件名通过日志的括号栈还原成 `main.tex`，行号从 `l.NN` 取；缺字体、数学模式错位、
缺图片各自给不同修复建议。

## 本轮边界

- 命令→宏包映射表只覆盖常用命令（约 70 条）；不在表内的报"核对拼写"，不猜宏包。
- `-file-line-error` 下个别包内的报错行号指向被 `\input` 的文件，报告按日志原样给出文件名，不做归并猜测。
- 派生判定是启发式：只贴半段日志时可能把真错误标成派生，所以两份清单（根因表 + 逐条表）都保留。
- 宏包版本取自日志 `Package:` 行；没有 `\listfiles` 时只记日志出现过的，其余不补。
- 本机仍无 TeX，`SUCCESS` 分支靠假引擎验证；真实 PDF 生成需在有引擎的机器上跑（第二轮记录里有 TeX Live 2023 的实测）。
