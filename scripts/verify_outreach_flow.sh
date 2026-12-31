#!/usr/bin/env bash
# 多轮个性化触达 · 金路径验收（AC-5）
# 隔离临时目录 + 临时 SQLite + 本地 mock 网关（OpenAI 兼容真实 HTTP，含 outreach_sequence 节点）
# + 本地 runserver + curl 登录（CSRF）。
# 覆盖：未登录 302 无写入、登录、新建非法邮箱 400 不落库、合法创建、无事实生成 4 轮依据通用、
#       添加事实、重新生成 4 轮（固定节奏/渠道/依据服务端派生/白名单外 F999 丢弃/旧版 superseded）、
#       编辑一轮持久化、未确认发送 400、确认序列→触达中、标记发送→sent、重复发送 400、
#       SMTP 默认关闭 400 无事件、社交轮不可系统发送、记录回复停止剩余轮次且再发 400、
#       记录拿到电话（号码校验/保存/剩余轮次 skipped/再发 400）、列表与首页统计、
#       跨范围 403+审计无写入、跨目标 touch 404、LLM 网关失败 502 无残留、server.log 无 500。
# 不读取/不修改 django/db.sqlite3；不实发邮件；不访问社交平台/外网。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$ROOT/django"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-outreach-XXXXXX")"
SERVER_PID=""
MOCK_PID=""
PASS_COUNT=0
JAR="$WORK_DIR/jar"
JAR2="$WORK_DIR/jar2"

