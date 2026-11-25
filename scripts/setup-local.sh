#!/usr/bin/env bash
# ============================================================================
# hr-p 本地环境一键准备
#
#   bash scripts/setup-local.sh
#
# 做的事：
#   1. 检查 Docker / Docker Compose（docker CLI 可能不在默认 PATH，自动补 PATH）
#   2. 检查 uv + Python 3.12、Node + corepack + pnpm 9.15.3
#   3. 从模板生成带真实密钥的本地环境文件（docker/.env.development、
#      backend/env/.env.dev），并建立 docker/.env 软链供 compose 插值
#   4. 打印下一步命令
#
# 约束：
#   G1 不出现宿主绝对路径：项目根由脚本自身位置推导，HOME 用 $HOME
#   G4 不依赖 macOS 特性（keychain / launchd / homebrew），密钥只走 env 文件
# ============================================================================
set -euo pipefail

# 项目根目录：由脚本自身位置推导，不写死绝对路径
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

BLUE='\033[0;34m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { printf "${BLUE}[hr-p]${NC} %s\n" "$*"; }
ok()    { printf "${GREEN}[ok]${NC} %s\n" "$*"; }
warn()  { printf "${YELLOW}[warn]${NC} %s\n" "$*"; }
fail()  { printf "${RED}[fail]${NC} %s\n" "$*"; }

# ---------------------------------------------------------------------------
# 1. Docker
# ---------------------------------------------------------------------------
setup_docker() {
  if command -v docker >/dev/null 2>&1; then
    ok "docker: $(docker --version)"
  else
    # Docker Desktop 的 CLI 默认装在 ~/.docker/bin，不在 PATH 里
    local docker_bin="$HOME/.docker/bin/docker"
    if [ -x "$docker_bin" ]; then
      export PATH="$HOME/.docker/bin:$PATH"
      ok "docker: 已在 $HOME/.docker/bin 找到，已加入本次会话的 PATH"
      warn "请把下面一行写进 ~/.zshrc（Docker Desktop 安装后 CLI 不在默认 PATH）："
      echo '    export PATH="$HOME/.docker/bin:$PATH"'
    else
      fail "未找到 docker CLI。请先安装并启动 Docker Desktop（含 compose v2）。"
      return 1
    fi
  fi

  if docker compose version >/dev/null 2>&1; then
    ok "docker compose: $(docker compose version)"
  else
    fail "未找到 docker compose v2（需要 >= v2.20）。"
    return 1
  fi

  if ! docker info >/dev/null 2>&1; then
    fail "Docker daemon 未就绪。请启动 Docker Desktop 后重跑本脚本。"
    return 1
  fi
  ok "Docker daemon 就绪"
}

# ---------------------------------------------------------------------------
# 2. Python / Node 工具链
# ---------------------------------------------------------------------------
setup_python() {
  if ! command -v uv >/dev/null 2>&1; then
    warn "未找到 uv。安装命令（不改动系统 Python）："
    echo '    curl -LsSf https://astral.sh/uv/install.sh | sh'
    warn "装完重跑本脚本即可。"
  else
    ok "uv: $(uv --version)"
    if uv python list 2>/dev/null | grep -q 'cpython-3\.12'; then
      ok "Python 3.12: $(uv python list 2>/dev/null | grep 'cpython-3\.12' | head -1 | awk '{print $1}')"
    else
      warn "未找到 uv 管理的 Python 3.12，请执行： uv python install 3.12"
    fi
  fi
}

setup_node() {
  if ! command -v node >/dev/null 2>&1; then
    warn "未找到 node（需要 >= 20.19）。"
    return 0
  fi
  ok "node: $(node --version)"

  if ! command -v pnpm >/dev/null 2>&1; then
    warn "未找到 pnpm。请执行： corepack enable && corepack prepare pnpm@9.15.3 --activate"
    warn "（若 corepack 也不在 PATH，node 的 bin 目录里通常有 corepack，可自行软链到 PATH）"
  else
    local pnpm_ver
    pnpm_ver="$(pnpm --version)"
    if [ "$pnpm_ver" = "9.15.3" ]; then
      ok "pnpm: $pnpm_ver"
    else
      warn "pnpm 版本为 $pnpm_ver，项目锁定 9.15.3。请执行： corepack prepare pnpm@9.15.3 --activate"
    fi
  fi
}

# ---------------------------------------------------------------------------
# 3. 环境文件（真实密钥）
# ---------------------------------------------------------------------------
# 生成一个密钥；优先用 openssl，没有就用 python/uv 的随机数
gen_secret() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 32
  elif command -v python3 >/dev/null 2>&1; then
    python3 -c 'import secrets; print(secrets.token_hex(32))'
  else
    fail "既没有 openssl 也没有 python3，无法生成 SECRET_KEY"
    return 1
  fi
}

# 从模板生成真实环境文件；已存在则不覆盖（避免把真实密钥换掉）
make_env_file() {
  local template="$1" target="$2" label="$3"
  if [ -f "$target" ]; then
    ok "$label 已存在，保留原值：$target"
    return 0
  fi
  if [ ! -f "$template" ]; then
    fail "模板缺失：$template"
    return 1
  fi
  local secret
  secret="$(gen_secret)"
  # 把模板里的占位符换成真实密钥
  sed "s|^SECRET_KEY=.*|SECRET_KEY=${secret}|" "$template" > "$target"
  chmod 600 "$target"
  ok "$label 已生成（SECRET_KEY 为真实值，文件权限 600）：$target"
}

setup_env_files() {
  make_env_file "docker/.env.development.example" "docker/.env.development" "compose 环境变量"
  make_env_file "backend/env/.env.dev.example" "backend/env/.env.dev" "本机后端环境变量"

  # compose 用 docker/.env 做 ${VAR} 插值；软链保证与 .env.development 同一份事实源
  if [ ! -e "docker/.env" ]; then
    ln -s ".env.development" "docker/.env"
    ok "已建立软链 docker/.env -> .env.development（compose 插值用）"
  else
    ok "docker/.env 已存在，跳过软链"
  fi
}

# ---------------------------------------------------------------------------
main() {
  info "项目根目录：$PROJECT_ROOT"
  echo
  setup_docker
  echo
  setup_python
  echo
  setup_node
  echo
  setup_env_files
  echo
  info "下一步："
  echo "  1) 安装依赖"
  echo "       cd backend && uv sync --extra postgres && cd .."
  echo "       cd frontend/web && pnpm install && cd ../.."
  echo "  2) 起栈（首次会构建镜像，耗时较长）"
  echo "       docker compose -f docker/docker-compose.dev.yaml up -d"
  echo "       docker compose -f docker/docker-compose.dev.yaml ps"
  echo "  3) 本机直跑后端（可选，与栈二选一）"
  echo "       cd backend && uv run main.py run --env=dev"
}

main "$@"
