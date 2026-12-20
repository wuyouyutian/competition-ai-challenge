#!/usr/bin/env python3
"""Minimal example svg2png helper used by the local synthetic check."""
import subprocess
import sys


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: svg2png.py <input.svg> <output.png>", file=sys.stderr)
        return 2
    src, dst = sys.argv[1], sys.argv[2]
    proc = subprocess.run(["convert", "-background", "white", "-density", "144", src, dst])
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
