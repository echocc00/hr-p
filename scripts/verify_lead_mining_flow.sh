#!/usr/bin/env bash
# 职位线索挖掘 · 金路径验收（AC-5）
# 隔离临时目录 + 临时 SQLite + 本地 mock 网关（OpenAI 兼容真实 HTTP，含 lead_match）+ 假搜索夹具
# + 本地 runserver + curl 登录（CSRF）。
# 覆盖：未登录 302、登录、缺 JD 正文导入 400 不落库、链接导入选项与内网/非法协议拒绝、
#       实抓猎聘默认关闭不写入、合法粘贴导入（含重复导入不新增）、
#       列表/详情（特征/查询/钩子）、开始比对（mock 网关真实 HTTP）→ 候选（幻觉/坏 URL 丢弃）、
#       确认候选、重读已确认、确认不存在候选 404、转案件 → 案件详情含 JD + 线索回链、
#       重复转案件幂等、跨范围账号 403 + 审计 + 无写入、LLM 网关失败 502 且无新增 run/候选。
# 不读取/不修改 django/db.sqlite3；不打印密码；不实抓猎聘。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$ROOT/django"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-leads-XXXXXX")"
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
unset HRP_LEAD_SEARCH_PROVIDER 2>/dev/null || true
unset HRP_LEAD_SEARCH_BASE_URL 2>/dev/null || true
unset HRP_LEAD_SEARCH_API_KEY 2>/dev/null || true
unset HRP_LEAD_SEARCH_TIMEOUT 2>/dev/null || true
unset HRP_LIEPIN_ENABLED 2>/dev/null || true
unset HRP_LIEPIN_COOKIE 2>/dev/null || true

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
  tail -n 30 "$WORK_DIR/server.log" >&2 || true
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

count_leads() {
  sql_value "select count(*) from leads_leadpost"
}

count_cases() {
  sql_value "select count(*) from cases_case"
}

count_runs() { # lead_id
  sql_value "select count(*) from leads_leadmatchrun where lead_id=$1"
}

count_candidates() { # lead_id
  sql_value "select count(*) from leads_employercandidate where lead_id=$1"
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
    -H "Referer: $BASE/leads/" \
    --data-urlencode "csrfmiddlewaretoken=$CSRF" "$@" "$BASE$path")"
  [ "$code" = "$expected" ] || {
    head -c 800 "$WORK_DIR/resp.html" >&2 || true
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

# ── 1) 未登录 → 302 登录页 ──────────────────────────────────────────────────
SEED_LEAD_ID="$(sql_value "select id from leads_leadpost where title like '%量化研究员%' limit 1")"
[ -n "$SEED_LEAD_ID" ] || fail "seed_demo 未注入演示线索"
CODE="$(curl -sS -o /dev/null -w '%{http_code}' "$BASE/leads/")"
[ "$CODE" = "302" ] || fail "未登录访问 /leads/ 期望 302，实际 $CODE"
curl -sS -c "$JAR" -o "$WORK_DIR/anon_login.html" "$BASE/login/"
ANON_TOKEN="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/anon_login.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
[ -n "$ANON_TOKEN" ] || fail "登录页缺少 csrfmiddlewaretoken（未登录 POST 场景）"
CODE="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR" -c "$JAR" -X POST \
  -H "Referer: $BASE/login/" \
  --data-urlencode "csrfmiddlewaretoken=$ANON_TOKEN" \
  "$BASE/leads/$SEED_LEAD_ID/match/")"
[ "$CODE" = "302" ] || fail "未登录 POST match 期望 302，实际 $CODE"
[ "$(count_runs "$SEED_LEAD_ID")" = "0" ] || fail "未登录 POST 不应创建比对"
ok "未登录访问 /leads/ 与 POST match -> 302 且无写入"

# ── 2) 登录（带 CSRF）──────────────────────────────────────────────────────
curl -sS -c "$JAR" -o "$WORK_DIR/login.html" "$BASE/login/"
TOKEN="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/login.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
[ -n "$TOKEN" ] || fail "登录页缺少 csrfmiddlewaretoken"
LOGIN_CODE="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR" -c "$JAR" \
  -H "Referer: $BASE/login/" \
  --data-urlencode "csrfmiddlewaretoken=$TOKEN" \
  --data-urlencode "username=$DEMO_USER" \
  --data-urlencode "password=$DEMO_PASSWORD" \
  --data-urlencode "next=/" \
  "$BASE/login/")"
[ "$LOGIN_CODE" = "302" ] || fail "登录 POST 期望 302，实际 $LOGIN_CODE"
ok "登录成功"

