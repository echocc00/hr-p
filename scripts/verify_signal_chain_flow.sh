#!/usr/bin/env bash
# 市场信号判断 → 线索 → 触达 · 金路径验收（AC-6）
# 隔离临时目录 + 临时 SQLite + 本地 mock 网关（OpenAI 兼容真实 HTTP，含 lead_judgment 节点）
# + 本地 runserver + curl 登录（CSRF）。
# 覆盖：未登录 302、空材料 400 不落库、新建信号、开始判断（待审核）、未采纳转线索 400、
#       采纳（不可重复审核）、反馈留痕、转线索 302 且回链、线索创建触达目标、
#       来源信号素材自动写入事实、生成 4 轮触达序列且依据非空、坏输出 needs_revision、
#       跨范围 403 + permission_denied 审计、LLM 网关失败 failed 且无可用结论、server.log 无 500。
# 不读取/不修改 django/db.sqlite3；不访问外网；不实发邮件。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$ROOT/django"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-signals-XXXXXX")"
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

count_signals() {
  sql_value "select count(*) from signals_marketsignal"
}

count_runs() {
  sql_value "select count(*) from signals_signalassessmentrun"
}

count_leads() {
  sql_value "select count(*) from leads_leadpost"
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

count_audit_denied() {
  sql_value "select count(*) from audit_auditlog where action='permission_denied'"
}

latest_run_status() { # signal_id
  sql_value "select status from signals_signalassessmentrun where signal_id=$1 order by version desc limit 1"
}

latest_run_id() { # signal_id
  sql_value "select id from signals_signalassessmentrun where signal_id=$1 order by version desc limit 1"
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
    -H "Referer: $BASE/signals/" \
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
SEED_SIGNAL_ID="$(sql_value "select id from signals_marketsignal limit 1")"
[ -n "$SEED_SIGNAL_ID" ] || fail "seed_demo 未注入演示信号"
BEFORE_RUNS="$(count_runs)"
for path in "/signals/" "/signals/new/"; do
  CODE="$(curl -sS -o /dev/null -w '%{http_code}' "$BASE$path")"
  [ "$CODE" = "302" ] || fail "未登录访问 $path 期望 302，实际 $CODE"
done
curl -sS -c "$JAR" -o "$WORK_DIR/anon_login.html" "$BASE/login/"
ANON_TOKEN="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/anon_login.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
[ -n "$ANON_TOKEN" ] || fail "登录页缺少 csrfmiddlewaretoken（未登录 POST 场景）"
CODE="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR" -c "$JAR" -X POST \
  -H "Referer: $BASE/login/" \
  --data-urlencode "csrfmiddlewaretoken=$ANON_TOKEN" \
  "$BASE/signals/$SEED_SIGNAL_ID/run/")"
[ "$CODE" = "302" ] || fail "未登录 POST run 期望 302，实际 $CODE"
[ "$(count_runs)" = "$BEFORE_RUNS" ] || fail "未登录 POST 不应新增判断运行"
ok "未登录访问 /signals/、/signals/new/ 与 POST run -> 302 且无写入"

# ── 2) 登录 + 列表/首页 ─────────────────────────────────────────────────────
login_jar "$JAR" "$DEMO_USER"
ok "登录成功 ($DEMO_USER)"
assert_get_contains "$JAR" "/signals/" "市场信号"
assert_get_contains "$JAR" "/signals/" "data-signal-id=\"$SEED_SIGNAL_ID\""
assert_get_contains "$JAR" "/" "data-home-signals"
ok "列表与首页显示演示信号与统计卡"

# ── 3) 负例：空材料新建 → 400 且不落库 ─────────────────────────────────────
BEFORE_SIGNALS="$(count_signals)"
fetch_csrf "$JAR" "/signals/new/"
post_expect "$JAR" 400 "/signals/new/" --data-urlencode "material=   "
grep -Fq "线索原文" "$WORK_DIR/resp.html" || fail "空材料错误提示不符合预期"
[ "$(count_signals)" = "$BEFORE_SIGNALS" ] || fail "空材料不应落库"
ok "空材料新建 -> 400 且不落库"

# ── 4) 合法新建信号 ─────────────────────────────────────────────────────────
fetch_csrf "$JAR" "/signals/new/"
post_expect "$JAR" 302 "/signals/new/" \
  --data-urlencode "material=金路径：华东某期货公司总部拟新设 AI 应用团队，公开招聘算法负责人。" \
  --data-urlencode "judgment_at=2026-10-10" \
  --data-urlencode "client_context=该客户属于本团队想进入的目标客户。" \
  --data-urlencode "team_context=团队擅长期货 AI 方向交付。"
LOC="$(location_header)"
case "$LOC" in
  /signals/*/?notice=created) ;;
  *) fail "新建信号重定向 Location 不符: $LOC" ;;
esac
SIGNAL_ID="$(sql_value "select id from signals_marketsignal where raw_material like '金路径：%'")"
[ -n "$SIGNAL_ID" ] || fail "未找到新建信号"
[ "$(count_signals)" = "$((BEFORE_SIGNALS + 1))" ] || fail "新建信号后信号数应 +1"
[ "$(sql_value "select json_array_length(source_items) from signals_marketsignal where id=$SIGNAL_ID")" = "3" ] || fail "新建信号应自动生成 3 条来源"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/?notice=created" "信号已创建"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" "data-run-form"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" 'data-source-item="S1"'
ok "合法新建信号 -> 详情页（3 条来源 + 开始判断按钮）"

# ── 5) 开始判断（mock 网关 lead_judgment）→ 待审核 ──────────────────────────
BEFORE_LEADS="$(count_leads)"
fetch_csrf "$JAR" "/signals/$SIGNAL_ID/"
post_expect "$JAR" 302 "/signals/$SIGNAL_ID/run/"
case "$(location_header)" in
  *"/signals/$SIGNAL_ID/?notice=run_generated"*) ;;
  *) fail "判断重定向 Location 不符: $(location_header)" ;;
esac
[ "$(latest_run_status "$SIGNAL_ID")" = "generated_pending_review" ] || fail "判断后运行状态应为 generated_pending_review"
[ "$(count_leads)" = "$BEFORE_LEADS" ] || fail "AI 判断不应自动新建线索"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/?notice=run_generated" "待审核"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" 'data-run-status="generated_pending_review"'
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" "data-run-adopt"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" "data-run-reject"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" "这家公司是谁"
assert_get_not_contains "$JAR" "/signals/$SIGNAL_ID/" "data-convert-lead-form"
ok "开始判断 -> 待审核（结构化输出 + 引用 + 采纳/驳回按钮，不自动改线索）"

# ── 6) 未采纳转线索 → 400 且不新建线索 ─────────────────────────────────────
RUN_ID="$(latest_run_id "$SIGNAL_ID")"
fetch_csrf "$JAR" "/signals/$SIGNAL_ID/"
post_expect "$JAR" 400 "/signals/$SIGNAL_ID/runs/$RUN_ID/convert-lead/" --data-urlencode "title=未采纳"
grep -Fq "采纳" "$WORK_DIR/resp.html" || fail "未采纳转线索错误提示不符合预期"
[ "$(count_leads)" = "$BEFORE_LEADS" ] || fail "未采纳不应新建线索"
ok "未采纳转线索 -> 400 且不新建线索"

# ── 7) 采纳 → 转线索（幂等） ────────────────────────────────────────────────
fetch_csrf "$JAR" "/signals/$SIGNAL_ID/"
post_expect "$JAR" 302 "/signals/$SIGNAL_ID/runs/$RUN_ID/review/" \
  --data-urlencode "decision=adopted" --data-urlencode "note=同意跟进"
[ "$(sql_value "select review_status from signals_signalassessmentrun where id=$RUN_ID")" = "adopted" ] || fail "审核状态应为 adopted"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/?notice=adopted" "已采纳"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" "data-convert-lead-form"
assert_get_not_contains "$JAR" "/signals/$SIGNAL_ID/" "data-run-adopt"
fetch_csrf "$JAR" "/signals/$SIGNAL_ID/"
post_expect "$JAR" 400 "/signals/$SIGNAL_ID/runs/$RUN_ID/review/" --data-urlencode "decision=rejected"
grep -Fq "已审核" "$WORK_DIR/resp.html" || fail "重复审核错误提示不符合预期"
ok "采纳成功且不可重复审核（转线索表单出现）"

fetch_csrf "$JAR" "/signals/$SIGNAL_ID/"
post_expect "$JAR" 302 "/signals/$SIGNAL_ID/runs/$RUN_ID/convert-lead/" \
  --data-urlencode "title=金路径期货 AI 团队信号" \
  --data-urlencode "confirmed_company=申江期货股份有限公司" \
  --data-urlencode "priority=high"
LEAD_ID="$(sql_value "select lead_post_id from signals_marketsignal where id=$SIGNAL_ID")"
[ -n "$LEAD_ID" ] || fail "转线索后 signal.lead_post_id 为空"
case "$(location_header)" in
  "/leads/$LEAD_ID/") ;;
  *) fail "转线索重定向 Location 不符: $(location_header)" ;;
esac
[ "$(sql_value "select confirmed_company from leads_leadpost where id=$LEAD_ID")" = "申江期货股份有限公司" ] || fail "线索确认雇主未保存"
[ "$(sql_value "select status from leads_leadpost where id=$LEAD_ID")" = "confirmed" ] || fail "线索状态应为 confirmed"
fetch_csrf "$JAR" "/signals/$SIGNAL_ID/"
post_expect "$JAR" 302 "/signals/$SIGNAL_ID/runs/$RUN_ID/convert-lead/" --data-urlencode "title=再次"
[ "$(count_leads)" = "$((BEFORE_LEADS + 1))" ] || fail "重复转线索应幂等不新增线索"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" "data-lead-link"
ok "采纳后转线索 -> LeadPost + 回链 + 幂等"

# ── 8) 反馈留痕（不改状态） ─────────────────────────────────────────────────
fetch_csrf "$JAR" "/signals/$SIGNAL_ID/"
post_expect "$JAR" 302 "/signals/$SIGNAL_ID/runs/$RUN_ID/feedback/" --data-urlencode "feedback=这里应轻量核实公司主体"
[ "$(sql_value "select count(*) from signals_signalassessmentfeedback where run_id=$RUN_ID")" = "1" ] || fail "反馈未留痕"
[ "$(sql_value "select rules_changed from signals_signalassessmentfeedback where run_id=$RUN_ID")" = "0" ] || fail "反馈不应改规则"
[ "$(sql_value "select review_status from signals_signalassessmentrun where id=$RUN_ID")" = "adopted" ] || fail "反馈不应改运行审核状态"
assert_get_contains "$JAR" "/signals/$SIGNAL_ID/" "这里应轻量核实公司主体"
ok "反馈留痕（rules_changed=false，不改运行状态）"

# ── 9) 线索 → 触达目标（带入来源信号事实） ──────────────────────────────────
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-source-signal"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-lead-outreach-form"
BEFORE_TARGETS="$(count_targets)"
BEFORE_FACTS="$(count_facts)"
fetch_csrf "$JAR" "/leads/$LEAD_ID/"
post_expect "$JAR" 302 "/leads/$LEAD_ID/outreach/" --data-urlencode "name=陈工"
TARGET_ID="$(sql_value "select id from outreach_outreachtarget where lead_post_id=$LEAD_ID")"
[ -n "$TARGET_ID" ] || fail "未从线索创建触达目标"
case "$(location_header)" in
  "/outreach/$TARGET_ID/?notice=from_lead") ;;
  *) fail "转触达目标重定向 Location 不符: $(location_header)" ;;
esac
[ "$(count_targets)" = "$((BEFORE_TARGETS + 1))" ] || fail "触达目标数应 +1"
[ "$(count_facts)" = "$((BEFORE_FACTS + 3))" ] || fail "应把 3 条信号来源写入已知事实"
[ "$(sql_value "select company from outreach_outreachtarget where id=$TARGET_ID")" = "申江期货股份有限公司" ] || fail "触达目标应默认带入线索公司"
[ "$(sql_value "select position from outreach_outreachtarget where id=$TARGET_ID")" = "金路径期货 AI 团队信号" ] || fail "触达目标应默认带入线索标题"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/?notice=from_lead" "已从线索创建触达目标"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-source-lead"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "S1 · 用户输入"
ok "线索创建触达目标 -> 关联线索 + 公司/职位默认 + 3 条信号来源事实"

# ── 10) 触达生成 4 轮序列（依据来自信号来源事实） ───────────────────────────
fetch_csrf "$JAR" "/outreach/$TARGET_ID/"
post_expect "$JAR" 302 "/outreach/$TARGET_ID/generate/"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$TARGET_ID")" = "4" ] || fail "应生成 4 轮触达"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$TARGET_ID and basis='[]'")" = "0" ] || fail "4 轮触达都应带来源依据"
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" 'data-touch-round="1"'
assert_get_contains "$JAR" "/outreach/$TARGET_ID/" "data-touch-basis"
assert_get_not_contains "$JAR" "/outreach/$TARGET_ID/" "data-basis-generic"
ok "触达生成 4 轮序列，依据徽标来自信号来源事实"

# ── 11) 坏输出 → needs_revision（无采纳按钮） ───────────────────────────────
fetch_csrf "$JAR" "/signals/new/"
post_expect "$JAR" 302 "/signals/new/" --data-urlencode "material=MOCK_INVALID 某期货公司信号，用于校验负例。"
BAD_SIGNAL_ID="$(sql_value "select id from signals_marketsignal where raw_material like 'MOCK_INVALID%'")"
[ -n "$BAD_SIGNAL_ID" ] || fail "未找到坏输出测试信号"
fetch_csrf "$JAR" "/signals/$BAD_SIGNAL_ID/"
post_expect "$JAR" 302 "/signals/$BAD_SIGNAL_ID/run/"
[ "$(latest_run_status "$BAD_SIGNAL_ID")" = "needs_revision" ] || fail "坏输出运行状态应为 needs_revision"
assert_get_contains "$JAR" "/signals/$BAD_SIGNAL_ID/?notice=run_revision" "需修订"
assert_get_contains "$JAR" "/signals/$BAD_SIGNAL_ID/" "data-run-checks"
assert_get_contains "$JAR" "/signals/$BAD_SIGNAL_ID/" "结构错误"
assert_get_not_contains "$JAR" "/signals/$BAD_SIGNAL_ID/" "data-run-adopt"
ok "模型坏输出 -> needs_revision（列出校验错误，无采纳按钮）"

# ── 12) 跨范围账号 403 + 审计 + 无写入 ──────────────────────────────────────
login_jar "$JAR2" "flow_other"
assert_get_not_contains "$JAR2" "/signals/" "金路径期货 AI 团队信号"
CODE="$(curl -sS -b "$JAR2" -o /dev/null -w '%{http_code}' "$BASE/signals/$SIGNAL_ID/")"
[ "$CODE" = "403" ] || fail "跨范围访问信号详情期望 403，实际 $CODE"
BEFORE_DENIED="$(count_audit_denied)"
fetch_csrf "$JAR2" "/signals/new/"
post_expect "$JAR2" 403 "/signals/$BAD_SIGNAL_ID/run/"
AFTER_DENIED="$(count_audit_denied)"
[ "$AFTER_DENIED" -gt "$BEFORE_DENIED" ] || fail "跨范围 POST 应写入 permission_denied 审计"
[ "$(latest_run_status "$BAD_SIGNAL_ID")" = "needs_revision" ] || fail "跨范围 POST 不应新增运行"
ok "跨范围账号 403 + permission_denied 审计 + 无写入"

# ── 13) LLM 网关不可用 → failed 且无可用结论 ───────────────────────────────
if [ -n "$MOCK_PID" ] && kill -0 "$MOCK_PID" 2>/dev/null; then
  kill "$MOCK_PID" 2>/dev/null || true
  wait "$MOCK_PID" 2>/dev/null || true
fi
MOCK_PID=""
fetch_csrf "$JAR" "/signals/new/"
post_expect "$JAR" 302 "/signals/new/" --data-urlencode "material=网关失败测试信号：某期货公司信号。"
FAIL_SIGNAL_ID="$(sql_value "select id from signals_marketsignal where raw_material like '网关失败测试信号%'")"
[ -n "$FAIL_SIGNAL_ID" ] || fail "未找到网关失败测试信号"
fetch_csrf "$JAR" "/signals/$FAIL_SIGNAL_ID/"
post_expect "$JAR" 302 "/signals/$FAIL_SIGNAL_ID/run/"
[ "$(latest_run_status "$FAIL_SIGNAL_ID")" = "failed" ] || fail "网关失败运行状态应为 failed"
[ "$(sql_value "select length(output_payload) from signals_signalassessmentrun where signal_id=$FAIL_SIGNAL_ID order by version desc limit 1")" = "2" ] || fail "网关失败运行的输出必须为空对象"
assert_get_contains "$JAR" "/signals/$FAIL_SIGNAL_ID/?notice=run_failed" "判断失败"
assert_get_not_contains "$JAR" "/signals/$FAIL_SIGNAL_ID/" "data-run-adopt"
ok "LLM 网关不可用 -> failed（无可用结论，无采纳按钮）"

# ── 14) server.log 无 500 ───────────────────────────────────────────────────
if grep -q " 500 " "$WORK_DIR/server.log"; then
  tail -n 60 "$WORK_DIR/server.log" >&2 || true
  fail "server.log 出现 500 响应"
fi
ok "server.log 无 500"

echo ""
echo "ALL CHECKS PASSED ($PASS_COUNT checks)"
