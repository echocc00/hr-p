#!/usr/bin/env bash
# ============================================================================
# hr-p 首轮深度沟通（firstcall）隔离金路径验收
#
# 在**隔离临时目录**里拉起假 LLM 网关 + 隔离后端（SQLite + fakeredis），
# 对着**真实 HTTP 接口**跑完整条金路径，每一步都有可判定的断言；退出码非 0 = 失败。
#
#   ① 建案（带 JD）                     ② 无简历无材料生成 → 400 且不落要点
#   ③ 录 1 条网搜材料                   ④ 材料列表 1 条
#   ⑤ 生成要点（version 1，10 动力 + 10 阻力 + 4 收尾 + 事实 + 话术）
#   ⑥ PATCH 回填 M1 判定并确认定稿      ⑦ 重读一致 + 时间轴有 generated/confirmed 事件
#   ⑧ 再生成 version 2、旧版判定不变    ⑨ 删材料后旧版仍可读
#
# 前置条件：
#   - 本机 Python：backend/.venv（含 fakeredis，见 backend/pyproject.toml 开发依赖）
#   - 无需 Docker / PostgreSQL / Redis / 外网
#
# 约束（与仓库其它脚本一致）：
#   G1 零硬编码绝对路径（仓库根由脚本位置推导）
#   G2 POSIX 风格路径　G3 配置全外置（端口 / Python 路径都可用环境变量改）
#   G4 不用 jq（用 python3 标准库解析 JSON）
#   G10 不写死任何 token / 口令 —— admin 口令每次运行随机生成
#
# ⚠️ 假网关返回编造内容，只用于本地验收，绝不能指到生产环境。
# ============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# ---------------------------------------------------------------------------
# 配置（全外置）
# ---------------------------------------------------------------------------
MOCK_PORT="${HRP_FIRSTCALL_MOCK_PORT:-9199}"
BACKEND_PORT="${HRP_FIRSTCALL_BACKEND_PORT:-8199}"
PY="${HRP_BACKEND_PYTHON:-$ROOT/backend/.venv/bin/python}"
PYTHON3="${HRP_PYTHON3:-python3}"
API_PREFIX="${HRP_API_PREFIX:-/api/v1}"
API_TIMEOUT="${HRP_FIRSTCALL_API_TIMEOUT:-60}"
KEEP_WORK_DIR="${HRP_FIRSTCALL_KEEP_LOGS:-0}"

BASE="http://127.0.0.1:${BACKEND_PORT}${API_PREFIX}"
MOCK_BASE="http://127.0.0.1:${MOCK_PORT}"
MOCK_URL="${MOCK_BASE}/v1"

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-firstcall.XXXXXX")"
MOCK_PID=""
BACKEND_PID=""
STEP=0
TOKEN=""
HTTP_STATUS=""
RESP_FILE="$WORK_DIR/response.json"

GREEN=$'\033[0;32m'; RED=$'\033[0;31m'; NC=$'\033[0m'

step() { STEP=$((STEP + 1)); printf '\n[%s] %s\n' "$STEP" "$*"; }
ok()   { printf '  %s✓%s %s\n' "$GREEN" "$NC" "$*"; }

fail() {
  printf '\n[FAIL] %s\n' "$*" >&2
  if [ -f "$WORK_DIR/backend.log" ]; then
    printf '\n--- backend.log（末尾 15 行）---\n' >&2
    tail -n 15 "$WORK_DIR/backend.log" >&2 || true
  fi
  if [ -f "$WORK_DIR/mock.log" ]; then
    printf '\n--- mock.log（末尾 10 行）---\n' >&2
    tail -n 10 "$WORK_DIR/mock.log" >&2 || true
  fi
  exit 1
}

cleanup() {
  if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
  if [ -n "$MOCK_PID" ] && kill -0 "$MOCK_PID" 2>/dev/null; then
    kill "$MOCK_PID" 2>/dev/null || true
    wait "$MOCK_PID" 2>/dev/null || true
  fi
  if [ "$KEEP_WORK_DIR" = "1" ]; then
    printf '（已保留临时目录：%s）\n' "$WORK_DIR" >&2
  else
    rm -rf "$WORK_DIR"
  fi
}
trap cleanup EXIT