# ── 3) 负例：缺 JD 正文导入 → 400 且不落库 ─────────────────────────────────
BEFORE_LEADS="$(count_leads)"
fetch_csrf "$JAR" "/leads/import/"
post_expect "$JAR" 400 "/leads/import/" \
  --data-urlencode "source_kind=paste" \
  --data-urlencode "raw_text=标题：缺正文职位
城市：上海"
grep -Fq "缺少 JD 正文" "$WORK_DIR/resp.html" || fail "缺正文导入错误提示不符合预期"
[ "$(count_leads)" = "$BEFORE_LEADS" ] || fail "缺正文导入不应落库"
ok "缺 JD 正文导入 -> 400 且不落库"

# ── 3b) 链接导入：页面含链接选项；负例拒绝非 http/内网地址且不落库 ─────────
assert_get_contains "$JAR" "/leads/import/" 'value="url"'
assert_get_contains "$JAR" "/leads/import/" "链接导入"
fetch_csrf "$JAR" "/leads/import/"
post_expect "$JAR" 400 "/leads/import/" \
  --data-urlencode "source_kind=url" \
  --data-urlencode "raw_text=file:///etc/passwd"
grep -Fq "http/https" "$WORK_DIR/resp.html" || fail "非法协议链接错误提示不符合预期"
[ "$(count_leads)" = "$BEFORE_LEADS" ] || fail "非法协议链接不应落库"
fetch_csrf "$JAR" "/leads/import/"
post_expect "$JAR" 400 "/leads/import/" \
  --data-urlencode "source_kind=url" \
  --data-urlencode "raw_text=http://127.0.0.1/job"
grep -Fq "公网" "$WORK_DIR/resp.html" || fail "内网链接错误提示不符合预期"
[ "$(count_leads)" = "$BEFORE_LEADS" ] || fail "内网链接不应落库"
ok "链接导入选项可见 + 拒绝 file:// 与内网地址 -> 400 且不落库"

# ── 3c) 实抓猎聘默认关闭：管理命令报错且不写入批次 ─────────────────────────
BEFORE_BATCHES="$(sql_value "select count(*) from leads_leadcrawlbatch")"
if uv run python manage.py crawl_liepin_leads --keyword 量化 --city 上海 >"$WORK_DIR/crawl.log" 2>&1; then
  fail "实抓默认关闭时管理命令不应成功"
fi
grep -Fq "默认关闭" "$WORK_DIR/crawl.log" || fail "实抓默认关闭错误提示不符合预期"
[ "$(sql_value "select count(*) from leads_leadcrawlbatch")" = "$BEFORE_BATCHES" ] || fail "实抓默认关闭不应写入批次"
ok "实抓猎聘默认关闭 -> 管理命令报错且无写入"

# ── 4) 合法导入（含重复导入不新增）────────────────────────────────────────
IMPORT_TEXT="标题：量化研究员（金路径导入）
发布猎头：某匿名猎头
城市：上海
学历：硕士
经验：3-5年
来源：https://example.com/liepin/flow-quant-001
职位描述：
负责期货、期权量化策略研究与交易模型开发。
熟悉 Python 与数据分析，3 年以上相关经验，硕士学历。"
fetch_csrf "$JAR" "/leads/import/"
post_expect "$JAR" 302 "/leads/import/" \
  --data-urlencode "source_kind=paste" \
  --data-urlencode "raw_text=$IMPORT_TEXT"
LOC="$(location_header)"
case "$LOC" in
  *"/leads/?imported=1&duplicates=0"*) ;;
  *) fail "导入成功重定向 Location 不符: $LOC" ;;
esac
[ "$(count_leads)" = "$((BEFORE_LEADS + 1))" ] || fail "合法导入后线索数应 +1"
LEAD_ID="$(sql_value "select id from leads_leadpost where source_url='https://example.com/liepin/flow-quant-001'")"
[ -n "$LEAD_ID" ] || fail "未找到导入的线索"
assert_get_contains "$JAR" "/leads/" "量化研究员（金路径导入）"
assert_get_contains "$JAR" "/leads/" "data-lead-id=\"$LEAD_ID\""

fetch_csrf "$JAR" "/leads/import/"
post_expect "$JAR" 302 "/leads/import/" \
  --data-urlencode "source_kind=paste" \
  --data-urlencode "raw_text=$IMPORT_TEXT"
LOC="$(location_header)"
case "$LOC" in
  *"/leads/?imported=0&duplicates=1"*) ;;
  *) fail "重复导入重定向 Location 不符: $LOC" ;;
esac
[ "$(count_leads)" = "$((BEFORE_LEADS + 1))" ] || fail "重复导入不应新增线索"
assert_get_contains "$JAR" "/leads/?imported=0&duplicates=1" "跳过重复 1 条"
ok "合法导入 + 重复导入不新增（计数 $((BEFORE_LEADS + 1))）"

