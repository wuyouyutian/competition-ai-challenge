#!/usr/bin/env python3
"""连续两次运行必须都成功，且编译状态一致（防止残留产物把第二次打挂）。"""
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
a = json.loads((root / "out1/result.json").read_text(encoding="utf-8"))
b = json.loads((root / "out2/result.json").read_text(encoding="utf-8"))
assert a["run_status"]["state"] == b["run_status"]["state"] == "success", (a["run_status"], b["run_status"])
assert a.get("compile", {}).get("state") == b.get("compile", {}).get("state"), "两次编译状态不一致"
print("重复运行：两次都 success，编译状态一致")
