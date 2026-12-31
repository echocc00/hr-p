#!/usr/bin/env bash
# ============================================================================
# 本地开发栈一键起停（**仅本地开发用** · 现行 Django 栈）
#
# 起 1 个进程，凑成「能干活」的本地环境：
#   Django 开发服务器   uv run python manage.py runserver → 8000
#   （LLM 走 Django 本地配置：没有 django/.env 时默认内置 FakeLLMClient；存在 django/.env 时按其中配置，
#     可设 HRP_DISABLE_LOCAL_ENV=1 跳过 .env 自动加载）
#
# 用法：
#   ./scripts/dev_stack.sh start     # 缺则起（先 migrate + seed_demo），已在跑的跳过
#   ./scripts/dev_stack.sh status    # 打印 pid / 端口 / 健康
#   ./scripts/dev_stack.sh stop      # 只停本脚本起过的进程（按 pid 文件 + 命令行双重校验）
#   ./scripts/dev_stack.sh restart
#
# 约束（与仓库其它脚本一致）：
#   G1 零硬编码绝对路径（仓库根由脚本位置推导）
#   G2 POSIX 风格路径
#   G3 配置全外置（端口 / 日志目录都能用环境变量改）
#   G10 不写死任何 token / 口令 —— 演示口令来自 seed_demo（HRP_DEMO_PASSWORD 可覆盖）
#
# 旧 FastAPI 栈（backend/、frontend/、docker/）的开发栈脚本已随旧栈冻结，
# 可从 tag v0.1.0-fastapiadmin-maintenance 取回。
# ============================================================================
set -uo pipefail

# ---------------------------------------------------------------------------
# 仓库根与目录（G1：零硬编码绝对路径）
# ---------------------------------------------------------------------------
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$REPO_ROOT/django"

# ---------------------------------------------------------------------------
# 配置（G3：全外置）
# ---------------------------------------------------------------------------
PORT="${HRP_DEV_DJANGO_PORT:-8000}"
RUN_DIR="${HRP_DEV_RUN_DIR:-${TMPDIR:-/tmp}/hrp-dev-stack}"
LOG_DIR="${HRP_DEV_LOG_DIR:-$RUN_DIR/logs}"
PID_DIR="${HRP_DEV_PID_DIR:-$RUN_DIR/pids}"

GREEN=$'\033[0;32m'; YELLOW=$'\033[0;33m'; RED=$'\033[0;31m'; NC=$'\033[0m'

say()  { printf '%s\n' "$*"; }
ok()   { printf '  %s✓%s %s\n' "$GREEN" "$NC" "$*"; }
warn() { printf '  %s!%s %s\n' "$YELLOW" "$NC" "$*"; }
bad()  { printf '  %s✗%s %s\n' "$RED" "$NC" "$*"; }

# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

# 端口有没有人在听
port_busy() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$port" -sTCP:LISTEN -t >/dev/null 2>&1 && return 0
    return 1
  fi
  if command -v nc >/dev/null 2>&1; then
    nc -z 127.0.0.1 "$port" >/dev/null 2>&1 && return 0
    return 1
  fi
  return 1
}

# HTTP 探活
http_ok() {
  local url="$1"
  curl -s -o /dev/null -m 3 --fail "$url" >/dev/null 2>&1
}

# 记下的 pid 还活着吗
pid_alive() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" >/dev/null 2>&1
}

# 读 pid 文件
pid_of() {
  local name="$1" file="$PID_DIR/$1.pid"
  [ -f "$file" ] || return 1
  cat "$file" 2>/dev/null | tr -d '[:space:]'
}

# 进程还在、且命令行里还有我们认的标记 → 才算「是我们起的那个」
owned_alive() {
  local name="$1" marker="$2" pid cmd
  pid="$(pid_of "$name")" || return 1
  pid_alive "$pid" || return 1
  cmd="$(ps -p "$pid" -o command= 2>/dev/null)"
  case "$cmd" in
    *"$marker"*) return 0 ;;
    *) return 1 ;;
  esac
}

# ---------------------------------------------------------------------------
# 起进程
# ---------------------------------------------------------------------------

# 启一个后台常驻进程（**注意这里的写法**）
#
# ⚠️ **不能用 `( cmd & echo $! > pid )`**：bash 的**子 shell 会等自己的后台子进程结束**
#    才退出 → 常驻服务永远等不到 → 脚本挂死。
# ✅ 正确写法：`( cd dir && exec nohup cmd >log 2>&1 </dev/null ) & disown`
#    - `exec` 让子 shell **变成**目标进程 → `$!` 就是真正的服务 pid；
#    - `disown` 把 job 从任务表摘掉 → 脚本退出时不等它；
#    - `>/dev/null` + `</dev/null` → 子进程不持有调用方的管道 fd
#      （否则 `script | tail` 会一直等管道 EOF）。
spawn_bg() {
  local dir="$1" name="$2" log="$3"
  shift 3
  ( cd "$dir" && exec nohup "$@" > "$log" 2>&1 < /dev/null ) &
  local pid=$!
  echo "$pid" > "$PID_DIR/$name.pid"
  disown "$pid" 2>/dev/null || true
}

