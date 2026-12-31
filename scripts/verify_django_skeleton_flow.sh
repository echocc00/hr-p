#!/usr/bin/env bash
# 方案 A1 骨架金路径验收（OC-1 辅助脚本）
# 隔离临时 SQLite + 种子数据 + 本地 runserver + curl 检查：未登录 302、登录、工作台各页、6 步骨架、HTMX 片段、后台登录。
# 不读取/不修改 django/db.sqlite3；脚本输出不打印密码；可用 HRP_DEMO_PASSWORD 覆盖种子密码（默认值见 django/README.md）。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$ROOT/django"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-flow-XXXXXX")"
SERVER_PID=""
PASS_COUNT=0

cleanup() {
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

ok() {
  PASS_COUNT=$((PASS_COUNT + 1))
  echo "PASS $*"
}

free_port() {
  python3 - <<'PY'
import socket

s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()
PY
}

PORT="${HRP_FLOW_PORT:-$(free_port)}"
DEMO_USER="${HRP_FLOW_USER:-demo_consultant}"
DEMO_PASSWORD="${HRP_DEMO_PASSWORD:-demo-pass-12345}"

export DATABASE_URL="sqlite:///$WORK_DIR/flow.sqlite3"
export DJANGO_SETTINGS_MODULE=config.settings.local
export HRP_DISABLE_LOCAL_ENV=1
export PYTHONDONTWRITEBYTECODE=1
export HRP_DEMO_PASSWORD="$DEMO_PASSWORD"

cd "$DJANGO_DIR"
uv run python manage.py migrate --noinput >"$WORK_DIR/migrate.log" 2>&1 || {
  cat "$WORK_DIR/migrate.log" >&2
  fail "migrate 失败"
}
uv run python manage.py seed_demo --force >"$WORK_DIR/seed.log" 2>&1 || {
  cat "$WORK_DIR/seed.log" >&2
  fail "seed_demo 失败"
}

uv run python manage.py runserver "127.0.0.1:$PORT" --noreload >"$WORK_DIR/server.log" 2>&1 &
SERVER_PID=$!
BASE="http://127.0.0.1:$PORT"

READY=0
for _ in $(seq 1 60); do
  if curl -fsS -o /dev/null "$BASE/login/" 2>/dev/null; then
    READY=1
    break
  fi
  sleep 0.5
done
if [ "$READY" != "1" ]; then
  tail -n 30 "$WORK_DIR/server.log" >&2 || true
  fail "runserver 未在 30s 内就绪"
fi

assert_redirect() { # path needle [curl args...]
  local path="$1" needle="$2"
  shift 2
  local headers code location
  headers="$WORK_DIR/redirect_headers"
  code="$(curl -sS -o /dev/null -D "$headers" -w '%{http_code}' "$@" "$BASE$path")"
  [ "$code" = "302" ] || fail "GET $path 期望 302，实际 $code"
  location="$(tr -d '\r' <"$headers" | awk 'tolower($1)=="location:"{print $2}' | tail -n 1)"
  case "$location" in
    *"$needle"*) ;;
    *) fail "GET $path 302 Location=$location 未包含 $needle" ;;
  esac
  ok "GET $path -> 302 ($needle)"
}

assert_get() { # path expected_body_pattern [curl args...]
  local path="$1" pattern="$2"
  shift 2
  local body="$WORK_DIR/body" code
  code="$(curl -sS -o "$body" -w '%{http_code}' "$@" "$BASE$path")"
  [ "$code" = "200" ] || fail "GET $path 期望 200，实际 $code"
  grep -q -- "$pattern" "$body" || fail "GET $path 响应未包含: $pattern"
  ok "GET $path -> 200 (含 $pattern)"
}

# 1) 未登录
assert_redirect "/" "/login/"
assert_redirect "/cases/" "/login/"
assert_get "/login/" "登录"
assert_get "/admin/login/" "unfold"

# 2) 登录（带 CSRF）
curl -sS -c "$WORK_DIR/jar" -o "$WORK_DIR/login.html" "$BASE/login/"
TOKEN="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/login.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
[ -n "$TOKEN" ] || fail "登录页缺少 csrfmiddlewaretoken"
LOGIN_HEADERS="$WORK_DIR/login_headers"
LOGIN_CODE="$(curl -sS -o /dev/null -D "$LOGIN_HEADERS" -w '%{http_code}' \
  -b "$WORK_DIR/jar" -c "$WORK_DIR/jar" \
  -H "Referer: $BASE/login/" \
  --data-urlencode "csrfmiddlewaretoken=$TOKEN" \
  --data-urlencode "username=$DEMO_USER" \
  --data-urlencode "password=$DEMO_PASSWORD" \
  --data-urlencode "next=/" \
  "$BASE/login/")"
