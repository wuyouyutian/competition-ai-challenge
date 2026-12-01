# material-note-builder

从一篇 PDF 生成「每句话都能回溯到原文」的结构化笔记。

核心不是「会总结」，而是**「总结会不会编造」**。每条结论必须带页码与原文原话，
脚本逐条回原文核对，抓出三类问题：

1. **凭空写** —— 原文根本没有的结论；
2. **引文真、结论变** —— 引文一字不差，结论说的是另一件事甚至相反（最危险）；
3. **页码错 / 缺出处** —— 找不到来源的结论。

## 快速开始

```bash
pip install -r requirements.txt          # 唯一依赖 pymupdf
python selftest.py                       # 自检 28 项，不依赖外部文件

# 生成结构化笔记草稿（引文已抄好、页码已对齐，只差写结论）
python scripts/nb_quote.py 论文.pdf --draft notes.md

# 逐条回原文校验（核心）
python scripts/nb_verify.py notes.md 论文.pdf

# 出机器可读的结构化结果（五块：输入/主结果/证据/状态/不确定性）
python scripts/nb_verify.py notes.md 论文.pdf --result out.json
```

## 四个脚本

| 脚本 | 回答什么问题 |
|---|---|
| `nb_scaffold.py` | 按论文章节生成待填的笔记骨架 |
| `nb_quote.py` | 原文里哪些句子可以当引文（`--draft` 直接出草稿） |
| `nb_verify.py` | 这条引文真的在这一页吗（核心校验） |
| `nb_claims.py` | 结论和引文在说同一件事吗（一致性提示） |

## 平台运行入口（Harbor）

```
python scripts/nb_case_runner.py          # 读 /input/case.json → 写 /app/output/result.json
```

详细运行契约见 `environment/resources.yaml`。完整说明、实测效果、失败处理见 `SKILL.md`。

## 文件

- `SKILL.md` —— 完整技能说明（什么时候用/不要用、处理逻辑、失败与限制、常见问题）
- `MINIMAL_EXAMPLES.md` —— 最小调用示例（输入/命令/示意输出，均标明为示例）
- `selftest.py` —— 自检，造测试 PDF 跑完整链路，28 项
- `requirements.txt` —— 锁 `pymupdf==1.24.14`（单 wheel 零依赖，约 57 MB）
- `environment/resources.yaml` —— Harbor 运行契约入口
- `GITHUB_URL.txt` —— 本仓库公开链接（第一行 URL，第二行 SKILL.md 相对路径）

## 依赖

- Python 3.8+
- **唯一依赖：pymupdf**。不需要 OCR、不联网、不需要 API key、不需要任何大模型。

> 本工具只处理「有文本层」的 PDF；纯扫描件会如实报「无法校验」而不是硬猜。
> 与学科无关：只问「你写的结论能不能在标注那页找到原句」。
