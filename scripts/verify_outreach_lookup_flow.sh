#!/usr/bin/env bash
# 自动查找联系方式 · 金路径验收（契约 #70 AC-5）
# 隔离临时目录 + 临时 SQLite + seed_demo + 本地 mock LLM 网关（生成 4 轮序列）
# + 本地 mock 第三方数据网关（HRP_CONTACT_PROVIDER=http_json 真实 HTTP 适配）
# + 假 Maigret（HRP_MAIGRET_BIN）+ 本地 runserver + curl（CSRF）。
# 覆盖：未登录 302 无写入、登录、新建仅姓名目标、不勾来源 400 无落库、
#       公开网页 SSRF 拒绝以可读错误呈现、A/B/C 同时运行（部分失败隔离/候选落库/不自动写目标）、
#       采纳邮箱/领英/GitHub/其他社交、忽略候选（忽略后不可采纳）、
#       生成 4 轮序列（社交轮选领英）/确认/标记第 1 轮已发送、
#       另一目标采纳电话（状态=已拿电话/事件含来源/后续生成被拒）、
#       未配置第三方提示不落假数据、跨范围 403+审计无写入、跨目标候选 404、
#       server.log 无 500。
# 不读取/不修改 django/db.sqlite3；不发起真实外部 API/社交平台请求。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$ROOT/django"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-lookup-XXXXXX")"
SERVER_PID=""
MOCK_PID=""
LOOKUP_PID=""
PASS_COUNT=0
JAR="$WORK_DIR/jar"
JAR2="$WORK_DIR/jar2"