# ── 5) 详情页（特征/查询/钩子）─────────────────────────────────────────────
assert_get_contains "$JAR" "/leads/$LEAD_ID/" 'data-lead-status="new"'
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-match-form"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "JD 特征与搜索查询"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "负责期货、期权量化策略研究与交易模型开发"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "搜索查询"
ok "线索详情 200（特征/查询/比对表单）"

# ── 6) 开始 AI 比对（mock 网关真实 HTTP）→ 候选（幻觉/坏 URL 丢弃）────────
fetch_csrf "$JAR" "/leads/$LEAD_ID/"
post_expect "$JAR" 302 "/leads/$LEAD_ID/match/"
LOC="$(location_header)"
case "$LOC" in
  *"/leads/$LEAD_ID/?notice=match"*) ;;
  *) fail "比对重定向 Location 不符: $LOC" ;;
esac
[ "$(count_runs "$LEAD_ID")" = "1" ] || fail "比对后应有 1 条 run"
[ "$(count_candidates "$LEAD_ID")" -ge 1 ] || fail "比对后应有候选雇主"
assert_get_contains "$JAR" "/leads/$LEAD_ID/?notice=match" 'data-lead-status="pending_confirm"'
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-candidate"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-candidate-confidence"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-candidate-score"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "置信度"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "匹配分"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "命中点"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-evidence-link"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "沪东期货有限公司"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "https://example.com/jobs/hudong-quant"
assert_get_not_contains "$JAR" "/leads/$LEAD_ID/" "不存在影子公司有限公司"
assert_get_not_contains "$JAR" "/leads/$LEAD_ID/" "evil.example.com"
ok "AI 比对 -> 候选可见（置信度/匹配分/命中点/证据链接；幻觉与非法 URL 已丢弃）"

# ── 7) 确认候选（同线索其余候选排他）──────────────────────────────────────
CAND_ID="$(sql_value "select id from leads_employercandidate where lead_id=$LEAD_ID and company='沪东期货有限公司'")"
[ -n "$CAND_ID" ] || fail "未找到沪东期货有限公司候选"
fetch_csrf "$JAR" "/leads/$LEAD_ID/"
post_expect "$JAR" 302 "/leads/$LEAD_ID/candidates/$CAND_ID/confirm/"
LOC="$(location_header)"
case "$LOC" in
  *"/leads/$LEAD_ID/?notice=confirm"*) ;;
  *) fail "确认候选重定向 Location 不符: $LOC" ;;
esac
[ "$(sql_value "select status from leads_leadpost where id=$LEAD_ID")" = "confirmed" ] || fail "确认候选后线索状态应为 confirmed"
[ "$(sql_value "select confirmed_company from leads_leadpost where id=$LEAD_ID")" = "沪东期货有限公司" ] || fail "confirmed_company 不符合预期"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" 'data-lead-status="confirmed"'
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-convert-form"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "沪东期货有限公司"
assert_get_not_contains "$JAR" "/leads/$LEAD_ID/" "data-confirm-form"
ok "确认候选 -> 线索已确认雇主，转案件表单出现（其余候选不再显示确认按钮）"

# ── 8) 负例：确认不存在候选 → 404 ─────────────────────────────────────────
fetch_csrf "$JAR" "/leads/$LEAD_ID/"
post_expect "$JAR" 404 "/leads/$LEAD_ID/candidates/999999/confirm/"
grep -Fq "候选雇主不存在" "$WORK_DIR/resp.html" || fail "不存在候选错误提示不符合预期"
ok "确认不存在候选 -> 404"

