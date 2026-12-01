#!/usr/bin/env python3
"""连续两次运行必须得到同一结论，且编译状态一致（防止残留产物把第二次打挂）。

注意：有 TeX 引擎时两次都应是 success；没有引擎时两次都应是 partial
（ENGINE_NOT_FOUND 是环境事实，不是工具缺陷）。所以这里断言的是
「两次相同」以及「不得比无引擎基线更差」，而不是硬写 success——
硬写 success 会让这条测试在没有 TeX 的机器上必然失败。
"""
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
a = json.loads((root / "out1/result.json").read_text(encoding="utf-8"))
b = json.loads((root / "out2/result.json").read_text(encoding="utf-8"))

sa, sb = a["run_status"]["state"], b["run_status"]["state"]
assert sa == sb, f"两次运行结论不一致：{sa} vs {sb}"
assert sa in {"success", "partial"}, f"状态异常：{sa}"

comp_a = a.get("main_result", {}).get("compile", {}).get("state")
comp_b = b.get("main_result", {}).get("compile", {}).get("state")
assert comp_a == comp_b, f"两次编译状态不一致：{comp_a} vs {comp_b}"

if comp_a == "ENGINE_NOT_FOUND":
    # 没有引擎：不能凭空出现 PDF，也不能声称 success
    assert sa == "partial", f"无引擎却报 {sa}"
    assert a["main_result"].get("pdf_path") is None, "无引擎却写入了 pdf_path"
    note = "（本机无 TeX 引擎，两次均为 partial，符合预期）"
else:
    assert sa == "success", f"有引擎但状态为 {sa}"

# 产物文件集合也应一致，避免第二次被前一轮残留污染
files_a = sorted(p.name for p in (root / "out1").iterdir() if p.is_file())
files_b = sorted(p.name for p in (root / "out2").iterdir() if p.is_file())
assert files_a == files_b, f"两次产物不一致：{files_a} vs {files_b}"

print(f"重复运行：两次都为 {sa}，编译状态一致 {comp_a}，产物 {len(files_a)} 个相同 {note if comp_a == 'ENGINE_NOT_FOUND' else ''}")
