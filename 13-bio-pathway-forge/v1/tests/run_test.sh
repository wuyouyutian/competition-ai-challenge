#!/bin/sh
set -e
cd "$(dirname "$0")/.."
PYTHONDONTWRITEBYTECODE=1 python tests/check.py
