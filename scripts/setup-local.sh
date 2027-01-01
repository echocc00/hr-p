#!/usr/bin/env bash
# ============================================================================
# hr-p 本地环境一键准备（现行 Django 栈）
#
#   bash scripts/setup-local.sh
#
# 做的事：
#   1. 检查 uv（缺失时给出安装命令并退出）
#   2. 检查 Python 3.14（uv 管理的运行时）
#   3. 在 django/ 下同步依赖（uv sync）
#   4. 应用迁移 + 写入本地演示种子（migrate / seed_demo，均幂等）
#   5. 打印下一步命令
#
# 说明：
#   - 不依赖 Docker / PostgreSQL / Node / pnpm：本地默认 SQLite；
#   - 不生成 django/.env：默认走 FakeLLMClient / FakeSearchProvider；
#     需要 .env 覆盖本地配置时可按 django/README.md「配置说明」把 .env.example
#     复制为 django/.env（模板只含空占位，切勿填真实密钥后提交），再接真实网关；
#   - 不写死任何绝对路径与口令（G1 / G10）。
#
# 旧 FastAPI 栈（backend/、frontend/、docker/）的环境准备脚本已随旧栈冻结，
# 可从 tag v0.1.0-fastapiadmin-maintenance 取回。
# ============================================================================
set -euo pipefail

# 项目根目录：由脚本自身位置推导，不写死绝对路径
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$PROJECT_ROOT/django"
cd "$PROJECT_ROOT"

BLUE='\033[0;34m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { printf "${BLUE}[hr-p]${NC} %s\n" "$*"; }
ok()    { printf "${GREEN}[ok]%s${NC} %s\n" "" "$*"; }
warn()  { printf "${YELLOW}[warn]${NC} %s\n" "$*"; }
fail()  { printf "${RED}[fail]${NC} %s\n" "$*" >&2; }

# ---------------------------------------------------------------------------
# 1. uv
# ---------------------------------------------------------------------------
setup_uv() {
  if ! command -v uv >/dev/null 2>&1; then
    fail "未找到 uv。安装命令（不改动系统 Python）："
    echo '    curl -LsSf https://astral.sh/uv/install.sh | sh' >&2
    fail "装完重跑本脚本即可。"
    exit 1
  fi
  ok "uv: $(uv --version)"
}

# ---------------------------------------------------------------------------
# 2. Python 3.14（django/pyproject.toml 要求 ==3.14.*）
# ---------------------------------------------------------------------------
setup_python() {
  local found
  found="$(cd "$DJANGO_DIR" && uv python list 2>/dev/null | grep 'cpython-3\.14\.' | head -1 || true)"
  if [ -n "$found" ]; then
    ok "Python 3.14: $(printf '%s' "$found" | awk '{print $1}')"
  else
    warn "未找到 uv 管理的 Python 3.14；uv sync 会按 django/pyproject.toml 自动解析/下载，"
    warn "如失败请执行： uv python install 3.14"
  fi
}

# ---------------------------------------------------------------------------
# 3. 依赖 / 迁移 / 种子
# ---------------------------------------------------------------------------
setup_django() {
  info "同步依赖（cd django && uv sync）…"
  ( cd "$DJANGO_DIR" && uv sync )
  ok "依赖已同步（django/.venv）"

  info "应用迁移（migrate）…"
  ( cd "$DJANGO_DIR" && uv run python manage.py migrate --noinput )
  ok "迁移已应用（本地默认 SQLite：django/db.sqlite3）"

  info "写入本地演示种子（seed_demo，幂等）…"
  ( cd "$DJANGO_DIR" && uv run python manage.py seed_demo )
  ok "演示种子已就绪"
}

# ---------------------------------------------------------------------------
main() {
  info "项目根目录：$PROJECT_ROOT"
  echo
  setup_uv
  setup_python
  echo
  setup_django
  echo
  info "下一步："
  echo "  1) 起本地开发栈"
  echo "       ./scripts/dev_stack.sh start"
  echo "     或： cd django && uv run python manage.py runserver 8000"
  echo "  2) 浏览器打开 http://127.0.0.1:8000/ ，用 demo_consultant / demo_lead / demo_admin 登录（本地演示密码见 django/README.md，可用 HRP_DEMO_PASSWORD 覆盖）"
  echo "  3) 跑验收"
  echo "       make test      # Django 全量测试（614 passed）"
  echo "       make verify    # 5 个隔离金路径验收脚本"
  echo "  4) 接真实 LLM / 搜索网关：按 django/README.md「配置说明」配置进程环境变量，或把 .env.example 复制为 django/.env 后按注释取消注释（模板只含空占位，切勿提交真实密钥）"
}

main "$@"
