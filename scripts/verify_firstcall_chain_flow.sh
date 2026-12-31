#!/usr/bin/env bash
# 首轮深度沟通转化 5 节点链路 · 金路径验收（AC-5）
# 隔离临时目录 + 临时 SQLite + 本地 mock 网关（OpenAI 兼容真实 HTTP）+ 本地 runserver + curl 登录。
# 覆盖：缺料/跳步负例（400 且不落行）、5 节点生成与串联、来源覆盖与未知 key 丢弃、
#       判定回填、最终结果重读一致、上游重生成→下游过期→恢复、跨范围 403 且不写行、
#       社交平台来源类型 + Maigret 检索助手（假 CLI，只读不落库）+ 人工确认添加材料。
# 不读取/不修改 django/db.sqlite3；不打印密码；curl 日志只针本项目临时文件。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$ROOT/django"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-firstcall-XXXXXX")"
SERVER_PID=""
MOCK_PID=""
PASS_COUNT=0
JAR="$WORK_DIR/jar"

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

# 假 Maigret：仅在隔离临时目录生成可执行脚本，供节点 2 社交平台检索助手调用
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
    "GitHub": {
        "rank": 10,
        "status": {
            "site_name": "GitHub",
            "url": f"https://github.com/{username}",
            "status": "Claimed",
        },
    }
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

count_nodes() { # case_id node
  uv run python - "$1" "$2" <<'PY'
import os
import sqlite3
import sys

db = os.environ["DATABASE_URL"][len("sqlite:///"):]
con = sqlite3.connect(db)
row = con.execute(
    "select count(*) from firstcall_firstcallnode where case_id=? and node=?",
    (int(sys.argv[1]), sys.argv[2]),
).fetchone()
print(row[0])
PY
}

count_materials() { # case_id
  uv run python - "$1" <<'PY'
import os
import sqlite3
import sys

db = os.environ["DATABASE_URL"][len("sqlite:///"):]
con = sqlite3.connect(db)
row = con.execute(
    "select count(*) from firstcall_firstcallmaterial where case_id=?",
    (int(sys.argv[1]),),
).fetchone()
print(row[0])
PY
}

count_audit_denied() {
  uv run python - <<'PY'
import os
import sqlite3

db = os.environ["DATABASE_URL"][len("sqlite:///"):]
con = sqlite3.connect(db)
row = con.execute(
    "select count(*) from audit_auditlog where action='permission_denied'"
).fetchone()
print(row[0])
PY
}

CASE_ID="$(sql_value "select id from cases_case where code='C-DEMO-001'")"
OTHER_CASE_ID="$(sql_value "select id from cases_case where code='C-DEMO-002'")"
[ -n "$CASE_ID" ] || fail "未找到演示案件 C-DEMO-001"
[ -n "$OTHER_CASE_ID" ] || fail "未找到演示案件 C-DEMO-002"

# 1) 未登录 → 302 登录页
CODE="$(curl -sS -o /dev/null -w '%{http_code}' "$BASE/cases/$CASE_ID/")"
[ "$CODE" = "302" ] || fail "未登录访问案件详情期望 302，实际 $CODE"
ok "未登录访问 /cases/$CASE_ID/ -> 302"

# 2) 登录（带 CSRF）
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