cleanup() {
  for pid in "$SERVER_PID" "$MOCK_PID"; do
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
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

PORT="$(free_port)"
BASE="http://127.0.0.1:$PORT"
MOCK_PORT="$(free_port)"
DEMO_USER="${HRP_FLOW_USER:-demo_consultant}"
DEMO_PASSWORD="${HRP_DEMO_PASSWORD:-demo-pass-12345}"

export DATABASE_URL="sqlite:///$WORK_DIR/flow.sqlite3"
export DJANGO_SETTINGS_MODULE=config.settings.local
export HRP_DISABLE_LOCAL_ENV=1
export PYTHONDONTWRITEBYTECODE=1
export HRP_DEMO_PASSWORD="$DEMO_PASSWORD"
export HRP_LLM_BASE_URL="http://127.0.0.1:$MOCK_PORT/v1"
export HRP_LLM_MODEL="mock-llm-gateway"
export HRP_LLM_TIMEOUT="10"
unset HRP_OUTREACH_SEND_ENABLED 2>/dev/null || true
unset HRP_SMTP_HOST 2>/dev/null || true
unset HRP_SMTP_PORT 2>/dev/null || true
unset HRP_SMTP_USER 2>/dev/null || true
unset HRP_SMTP_PASSWORD 2>/dev/null || true
unset HRP_SMTP_FROM 2>/dev/null || true
unset HRP_SMTP_USE_TLS 2>/dev/null || true
unset HRP_SMTP_TIMEOUT 2>/dev/null || true

cd "$DJANGO_DIR"
uv run python manage.py migrate --noinput >"$WORK_DIR/migrate.log" 2>&1 || {
  cat "$WORK_DIR/migrate.log" >&2
  fail "migrate 失败"
}
uv run python manage.py seed_demo --force >"$WORK_DIR/seed.log" 2>&1 || {
  cat "$WORK_DIR/seed.log" >&2
  fail "seed_demo 失败"
}
uv run python manage.py shell -c "import os; from hrp.accounts.models import User, Team, DataScope; t=Team.objects.get(code='east-1-a'); u=User.objects.create_user(username='flow_other', password=os.environ['HRP_DEMO_PASSWORD'], team=t, data_scope=DataScope.SELF); print(u.pk)" >"$WORK_DIR/other_user.log" 2>&1 || {
  cat "$WORK_DIR/other_user.log" >&2
  fail "创建跨范围账号失败"
}

python3 "$ROOT/scripts/mock_llm_gateway.py" --host 127.0.0.1 --port "$MOCK_PORT" \
  >"$WORK_DIR/mock.log" 2>&1 &
MOCK_PID=$!
MOCK_READY=0
for _ in $(seq 1 60); do
  if curl -fsS -o /dev/null "http://127.0.0.1:$MOCK_PORT/health" 2>/dev/null; then
    MOCK_READY=1
    break
  fi
  sleep 0.2
done
if [ "$MOCK_READY" != "1" ]; then
  tail -n 20 "$WORK_DIR/mock.log" >&2 || true
  fail "mock 网关未就绪"
fi

uv run python manage.py runserver "127.0.0.1:$PORT" --noreload >"$WORK_DIR/server.log" 2>&1 &
SERVER_PID=$!
READY=0
for _ in $(seq 1 60); do
  if curl -fsS -o /dev/null "$BASE/login/" 2>/dev/null; then
    READY=1
    break
  fi
  sleep 0.5
done
if [ "$READY" != "1" ]; then
  tail -n 40 "$WORK_DIR/server.log" >&2 || true
  fail "runserver 未在 30s 内就绪"
fi

sql_value() {
  uv run python - "$1" <<'PY'
import os
import sqlite3
import sys

db = os.environ["DATABASE_URL"][len("sqlite:///"):]
con = sqlite3.connect(db)
row = con.execute(sys.argv[1]).fetchone()
print(row[0] if row else "")
PY
}

count_targets() {
  sql_value "select count(*) from outreach_outreachtarget"
}

count_facts() {
  sql_value "select count(*) from outreach_outreachfact"
}

count_sequences() {
  sql_value "select count(*) from outreach_outreachsequence"
}

count_touches() {
  sql_value "select count(*) from outreach_outreachtouch"
}

count_events() {
  sql_value "select count(*) from outreach_outreachevent"
}

count_sent_events() {
  sql_value "select count(*) from outreach_outreachevent where kind='sent'"
}

count_audit_denied() {
  sql_value "select count(*) from audit_auditlog where action='permission_denied'"
}

fetch_csrf() { # jar path
  local jar="$1" path="$2"
  curl -sS -b "$jar" -c "$jar" -o "$WORK_DIR/page.html" "$BASE$path"
  CSRF="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/page.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
  [ -n "$CSRF" ] || fail "页面缺少 csrfmiddlewaretoken: $path"
}

post_expect() { # jar expected_status path [curl data args...]
  local jar="$1" expected="$2" path="$3"
  shift 3
  local code
  code="$(curl -sS -b "$jar" -c "$jar" -o "$WORK_DIR/resp.html" -D "$WORK_DIR/resp_headers" -w '%{http_code}' \
    -H "Referer: $BASE/outreach/" \
    --data-urlencode "csrfmiddlewaretoken=$CSRF" "$@" "$BASE$path")"
  [ "$code" = "$expected" ] || {
    head -c 1200 "$WORK_DIR/resp.html" >&2 || true
    echo "" >&2
    fail "POST $path 期望 ${expected}，实际 $code"
  }
}

location_header() {
  tr -d '\r' <"$WORK_DIR/resp_headers" | awk 'tolower($1)=="location:"{print $2}' | tail -n 1
}

assert_get_contains() { # jar path pattern
  local jar="$1" path="$2" pattern="$3" code
  code="$(curl -sS -b "$jar" -c "$jar" -o "$WORK_DIR/page.html" -w '%{http_code}' "$BASE$path")"
  [ "$code" = "200" ] || fail "GET $path 期望 200，实际 $code"
  grep -Fq -- "$pattern" "$WORK_DIR/page.html" || fail "GET $path 响应未包含: $pattern"
}

assert_get_not_contains() { # jar path pattern
  local jar="$1" path="$2" pattern="$3" code
  code="$(curl -sS -b "$jar" -c "$jar" -o "$WORK_DIR/page.html" -w '%{http_code}' "$BASE$path")"
  [ "$code" = "200" ] || fail "GET $path 期望 200，实际 $code"
  if grep -Fq -- "$pattern" "$WORK_DIR/page.html"; then
    fail "GET $path 响应不应包含: $pattern"
  fi
}

login_jar() { # jar username
  local jar="$1" username="$2"
  curl -sS -c "$jar" -o "$WORK_DIR/login.html" "$BASE/login/"
  local token code
  token="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/login.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
  [ -n "$token" ] || fail "登录页缺少 csrfmiddlewaretoken"
  code="$(curl -sS -o /dev/null -w '%{http_code}' -b "$jar" -c "$jar" \
    -H "Referer: $BASE/login/" \
    --data-urlencode "csrfmiddlewaretoken=$token" \
    --data-urlencode "username=$username" \
    --data-urlencode "password=$DEMO_PASSWORD" \
    --data-urlencode "next=/" \
    "$BASE/login/")"
  [ "$code" = "302" ] || fail "登录 POST ($username) 期望 302，实际 $code"
}

# ── 1) 未登录 → 302 登录页且无写入 ─────────────────────────────────────────
SEED_TARGET_ID="$(sql_value "select id from outreach_outreachtarget where name='林嘉' limit 1")"
[ -n "$SEED_TARGET_ID" ] || fail "seed_demo 未注入演示目标"
CODE="$(curl -sS -o /dev/null -w '%{http_code}' "$BASE/outreach/")"
[ "$CODE" = "302" ] || fail "未登录访问 /outreach/ 期望 302，实际 $CODE"
CODE="$(curl -sS -o /dev/null -w '%{http_code}' "$BASE/outreach/new/")"
[ "$CODE" = "302" ] || fail "未登录访问 /outreach/new/ 期望 302，实际 $CODE"
curl -sS -c "$JAR" -o "$WORK_DIR/anon_login.html" "$BASE/login/"
ANON_TOKEN="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/anon_login.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
[ -n "$ANON_TOKEN" ] || fail "登录页缺少 csrfmiddlewaretoken（未登录 POST 场景）"
CODE="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR" -c "$JAR" -X POST \
  -H "Referer: $BASE/login/" \
  --data-urlencode "csrfmiddlewaretoken=$ANON_TOKEN" \
  "$BASE/outreach/$SEED_TARGET_ID/generate/")"