# ---------------------------------------------------------------------------
# 预检
# ---------------------------------------------------------------------------
[ -x "$PY" ] || fail "找不到后端 Python：$PY（可用 HRP_BACKEND_PYTHON 指定）"
command -v "$PYTHON3" >/dev/null 2>&1 || fail "找不到 $PYTHON3"
command -v curl >/dev/null 2>&1 || fail "找不到 curl"

port_busy() {
  "$PYTHON3" - "$1" <<'PY'
import socket, sys
s = socket.socket()
s.settimeout(0.3)
try:
    s.connect(("127.0.0.1", int(sys.argv[1])))
except OSError:
    sys.exit(1)
finally:
    s.close()
sys.exit(0)
PY
}

if port_busy "$MOCK_PORT"; then fail "端口 ${MOCK_PORT} 被占用（可用 HRP_FIRSTCALL_MOCK_PORT 换端口）"; fi
if port_busy "$BACKEND_PORT"; then fail "端口 ${BACKEND_PORT} 被占用（可用 HRP_FIRSTCALL_BACKEND_PORT 换端口）"; fi

# ---------------------------------------------------------------------------
# 起假网关 + 隔离后端
# ---------------------------------------------------------------------------
step "启动假 LLM 网关（端口 ${MOCK_PORT}）与隔离后端（端口 ${BACKEND_PORT}，SQLite 临时库）"
"$PYTHON3" "$ROOT/scripts/mock_llm_gateway.py" --port "$MOCK_PORT" >"$WORK_DIR/mock.log" 2>&1 &
MOCK_PID=$!
for _ in $(seq 1 40); do
  if curl -s -m 2 "$MOCK_BASE/health" >/dev/null 2>&1; then break; fi
  sleep 0.2
done
curl -s -m 2 "$MOCK_BASE/health" >/dev/null 2>&1 || fail "假 LLM 网关未就绪（端口 ${MOCK_PORT}）"
ok "假网关就绪"

ADMIN_PASSWORD="$("$PYTHON3" -c 'import secrets; print(secrets.token_hex(12))')"
DB_PATH="$WORK_DIR/firstcall.db"
(
  cd "$ROOT/backend"
  FIRSTCALL_DB_PATH="$DB_PATH" \
  FIRSTCALL_BACKEND_PORT="$BACKEND_PORT" \
  FIRSTCALL_MOCK_LLM_URL="$MOCK_URL" \
  FIRSTCALL_ADMIN_PASSWORD="$ADMIN_PASSWORD" \
  exec "$PY" "$ROOT/scripts/run_firstcall_verify_backend.py"
) >"$WORK_DIR/backend.log" 2>&1 &
BACKEND_PID=$!

BACKEND_UP=0
for _ in $(seq 1 120); do
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    fail "隔离后端启动失败（进程已退出）"
  fi
  if curl -s -m 2 -o /dev/null -w '%{http_code}' "http://127.0.0.1:${BACKEND_PORT}/docs" 2>/dev/null | grep -q '^200$'; then
    BACKEND_UP=1
    break
  fi
  sleep 0.5
done
[ "$BACKEND_UP" = "1" ] || fail "隔离后端未在 60s 内就绪"
ok "隔离后端就绪"

# ---------------------------------------------------------------------------
# 登录（隔离启动器已收敛 SQLite 锁等待，见 run_firstcall_verify_backend.py）
# ---------------------------------------------------------------------------
step "管理员登录（随机口令）"
LOGIN_FILE="$WORK_DIR/login.json"
LOGIN_RC=0
LOGIN_STATUS="$(curl -s -m 90 -o "$LOGIN_FILE" -w '%{http_code}' -X POST "${BASE}/system/auth/login" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode 'username=admin' \
  --data-urlencode "password=${ADMIN_PASSWORD}")" || LOGIN_RC=$?