fetch_csrf() { # path
  curl -sS -b "$JAR" -c "$JAR" -o "$WORK_DIR/page.html" "$BASE$1"
  CSRF="$(grep -o 'name="csrfmiddlewaretoken" value="[^"]*"' "$WORK_DIR/page.html" | head -n 1 | sed 's/.*value="//; s/"$//')"
  [ -n "$CSRF" ] || fail "页面缺少 csrfmiddlewaretoken: $1"
}

post_expect() { # expected_status path [curl data args...]
  local expected="$1" path="$2"
  shift 2
  local code
  code="$(curl -sS -b "$JAR" -c "$JAR" -o "$WORK_DIR/resp.html" -D "$WORK_DIR/resp_headers" -w '%{http_code}' \
    -H "Referer: $BASE/cases/$CASE_ID/" \
    --data-urlencode "csrfmiddlewaretoken=$CSRF" "$@" "$BASE$path")"
  [ "$code" = "$expected" ] || {
    head -c 600 "$WORK_DIR/resp.html" >&2 || true
    echo "" >&2
    fail "POST $path 期望 ${expected}，实际 $code"
  }
}

location_header() {
  tr -d '\r' <"$WORK_DIR/resp_headers" | awk 'tolower($1)=="location:"{print $2}' | tail -n 1
}

assert_get_contains() { # path pattern
  local path="$1" pattern="$2" code
  code="$(curl -sS -b "$JAR" -c "$JAR" -o "$WORK_DIR/page.html" -w '%{http_code}' "$BASE$path")"
  [ "$code" = "200" ] || fail "GET $path 期望 200，实际 $code"
  grep -Fq -- "$pattern" "$WORK_DIR/page.html" || fail "GET $path 响应未包含: $pattern"
}

assert_get_not_contains() { # path pattern
  local path="$1" pattern="$2"
  if grep -Fq -- "$pattern" "$WORK_DIR/page.html"; then
    fail "GET $path 响应不应包含: $pattern"
  fi
}

extract_final() { # src_html out_file
  python3 - "$1" "$2" <<'PY'
import sys

html = open(sys.argv[1], encoding="utf-8").read()
marker = html.find("data-final-result")
if marker < 0:
    sys.exit(2)
start = html.rfind("<section", 0, marker)
end = html.find("</section>", marker)
if start < 0 or end < 0:
    sys.exit(3)
open(sys.argv[2], "w", encoding="utf-8").write(html[start:end])
PY
}

fetch_csrf "/cases/$CASE_ID/"

# 3) 负例：缺材料生成节点 2 → 400 且不落行
post_expect 400 "/cases/$CASE_ID/first-call/nodes/web_research/generate/"
grep -Fq "请先录入至少一条网搜/内线材料" "$WORK_DIR/resp.html" || fail "缺材料错误提示不符合预期"
[ "$(count_nodes "$CASE_ID" "web_research")" = "0" ] || fail "缺材料生成不应落行"
ok "缺材料生成网搜事实 -> 400 且 0 行"

# 4) 负例：跳过上游生成节点 3 / 节点 5 → 400 且不落行
post_expect 400 "/cases/$CASE_ID/first-call/nodes/analysis/generate/"
grep -Fq "请先完成上游节点" "$WORK_DIR/resp.html" || fail "跳步错误提示不符合预期"
[ "$(count_nodes "$CASE_ID" "analysis")" = "0" ] || fail "跳步生成不应落行"
post_expect 400 "/cases/$CASE_ID/first-call/nodes/script/generate/"
[ "$(count_nodes "$CASE_ID" "script")" = "0" ] || fail "跳步生成话术不应落行"
ok "跳步生成节点 3/5 -> 400 且 0 行"

# 5) 负例：无简历案件生成节点 1 → 400 且不落行
NO_RESUME_ID="$(uv run python manage.py shell -c "from hrp.cases.models import Case; from hrp.accounts.models import User; u=User.objects.get(username='demo_consultant'); c=Case.objects.create(team=u.team, owner=u, code='C-NORESUME', title='无简历案件'); print(c.pk)" 2>/dev/null | tail -n 1 | tr -d '[:space:]')"
case "$NO_RESUME_ID" in
  ''|*[!0-9]*) fail "创建无简历案件失败: $NO_RESUME_ID" ;;
esac
fetch_csrf "/cases/$NO_RESUME_ID/"
post_expect 400 "/cases/$NO_RESUME_ID/first-call/nodes/resume_analysis/generate/" --data-urlencode "resume_text= "
grep -Fq "请先填写或上传简历文本" "$WORK_DIR/resp.html" || fail "缺简历错误提示不符合预期"
[ "$(count_nodes "$NO_RESUME_ID" "resume_analysis")" = "0" ] || fail "缺简历生成不应落行"
ok "缺简历生成简历分析 -> 400 且 0 行"

# 6) 节点 1 生成（使用 seed_demo 注入的简历文本）
fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/nodes/resume_analysis/generate/"
LOC="$(location_header)"
case "$LOC" in
  *"/cases/$CASE_ID/#node-resume_analysis"*) ;;
  *) fail "节点 1 重定向 Location 不符: $LOC" ;;
