---
name: pptx-edit-versioning
description: 对已有 PPTX 做可回溯的逐页编辑：每次改动生成版本快照、逐页 sha diff、母版保护、回退与交付版标记；指令解析与改写全用规则，不调用模型。当用户要求"改一页 PPT 但不能动母版/要能回退/要逐页对比版本"时调用。
---

# PPTX 编辑与版本

## 用途
在已有 deck 上做受控编辑：只改声明页、母版三件套不动、每次改动可回退、交付版唯一。

## 输入
- 初始 `.pptx`（运行时生成或用户提供）
- 自然语言指令：`压缩第 3 页`、`方法压到 3 条`、`改成给评审看`、`插入一页`、`回退到 v2`
- 术语表 `terms.txt`

## 输出
- `versions/vN/deck.pptx` 与 `manifest.json`
- 逐页 diff（变更/未变/新增/删除 + 段落级文本差异）
- 四条版本判据的可读证据

## 规则
- 指令解析用正则与关键词，**不调用 LLM**，保证三次重复字节一致。
- 一次编辑只许改声明页；未声明页 sha 变化即 FAIL。
- `slideMasters/`、`slideLayouts/`、`theme/` 的 sha 编辑前后必须一致。
- 回退后整体 sha 必须等于 manifest 记录值。
- `manifest.delivery` 只能指向一个版本。
- 换受众走固定称谓映射，并逐项核对术语表；缺词即 FAIL。

## 调用
```bash
python scripts/parse_paper.py ...            # 或直接给 deck
python tests/e2e.py                          # 三份编辑场景
python tests/test_instruct.py                # 指令 + 术语 + 四条判据
```

## 已知限制
- 支持单页压缩/拆条/称谓替换/加页/回退，未做跨页重排；
- 术语检查对压缩/拆条标为 not_applicable（可能有意删词），仅换受众强制；
- 加页为复制现有页，未做新内容生成。
