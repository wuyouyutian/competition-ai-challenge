# SUBMISSION

## 好任务
第七题考的不是"再生成一份 PPT"，而是生成之后的编辑与迭代：改一页不能顺手改坏母版和后面的页；多轮修改后要能回到上一版，并明确哪一版是交付版。评分要逐页 diff 与版本记录，因此交付物是 Skill 文本包，pptx 在运行时生成。

## 好作品
- `version_store.py`：每次编辑存 `versions/vN/deck.pptx`，manifest 记整体 sha、逐页 `slideN.xml` sha、母版三件套 sha、操作指令、意图、声明页、`is_delivery`。
- `diff_pptx.py`：按逐页 sha 判变更/未变/新增/删除，变更页给段落级增删改；硬判据是"未声明页 sha 必须不变"。
- `verify_version.py`：四条判据独立输出证据——声明页与实际变更页、母版三件套 sha 前后值、回退期望 sha 与实际 sha、交付版版本号。
- `edits.py` + `instruct.py`：全规则编辑，不调模型；压缩取首个分句、拆分按标点拆条、换受众走固定称谓映射表（we show→结果显示、we→本项目、our→本项目的、我们→本项目）。
- 术语保全：`examples/terms.txt` 六个术语，换受众后逐项检查仍在页面上。

## 好效果（实测）
- 三份场景 5/5 通过：压缩第 3 页、方法拆 3 条、插第 9 页后回退。
- 每次编辑变更页与声明页一致，未声明变更 **0**；母版/版式/主题 sha 前后完全一致。
- 回退 v1 后整体 sha 与 manifest 记录一致（`d0a5e72fb7c46e6e…`）。
- 交付版唯一：`manifest.delivery=1`，其余版本 `is_delivery=false`。
- 插入第 9 页的 deck 经 LibreOffice 24.2 转 PDF 为 9 页，可正常打开。