esac
assert_get_contains "/cases/$CASE_ID/" "候选人速览"
assert_get_contains "/cases/$CASE_ID/" "简历事实"
assert_get_contains "/cases/$CASE_ID/" 'data-node-status="generated"'
[ "$(count_nodes "$CASE_ID" "resume_analysis")" = "1" ] || fail "节点 1 应落 1 行"
ok "节点 1 简历分析生成 -> 302 + 输出可见"

# 7) 节点 2 录入材料并生成（来源覆盖 + 非法来源丢弃）
fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/materials/add/" \
  --data-urlencode "source_type=web_person" \
  --data-urlencode "title=公开报道" \
  --data-urlencode "url=https://example.com/report" \
  --data-urlencode "content=主导过核心系统重构" \
  --data-urlencode "credibility=高"
LOC="$(location_header)"
case "$LOC" in
  *"/cases/$CASE_ID/#node-web_research"*) ;;
  *) fail "材料录入重定向 Location 不符: $LOC" ;;
esac
fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/nodes/web_research/generate/"
assert_get_contains "/cases/$CASE_ID/" "公开报道"
assert_get_contains "/cases/$CASE_ID/" "可信度"
assert_get_contains "/cases/$CASE_ID/" "W1"
assert_get_not_contains "/cases/$CASE_ID/" "无来源臆测"
[ "$(count_nodes "$CASE_ID" "web_research")" = "1" ] || fail "节点 2 应落 1 行"
ok "节点 2 材料录入 + 网搜事实生成（来源覆盖、S99 丢弃）"

# 8) 节点 3 生成（10+10 + 切入点，判定重置，上游引用）
fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/nodes/analysis/generate/"
assert_get_contains "/cases/$CASE_ID/" 'data-upstream="resume_analysis"'
assert_get_contains "/cases/$CASE_ID/" 'data-upstream="web_research"'
assert_get_contains "/cases/$CASE_ID/" "M10"
assert_get_contains "/cases/$CASE_ID/" "R10"
assert_get_not_contains "/cases/$CASE_ID/" "模型臆测"
grep -q 'data-node-status="generated"' "$WORK_DIR/page.html" || fail "节点 3 状态应为已生成"
ok "节点 3 动力/阻力分析生成（20 点模板 + 判定重置）"

# 9) 节点 4 生成（10+10+C1–C4）
fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/nodes/talking_points/generate/"
assert_get_contains "/cases/$CASE_ID/" 'data-upstream="analysis"'
assert_get_contains "/cases/$CASE_ID/" "可入职时间点"
assert_get_contains "/cases/$CASE_ID/" "C1–C4"
ok "节点 4 沟通要点生成（C1–C4 + 判定表单）"

# 10) 判定回填（M1 命中/强/原话；R2 排除）
fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/talking-points/judgments/" \
  --data-urlencode "judgment-M1-verdict=命中" \
  --data-urlencode "judgment-M1-strength=强" \
  --data-urlencode "judgment-M1-evidence=原话验证：涨幅到 30% 我会考虑" \
  --data-urlencode "judgment-R2-verdict=排除" \
  --data-urlencode "judgment-R2-strength=" \
  --data-urlencode "judgment-R2-evidence=原话验证：头衔不是问题"
LOC="$(location_header)"
case "$LOC" in
  *"/cases/$CASE_ID/#node-talking_points"*) ;;
  *) fail "判定回填重定向 Location 不符: $LOC" ;;
esac
assert_get_contains "/cases/$CASE_ID/" "原话验证：涨幅到 30% 我会考虑"
ok "判定回填保存并重读一致"

# 11) 节点 5 生成（话术字段 + 未知 key 丢弃）
fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/nodes/script/generate/"
assert_get_contains "/cases/$CASE_ID/" 'data-upstream="talking_points"'
assert_get_contains "/cases/$CASE_ID/" "结构化岗位推荐话术"
assert_get_contains "/cases/$CASE_ID/" "开场 30 秒"
assert_get_not_contains "/cases/$CASE_ID/" "未知 key（应被丢弃）"
ok "节点 5 结构化话术生成（未知 key 丢弃）"

