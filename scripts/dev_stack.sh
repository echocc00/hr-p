#!/usr/bin/env bash
# ============================================================================
# 本地开发栈一键起停（**仅本地开发用**）
#
# 起四个进程，凑成「能干活」的本地环境：
#   ① 假 LLM 网关   scripts/mock_llm_gateway.py   → 9099（OpenAI 兼容 chat/completions）
#   ② 假 ASR 网关   scripts/mock_asr_gateway.py   → 9098（OpenAI 兼容 audio/transcriptions）
#   ③ 后端          backend/main.py run --env=dev  → 8001
#   ④ 前端 dev      vite --mode development        → 9528
#
# 用法：
#   ./scripts/dev_stack.sh start     # 缺哪个起哪个（已在跑的跳过）
#   ./scripts/dev_stack.sh status    # 打印四个服务的 pid / 端口 / 健康
#   ./scripts/dev_stack.sh stop      # 只停本脚本起过的进程（按 pid 文件 + 命令行双重校验）
#   ./scripts/dev_stack.sh restart
#
# 为什么要有它：
#   - 手动起这四个进程要记一堆环境变量（OPENAI_* / ASR_* / 端口），**漏一个就出现
#     「页面报服务器繁忙」这类假故障**（见 docs/骨架验收清单.md 的 2026-11-28 踩坑）；
#   - 后端重启后，**前端 dev server 的代理会因僵死 keep-alive 连接返回 500** →
#     `restart` 会把四个一起重起，代理问题自然消失。
#
# 约束（与仓库其它脚本一致）：
#   G1 零硬编码绝对路径（仓库根由脚本位置推导）
#   G2 POSIX 风格路径
#   G3 配置全外置（端口 / 日志目录都能用环境变量改）
#   G10 不写死任何 token / 口令 —— 后端账号口令由调用方自行配置，与本脚本无关
#
# ⚠️ 假网关返回的是**编造内容**，只用于本地跑通链路，绝不能指到生产环境。
# ============================================================================
set -uo pipefail

# ---------------------------------------------------------------------------
# 仓库根与目录（G1：零硬编码绝对路径）
# ---------------------------------------------------------------------------
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$REPO_ROOT/backend"
FRONTEND_DIR="$REPO_ROOT/frontend/web"

# ---------------------------------------------------------------------------
# 配置（G3：全外置）
# ---------------------------------------------------------------------------
BACKEND_PORT="${HRP_DEV_BACKEND_PORT:-8001}"
FRONTEND_PORT="${HRP_DEV_FRONTEND_PORT:-9528}"
MOCK_LLM_PORT="${HRP_DEV_MOCK_LLM_PORT:-9099}"
MOCK_ASR_PORT="${HRP_DEV_MOCK_ASR_PORT:-9098}"
RUN_DIR="${HRP_DEV_RUN_DIR:-${TMPDIR:-/tmp}/hrp-dev-stack}"
LOG_DIR="${HRP_DEV_LOG_DIR:-$RUN_DIR/logs}"
PID_DIR="${HRP_DEV_PID_DIR:-$RUN_DIR/pids}"

# 前端端口默认 9528 的原因：9527 常被 Docker Desktop 占用，vite 会自动跳端口
# → URL 会变 → 书签失效。这里显式 pin 住。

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
#    才退出 → 常驻服务（网关 / 后端 / vite）永远等不到 → 脚本挂死。
#    （这正是本脚本第一版的 bug：起完假 LLM 网关就卡住。）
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

start_mocks() {
  mkdir -p "$LOG_DIR" "$PID_DIR"
  if owned_alive mock_llm mock_llm_gateway.py; then
    ok "假 LLM 网关已在跑（pid=$(pid_of mock_llm)，端口 ${MOCK_LLM_PORT}）"
  else
    spawn_bg "$REPO_ROOT" mock_llm "$LOG_DIR/mock_llm.log" \
      python3 scripts/mock_llm_gateway.py --port "$MOCK_LLM_PORT"
    ok "假 LLM 网关已起（端口 ${MOCK_LLM_PORT}，日志 $LOG_DIR/mock_llm.log）"
  fi
  if owned_alive mock_asr mock_asr_gateway.py; then
    ok "假 ASR 网关已在跑（pid=$(pid_of mock_asr)，端口 ${MOCK_ASR_PORT}）"
  else
    spawn_bg "$REPO_ROOT" mock_asr "$LOG_DIR/mock_asr.log" \
      python3 scripts/mock_asr_gateway.py --port "$MOCK_ASR_PORT"
    ok "假 ASR 网关已起（端口 ${MOCK_ASR_PORT}，日志 $LOG_DIR/mock_asr.log）"
  fi
}