[ "$LOGIN_CODE" = "302" ] || fail "登录 POST 期望 302，实际 $LOGIN_CODE"
LOGIN_LOC="$(tr -d '\r' <"$LOGIN_HEADERS" | awk 'tolower($1)=="location:"{print $2}' | tail -n 1)"
[ "$LOGIN_LOC" = "/" ] || fail "登录后 Location 期望 /，实际 $LOGIN_LOC"
ok "POST /login/ -> 302 (/ )"

# 3) 登录后页面
assert_get "/" "工作台" -b "$WORK_DIR/jar"
assert_get "/cases/" "C-DEMO-001" -b "$WORK_DIR/jar"
if [ "$DEMO_USER" = "demo_consultant" ]; then
  if grep -q "C-DEMO-002" "$WORK_DIR/body"; then
    fail "demo_consultant(scope=1) 不应看到他组案件 C-DEMO-002"
  fi
  ok "scope=1 列表不泄露他组案件 C-DEMO-002"
fi

CASE_ID="$(grep -o '/cases/[0-9][0-9]*/' "$WORK_DIR/body" | head -n 1 | tr -dc '0-9')"
[ -n "$CASE_ID" ] || fail "案件列表未找到 /cases/<id>/ 链接"

assert_get "/cases/$CASE_ID/" "data-node=" -b "$WORK_DIR/jar"
for node in resume_analysis web_research analysis talking_points script; do
  grep -q "data-node=\"$node\"" "$WORK_DIR/body" || fail "案件主流程缺少 data-node=\"$node\""
done
NODE_COUNT="$(grep -o 'data-node=' "$WORK_DIR/body" | wc -l | tr -d ' ')"
[ "$NODE_COUNT" = "5" ] || fail "案件主流程 data-node 数期望 5，实际 $NODE_COUNT"
grep -q 'data-final-result' "$WORK_DIR/body" || fail "案件主流程缺少 data-final-result"
grep -q "面试流程（6 步）" "$WORK_DIR/body" || fail "案件主流程缺少 6 步次级入口"
ok "案件主流程 200（5 节点链路 + 最终结果区 + 6 步次级入口）"

assert_get "/cases/$CASE_ID/interview/" "data-step=" -b "$WORK_DIR/jar"
for step in profile diagnosis callprep communication verdict feedback; do
  grep -q "data-step=\"$step\"" "$WORK_DIR/body" || fail "面试流程页缺少 data-step=\"$step\""
done
STEP_COUNT="$(grep -o 'data-step=' "$WORK_DIR/body" | wc -l | tr -d ' ')"
[ "$STEP_COUNT" = "6" ] || fail "面试流程页 data-step 数期望 6，实际 $STEP_COUNT"
grep -q 'aria-current="step"' "$WORK_DIR/body" || fail "面试流程页当前步缺少 aria-current=\"step\""
grep -q 'hx-get=' "$WORK_DIR/body" || fail "面试流程页缺少 hx-get"
grep -q 'hx-target="#step-panel"' "$WORK_DIR/body" || fail "面试流程页缺少 hx-target"
ok "面试流程页 200（6 步进度轨 + aria-current + hx-get/hx-target）"

assert_get "/htmx/cases/$CASE_ID/step/diagnosis/" "后续阶段" -b "$WORK_DIR/jar"
if grep -q "<html" "$WORK_DIR/body"; then
  fail "HTMX 片段不应包含 <html>"
fi
ok "HTMX 片段不含 <html>"

assert_get "/cases/$CASE_ID/first-call/" 'data-node="resume_analysis"' -b "$WORK_DIR/jar"
grep -q 'data-final-result' "$WORK_DIR/body" || fail "首轮沟通页缺少 data-final-result"
ok "首轮沟通页 200（复用 5 节点链路）"
assert_get "/rubric/" "猎头辅导评分表" -b "$WORK_DIR/jar"

MISSING_CODE="$(curl -sS -o /dev/null -w '%{http_code}' -b "$WORK_DIR/jar" "$BASE/cases/999999/")"
[ "$MISSING_CODE" = "404" ] || fail "不存在案件期望 404，实际 $MISSING_CODE"
ok "GET /cases/999999/ -> 404"

assert_redirect "/admin/" "/admin/login/" -b "$WORK_DIR/jar"

if grep -q " 500 " "$WORK_DIR/server.log"; then
  fail "server.log 出现 500 响应"
fi
ok "server.log 无 500"

echo ""
echo "ALL CHECKS PASSED ($PASS_COUNT checks)"