[ "$CODE" = "302" ] || fail "未登录 POST generate 期望 302，实际 $CODE"
[ "$(count_sequences)" = "0" ] || fail "未登录 POST 不应生成序列"
ok "未登录访问 /outreach/、/outreach/new/ 与 POST generate -> 302 且无写入"

# ── 2) 登录 ─────────────────────────────────────────────────────────────────
login_jar "$JAR" "$DEMO_USER"
ok "登录成功 ($DEMO_USER)"

# ── 3) 负例：新建目标非法邮箱 → 400 且不落库 ───────────────────────────────
BEFORE_TARGETS="$(count_targets)"
fetch_csrf "$JAR" "/outreach/new/"
post_expect "$JAR" 400 "/outreach/new/" \
  --data-urlencode "name=非法邮箱目标" \
  --data-urlencode "email=not-an-email"
grep -Fq "邮箱格式不正确" "$WORK_DIR/resp.html" || fail "非法邮箱错误提示不符合预期"
[ "$(count_targets)" = "$BEFORE_TARGETS" ] || fail "非法邮箱不应落库"
ok "新建目标非法邮箱 -> 400 且不落库"

# ── 4) 合法创建目标 ─────────────────────────────────────────────────────────
fetch_csrf "$JAR" "/outreach/new/"
post_expect "$JAR" 302 "/outreach/new/" \
  --data-urlencode "name=金路径目标" \
  --data-urlencode "company=某新能源科技" \
  --data-urlencode "position=算法负责人" \
  --data-urlencode "email=walk@example.com" \
  --data-urlencode "linkedin_url=https://www.linkedin.com/in/walk-demo" \
  --data-urlencode "github_url=https://github.com/walk-demo"
