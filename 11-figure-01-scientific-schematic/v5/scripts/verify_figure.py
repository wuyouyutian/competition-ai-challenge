#!/usr/bin/env python3
"""兼容入口：验证逻辑已拆到 independent_verify.py。

本模块不导入 parse_material/build_svg/layout_plan/scene，避免生成器自己验自己。
"""
from __future__ import annotations

import sys

from independent_verify import Checks, render_report, verify  # noqa: F401


def main() -> int:
    from independent_verify import main as independent_main
    return independent_main()


if __name__ == "__main__":
    sys.exit(main())