cleanup() {
  for pid in "$SERVER_PID" "$MOCK_PID" "$LOOKUP_PID"; do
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
LOOKUP_PORT="$(free_port)"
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
export HRP_CONTACT_PROVIDER="http_json"
export HRP_CONTACT_PROVIDER_BASE_URL="http://127.0.0.1:$LOOKUP_PORT/contact/enrich"
export HRP_CONTACT_PROVIDER_TIMEOUT="10"
unset HRP_CONTACT_PROVIDER_API_KEY 2>/dev/null || true
unset HRP_PDL_API_KEY 2>/dev/null || true
unset HRP_PDL_BASE_URL 2>/dev/null || true
unset HRP_LEAD_SEARCH_PROVIDER 2>/dev/null || true
unset HRP_LEAD_SEARCH_BASE_URL 2>/dev/null || true
unset HRP_LEAD_SEARCH_API_KEY 2>/dev/null || true
unset HRP_LEAD_SEARCH_TIMEOUT 2>/dev/null || true
unset HRP_OUTREACH_SEND_ENABLED 2>/dev/null || true
unset HRP_SMTP_HOST 2>/dev/null || true
unset HRP_SMTP_PORT 2>/dev/null || true
unset HRP_SMTP_USER 2>/dev/null || true
unset HRP_SMTP_PASSWORD 2>/dev/null || true
unset HRP_SMTP_FROM 2>/dev/null || true
unset HRP_SMTP_USE_TLS 2>/dev/null || true
unset HRP_SMTP_TIMEOUT 2>/dev/null || true

# 假 Maigret：仅在隔离临时目录生成可执行脚本，供社交检索来源调用
FAKE_MAIGRET="$WORK_DIR/fake-maigret"
cat >"$FAKE_MAIGRET" <<'PY'
#!/usr/bin/env python3
import json
import sys
from pathlib import Path

args = sys.argv[1:]
username = next((a for a in args if not a.startswith("-")), "")
folder = args[args.index("--folderoutput") + 1] if "--folderoutput" in args else "."
content = {
    "LinkedIn": {
        "rank": 5,
        "status": {
            "site_name": "LinkedIn",
            "url": f"https://www.linkedin.com/in/{username}",
            "status": "Claimed",
        },
    },
    "GitHub": {
        "rank": 10,
        "status": {
            "site_name": "GitHub",
            "url": f"https://github.com/{username}",
            "status": "Claimed",
        },
    },
    "X": {
        "rank": 20,
        "status": {
            "site_name": "X",
            "url": f"https://x.com/{username}",
            "status": "Claimed",
        },
    },
}
Path(folder, f"report_{username}_simple.json").write_text(
    json.dumps(content, ensure_ascii=False), encoding="utf-8"
)
PY
chmod +x "$FAKE_MAIGRET"
export HRP_MAIGRET_BIN="$FAKE_MAIGRET"
export HRP_MAIGRET_TIMEOUT="10"
export HRP_MAIGRET_SITE_TIMEOUT="3"
export HRP_MAIGRET_TOP_SITES="10"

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
python3 "$ROOT/scripts/mock_lookup_gateway.py" --host 127.0.0.1 --port "$LOOKUP_PORT" \
  >"$WORK_DIR/lookup.log" 2>&1 &
LOOKUP_PID=$!
MOCK_READY=0
for _ in $(seq 1 60); do
  if curl -fsS -o /dev/null "http://127.0.0.1:$MOCK_PORT/health" 2>/dev/null \
    && curl -fsS -o /dev/null "http://127.0.0.1:$LOOKUP_PORT/health" 2>/dev/null; then
    MOCK_READY=1
    break
  fi
  sleep 0.2
done
if [ "$MOCK_READY" != "1" ]; then
  tail -n 20 "$WORK_DIR/mock.log" >&2 || true
  tail -n 20 "$WORK_DIR/lookup.log" >&2 || true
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

# ── helpers ─────────────────────────────────────────────────────────────────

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

count_candidates() { # target_id
  sql_value "select count(*) from outreach_outreachlookupcandidate where target_id=$1"
}

count_pending() { # target_id
  sql_value "select count(*) from outreach_outreachlookupcandidate where target_id=$1 and status='pending'"
}

count_runs() {
  sql_value "select count(*) from outreach_outreachlookuprun"
}

count_audit() { # action
  sql_value "select count(*) from audit_auditlog where action='$1'"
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
    head -c 1500 "$WORK_DIR/resp.html" >&2 || true
    echo "" >&2
    fail "POST $path 期望 ${expected}，实际 ${code}"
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

candidate_id() { # target_id source kind value
  sql_value "select id from outreach_outreachlookupcandidate where target_id=$1 and source='$2' and kind='$3' and value='$4' limit 1"
}

post_lookup() { # jar target_id [extra curl args...]
  local jar="$1" target_id="$2"
  shift 2
  fetch_csrf "$jar" "/outreach/$target_id/"
  post_expect "$jar" 302 "/outreach/$target_id/lookup/" "$@"
}

# ── 1) 未登录 → 302 且无写入 ────────────────────────────────────────────────
SEED_TARGET_ID="$(sql_value "select id from outreach_outreachtarget where name='林嘉' limit 1")"
[ -n "$SEED_TARGET_ID" ] || fail "seed_demo 未注入演示目标"
CODE="$(curl -sS -o /dev/null -w '%{http_code}' "$BASE/outreach/")"
[ "$CODE" = "302" ] || fail "未登录访问 /outreach/ 期望 302，实际 $CODE"
curl -sS -c "$JAR" -o "$WORK_DIR/anon_login.html" "$BASE/login/"
ANON_TOKEN="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/anon_login.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
[ -n "$ANON_TOKEN" ] || fail "登录页缺少 csrfmiddlewaretoken"
CODE="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR" -c "$JAR" -X POST \
  -H "Referer: $BASE/login/" \
  --data-urlencode "csrfmiddlewaretoken=$ANON_TOKEN" \
  "$BASE/outreach/$SEED_TARGET_ID/lookup/")"
[ "$CODE" = "302" ] || fail "未登录 POST lookup 期望 302，实际 $CODE"
[ "$(count_runs)" = "0" ] || fail "未登录 POST lookup 不应落库"
ok "未登录访问 /outreach/ 与 POST lookup -> 302 且无写入"

# ── 2) 登录 ─────────────────────────────────────────────────────────────────
login_jar "$JAR" "$DEMO_USER"
ok "登录成功 ($DEMO_USER)"

# ── 3) 新建仅姓名目标「周明」 ───────────────────────────────────────────────
fetch_csrf "$JAR" "/outreach/new/"
post_expect "$JAR" 302 "/outreach/new/" --data-urlencode "name=周明"
ZHOU_ID="$(sql_value "select id from outreach_outreachtarget where name='周明'")"
[ -n "$ZHOU_ID" ] || fail "未找到新目标 周明"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/?notice=target_created" "data-outreach-lookup"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "data-lookup-form"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "data-lookup-empty"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "已配置第三方数据服务：http_json"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "自动查找结果只作为待人工核实候选"
assert_get_not_contains "$JAR" "/outreach/$ZHOU_ID/" "系统不会自动抓取社交平台或猜测联系方式"
ok "新建仅姓名目标 -> 详情页含自动查找面板与第三方配置状态"

# ── 4) 负例：不勾来源 → 400 且不落库 ───────────────────────────────────────
BEFORE_RUNS="$(count_runs)"
fetch_csrf "$JAR" "/outreach/$ZHOU_ID/"
post_expect "$JAR" 400 "/outreach/$ZHOU_ID/lookup/"
grep -Fq "请至少选择一种查找来源" "$WORK_DIR/resp.html" || fail "空来源错误提示不符合预期"
[ "$(count_runs)" = "$BEFORE_RUNS" ] || fail "空来源不应创建 run"
ok "不勾来源 -> 400 且不落库"

# ── 5) 公开网页 SSRF 负例：可读错误、不产生候选 ─────────────────────────────
post_lookup "$JAR" "$ZHOU_ID" --data-urlencode "sources=public_web" \
  --data-urlencode "public_urls=http://127.0.0.1:$PORT/internal"
case "$(location_header)" in
  *"/outreach/$ZHOU_ID/?notice=lookup_run"*) ;;
  *) fail "公开网页查找重定向 Location 不符: $(location_header)" ;;
