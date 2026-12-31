#!/usr/bin/env bash
# ============================================================================
# 首轮深度沟通金路径验收（兼容入口 · 现行 Django 栈）
#
# 旧 FastAPI 栈的首轮沟通版本已随旧栈冻结在 tag v0.1.0-fastapiadmin-maintenance；
# 现行 Django 栈对应「首轮深度沟通 5 节点链路」：scripts/verify_firstcall_chain_flow.sh。
# 本脚本直接转发。
# ============================================================================
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/verify_firstcall_chain_flow.sh" "$@"