# 12) 最终结果区重读一致（两次 GET 的 data-final-result 区块相同）
curl -sS -b "$JAR" -c "$JAR" -o "$WORK_DIR/read1.html" "$BASE/cases/$CASE_ID/"
curl -sS -b "$JAR" -c "$JAR" -o "$WORK_DIR/read2.html" "$BASE/cases/$CASE_ID/"
extract_final "$WORK_DIR/read1.html" "$WORK_DIR/final1.html"
extract_final "$WORK_DIR/read2.html" "$WORK_DIR/final2.html"
grep -Fq "最终结果" "$WORK_DIR/final1.html" || fail "最终结果区缺失标题"
grep -Fq "沟通要点摘要" "$WORK_DIR/final1.html" || fail "最终结果区缺失沟通要点摘要"
grep -Fq "结构化话术" "$WORK_DIR/final1.html" || fail "最终结果区缺失结构化话术"
grep -Fq "原话验证：涨幅到 30% 我会考虑" "$WORK_DIR/final1.html" || fail "最终结果区未同步判定"
cmp -s "$WORK_DIR/final1.html" "$WORK_DIR/final2.html" || fail "最终结果区两次读取不一致"
ok "最终结果区展示沟通要点+结构化话术，两次重读一致"

# 13) 重新生成节点 1 → 下游 3/4/5 标记过期；过期上游拒绝生成；恢复链条
fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/nodes/resume_analysis/generate/"
[ "$(count_nodes "$CASE_ID" "resume_analysis")" = "2" ] || fail "节点 1 重新生成应到 v2"
curl -sS -b "$JAR" -c "$JAR" -o "$WORK_DIR/page.html" "$BASE/cases/$CASE_ID/"
STALE_COUNT="$(grep -o 'data-node-status="stale"' "$WORK_DIR/page.html" | wc -l | tr -d ' ')"
[ "$STALE_COUNT" = "3" ] || fail "节点 1 更新后应恰有 3 个下游过期，实际 $STALE_COUNT"
grep -Fq "简历分析 已更新到 v2" "$WORK_DIR/page.html" || fail "缺少过期原因"
ok "节点 1 重新生成 -> 节点 3/4/5 标记过期"

fetch_csrf "/cases/$CASE_ID/"
post_expect 400 "/cases/$CASE_ID/first-call/nodes/talking_points/generate/"
grep -Fq "已过期" "$WORK_DIR/resp.html" || fail "过期上游应提示已过期"
[ "$(count_nodes "$CASE_ID" "talking_points")" = "1" ] || fail "过期上游不应新增行"
ok "过期上游（analysis）拒绝生成沟通要点 -> 400 且不新增行"

for node in analysis talking_points script; do
  fetch_csrf "/cases/$CASE_ID/"
  post_expect 302 "/cases/$CASE_ID/first-call/nodes/$node/generate/"
done
assert_get_contains "/cases/$CASE_ID/" 'data-node-status="generated"'
GEN_COUNT="$(grep -o 'data-node-status="generated"' "$WORK_DIR/page.html" | wc -l | tr -d ' ')"
[ "$GEN_COUNT" = "5" ] || fail "恢复后 5 节点应全部已生成，实际 $GEN_COUNT"
ok "依次重新生成 3/4/5 后链路恢复（5 节点已生成）"

# 14) 跨范围访问 403 且不写行 + permission_denied 审计
BEFORE_DENIED="$(count_audit_denied)"
CODE="$(curl -sS -b "$JAR" -o /dev/null -w '%{http_code}' "$BASE/cases/$OTHER_CASE_ID/")"
[ "$CODE" = "403" ] || fail "跨范围访问案件期望 403，实际 $CODE"
fetch_csrf "/cases/$CASE_ID/"
post_expect 403 "/cases/$OTHER_CASE_ID/first-call/nodes/resume_analysis/generate/" \
  --data-urlencode "resume_text=越权简历"
[ "$(count_nodes "$OTHER_CASE_ID" "resume_analysis")" = "0" ] || fail "越权 POST 不应写节点"
AFTER_DENIED="$(count_audit_denied)"
[ "$AFTER_DENIED" -gt "$BEFORE_DENIED" ] || fail "越权访问应写入 permission_denied 审计"
ok "跨范围访问 403 + permission_denied 审计 + 无写入"

# 15) 次级入口 /interview/ 6 步仍可用
assert_get_contains "/cases/$CASE_ID/interview/" 'data-step="profile"'
assert_get_contains "/cases/$CASE_ID/interview/" 'hx-get='
ok "次级入口 /cases/$CASE_ID/interview/ 6 步骨架可用"