esac
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/?notice=lookup_run" "data-lookup-run"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" 'data-lookup-error-source="public_web"'
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "仅支持公网"
[ "$(count_candidates "$ZHOU_ID")" = "0" ] || fail "SSRF 链接不应产生候选"
ok "公开网页 SSRF 拒绝 -> 可读错误展示且无候选"

# ── 6) A/B/C 同时运行：部分失败隔离 + 候选落库 + 不自动写目标 ───────────────
post_lookup "$JAR" "$ZHOU_ID" \
  --data-urlencode "sources=public_web" \
  --data-urlencode "sources=third_party" \
  --data-urlencode "sources=social" \
  --data-urlencode "public_urls=http://127.0.0.1:$PORT/internal" \
  --data-urlencode "usernames=zhouming-demo"
case "$(location_header)" in
  *"/outreach/$ZHOU_ID/?notice=lookup_run"*) ;;
  *) fail "A/B/C 查找重定向 Location 不符" ;;
esac
# 第三方 3（email/linkedin/social/X） + 社交 3（linkedin/github/X）= 6
[ "$(count_candidates "$ZHOU_ID")" = "6" ] || fail "期望 6 条候选，实际 $(count_candidates "$ZHOU_ID")"
[ "$(sql_value "select count(distinct source) from outreach_outreachlookupcandidate where target_id=$ZHOU_ID and source in ('third_party','social')")" = "2" ] || fail "候选来源应含 third_party 与 social"
[ "$(sql_value "select count(*) from outreach_outreachlookupcandidate where target_id=$ZHOU_ID and status='pending'")" = "6" ] || fail "候选应全部为待确认"
[ "$(sql_value "select count(*) from outreach_outreachlookupcandidate where target_id=$ZHOU_ID and provider='http_json'")" = "3" ] || fail "第三方候选 provider 应为 http_json"
[ "$(sql_value "select count(*) from outreach_outreachlookupcandidate where target_id=$ZHOU_ID and provider='maigret'")" = "3" ] || fail "社交候选 provider 应为 maigret"
[ "$(sql_value "select count(*) from outreach_outreachtarget where id=$ZHOU_ID and email='' and linkedin_url='' and github_url='' and social_profiles='[]' and status='new'")" = "1" ] || fail "查找不应自动写目标字段或改变状态"
[ "$(sql_value "select errors from outreach_outreachlookuprun where target_id=$ZHOU_ID order by id desc limit 1")" != "[]" ] || fail "最近 run 应记录公开网页 SSRF 错误"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "data-lookup-candidate"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "data-lookup-errors"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "仅支持公网"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "http_json"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "maigret"
assert_get_not_contains "$JAR" "/outreach/$ZHOU_ID/" "data-candidate-demo"
ok "A/B/C 同时运行 -> 部分失败隔离（公开网页错误）+ 第三方/社交候选 6 条落库且不写目标"