start_backend() {
  mkdir -p "$LOG_DIR" "$PID_DIR"
  if owned_alive backend "main.py run"; then
    ok "后端已在跑（pid=$(pid_of backend)，端口 ${BACKEND_PORT}）"
    return 0
  fi
  if port_busy "$BACKEND_PORT"; then
    warn "端口 $BACKEND_PORT 已被别的进程占用 → 不起后端（请先处理占用）"
    return 1
  fi
  # 环境变量覆盖 backend/env/.env.dev —— ASR 指向本机假网关（G3：配置外置）
  spawn_bg "$BACKEND_DIR" backend "$LOG_DIR/backend.log" \
    env \
      SERVER_PORT="$BACKEND_PORT" \
      OPENAI_BASE_URL="http://127.0.0.1:${MOCK_LLM_PORT}/v1" \
      OPENAI_MODEL="mock-llm-gateway" \
      LLM_MODEL="mock-llm-gateway" \
      ASR_PROVIDER="cloud" \
      ASR_BASE_URL="http://127.0.0.1:${MOCK_ASR_PORT}/v1" \
      ASR_MODEL="mock-asr" \
      ASR_API_KEY="mock-asr-key" \
      ASR_RESPONSE_FORMAT="verbose_json" \
      .venv/bin/python main.py run --env=dev
  ok "后端已起（端口 ${BACKEND_PORT}，日志 $LOG_DIR/backend.log）"
}

start_frontend() {
  mkdir -p "$LOG_DIR" "$PID_DIR"
  if owned_alive frontend "vite"; then
    ok "前端 dev server 已在跑（pid=$(pid_of frontend)，端口 ${FRONTEND_PORT}）"
    return 0
  fi
  if port_busy "$FRONTEND_PORT"; then
    warn "端口 $FRONTEND_PORT 已被别的进程占用 → 不起前端（请先处理占用）"
    return 1
  fi
  spawn_bg "$FRONTEND_DIR" frontend "$LOG_DIR/frontend.log" \
    node node_modules/vite/bin/vite.js --mode development --port "$FRONTEND_PORT"
  ok "前端 dev server 已起（端口 ${FRONTEND_PORT}，日志 $LOG_DIR/frontend.log）"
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
  wait_for "假 LLM 网关" "http://127.0.0.1:${MOCK_LLM_PORT}/health" 15
  wait_for "假 ASR 网关" "http://127.0.0.1:${MOCK_ASR_PORT}/health" 15
  wait_for "后端" "http://127.0.0.1:${BACKEND_PORT}/api/v1/monitor/health/check" 60
  wait_for "前端" "http://127.0.0.1:${FRONTEND_PORT}/" 40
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
  stop_one frontend "vite"
  stop_one backend "main.py run"
  stop_one mock_asr "mock_asr_gateway.py"
  stop_one mock_llm "mock_llm_gateway.py"
}

# ---------------------------------------------------------------------------
# 状态
# ---------------------------------------------------------------------------

status_all() {
  printf '\n%s本地栈状态%s\n' "$GREEN" "$NC"
  local pid state
  row() {  # row <名字> <端口> <pid> <健康?>
    local name="$1" port="$2" pid="$3" healthy="$4"
    case "$healthy" in
      yes) state="${GREEN}健康${NC}" ;;
      # 端口能应答、但**不是我们起的那个进程** → 如 compose 容器占着 8001/9527
      # 此时报「健康」是误导（会让人以为本地栈还活着）→ 单独标出来
      other) state="${YELLOW}端口被别的服务占用${NC}（本地进程未运行）" ;;
      *) state="${RED}不通${NC}" ;;
    esac
    printf '  %-12s 端口 %-6s pid %-8s %b\n' "$name" "$port" "${pid:--}" "$state"
  }
  # 端口通不通 与 「是不是我们起的」是两件事 → 分开判
  # svc_state <服务键> <显示名> <端口> <pid> <健康检查URL> <进程标记>
  # ⚠️ 服务键（mock_llm/backend…）用来查 pid 文件；显示名只给人看 —— 两者不能混用
  svc_state() {
    local key="$1" name="$2" port="$3" pid="$4" url="$5" marker="$6"
    if ! http_ok "$url"; then row "$name" "$port" "$pid" no
    elif owned_alive "$key" "$marker"; then row "$name" "$port" "$pid" yes
    else row "$name" "$port" "$pid" other
    fi
  }
  svc_state "mock_llm" "假 LLM 网关" "$MOCK_LLM_PORT" "$(pid_of mock_llm)" "http://127.0.0.1:${MOCK_LLM_PORT}/health" "mock_llm_gateway.py"
  svc_state "mock_asr" "假 ASR 网关" "$MOCK_ASR_PORT" "$(pid_of mock_asr)" "http://127.0.0.1:${MOCK_ASR_PORT}/health" "mock_asr_gateway.py"
  svc_state "backend" "后端" "$BACKEND_PORT" "$(pid_of backend)" "http://127.0.0.1:${BACKEND_PORT}/api/v1/monitor/health/check" "main.py run"
  svc_state "frontend" "前端 dev" "$FRONTEND_PORT" "$(pid_of frontend)" "http://127.0.0.1:${FRONTEND_PORT}/" "vite"
  printf '\n  前端地址：http://127.0.0.1:%s/#/coach/workbench\n' "$FRONTEND_PORT"
  printf '  金路径：HRP_BACKEND_ROOT_URL=http://127.0.0.1:%s bash scripts/verify_skeleton_flow.sh\n\n' "$BACKEND_PORT"
}

# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
cmd="${1:-status}"

case "$cmd" in
  start)
    say "启动本地栈…"
    start_mocks
    start_backend
    start_frontend
    wait_all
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
    start_mocks
    start_backend
    start_frontend
    wait_all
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