# 16) 社交平台来源类型 + Maigret 人工触发检索（只读不落库）+ 人工确认添加材料
assert_get_contains "/cases/$CASE_ID/" 'data-social-search'
assert_get_contains "/cases/$CASE_ID/" '<option value="social_platform"'
BEFORE_MATERIALS="$(count_materials "$CASE_ID")"
fetch_csrf "/cases/$CASE_ID/"
SOCIAL_CODE="$(curl -sS -b "$JAR" -c "$JAR" -o "$WORK_DIR/social.html" -w '%{http_code}' \
  -H "Referer: $BASE/cases/$CASE_ID/" \
  -H "HX-Request: true" \
  --data-urlencode "csrfmiddlewaretoken=$CSRF" \
  --data-urlencode "query=alice" \
  "$BASE/cases/$CASE_ID/first-call/social-search/")"
[ "$SOCIAL_CODE" = "200" ] || fail "社交检索 HTMX 期望 200，实际 $SOCIAL_CODE"
if grep -Fq "<html" "$WORK_DIR/social.html"; then
  fail "社交检索 HTMX 响应不应是整页"
fi
grep -Fq "GitHub" "$WORK_DIR/social.html" || fail "社交检索结果缺少 GitHub 候选"
grep -Fq "https://github.com/alice" "$WORK_DIR/social.html" || fail "社交检索结果缺少主页链接"
grep -Fq "待人工核实" "$WORK_DIR/social.html" || fail "社交检索结果缺少待人工核实标记"
grep -Fq "确认并添加为材料" "$WORK_DIR/social.html" || fail "社交检索结果缺少人工确认按钮"
[ "$(count_materials "$CASE_ID")" = "$BEFORE_MATERIALS" ] || fail "社交检索不应自动写入材料"

fetch_csrf "/cases/$CASE_ID/"
EMPTY_CODE="$(curl -sS -b "$JAR" -c "$JAR" -o "$WORK_DIR/social_empty.html" -w '%{http_code}' \
  -H "Referer: $BASE/cases/$CASE_ID/" \
  -H "HX-Request: true" \
  --data-urlencode "csrfmiddlewaretoken=$CSRF" \
  --data-urlencode "query= " \
  "$BASE/cases/$CASE_ID/first-call/social-search/")"
[ "$EMPTY_CODE" = "400" ] || fail "空输入社交检索期望 400，实际 $EMPTY_CODE"
grep -Fq "请输入要检索的用户名或邮箱前缀" "$WORK_DIR/social_empty.html" || fail "空输入提示不符合预期"

fetch_csrf "/cases/$CASE_ID/"
post_expect 302 "/cases/$CASE_ID/first-call/materials/add/" \
  --data-urlencode "source_type=social_platform" \
  --data-urlencode "title=社交平台·GitHub：alice" \
  --data-urlencode "url=https://github.com/alice" \
  --data-urlencode "content=候选社交账号线索（待人工核实）" \
  --data-urlencode "credibility=中"
LOC="$(location_header)"
case "$LOC" in
  *"/cases/$CASE_ID/#node-web_research"*) ;;
  *) fail "社交平台材料录入重定向 Location 不符: $LOC" ;;
esac
[ "$(count_materials "$CASE_ID")" = "$((BEFORE_MATERIALS + 1))" ] || fail "确认添加后材料数应 +1"
SAVED_TYPE="$(sql_value "select source_type from firstcall_firstcallmaterial where case_id=$CASE_ID and title like '%GitHub%'")"
[ "$SAVED_TYPE" = "social_platform" ] || fail "社交平台材料 source_type 应为 social_platform，实际 $SAVED_TYPE"
assert_get_contains "/cases/$CASE_ID/" "社交平台·GitHub：alice"
assert_get_contains "/cases/$CASE_ID/" "社交平台"
ok "社交平台来源类型 + Maigret 检索（只读）+ 人工确认添加材料"

if grep -Fq " 500 " "$WORK_DIR/server.log"; then
  fail "server.log 出现 500 响应"
fi
ok "server.log 无 500"

echo ""
echo "ALL CHECKS PASSED ($PASS_COUNT checks)"