# ── 7) 采纳邮箱 / 领英 / GitHub / 其他社交 ──────────────────────────────────
EMAIL_CID="$(candidate_id "$ZHOU_ID" third_party email zhou.ming@example.com)"
LINKEDIN_CID="$(candidate_id "$ZHOU_ID" third_party linkedin https://www.linkedin.com/in/zhouming-demo)"
GITHUB_CID="$(candidate_id "$ZHOU_ID" social github https://github.com/zhouming-demo)"
SOCIAL_CID="$(candidate_id "$ZHOU_ID" third_party social https://x.com/zhouming_demo)"
for cid in "$EMAIL_CID" "$LINKEDIN_CID" "$GITHUB_CID" "$SOCIAL_CID"; do
  [ -n "$cid" ] || fail "缺少预期候选（id 为空）"
  fetch_csrf "$JAR" "/outreach/$ZHOU_ID/"
  post_expect "$JAR" 302 "/outreach/$ZHOU_ID/lookup/candidates/$cid/adopt/"
  case "$(location_header)" in
    *"/outreach/$ZHOU_ID/?notice=lookup_adopt"*) ;;
    *) fail "采纳候选重定向 Location 不符: $(location_header)" ;;
  esac
done
[ "$(sql_value "select email from outreach_outreachtarget where id=$ZHOU_ID")" = "zhou.ming@example.com" ] || fail "采纳邮箱未写入目标"
[ "$(sql_value "select linkedin_url from outreach_outreachtarget where id=$ZHOU_ID")" = "https://www.linkedin.com/in/zhouming-demo" ] || fail "采纳领英未写入目标"
[ "$(sql_value "select github_url from outreach_outreachtarget where id=$ZHOU_ID")" = "https://github.com/zhouming-demo" ] || fail "采纳 GitHub 未写入目标"
[ "$(sql_value "select count(*) from outreach_outreachlookupcandidate where id=$SOCIAL_CID and status='adopted'")" = "1" ] || fail "社交候选应为已采纳"
[ "$(sql_value "select count(*) from outreach_outreachtarget where id=$ZHOU_ID and social_profiles like '%x.com/zhouming_demo%'")" = "1" ] || fail "其他社交主页未写入目标: $(sql_value "select social_profiles from outreach_outreachtarget where id=$ZHOU_ID")"
[ "$(count_audit outreach_lookup_candidate_adopt)" = "4" ] || fail "采纳审计应为 4 次"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/?notice=lookup_adopt" "候选已采纳并写入目标"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "data-social-profile-link"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" "data-lookup-processed"
ok "采纳邮箱/领英/GitHub/其他社交 -> 写入目标字段、social_profiles 展示、审计 4 次"

# ── 8) 忽略候选 + 已忽略不可采纳 ────────────────────────────────────────────
DISMISS_CID="$(candidate_id "$ZHOU_ID" social social https://x.com/zhouming-demo)"
[ -n "$DISMISS_CID" ] || fail "缺少可忽略候选"
fetch_csrf "$JAR" "/outreach/$ZHOU_ID/"
post_expect "$JAR" 302 "/outreach/$ZHOU_ID/lookup/candidates/$DISMISS_CID/dismiss/"
[ "$(sql_value "select status from outreach_outreachlookupcandidate where id=$DISMISS_CID")" = "dismissed" ] || fail "忽略候选状态应为 dismissed"
[ "$(count_audit outreach_lookup_candidate_dismiss)" = "1" ] || fail "忽略审计应为 1 次"
[ "$(count_pending "$ZHOU_ID")" = "1" ] || fail "忽略后待确认应为 1 条"
fetch_csrf "$JAR" "/outreach/$ZHOU_ID/"
post_expect "$JAR" 400 "/outreach/$ZHOU_ID/lookup/candidates/$DISMISS_CID/adopt/"
grep -Fq "该候选已忽略，不能采纳" "$WORK_DIR/resp.html" || fail "忽略后再采纳错误提示不符合预期"
[ "$(sql_value "select status from outreach_outreachlookupcandidate where id=$DISMISS_CID")" = "dismissed" ] || fail "已忽略候选状态不应被改变"
ok "忽略候选 -> dismissed 且再采纳 400 无副作用"