LOC="$(location_header)"
case "$LOC" in
  /outreach/*/?notice=target_created) ;;
  *) fail "创建目标重定向 Location 不符: $LOC" ;;
esac
TARGET_ID="$(sql_value "select id from outreach_outreachtarget where name='金路径目标'")"
[ -n "$TARGET_ID" ] || fail "未找到创建的目标"
[ "$(count_targets)" = "$((BEFORE_TARGETS + 1))" ] || fail "创建目标后目标数应 +1"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/?notice=target_created" "目标已创建"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" 'data-target-status="new"'
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-fact-form"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-generate-form"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-reply-form"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-phone-form"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-decline-form"
ok "合法创建目标 -> 详情页（钩子齐全）"

# ── 5) 无事实生成 → 4 轮固定节奏 + 依据通用 ────────────────────────────────
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$TARGET_ID/generate/"
case "$(location_header)" in
  *"/outreach/$TARGET_ID/?notice=generate"*) ;;
  *) fail "生成序列重定向 Location 不符: $(location_header)" ;;
esac
[ "$(sql_value "select count(*) from outreach_outreachsequence where target_id=$TARGET_ID")" = "1" ] || fail "生成后应有 1 个序列"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$TARGET_ID")" = "4" ] || fail "生成后应有 4 轮触达"
[ "$(sql_value "select group_concat(round_no||':'||day_offset||':'||channel, ',') from (select * from outreach_outreachtouch where target_id=$TARGET_ID order by round_no)")" = "1:1:email,2:3:linkedin,3:5:email,4:7:email" ] || fail "固定 4 轮节奏/渠道不符合预期"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$TARGET_ID and basis='[]'")" = "4" ] || fail "无事实时 4 轮依据必须为空"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/?notice=generate" "已生成 4 轮触达序列草稿"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-basis-generic"
assert_get_not_contains "$JAR" "/outreach/$TARGET_ID/" "data-touch-basis"
ok "无事实生成 -> 4 轮（D1 邮件/D3 领英/D5 邮件/D7 邮件）且依据标通用"

# ── 6) 添加事实 → 重新生成（依据服务端派生、F999 丢弃、旧版 superseded）───
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$TARGET_ID/facts/add/" \
  --data-urlencode "title=公开演讲：电池寿命预测模型" \
  --data-urlencode "content=在 2026 新能源汽车算法峰会分享电池寿命预测模型，强调工程落地与线上验证。" \
  --data-urlencode "source_url=https://example.com/news/flow-fact" \
  --data-urlencode "credibility=high"
case "$(location_header)" in
  *"/outreach/$TARGET_ID/?notice=fact_add"*) ;;
  *) fail "添加事实重定向 Location 不符" ;;
esac
[ "$(count_facts)" = "3" ] || fail "添加事实后事实数应为 3（2 seed + 1）"
FACT_ID="$(sql_value "select id from outreach_outreachfact where target_id=$TARGET_ID limit 1")"
[ -n "$FACT_ID" ] || fail "未找到新增事实"

fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$TARGET_ID/generate/"
[ "$(sql_value "select count(*) from outreach_outreachsequence where target_id=$TARGET_ID")" = "2" ] || fail "重新生成后应有 2 个序列版本"
[ "$(sql_value "select status from outreach_outreachsequence where target_id=$TARGET_ID and version=1")" = "superseded" ] || fail "旧版本序列应为 superseded"
[ "$(sql_value "select status from outreach_outreachsequence where target_id=$TARGET_ID and version=2")" = "draft" ] || fail "新版本序列应为 draft"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$TARGET_ID and sequence_id=(select id from outreach_outreachsequence where target_id=$TARGET_ID and version=2)")" = "4" ] || fail "新序列应有 4 轮触达"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$TARGET_ID and basis like '%F999%'")" = "0" ] || fail "白名单外 basis ID F999 不应落库"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$TARGET_ID and sequence_id=(select id from outreach_outreachsequence where target_id=$TARGET_ID and version=2) and basis like '%example.com/news/flow-fact%' and basis != '[]'")" = "4" ] || fail "4 轮依据应由服务端从事实派生"
[ "$(sql_value "select channel||':'||subject from outreach_outreachtouch where target_id=$TARGET_ID and round_no=2 and sequence_id=(select id from outreach_outreachsequence where target_id=$TARGET_ID and version=2)")" = "linkedin:" ] || fail "社交轮应忽略标题"
SEQ_ID="$(sql_value "select id from outreach_outreachsequence where target_id=$TARGET_ID and version=2")"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-touch-basis"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "公开演讲：电池寿命预测模型"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "https://example.com/news/flow-fact"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "序列历史版本"
assert_get_not_contains "$JAR" "/outreach/$TARGET_ID/" "F999"
assert_get_not_contains "$JAR" "/outreach/$TARGET_ID/" "社交轮不应有标题"
ok "添加事实后重新生成 -> 4 轮依据服务端派生（F999 丢弃/社交轮无标题/旧版 superseded）"

# ── 7) 编辑草稿轮次 → 持久化 ────────────────────────────────────────────────
TOUCH1_ID="$(sql_value "select id from outreach_outreachtouch where target_id=$TARGET_ID and sequence_id=$SEQ_ID and round_no=1")"
TOUCH2_ID="$(sql_value "select id from outreach_outreachtouch where target_id=$TARGET_ID and sequence_id=$SEQ_ID and round_no=2")"
TOUCH3_ID="$(sql_value "select id from outreach_outreachtouch where target_id=$TARGET_ID and sequence_id=$SEQ_ID and round_no=3")"
[ -n "$TOUCH1_ID" ] || fail "未找到第 1 轮触达"
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$TARGET_ID/touches/$TOUCH1_ID/edit/" \
  --data-urlencode "angle=金路径角度" \
  --data-urlencode "subject=金路径自定义标题" \
  --data-urlencode "subject_alt=金路径备选标题" \
  --data-urlencode "body=金路径自定义正文内容" \
  --data-urlencode "cta=金路径 CTA"
case "$(location_header)" in
  *"/outreach/$TARGET_ID/?notice=touch_edit"*) ;;
  *) fail "编辑轮次重定向 Location 不符" ;;
esac
[ "$(sql_value "select body from outreach_outreachtouch where id=$TOUCH1_ID")" = "金路径自定义正文内容" ] || fail "编辑正文未持久化"
[ "$(sql_value "select subject from outreach_outreachtouch where id=$TOUCH1_ID")" = "金路径自定义标题" ] || fail "编辑标题未持久化"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/?notice=touch_edit" "触达轮次已保存"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "金路径自定义正文内容"
ok "编辑草稿轮次 -> 持久化"

# ── 8) 负例：未确认序列发送 → 400 无事件 ───────────────────────────────────
BEFORE_SENT="$(count_sent_events)"
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 400 "/outreach/$TARGET_ID/touches/$TOUCH1_ID/send/"
grep -Fq "请先确认序列" "$WORK_DIR/resp.html" || fail "未确认发送错误提示不符合预期"
[ "$(sql_value "select status from outreach_outreachtouch where id=$TOUCH1_ID")" = "pending" ] || fail "未确认发送不应改 touch 状态"
[ "$(count_sent_events)" = "$BEFORE_SENT" ] || fail "未确认发送不应写发送事件"
ok "未确认序列发送 -> 400 且无事件/无状态变化"

# ── 9) 确认序列 → 触达中 ────────────────────────────────────────────────────
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$TARGET_ID/sequences/$SEQ_ID/confirm/"
case "$(location_header)" in
  *"/outreach/$TARGET_ID/?notice=confirm"*) ;;
  *) fail "确认序列重定向 Location 不符" ;;
esac
[ "$(sql_value "select status from outreach_outreachsequence where id=$SEQ_ID")" = "confirmed" ] || fail "序列应为 confirmed"
[ "$(sql_value "select status from outreach_outreachtarget where id=$TARGET_ID")" = "active" ] || fail "确认后目标应为 active"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/?notice=confirm" 'data-sequence-status="confirmed"'
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" 'data-target-status="active"'
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-touch-send-form"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-touch-email-send-form"
assert_get_not_contains "$JAR" "/outreach/$TARGET_ID/" "data-touch-edit-form"
ok "确认序列 -> 触达中，发送表单出现且编辑表单消失"

# ── 10) 标记第 1 轮已发送 + 重复发送 400 ───────────────────────────────────
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$TARGET_ID/touches/$TOUCH1_ID/send/"
case "$(location_header)" in
  *"/outreach/$TARGET_ID/?notice=sent"*) ;;
  *) fail "标记发送重定向 Location 不符" ;;
esac
[ "$(sql_value "select status from outreach_outreachtouch where id=$TOUCH1_ID")" = "sent" ] || fail "第 1 轮状态应为 sent"
[ "$(sql_value "select sent_via from outreach_outreachtouch where id=$TOUCH1_ID")" = "manual" ] || fail "人工标记 sent_via 应为 manual"
[ "$(count_sent_events)" = "1" ] || fail "标记发送后应有 1 条 sent 事件"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/?notice=sent" "已标记该轮为已发送"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" 'data-touch-status="sent"'

fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 400 "/outreach/$TARGET_ID/touches/$TOUCH1_ID/send/"
grep -Fq "不能重复标记" "$WORK_DIR/resp.html" || fail "重复发送错误提示不符合预期"
[ "$(count_sent_events)" = "1" ] || fail "重复发送不应新增 sent 事件"
ok "标记第 1 轮已发送 -> sent + 事件；重复发送 -> 400 且事件不增"

# ── 11) SMTP 默认关闭：发送 400 无事件；社交轮不可系统发送 ──────────────────
EVENTS_BEFORE="$(count_events)"
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 400 "/outreach/$TARGET_ID/touches/$TOUCH3_ID/send-email/"
grep -Fq "邮件发送默认关闭" "$WORK_DIR/resp.html" || fail "SMTP 默认关闭提示不符合预期"
[ "$(sql_value "select status from outreach_outreachtouch where id=$TOUCH3_ID")" = "pending" ] || fail "SMTP 默认关闭不应改 touch 状态"
[ "$(count_events)" = "$EVENTS_BEFORE" ] || fail "SMTP 默认关闭不应写事件"

fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 400 "/outreach/$TARGET_ID/touches/$TOUCH2_ID/send-email/"
grep -Fq "社交轮次" "$WORK_DIR/resp.html" || fail "社交轮 SMTP 发送错误提示不符合预期"
ok "SMTP 默认关闭 -> 400 无事件；社交轮不可系统发送 -> 400"

# ── 12) 另一目标：记录回复 → 剩余轮次 skipped 且再发 400 ───────────────────
fetch_csrf "$JAR" "/outreach/new/"
REPLY_NAME="回复目标"
post_expect "$JAR" 302 "/outreach/new/" \
  --data-urlencode "name=$REPLY_NAME" \
  --data-urlencode "email=reply@example.com"
REPLY_TARGET_ID="$(sql_value "select id from outreach_outreachtarget where name='$REPLY_NAME'")"
[ -n "$REPLY_TARGET_ID" ] || fail "未找到回复目标"
fetch_csrf "$JAR" "/outreach/$REPLY_TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$REPLY_TARGET_ID/generate/"
REPLY_SEQ_ID="$(sql_value "select id from outreach_outreachsequence where target_id=$REPLY_TARGET_ID and version=1")"
fetch_csrf "$JAR" "/outreach/$REPLY_TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$REPLY_TARGET_ID/sequences/$REPLY_SEQ_ID/confirm/"
fetch_csrf "$JAR" "/outreach/$REPLY_TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$REPLY_TARGET_ID/reply/" \
  --data-urlencode "note=对方回了消息"
[ "$(sql_value "select status from outreach_outreachtarget where id=$REPLY_TARGET_ID")" = "replied" ] || fail "记录回复后目标应为 replied"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$REPLY_TARGET_ID and status='skipped'")" = "4" ] || fail "记录回复后剩余轮次应全部 skipped"
REPLY_TOUCH1_ID="$(sql_value "select id from outreach_outreachtouch where target_id=$REPLY_TARGET_ID and round_no=1")"
fetch_csrf "$JAR" "/outreach/$REPLY_TARGET_ID/"
post_expect "$JAR" 400 "/outreach/$REPLY_TARGET_ID/touches/$REPLY_TOUCH1_ID/send/"
grep -Fq "已停止触达" "$WORK_DIR/resp.html" || fail "已回复后再发送错误提示不符合预期"
ok "记录回复 -> replied + 剩余 4 轮 skipped + 再发 400"

# ── 13) 记录拿到电话：号码校验 → 保存/停止/再发 400 ────────────────────────
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 400 "/outreach/$TARGET_ID/phone/" \
  --data-urlencode "phone="
grep -Fq "有效的电话号码" "$WORK_DIR/resp.html" || fail "空号码错误提示不符合预期"
post_expect "$JAR" 400 "/outreach/$TARGET_ID/phone/" \
  --data-urlencode "phone=abc"
grep -Fq "有效的电话号码" "$WORK_DIR/resp.html" || fail "非法号码错误提示不符合预期"
[ "$(sql_value "select status from outreach_outreachtarget where id=$TARGET_ID")" = "active" ] || fail "号码非法不应改目标状态"

fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$TARGET_ID/phone/" \
  --data-urlencode "phone=138-0000-0000" \
  --data-urlencode "note=约定周五沟通"
case "$(location_header)" in
  *"/outreach/$TARGET_ID/?notice=phone_obtained"*) ;;
  *) fail "记录拿到电话重定向 Location 不符" ;;
esac
[ "$(sql_value "select status from outreach_outreachtarget where id=$TARGET_ID")" = "phone_obtained" ] || fail "拿到电话后目标状态应为 phone_obtained"
[ "$(sql_value "select phone from outreach_outreachtarget where id=$TARGET_ID")" = "138-0000-0000" ] || fail "电话号码未保存"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$TARGET_ID and status='pending'")" = "0" ] || fail "拿到电话后不应残留 pending 轮次"
[ "$(sql_value "select count(*) from outreach_outreachtouch where sequence_id=$SEQ_ID and status='skipped'")" = "3" ] || fail "拿到电话后当前序列剩余 3 轮应 skipped"
[ "$(sql_value "select count(*) from outreach_outreachevent where target_id=$TARGET_ID and kind='phone_obtained'")" = "1" ] || fail "应记录 1 条 phone_obtained 事件"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/?notice=phone_obtained" 'data-target-status="phone_obtained"'
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "138-0000-0000"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-target-stopped"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" 'data-event-kind="phone_obtained"'
assert_get_not_contains "$JAR" "/outreach/$TARGET_ID/" "data-touch-send-form"
assert_get_not_contains "$JAR" "/outreach/$TARGET_ID/" "data-generate-form"

fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 400 "/outreach/$TARGET_ID/touches/$TOUCH2_ID/send/"
grep -Fq "已停止触达" "$WORK_DIR/resp.html" || fail "停止后再发错误提示不符合预期"
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 400 "/outreach/$TARGET_ID/generate/"
grep -Fq "已停止触达" "$WORK_DIR/resp.html" || fail "停止后再生成错误提示不符合预期"
ok "记录拿到电话 -> 状态/电话保存 + 剩余轮次 skipped + 再发/再生成 400"

# ── 14) 列表与首页统计 ──────────────────────────────────────────────────────
assert_get_contains "$JAR" "/outreach/" 'data-outreach-stats'
assert_get_contains "$JAR" "/outreach/" 'data-total="3"'
assert_get_contains "$JAR" "/outreach/" 'data-phone-obtained="1"'
assert_get_contains "$JAR" "/outreach/" 'data-replied="1"'
assert_get_contains "$JAR" "/outreach/" "观察性转化"
assert_get_contains "$JAR" "/outreach/" "金路径目标"
assert_get_contains "$JAR" "/" 'data-outreach-total="3"'
assert_get_contains "$JAR" "/" 'data-outreach-phone="1"'
ok "列表/首页统计（目标 3 / 已回复 1 / 已拿电话 1 / 观察性转化）"

# ── 15) 跨目标 touch 404 ────────────────────────────────────────────────────
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 404 "/outreach/$TARGET_ID/touches/$REPLY_TOUCH1_ID/edit/" \
  --data-urlencode "angle=越权角度" \
  --data-urlencode "subject=标题" \
  --data-urlencode "body=正文" \
  --data-urlencode "cta=CTA"
grep -Fq "触达轮次不存在" "$WORK_DIR/resp.html" || fail "跨目标 touch 错误提示不符合预期"
ok "跨目标 touch 操作 -> 404"

# ── 16) 跨范围账号 403 + 审计 + 无写入 ──────────────────────────────────────
login_jar "$JAR2" "flow_other"
assert_get_not_contains "$JAR2" "/outreach/" "金路径目标"
CODE="$(curl -sS -b "$JAR2" -o /dev/null -w '%{http_code}' "$BASE/outreach/$TARGET_ID/")"
[ "$CODE" = "403" ] || fail "跨范围访问目标详情期望 403，实际 $CODE"
BEFORE_DENIED="$(count_audit_denied)"
fetch_csrf "$JAR2" "/outreach/"
post_expect "$JAR2" 403 "/outreach/$TARGET_ID/phone/" --data-urlencode "phone=13900000000"
AFTER_DENIED="$(count_audit_denied)"
[ "$AFTER_DENIED" -gt "$BEFORE_DENIED" ] || fail "跨范围 POST 应写入 permission_denied 审计"
[ "$(sql_value "select phone from outreach_outreachtarget where id=$TARGET_ID")" = "138-0000-0000" ] || fail "跨范围 POST 不应改写目标"
ok "跨范围账号 403 + permission_denied 审计 + 无写入"

# ── 17) LLM 网关失败 → 502 且无新增 sequence/touch ──────────────────────────
if [ -n "$MOCK_PID" ] && kill -0 "$MOCK_PID" 2>/dev/null; then
  kill "$MOCK_PID" 2>/dev/null || true
  wait "$MOCK_PID" 2>/dev/null || true
fi
MOCK_PID=""
fetch_csrf "$JAR" "/outreach/new/"
post_expect "$JAR" 302 "/outreach/new/" \
  --data-urlencode "name=网关失败目标" \
  --data-urlencode "email=fail@example.com"
FAIL_TARGET_ID="$(sql_value "select id from outreach_outreachtarget where name='网关失败目标'")"
[ -n "$FAIL_TARGET_ID" ] || fail "未找到网关失败测试目标"
SEQ_BEFORE="$(count_sequences)"
TOUCH_BEFORE="$(count_touches)"
fetch_csrf "$JAR" "/outreach/$FAIL_TARGET_ID/"
post_expect "$JAR" 502 "/outreach/$FAIL_TARGET_ID/generate/"
grep -Fq "模型网关" "$WORK_DIR/resp.html" || fail "网关失败错误提示不符合预期"
[ "$(count_sequences)" = "$SEQ_BEFORE" ] || fail "网关失败不应新增 sequence"
[ "$(count_touches)" = "$TOUCH_BEFORE" ] || fail "网关失败不应新增 touch"
ok "LLM 网关失败 -> 502 且无半成品 sequence/touch"

# ── 18) server.log 无 500 ───────────────────────────────────────────────────
if grep -q " 500 " "$WORK_DIR/server.log"; then
  tail -n 60 "$WORK_DIR/server.log" >&2 || true
  fail "server.log 出现 500 响应"
fi
ok "server.log 无 500"

echo ""
echo "ALL CHECKS PASSED ($PASS_COUNT checks)"