[ "$LOGIN_RC" = "0" ] || fail "登录请求未完成（curl exit=${LOGIN_RC}）：$(head -c 300 "$LOGIN_FILE" 2>/dev/null || true)"
[ "$LOGIN_STATUS" = "200" ] || fail "登录失败（HTTP ${LOGIN_STATUS}）：$(head -c 300 "$LOGIN_FILE")"
TOKEN="$("$PYTHON3" - "$LOGIN_FILE" <<'PY'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
print((data.get("data") or {}).get("access_token") or "")
PY
)"
[ -n "$TOKEN" ] || fail "登录响应缺少 access_token"
ok "登录成功"

# ---------------------------------------------------------------------------
# HTTP 调用辅助
# ---------------------------------------------------------------------------
api_call() {
  local method="$1" path="$2" body="${3:-}"
  local rc=0
  local -a args
  args=(-s -m "$API_TIMEOUT" -o "$RESP_FILE" -w '%{http_code}' -X "$method" "${BASE}${path}" \
    -H "Authorization: Bearer ${TOKEN}")
  if [ -n "$body" ]; then
    args+=(-H 'Content-Type: application/json' --data-binary "$body")
  fi
  HTTP_STATUS="$(curl "${args[@]}" 2>/dev/null)" || rc=$?
  [ "$rc" = "0" ] || fail "${method} ${path} 请求未完成（curl exit=${rc}，HTTP=${HTTP_STATUS:-无}）：$(head -c 300 "$RESP_FILE" 2>/dev/null || true)"
}

json_field() {
  # 用法：json_field <响应文件> <python 表达式：data 为根 JSON 的 data 字段>
  "$PYTHON3" - "$1" "$2" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
data = root.get("data")
print(eval(sys.argv[2], {"__builtins__": {}}, {"data": data, "root": root}) or "")
PY
}

# ---------------------------------------------------------------------------
# 金路径
# ---------------------------------------------------------------------------
TAG="$(date +%s)"
CASE_NAME="验收候选人-firstcall-${TAG}"

step "建案（带 JD）"
CASE_BODY="$("$PYTHON3" - "$CASE_NAME" <<'PY'
import json, sys
print(json.dumps({
    "name": sys.argv[1],
    "job_title": "研究员",
    "job_company": "某机构",
    "jd_text": "岗位JD：负责期货品种研究，3 年以上经验",
}, ensure_ascii=False))
PY
)"
api_call POST "/coach/case/create" "$CASE_BODY"
[ "$HTTP_STATUS" = "200" ] || fail "建案失败（HTTP ${HTTP_STATUS}）：$(head -c 300 "$RESP_FILE")"
CASE_ID="$(json_field "$RESP_FILE" 'data["id"]')"
[ -n "$CASE_ID" ] || fail "建案响应缺少案件 ID"
ok "案件 ID=${CASE_ID}"

step "负例：无简历且无材料生成 → 400 且不落要点"
api_call POST "/coach/first-call/generate" "{\"case_id\": ${CASE_ID}}"
[ "$HTTP_STATUS" = "400" ] || fail "无材料生成应返回 400，实际 HTTP ${HTTP_STATUS}：$(head -c 300 "$RESP_FILE")"
"$PYTHON3" - "$RESP_FILE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
msg = str(root.get("msg") or "")
assert "请先上传简历或录入至少一条网搜材料" in msg, f"错误文案不可读：{msg!r}"
PY
api_call GET "/coach/first-call/briefs?case_id=${CASE_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "查询要点列表失败（HTTP ${HTTP_STATUS}）"
"$PYTHON3" - "$RESP_FILE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
assert root.get("data") == [], f"缺料被拒后不应落任何要点：{root.get('data')!r}"
PY
ok "缺料被拒且未落行"