# ── 9) 生成 4 轮序列（社交轮选领英）/ 确认 / 标记第 1 轮已发送 ───────────────
fetch_csrf "$JAR" "/outreach/$ZHOU_ID/"
post_expect "$JAR" 302 "/outreach/$ZHOU_ID/generate/"
SEQ_ID="$(sql_value "select id from outreach_outreachsequence where target_id=$ZHOU_ID order by id desc limit 1")"
[ -n "$SEQ_ID" ] || fail "生成序列失败"
[ "$(sql_value "select count(*) from outreach_outreachtouch where target_id=$ZHOU_ID and sequence_id=$SEQ_ID")" = "4" ] || fail "应有 4 轮触达"
[ "$(sql_value "select channel from outreach_outreachtouch where target_id=$ZHOU_ID and sequence_id=$SEQ_ID and round_no=2")" = "linkedin" ] || fail "第 2 轮渠道应为领英（已采纳领英）"
fetch_csrf "$JAR" "/outreach/$ZHOU_ID/"
post_expect "$JAR" 302 "/outreach/$ZHOU_ID/sequences/$SEQ_ID/confirm/"
[ "$(sql_value "select status from outreach_outreachtarget where id=$ZHOU_ID")" = "active" ] || fail "确认序列后目标应为 active"
TOUCH1_ID="$(sql_value "select id from outreach_outreachtouch where target_id=$ZHOU_ID and sequence_id=$SEQ_ID and round_no=1")"
fetch_csrf "$JAR" "/outreach/$ZHOU_ID/"
post_expect "$JAR" 302 "/outreach/$ZHOU_ID/touches/$TOUCH1_ID/send/"
[ "$(sql_value "select status from outreach_outreachtouch where id=$TOUCH1_ID")" = "sent" ] || fail "第 1 轮应标记为已发送"
[ "$(sql_value "select count(*) from outreach_outreachevent where target_id=$ZHOU_ID and kind='sent'")" = "1" ] || fail "应记录 1 条 sent 事件"
assert_get_contains "$JAR" "/outreach/$ZHOU_ID/" 'data-touch-status="sent"'
ok "采纳邮箱/社交后生成 4 轮序列（第 2 轮领英）-> 确认 -> 标记第 1 轮已发送"

# ── 10) 目标「陈岚」：采纳电话 → 已拿电话 + 事件来源 + 后续生成被拒 ─────────
fetch_csrf "$JAR" "/outreach/new/"
post_expect "$JAR" 302 "/outreach/new/" --data-urlencode "name=陈岚"
CHEN_ID="$(sql_value "select id from outreach_outreachtarget where name='陈岚'")"
[ -n "$CHEN_ID" ] || fail "未找到新目标 陈岚"
post_lookup "$JAR" "$CHEN_ID" --data-urlencode "sources=third_party"
[ "$(sql_value "select count(*) from outreach_outreachlookupcandidate where target_id=$CHEN_ID and kind='phone' and value='+86 138 0000 1234' and status='pending'")" = "1" ] || fail "陈岚应有 1 条待确认电话候选"
[ "$(sql_value "select phone from outreach_outreachtarget where id=$CHEN_ID")" = "" ] || fail "查找不应自动写入电话"
PHONE_CID="$(candidate_id "$CHEN_ID" third_party phone "+86 138 0000 1234")"
fetch_csrf "$JAR" "/outreach/$CHEN_ID/"
post_expect "$JAR" 302 "/outreach/$CHEN_ID/lookup/candidates/$PHONE_CID/adopt/"
[ "$(sql_value "select status from outreach_outreachtarget where id=$CHEN_ID")" = "phone_obtained" ] || fail "采纳电话后目标应为 phone_obtained"
[ "$(sql_value "select phone from outreach_outreachtarget where id=$CHEN_ID")" = "+86 138 0000 1234" ] || fail "采纳电话未写入目标"
[ "$(sql_value "select count(*) from outreach_outreachlookupcandidate where id=$PHONE_CID and status='adopted'")" = "1" ] || fail "电话候选应为已采纳"
[ "$(sql_value "select count(*) from outreach_outreachevent where target_id=$CHEN_ID and kind='phone_obtained' and phone='+86 138 0000 1234' and detail like '%自动查找采纳%' and detail like '%第三方数据%'")" = "1" ] || fail "电话事件应含来源说明"
assert_get_contains "$JAR" "/outreach/$CHEN_ID/?notice=lookup_adopt" 'data-target-status="phone_obtained"'
assert_get_contains "$JAR" "/outreach/$CHEN_ID/" "data-target-stopped"
assert_get_contains "$JAR" "/outreach/$CHEN_ID/" "data-event-kind=\"phone_obtained\""
fetch_csrf "$JAR" "/outreach/$CHEN_ID/"
post_expect "$JAR" 400 "/outreach/$CHEN_ID/generate/"
grep -Fq "目标已停止触达" "$WORK_DIR/resp.html" || fail "已拿电话目标生成应 400"
ok "采纳电话 -> phone_obtained/号码/事件含来源，后续生成 400"

