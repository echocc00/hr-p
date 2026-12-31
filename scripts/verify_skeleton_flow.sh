#!/usr/bin/env bash
# ============================================================================
# 骨架金路径验收（兼容入口 · 现行 Django 栈）
#
# 旧 FastAPI 栈版本（Task 7 · 裁决 E）已随旧栈冻结在 tag
# v0.1.0-fastapiadmin-maintenance；现行 Django 栈的骨架验收由
# scripts/verify_django_skeleton_flow.sh 实现，本脚本直接转发。
# ============================================================================
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/verify_django_skeleton_flow.sh" "$@"