step "录 1 条网搜材料并查看列表"
MATERIAL_BODY="$("$PYTHON3" - "$CASE_ID" "$TAG" <<'PY'
import json, sys
print(json.dumps({
    "case_id": int(sys.argv[1]),
    "source_type": "web_person",
    "title": "研究员公开访谈",
    "url": "https://example.com/interview",
    "content": f"公开访谈材料 marker-{sys.argv[2]}：候选人提到研究方向与团队情况",
    "credibility": "高",
}, ensure_ascii=False))
PY
)"
api_call POST "/coach/first-call/materials" "$MATERIAL_BODY"
[ "$HTTP_STATUS" = "200" ] || fail "录材料失败（HTTP ${HTTP_STATUS}）：$(head -c 300 "$RESP_FILE")"
MATERIAL_ID="$(json_field "$RESP_FILE" 'data["id"]')"
[ -n "$MATERIAL_ID" ] || fail "录材料响应缺少材料 ID"
api_call GET "/coach/first-call/materials?case_id=${CASE_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "查询材料列表失败（HTTP ${HTTP_STATUS}）"
"$PYTHON3" - "$RESP_FILE" "$MATERIAL_ID" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
items = root.get("data") or []
assert len(items) == 1, f"材料列表应恰好 1 条：{items!r}"
assert str(items[0]["id"]) == sys.argv[2]
assert items[0]["source_type"] == "web_person"
assert items[0]["credibility"] == "高"
PY
ok "材料 ID=${MATERIAL_ID}"

step "生成首轮深度沟通要点（version 1）"
api_call POST "/coach/first-call/generate" "{\"case_id\": ${CASE_ID}}"
[ "$HTTP_STATUS" = "200" ] || fail "生成要点失败（HTTP ${HTTP_STATUS}）：$(head -c 400 "$RESP_FILE")"
BRIEF_ID="$(json_field "$RESP_FILE" 'data["id"]')"
[ -n "$BRIEF_ID" ] || fail "生成响应缺少要点 ID"
"$PYTHON3" - "$RESP_FILE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
data = root.get("data") or {}
brief = data.get("brief") or {}
assert data.get("version") == 1, f"首次生成 version 应为 1：{data.get('version')!r}"
assert data.get("status") == 0, f"初始状态应为草稿 0：{data.get('status')!r}"
motivations = brief.get("motivations") or []
resistances = brief.get("resistances") or []
closings = brief.get("closing_checks") or []
assert [p.get("key") for p in motivations] == [f"M{i}" for i in range(1, 11)], "动力点必须恰好 M1–M10"
assert [p.get("key") for p in resistances] == [f"R{i}" for i in range(1, 11)], "阻力点必须恰好 R1–R10"
assert [c.get("key") for c in closings] == [f"C{i}" for i in range(1, 5)], "收尾必确认必须恰好 C1–C4"
for point in motivations + resistances:
    assert point.get("verdict") == "待确认", f"AI 生成的判定必须初始为待确认：{point.get('key')}"
    assert point.get("strength") == "", f"初始强度必须为空：{point.get('key')}"
    assert point.get("evidence") == "", f"初始证据必须为空：{point.get('key')}"
facts = brief.get("facts") or []
assert len(facts) >= 1, "facts 不应为空"
assert all(str(f.get("source_id", "")).startswith("S") for f in facts), "facts 的来源必须是 S 编号"
assert all(f.get("source_type") and f.get("source_ref") and f.get("credibility") for f in facts), "facts 来源字段必须被服务端覆盖"
assert len(brief.get("entry_points") or []) >= 1, "应至少有 1 个切入点"
script = brief.get("script") or {}
assert script.get("opening_30s"), "话术缺少开场"
assert script.get("structured_pitch"), "话术缺少结构化推荐话术"
PY
ok "要点 ID=${BRIEF_ID}（10 动力 + 10 阻力 + 4 收尾 + 事实 + 话术）"

step "PATCH 回填 M1 判定并确认定稿"
EVIDENCE="候选人说：收入到顶了（marker-${TAG}）"
PATCH_BODY="$("$PYTHON3" - "$EVIDENCE" <<'PY'
import json, sys
print(json.dumps({
    "point_updates": [{"key": "M1", "verdict": "命中", "strength": "强", "evidence": sys.argv[1]}],
    "confirm": True,
}, ensure_ascii=False))
PY
)"
api_call PATCH "/coach/first-call/briefs/${BRIEF_ID}" "$PATCH_BODY"
[ "$HTTP_STATUS" = "200" ] || fail "PATCH 判定失败（HTTP ${HTTP_STATUS}）：$(head -c 400 "$RESP_FILE")"
"$PYTHON3" - "$RESP_FILE" "$EVIDENCE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
data = root.get("data") or {}
assert data.get("status") == 1, f"确认定稿后 status 应为 1：{data.get('status')!r}"
brief = data.get("brief") or {}
m1 = next(p for p in brief.get("motivations") or [] if p.get("key") == "M1")
assert m1.get("verdict") == "命中", m1
assert m1.get("strength") == "强", m1
assert m1.get("evidence") == sys.argv[2], m1
PY
ok "判定已保存并确认定稿"