# ── 11) 负例：跨范围 403 + permission_denied 审计 + 无写入 ──────────────────
PENDING_CID="$(sql_value "select id from outreach_outreachlookupcandidate where target_id=$ZHOU_ID and status='pending' limit 1")"
[ -n "$PENDING_CID" ] || fail "缺少待确认候选（跨范围负例）"
login_jar "$JAR2" "flow_other"
DENIED_BEFORE="$(count_audit permission_denied)"
BEFORE_RUNS="$(count_runs)"
fetch_csrf "$JAR2" "/outreach/"
CODE="$(curl -sS -b "$JAR2" -c "$JAR2" -o /dev/null -w '%{http_code}' \
  -H "Referer: $BASE/outreach/" \
  --data-urlencode "csrfmiddlewaretoken=$CSRF" \
  --data-urlencode "sources=third_party" \
  "$BASE/outreach/$ZHOU_ID/lookup/")"
[ "$CODE" = "403" ] || fail "跨范围 POST lookup 期望 403，实际 $CODE"
fetch_csrf "$JAR2" "/outreach/"
CODE="$(curl -sS -b "$JAR2" -c "$JAR2" -o /dev/null -w '%{http_code}' \
  -H "Referer: $BASE/outreach/" \
  --data-urlencode "csrfmiddlewaretoken=$CSRF" \
  "$BASE/outreach/$ZHOU_ID/lookup/candidates/$PENDING_CID/adopt/")"
[ "$CODE" = "403" ] || fail "跨范围 POST adopt 期望 403，实际 $CODE"
[ "$(count_audit permission_denied)" -ge "$((DENIED_BEFORE + 2))" ] || fail "跨范围应写 permission_denied 审计"
[ "$(count_runs)" = "$BEFORE_RUNS" ] || fail "跨范围 POST lookup 不应落库"
[ "$(sql_value "select status from outreach_outreachlookupcandidate where id=$PENDING_CID")" = "pending" ] || fail "跨范围 adopt 不应改变候选状态"
ok "跨范围 POST lookup/adopt -> 403 + permission_denied 审计且无写入"

# ── 12) 负例：跨目标候选 404 ────────────────────────────────────────────────
fetch_csrf "$JAR" "/outreach/$ZHOU_ID/"
post_expect "$JAR" 404 "/outreach/$ZHOU_ID/lookup/candidates/$PHONE_CID/adopt/"
grep -Fq "候选不存在" "$WORK_DIR/resp.html" || fail "跨目标候选错误提示不符合预期"
ok "跨目标候选采纳 -> 404「候选不存在」"

# ── 13) 负例：未配置第三方 → 可读提示且不落假数据 ───────────────────────────
UNCONF_OUT="$(env -u HRP_CONTACT_PROVIDER -u HRP_CONTACT_PROVIDER_BASE_URL -u HRP_PDL_API_KEY \
  uv run python manage.py shell -c "
from hrp.accounts.models import User
from hrp.outreach.models import OutreachTarget
from hrp.outreach.lookup_services import run_lookup
u = User.objects.get(username='demo_consultant')
t = OutreachTarget.objects.get(name='陈岚')
before = t.lookup_candidates.count()
run = run_lookup(target=t, user=u, sources=['third_party'])
print(run.errors[0]['message'])
print(t.lookup_candidates.count() == before)
")"
grep -q "未配置第三方数据服务" <<<"$UNCONF_OUT" || fail "未配置第三方提示不符合预期: $UNCONF_OUT"
grep -q "True" <<<"$UNCONF_OUT" || fail "未配置第三方不应产生任何候选"
[ "$(sql_value "select count(*) from outreach_outreachlookupcandidate where target_id=$CHEN_ID and provider like 'fake%'")" = "0" ] || fail "未配置时不应回退 fake"
ok "未配置第三方 -> 可读提示且不落假数据"

# ── 14) server.log 无 500 ───────────────────────────────────────────────────
if grep -Eq " 500 " "$WORK_DIR/server.log"; then
  tail -n 40 "$WORK_DIR/server.log" >&2 || true
  fail "server.log 出现 500"
fi
ok "server.log 无 500"

echo "ALL ${PASS_COUNT} CHECKS PASSED"
