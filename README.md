# 玻尔 AI 产品挑战赛（郑大分站赛）· 10 个赛题 Skill 作品集

本仓库收录本次参赛 10 个赛题的 Skill 作品。**每个赛题一个子目录**，目录内为该赛题可直接加载运行的 Skill 本体（`SKILL.md` + 脚本 + 资源 + 示例 + 测试）。

| # | 赛题 | 目录 | Skill 名称 |
|---|---|---|---|
| 1 | 阅读01 文献文档解析 | [`01-reading-01-document-parser`](01-reading-01-document-parser) | material-paper-parser |
| 2 | 阅读03 文献翻译 | [`02-reading-03-literature-translation`](02-reading-03-literature-translation) | literature-translation |
| 3 | 阅读10 文献总结与结构化笔记 | [`03-reading-10-structured-notes`](03-reading-10-structured-notes) | material-note-builder |
| 4 | 阅读14 Nanopublication | [`04-reading-14-nanopublication`](04-reading-14-nanopublication) | nanopub-builder |
| 5 | 阅读15 文献知识图谱构建 | [`05-reading-15-knowledge-graph`](05-reading-15-knowledge-graph) | literature-knowledge-graph |
| 6 | 写作02 学术语言润色 | [`06-writing-02-academic-language-polish`](06-writing-02-academic-language-polish) | academic-language-polish |
| 7 | 写作04 参考文献与引用管理 | [`07-writing-04-reference-auditor`](07-writing-04-reference-auditor) | reference-auditor |
| 8 | 写作08 引言与相关工作写作 | [`08-writing-08-intro-related-work`](08-writing-08-intro-related-work) | intro-related-work-writing |
| 9 | 写作09 方法与实验章节写作 | [`09-writing-09-methods-extractor`](09-writing-09-methods-extractor) | methods-extractor |
| 10 | 写作13 LaTeX 写作与编译 | [`10-writing-13-latex`](10-writing-13-latex) | latex-writing-compilation |

## 使用方式

每个子目录都是一个独立的 Skill 包，可直接安装到技能目录：

```bash
cd 10-writing-13-latex
cat SKILL.md            # 用途、适用条件、调用方式、输入输出、异常处理
bash tests/run_test.sh  # 回归自检（各赛题具体命令见其 README）
```

依赖以 Python 3.9+ 标准库为主，第三方依赖在子目录 `requirements.txt` / `environment/resources.yaml` 中声明。

## 说明

- 本仓库只存放 Skill 本体与必要资源，**不含平台正式测试案例的答案，也不含正式测评结果**。
- 各子目录的示例输出均明确标注为「示例」，不代表官方案例结果。
- 平台固定案例由组织方提供并在评测环境运行。