step "重读一致 + 时间轴含 firstcall.generated / firstcall.confirmed"
api_call GET "/coach/first-call/briefs/${BRIEF_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "重读要点失败（HTTP ${HTTP_STATUS}）"
"$PYTHON3" - "$RESP_FILE" "$EVIDENCE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
data = root.get("data") or {}
assert data.get("status") == 1
m1 = next(p for p in (data.get("brief") or {}).get("motivations") or [] if p.get("key") == "M1")
assert (m1.get("verdict"), m1.get("strength"), m1.get("evidence")) == ("命中", "强", sys.argv[2]), m1
PY
api_call GET "/coach/case/timeline/${CASE_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "查询时间轴失败（HTTP ${HTTP_STATUS}）"
"$PYTHON3" - "$RESP_FILE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
events = root.get("data") or []
types = {e.get("event_type") for e in events}
assert "firstcall.generated" in types, f"时间轴缺少 firstcall.generated：{types}"
assert "firstcall.confirmed" in types, f"时间轴缺少 firstcall.confirmed：{types}"
for event in events:
    if event.get("event_type") in ("firstcall.generated", "firstcall.confirmed"):
        payload = event.get("payload") or {}
        assert set(payload.keys()) <= {"brief_id", "version"}, f"事件载荷只允许 brief_id/version：{payload!r}"
PY
ok "重读一致、事件齐备"

step "再生成 version 2（旧版判定不变）"
api_call POST "/coach/first-call/generate" "{\"case_id\": ${CASE_ID}}"
[ "$HTTP_STATUS" = "200" ] || fail "第二次生成失败（HTTP ${HTTP_STATUS}）：$(head -c 400 "$RESP_FILE")"
"$PYTHON3" - "$RESP_FILE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
assert (root.get("data") or {}).get("version") == 2, f"第二次生成 version 应为 2：{(root.get('data') or {}).get('version')!r}"
PY
api_call GET "/coach/first-call/briefs?case_id=${CASE_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "查询要点列表失败（HTTP ${HTTP_STATUS}）"
"$PYTHON3" - "$RESP_FILE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
versions = [item.get("version") for item in (root.get("data") or [])]
assert versions == [2, 1], f"要点列表应按版本倒序 [2, 1]：{versions}"
PY
api_call GET "/coach/first-call/briefs/${BRIEF_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "重读 v1 失败（HTTP ${HTTP_STATUS}）"
"$PYTHON3" - "$RESP_FILE" "$EVIDENCE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
data = root.get("data") or {}
m1 = next(p for p in (data.get("brief") or {}).get("motivations") or [] if p.get("key") == "M1")
assert (m1.get("verdict"), m1.get("strength"), m1.get("evidence")) == ("命中", "强", sys.argv[2]), "旧版 v1 的判定不应被重生成改写"
PY
ok "版本递增与旧版隔离正确"

step "删除材料（旧版要点仍可读）"
api_call DELETE "/coach/first-call/materials/${MATERIAL_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "删除材料失败（HTTP ${HTTP_STATUS}）：$(head -c 300 "$RESP_FILE")"
api_call GET "/coach/first-call/materials?case_id=${CASE_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "查询材料列表失败（HTTP ${HTTP_STATUS}）"
"$PYTHON3" - "$RESP_FILE" <<'PY'
import json, sys
root = json.load(open(sys.argv[1], encoding="utf-8"))
assert root.get("data") == [], f"删除后材料列表应为空：{root.get('data')!r}"
PY
api_call GET "/coach/first-call/briefs/${BRIEF_ID}"
[ "$HTTP_STATUS" = "200" ] || fail "删除材料后旧版要点应仍可读（HTTP ${HTTP_STATUS}）"
ok "材料删除不影响已生成要点"

printf '\n%sFIRSTCALL FLOW OK%s（共 %s 步）\n' "$GREEN" "$NC" "$STEP"
exit 0