# ── 9) 转案件 → 案件详情含 JD + 线索回链；重复转案件幂等 ───────────────────
BEFORE_CASES="$(count_cases)"
fetch_csrf "$JAR" "/leads/$LEAD_ID/"
post_expect "$JAR" 302 "/leads/$LEAD_ID/convert/"
LOC="$(location_header)"
case "$LOC" in
  /cases/*/) CASE_ID="${LOC#/cases/}"; CASE_ID="${CASE_ID%/}" ;;
  *) fail "转案件重定向 Location 不符: $LOC" ;;
esac
[ -n "$CASE_ID" ] || fail "无法从 Location 解析案件 ID"
[ "$(count_cases)" = "$((BEFORE_CASES + 1))" ] || fail "转案件后案件数应 +1"
assert_get_contains "$JAR" "/cases/$CASE_ID/" "负责期货、期权量化策略研究与交易模型开发"
assert_get_contains "$JAR" "/cases/$CASE_ID/" "沪东期货有限公司"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" 'data-lead-status="converted"'
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "data-case-link"
assert_get_contains "$JAR" "/leads/$LEAD_ID/" "href=\"/cases/$CASE_ID/\""
assert_get_not_contains "$JAR" "/leads/$LEAD_ID/" "data-convert-form"

fetch_csrf "$JAR" "/leads/$LEAD_ID/"
post_expect "$JAR" 302 "/leads/$LEAD_ID/convert/"
LOC="$(location_header)"
[ "$LOC" = "/cases/$CASE_ID/" ] || fail "重复转案件应幂等返回同一案件，实际 Location: $LOC"
[ "$(count_cases)" = "$((BEFORE_CASES + 1))" ] || fail "重复转案件不应新增案件"
ok "转案件 -> /cases/$CASE_ID/（JD 已带入）+ 线索回链 converted；重复转案件幂等"

# ── 10) 跨范围账号 403 + 审计 + 无写入 ─────────────────────────────────────
curl -sS -c "$JAR2" -o "$WORK_DIR/login2.html" "$BASE/login/"
TOKEN2="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/login2.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
[ -n "$TOKEN2" ] || fail "登录页缺少 csrfmiddlewaretoken（跨范围账号）"
LOGIN2_CODE="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR2" -c "$JAR2" \
  -H "Referer: $BASE/login/" \
  --data-urlencode "csrfmiddlewaretoken=$TOKEN2" \
  --data-urlencode "username=flow_other" \
  --data-urlencode "password=$DEMO_PASSWORD" \
  --data-urlencode "next=/" \
  "$BASE/login/")"
[ "$LOGIN2_CODE" = "302" ] || fail "跨范围账号登录期望 302，实际 $LOGIN2_CODE"
assert_get_not_contains "$JAR2" "/leads/" "量化研究员（金路径导入）"
CODE="$(curl -sS -b "$JAR2" -o /dev/null -w '%{http_code}' "$BASE/leads/$LEAD_ID/")"
[ "$CODE" = "403" ] || fail "跨范围访问线索详情期望 403，实际 $CODE"
BEFORE_DENIED="$(count_audit_denied)"
fetch_csrf "$JAR2" "/leads/"
post_expect "$JAR2" 403 "/leads/$LEAD_ID/confirm-manual/" --data-urlencode "company=越权公司"
AFTER_DENIED="$(count_audit_denied)"
[ "$AFTER_DENIED" -gt "$BEFORE_DENIED" ] || fail "跨范围 POST 应写入 permission_denied 审计"
[ "$(sql_value "select confirmed_company from leads_leadpost where id=$LEAD_ID")" = "沪东期货有限公司" ] || fail "跨范围 POST 不应改写线索"
ok "跨范围账号 403 + permission_denied 审计 + 无写入"

# ── 11) LLM 网关失败 → 502 且无新增 run/候选 ───────────────────────────────
if [ -n "$MOCK_PID" ] && kill -0 "$MOCK_PID" 2>/dev/null; then
  kill "$MOCK_PID" 2>/dev/null || true
  wait "$MOCK_PID" 2>/dev/null || true
fi
MOCK_PID=""
FAIL_TEXT="标题：网关失败测试线索
发布猎头：某匿名猎头
城市：上海
来源：https://example.com/liepin/flow-fail-001
职位描述：负责期货量化策略研究与交易模型开发。"
fetch_csrf "$JAR" "/leads/import/"
post_expect "$JAR" 302 "/leads/import/" \
  --data-urlencode "source_kind=paste" \
  --data-urlencode "raw_text=$FAIL_TEXT"
FAIL_LEAD_ID="$(sql_value "select id from leads_leadpost where source_url='https://example.com/liepin/flow-fail-001'")"
[ -n "$FAIL_LEAD_ID" ] || fail "未找到网关失败测试线索"
fetch_csrf "$JAR" "/leads/$FAIL_LEAD_ID/"
post_expect "$JAR" 502 "/leads/$FAIL_LEAD_ID/match/"
grep -Fq "模型网关" "$WORK_DIR/resp.html" || fail "网关失败错误提示不符合预期"
[ "$(count_runs "$FAIL_LEAD_ID")" = "0" ] || fail "网关失败不应新增 run"
[ "$(count_candidates "$FAIL_LEAD_ID")" = "0" ] || fail "网关失败不应新增候选"
ok "LLM 网关失败 -> 502 且无半成品 run/候选"

# ── 12) server.log 无 500 ───────────────────────────────────────────────────
if grep -q " 500 " "$WORK_DIR/server.log"; then
  tail -n 40 "$WORK_DIR/server.log" >&2 || true
  fail "server.log 出现 500 响应"
fi
ok "server.log 无 500"

echo ""
echo "ALL CHECKS PASSED ($PASS_COUNT checks)"