start_django() {
  mkdir -p "$LOG_DIR" "$PID_DIR"
  if owned_alive django "manage.py runserver"; then
    ok "Django 开发服务器已在跑（pid=$(pid_of django)，端口 ${PORT}）"
    return 0
  fi
  if port_busy "$PORT"; then
    local holder
    holder="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1 || true)"
    warn "端口 $PORT 已被别的进程占用（pid=${holder:-?}）→ 不起 Django（先处理占用，或 HRP_DEV_DJANGO_PORT 换端口）"
    return 1
  fi
  # 本地默认 SQLite：先应用迁移 + 幂等种子（日志落 LOG_DIR，不污染终端）
  if ! ( cd "$DJANGO_DIR" && uv run python manage.py migrate --noinput ) \
      > "$LOG_DIR/migrate.log" 2>&1; then
    bad "migrate 失败（看 $LOG_DIR/migrate.log）"
    return 1
  fi
  if ! ( cd "$DJANGO_DIR" && uv run python manage.py seed_demo ) \
      > "$LOG_DIR/seed.log" 2>&1; then
    bad "seed_demo 失败（看 $LOG_DIR/seed.log）"
    return 1
  fi
  spawn_bg "$DJANGO_DIR" django "$LOG_DIR/django.log" \
    uv run python manage.py runserver "127.0.0.1:${PORT}" --noreload
  ok "Django 开发服务器已起（端口 ${PORT}，日志 $LOG_DIR/django.log）"
}

# ---------------------------------------------------------------------------
# 等就绪
# ---------------------------------------------------------------------------

wait_for() {
  local label="$1" url="$2" tries="${3:-40}"
  local i=0
  while [ "$i" -lt "$tries" ]; do
    if http_ok "$url"; then
      ok "$label 就绪（${url}）"
      return 0
    fi
    i=$((i + 1))
    sleep 1
  done
  bad "$label 没就绪（${url}）—— 看 $LOG_DIR 下的日志"
  return 1
}

wait_all() {
  wait_for "Django 开发服务器" "http://127.0.0.1:${PORT}/login/" 60
}

# ---------------------------------------------------------------------------
# 停进程（只停本脚本起过的）
# ---------------------------------------------------------------------------

stop_one() {
  local name="$1" marker="$2" pid cmd
  pid="$(pid_of "$name")" || { warn "$name 没有 pid 文件（不是我起的）→ 跳过"; return 0; }
  if ! pid_alive "$pid"; then
    warn "$name 进程已不在（pid=${pid}）"
    rm -f "$PID_DIR/$name.pid"
    return 0
  fi
  cmd="$(ps -p "$pid" -o command= 2>/dev/null)"
  case "$cmd" in
    *"$marker"*)
      # uv run 可能再 fork 出 python 子进程：连同子进程一起收掉
      local child
      for child in $(pgrep -P "$pid" 2>/dev/null || true); do
        kill "$child" >/dev/null 2>&1 || true
      done
      kill "$pid" >/dev/null 2>&1
      sleep 1
      if pid_alive "$pid"; then kill -9 "$pid" >/dev/null 2>&1; fi
      ok "$name 已停（pid=${pid}）"
      ;;
    *)
      # pid 被系统回收后复用给了别的进程 → 绝不能误杀
      warn "$name 的 pid=$pid 现在是别的进程（命令行不含 '$marker'）→ **不杀**，只清 pid 文件"
      ;;
  esac
  rm -f "$PID_DIR/$name.pid"
}

stop_all() {
  stop_one django "manage.py runserver"
}

# ---------------------------------------------------------------------------
# 状态
# ---------------------------------------------------------------------------

status_all() {
  printf '\n%s本地栈状态（Django 栈）%s\n' "$GREEN" "$NC"
  local state pid
  pid="$(pid_of django)" || pid="-"
  if ! http_ok "http://127.0.0.1:${PORT}/login/"; then
    state="${RED}不通${NC}"
  elif owned_alive django "manage.py runserver"; then
    state="${GREEN}健康${NC}"
  else
    state="${YELLOW}端口被别的服务占用${NC}（本地进程未运行）"
  fi
  printf '  %-12s 端口 %-6s pid %-8s %b\n' "Django" "$PORT" "$pid" "$state"
  printf '\n  工作台：http://127.0.0.1:%s/  （演示账号见 django/README.md）\n' "$PORT"
  printf '  骨架验收：bash scripts/verify_skeleton_flow.sh\n'
  printf '  全量验收：make verify\n\n'
}

# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
cmd="${1:-status}"

case "$cmd" in
  start)
    say "启动本地栈…"
    start_django || exit 1
    wait_all || exit 1
    status_all
    ;;
  stop)
    say "停止本地栈…"
    stop_all
    ;;
  restart)
    say "重启本地栈…"
    stop_all
    sleep 2
    start_django || exit 1
    wait_all || exit 1
    status_all
    ;;
  status)
    status_all
    ;;
  *)
    say "用法：$0 {start|stop|restart|status}"
    exit 2
    ;;
esac
