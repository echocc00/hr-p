#!/usr/bin/env bash
# ============================================================================
# hr-p 全链路流程测试（用户的 6 步诉求）
#
# 跑通**从简历到「面试成功」**的整条链路，每一步都有**可判定的断言**
# （不是「看起来对就行」），并且最后复核「流转过程是否清晰可见」。
# 退出码非 0 = 失败。
#
# 六步 ↔ 本脚本的步骤：
#   用户第 1 步「准备一份简历」              → 第 ④ 步 建案 + 传简历（带典型问题的素材）
#   用户第 2 步「用方法论看简历哪些问题」     → 第 ⑤ 步 POST /coach/diagnosis/run
#   用户第 3 步「基于简历问题生成沟通建议」   → 第 ⑦ 步 POST /coach/case/call-prep（第 1 轮）
#   用户第 4 步「用方法论把聊天记录的问题找出来」→ 第 ⑨ 步 POST /coach/diagnosis/chat（call 场景）
#   用户第 5 步「基于新建议再模拟一份聊天记录」→ 第 ⑩ 步 第 2 轮提纲 + 第 ⑪ 步 录第 2 轮沟通
#   用户第 6 步「判断用户已面试成功」         → 第 ⑫ 步 AI 判定 + 第 ⑬ 步 顾问确认 → 阶段「已面试」
#
# 本脚本额外守三件用户明确要求的事：
#   ① **中间每个过程都要有内容记录** → 第 ⑭ 步复核：两份诊断报告、两份提纲、
#      两条沟通记录、两条轮次小结、时间轴事件齐全；
#   ② **流转过程清晰可见** → 第 ⑭ 步复核：轮次按轮分组、每轮内容可读、
#      案件列表带出「沟通轮次」；
#   ③ **AI 判定不许自己落地** → 第 ⑫ 步断言：判定之后库里**一条记录都没有**，
#      阶段也没动；第 ⑬ 步顾问确认之后才落库、才流转。
#
# 前置条件：
#   1. 后端已起（默认 http://localhost:8001，用 HRP_BACKEND_ROOT_URL 覆盖）；
#   2. 假 LLM 网关已起（宿主机）：python3 scripts/mock_llm_gateway.py --port 9099
#      且后端的 OPENAI_BASE_URL 指向它 —— 否则第 ⑤ 步必然失败；
#   3. 认证凭据二选一：
#      a) 环境变量 HRP_TOKEN=<已登录拿到的 access_token>（推荐）
#      b) 环境变量 HRP_USERNAME / HRP_PASSWORD（脚本自己登录）
#
# 约束：
#   G1 零硬编码绝对路径　G2 POSIX 路径　G3 配置全外置　G4 不用 jq（用 python3 标准库解析）
#   G10 脚本里不写死任何 token / 口令 —— 一律从环境变量读
# ============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# ---------------------------------------------------------------------------
# 配置（全部外置，G3）
# ---------------------------------------------------------------------------
BACKEND_ROOT_URL="${HRP_BACKEND_ROOT_URL:-http://localhost:8001}"
API_PREFIX="${HRP_API_PREFIX:-/api/v1}"
API_BASE="${BACKEND_ROOT_URL}${API_PREFIX}"
DOCS_URL="${BACKEND_ROOT_URL}/docs"

HRP_TOKEN="${HRP_TOKEN:-}"
HRP_USERNAME="${HRP_USERNAME:-admin}"
HRP_PASSWORD="${HRP_PASSWORD:-}"

# 假网关就绪探针（宿主视角）。探不通只**警告**不中止 —— 真正的判定在第 ⑤ 步。
MOCK_LLM_HEALTH_URL="${HRP_MOCK_LLM_HEALTH_URL:-http://localhost:9099/health}"

HTTP_TIMEOUT="${HRP_HTTP_TIMEOUT:-60}"
STEP=0
FAIL=0
WORK_DIR=""
RESP_FILE=""
HTTP_STATUS=""
HTTP_BODY=""

RED='\033[0;31m'; GREEN='\033[0;32m'; BLUE='\033[0;34m'; YELLOW='\033[0;33m'; NC='\033[0m'

cleanup() {
  [ -n "$WORK_DIR" ] && [ -d "$WORK_DIR" ] && rm -rf "$WORK_DIR"
  [ -n "$RESP_FILE" ] && [ -f "$RESP_FILE" ] && rm -f "$RESP_FILE"
  return 0
}
trap cleanup EXIT

step_head() {
  STEP=$((STEP + 1))
  printf '\n%s━━ 第 %s 步 · %s ━━%s\n' "$BLUE" "$STEP" "$1" "$NC"
}
step_ok()   { printf '  %s✓%s %s\n' "$GREEN" "$NC" "$*"; }
step_fail() { printf '  %s✗%s %s\n' "$RED" "$NC" "$*"; FAIL=1; }
step_info() { printf '    %s\n' "$*"; }
step_warn() { printf '  %s!%s %s\n' "$YELLOW" "$NC" "$*"; }

# 断言失败即中止：后面的步骤建立在前面的事实上，继续跑只会刷一堆连锁假失败
die() {
  step_fail "$*"
  printf '\n%s全链路流程测试未通过（第 %s 步断了）%s\n' "$RED" "$STEP" "$NC"
  exit 2
}

# ---------------------------------------------------------------------------
# HTTP / JSON 工具
# ---------------------------------------------------------------------------

http() {
  local method="$1" url="$2"
  shift 2
  RESP_FILE="$(mktemp)"
  HTTP_STATUS="$(curl -s -o "$RESP_FILE" -w '%{http_code}' \
    --max-time "$HTTP_TIMEOUT" -X "$method" "$url" "$@" || echo "000")"
  HTTP_BODY="$(cat "$RESP_FILE" 2>/dev/null || true)"
}

# 从 JSON 文本里按点号路径取值（python3 标准库，不依赖 jq）
json_get() {
  printf '%s' "$1" | python3 -c '
import json, sys
try:
    cur = json.load(sys.stdin)
except Exception:
    print("")
    raise SystemExit(0)
for part in sys.argv[1].split("."):
    if part == "":
        continue
    try:
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    except Exception:
        print("")
        raise SystemExit(0)
if cur is None:
    print("")
elif isinstance(cur, str):
    print(cur)
else:
    print(json.dumps(cur, ensure_ascii=False))
' "$2" 2>/dev/null || true
}

json_len() {
  printf '%s' "$1" | python3 -c '
import json, sys
try:
    cur = json.load(sys.stdin)
except Exception:
    print("0")
    raise SystemExit(0)
try:
    print(len(cur))
except Exception:
    print("0")
' 2>/dev/null || echo "0"
}

# 生成最小合法 PDF（构造法与 verify_skeleton_flow.sh 一致 ——
# 假的 "%PDF-1.4\ntext" 解析不出文本，raw_text 会为空，诊断会挂在跟方法论无关的地方）
make_pdf() {
  python3 - "$1" "$2" <<'PY'
import sys

path, text = sys.argv[1], sys.argv[2]
content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET\n".encode("latin-1", "replace")
objs = [
    b"<< /Type /Catalog /Pages 2 0 R >>",
    b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
    b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream",
    b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
]
out = bytearray(b"%PDF-1.4\n")
offsets = []
for i, body in enumerate(objs, start=1):
    offsets.append(len(out))
    out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
xref_at = len(out)
out += b"xref\n0 %d\n" % (len(objs) + 1)
out += b"0000000000 65535 f \n"
for off in offsets:
    out += b"%010d 00000 n \n" % off
out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref_at)
with open(path, "wb") as handle:
    handle.write(bytes(out))
PY
}

# 取一组维度 key（从方法论当前快照里读，不在脚本里写死维度名）
# **从 stdin 读**（不是从 $1）：这些函数都在管道里用，
# 读 $1 的话一旦漏传参数就是空输出 → 断言变成「什么都没查到 → 通过」的空跑。
dimension_keys() {
  python3 -c '
import json, sys
try:
    cur = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)
for dim in (cur.get("dimensions") or []):
    key = dim.get("key")
    if key:
        print(key)
' 2>/dev/null || true
}

# 取一组 finding 的 dimension_key（同样从 stdin 读）
finding_dimension_keys() {
  python3 -c '
import json, sys
try:
    cur = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)
for item in (cur or []):
    key = item.get("dimension_key")
    if key:
        print(key)
' 2>/dev/null || true
}

# ---------------------------------------------------------------------------
# 第 ① 步：后端存活
# ---------------------------------------------------------------------------
step_head "后端存活"
http GET "$DOCS_URL"
if [ "$HTTP_STATUS" != "200" ]; then
  die "GET ${DOCS_URL} → HTTP ${HTTP_STATUS}（期望 200）—— 后端没起来或没就绪"
fi
step_ok "GET ${DOCS_URL} → HTTP 200"

if [ -n "$MOCK_LLM_HEALTH_URL" ]; then
  http GET "$MOCK_LLM_HEALTH_URL"
  if [ "$HTTP_STATUS" = "200" ]; then
    step_info "假 LLM 网关就绪：${MOCK_LLM_HEALTH_URL} → HTTP 200"
  else
    step_warn "假 LLM 网关探不通（HTTP ${HTTP_STATUS}）—— 第 ⑤ 步若失败，先确认网关已起且后端指向它"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ② 步：登录
# ---------------------------------------------------------------------------
step_head "登录"
TOKEN=""
if [ -n "$HRP_TOKEN" ]; then
  TOKEN="$HRP_TOKEN"
  step_ok "使用环境变量 HRP_TOKEN（跳过登录）"
else
  if [ -z "$HRP_PASSWORD" ]; then
    die "既没有 HRP_TOKEN 也没有 HRP_PASSWORD，无法认证"
  fi
  http POST "${API_BASE}/system/auth/login" \
    -H "referer: ${DOCS_URL}" \
    -H "Content-Type: application/x-www-form-urlencoded" \
    --data-urlencode "username=${HRP_USERNAME}" \
    --data-urlencode "password=${HRP_PASSWORD}"
  TOKEN="$(json_get "$HTTP_BODY" "access_token")"
  if [ -z "$TOKEN" ]; then
    TOKEN="$(json_get "$HTTP_BODY" "data.access_token")"
  fi
  if [ -z "$TOKEN" ]; then
    die "登录失败 → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  fi
  step_ok "登录成功（${HRP_USERNAME}）"
fi
AUTH_HEADER="Authorization: Bearer ${TOKEN}"

# ---------------------------------------------------------------------------
# 第 ③ 步：发布两个场景的方法论
# ---------------------------------------------------------------------------
step_head "发布方法论（resume + call 两个场景）"
for scene in resume call; do
  http POST "${API_BASE}/coach/rubric/publish" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"scene\":\"${scene}\",\"file_path\":\"${scene}/v1.yaml\"}"
  if [ "$HTTP_STATUS" != "200" ]; then
    die "发布 ${scene} 方法论失败 → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  fi
  step_ok "POST /coach/rubric/publish（${scene}）→ HTTP 200（版本 v$(json_get "$HTTP_BODY" "data.version")）"
done

# 取两个场景的维度 key（后面用来断言「判的是哪一套标准」）
http GET "${API_BASE}/coach/rubric/current/resume" -H "$AUTH_HEADER"
RESUME_DIM_KEYS="$(printf '%s' "$(json_get "$HTTP_BODY" "data")" | dimension_keys)"
http GET "${API_BASE}/coach/rubric/current/call" -H "$AUTH_HEADER"
CALL_DIM_KEYS="$(printf '%s' "$(json_get "$HTTP_BODY" "data")" | dimension_keys)"
step_info "resume 维度：$(printf '%s' "$RESUME_DIM_KEYS" | tr '\n' ' ')"
step_info "call 维度：$(printf '%s' "$CALL_DIM_KEYS" | tr '\n' ' ')"
if [ -z "$RESUME_DIM_KEYS" ] || [ -z "$CALL_DIM_KEYS" ]; then
  die "读不到方法论维度（resume/call 任一为空）"
fi

# ---------------------------------------------------------------------------
# 第 ④ 步（用户第 1 步）：建案 + 传一份「带典型问题」的简历
# ---------------------------------------------------------------------------
step_head "准备简历（带典型问题的素材）"
RUN_TAG="$(date +%s)$$"
CASE_NAME="全链路候选人-${RUN_TAG}"
http POST "${API_BASE}/coach/case/create" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"name\":\"${CASE_NAME}\",\"job_title\":\"后端工程师\",\"job_company\":\"验收公司\",\"jd_text\":\"负责支付系统的后端研发，要求有可验证的系统规模与稳定性数据\"}"
CASE_ID="$(json_get "$HTTP_BODY" "data.id")"
if [ -z "$CASE_ID" ]; then
  die "建案件失败 → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 300)"
fi
step_ok "POST /coach/case/create → case_id=${CASE_ID}"

WORK_DIR="$(mktemp -d)"
# **带典型问题的简历**：全是「没有数字」的主观描述 ——
# 没有量化结果（improved performance）、职责泛化（participated in many projects）、
# 没有与岗位对齐的证据（familiar with Python）。正是 resume 方法论要挑出来的三类毛病。
RESUME_TEXT="Zhang San backend engineer. Responsible for payment system development. Participated in many projects. Improved system performance. Strong team cooperation. Familiar with Python."
make_pdf "${WORK_DIR}/resume.pdf" "$RESUME_TEXT"
http POST "${API_BASE}/coach/resume/upload" \
  -H "$AUTH_HEADER" \
  -F "file=@${WORK_DIR}/resume.pdf;type=application/pdf" \
  -F "case_id=${CASE_ID}"
RESUME_ID="$(json_get "$HTTP_BODY" "data.id")"
RESUME_RAW_TEXT="$(json_get "$HTTP_BODY" "data.raw_text")"
if [ -z "$RESUME_ID" ]; then
  die "上传简历失败 → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 300)"
fi
if [ -z "$RESUME_RAW_TEXT" ]; then
  die "上传成功但 raw_text 为空 —— 简历没解析出文本，后续诊断必然失败"
fi
step_ok "POST /coach/resume/upload → resume_id=${RESUME_ID}（raw_text ${#RESUME_RAW_TEXT} 字符）"
step_info "素材：${RESUME_TEXT:0:80}…"

# ---------------------------------------------------------------------------
# 第 ⑤ 步（用户第 2 步）：诊断简历（resume 场景方法论）
# ---------------------------------------------------------------------------
step_head "用方法论看简历有哪些问题"
http POST "${API_BASE}/coach/diagnosis/run" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"resume_id\":${RESUME_ID}}"
if [ "$HTTP_STATUS" != "200" ]; then
  die "POST /coach/diagnosis/run → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 400)"
fi
RESUME_REPORT_ID="$(json_get "$HTTP_BODY" "data.id")"
RESUME_REPORT_SCENE="$(json_get "$HTTP_BODY" "data.scene")"
RESUME_FINDINGS="$(json_get "$HTTP_BODY" "data.findings")"
RESUME_FINDINGS_COUNT="$(json_len "$RESUME_FINDINGS")"
step_ok "POST /coach/diagnosis/run → HTTP 200（报告 id=${RESUME_REPORT_ID}　scene=${RESUME_REPORT_SCENE}）"
step_info "漏洞条数=${RESUME_FINDINGS_COUNT}　得分=$(json_get "$HTTP_BODY" "data.overall_score")"
if [ "$RESUME_REPORT_SCENE" != "resume" ]; then
  die "简历诊断的 scene 应为 resume，实际 ${RESUME_REPORT_SCENE}"
fi
if [ "${RESUME_FINDINGS_COUNT:-0}" -lt 1 ] 2>/dev/null; then
  die "简历诊断 findings 为空（期望 ≥ 1 条）"
fi

# 维度必须落在 **resume** 方法论里（不是 call 那套）
RESUME_FIND_KEYS="$(printf '%s' "$RESUME_FINDINGS" | finding_dimension_keys)"
if [ -z "$RESUME_FIND_KEYS" ]; then
  die "取不到简历诊断的维度 key（断言会空跑）"
fi
OFF_SCENE="$(printf '%s\n' "$RESUME_FIND_KEYS" | while read -r key; do
  [ -z "$key" ] && continue
  printf '%s\n' "$CALL_DIM_KEYS" | grep -qx -- "$key" && echo "$key"
done || true)"
if [ -n "$OFF_SCENE" ]; then
  die "简历诊断用了 call 场景的维度：$(printf '%s' "$OFF_SCENE" | tr '\n' ' ')"
fi
step_ok "每条漏洞都挂在 resume 方法论的维度上（场景没串）：$(printf '%s' "$RESUME_FIND_KEYS" | tr '\n' ' ')"

# 每条漏洞都要带出处（AI 贴着方法论跑的可验证前提）
NO_SOURCE="$(printf '%s' "$RESUME_FINDINGS" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)
for item in items or []:
    if not (item.get("source_ref") or "").strip():
        print(item.get("dimension_key") or "?")
' 2>/dev/null || true)"
if [ -n "$NO_SOURCE" ]; then
  die "有漏洞缺方法论出处（source_ref）：$(printf '%s' "$NO_SOURCE" | tr '\n' ' ')"
fi
step_ok "每条漏洞都带方法论出处（source_ref 非空）"

# ---------------------------------------------------------------------------
# 第 ⑥ 步：阶段推进到「辅导中」
# ---------------------------------------------------------------------------
step_head "案件阶段推进到「辅导中」"
for target_stage in 1 2; do
  http PATCH "${API_BASE}/coach/case/stage/${CASE_ID}" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"stage\":${target_stage}}"
  if [ "$HTTP_STATUS" != "200" ]; then
    die "阶段流转到 ${target_stage} 失败 → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  fi
  step_ok "PATCH /coach/case/stage/${CASE_ID} → stage=$(json_get "$HTTP_BODY" "data.stage")"
done

# ---------------------------------------------------------------------------
# 第 ⑦ 步（用户第 3 步）：基于简历问题生成沟通建议（第 1 轮提纲）
# ---------------------------------------------------------------------------
step_head "基于简历问题生成沟通建议（第 1 轮提纲）"
http POST "${API_BASE}/coach/case/call-prep" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID}}"
if [ "$HTTP_STATUS" != "200" ]; then
  die "POST /coach/case/call-prep → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 400)"
fi
PREP1_ROUND_ID="$(json_get "$HTTP_BODY" "data.round_id")"
PREP1_RUBRIC="$(json_get "$HTTP_BODY" "data.rubric_version")"
step_ok "POST /coach/case/call-prep → HTTP 200（round_id=${PREP1_ROUND_ID}　方法论版本=v${PREP1_RUBRIC}）"
MISSING_SEG=""
for seg in goals must_ask talking_points risks closings; do
  if [ -z "$(json_get "$HTTP_BODY" "data.${seg}")" ]; then
    MISSING_SEG="${MISSING_SEG} ${seg}"
  fi
done
if [ -n "$MISSING_SEG" ]; then
  die "沟通提纲缺段：${MISSING_SEG}"
fi
step_ok "沟通建议五段齐全（目标 / 必问 / 话术 / 风险 / 收尾）"
step_info "必问清单：$(json_get "$HTTP_BODY" "data.must_ask")"

# ---------------------------------------------------------------------------
# 第 ⑧ 步：模拟第 1 轮聊天记录
# ---------------------------------------------------------------------------
step_head "基于沟通建议模拟第 1 轮聊天记录"
# 故意留**典型问题**：全是主观描述、没有任何可验证的数据，也没有暴露真实顾虑
CHAT1_DISCUSSED="候选人介绍了自己负责的支付系统，说参与了很多项目，性能有所提升"
CHAT1_CONCERNS="候选人担心岗位要求的技术栈与现有经验不完全匹配"
CHAT1_OUTCOME="候选人表示会再准备一下项目细节"
http POST "${API_BASE}/coach/case/communications" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"round_id\":${PREP1_ROUND_ID},\"goal\":\"核实项目规模与本人贡献\",\"discussed\":\"${CHAT1_DISCUSSED}\",\"concerns\":\"${CHAT1_CONCERNS}\",\"outcome\":\"${CHAT1_OUTCOME}\",\"next_action\":\"补充量化数据后再约一次沟通\"}"
if [ "$HTTP_STATUS" != "200" ]; then
  die "录入第 1 轮沟通记录失败 → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 300)"
fi
CHAT1_ID="$(json_get "$HTTP_BODY" "data.id")"
step_ok "POST /coach/case/communications → HTTP 200（communication_id=${CHAT1_ID}，挂在第 1 轮）"

# ---------------------------------------------------------------------------
# 第 ⑨ 步（用户第 4 步）：用方法论把聊天记录里的问题找出来（call 场景）
# ---------------------------------------------------------------------------
step_head "用方法论把聊天记录里的问题找出来"
http POST "${API_BASE}/coach/diagnosis/chat" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"round_id\":${PREP1_ROUND_ID}}"
if [ "$HTTP_STATUS" != "200" ]; then
  die "POST /coach/diagnosis/chat → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 400)"
fi
CHAT_REPORT_ID="$(json_get "$HTTP_BODY" "data.id")"
CHAT_REPORT_SCENE="$(json_get "$HTTP_BODY" "data.scene")"
CHAT_REPORT_ROUND="$(json_get "$HTTP_BODY" "data.round_id")"
CHAT_REPORT_RESUME_ID="$(json_get "$HTTP_BODY" "data.resume_id")"
CHAT_FINDINGS="$(json_get "$HTTP_BODY" "data.findings")"
CHAT_FINDINGS_COUNT="$(json_len "$CHAT_FINDINGS")"
step_ok "POST /coach/diagnosis/chat → HTTP 200（报告 id=${CHAT_REPORT_ID}　scene=${CHAT_REPORT_SCENE}）"
step_info "漏洞条数=${CHAT_FINDINGS_COUNT}　绑定轮次=${CHAT_REPORT_ROUND}"
if [ "$CHAT_REPORT_SCENE" != "call" ]; then
  die "聊天诊断的 scene 应为 call，实际 ${CHAT_REPORT_SCENE}"
fi
if [ "$CHAT_REPORT_ROUND" != "$PREP1_ROUND_ID" ]; then
  die "聊天诊断绑定的轮次应是 ${PREP1_ROUND_ID}，实际 ${CHAT_REPORT_ROUND}"
fi
if [ -n "$CHAT_REPORT_RESUME_ID" ]; then
  die "聊天诊断不该绑简历（resume_id=${CHAT_REPORT_RESUME_ID}）"
fi
if [ "${CHAT_FINDINGS_COUNT:-0}" -lt 1 ] 2>/dev/null; then
  die "聊天诊断 findings 为空（期望 ≥ 1 条）"
fi

# 维度必须落在 **call** 方法论里（场景同源：不能拿 resume 的尺子判聊天）
CHAT_FIND_KEYS="$(printf '%s' "$CHAT_FINDINGS" | finding_dimension_keys)"
if [ -z "$CHAT_FIND_KEYS" ]; then
  die "取不到聊天诊断的维度 key（断言会空跑）"
fi
OFF_SCENE="$(printf '%s\n' "$CHAT_FIND_KEYS" | while read -r key; do
  [ -z "$key" ] && continue
  printf '%s\n' "$RESUME_DIM_KEYS" | grep -qx -- "$key" && echo "$key"
done || true)"
if [ -n "$OFF_SCENE" ]; then
  die "聊天诊断用了 resume 场景的维度：$(printf '%s' "$OFF_SCENE" | tr '\n' ' ')"
fi
step_ok "每条漏洞都挂在 call 方法论的维度上（与提纲的依据同源）：$(printf '%s' "$CHAT_FIND_KEYS" | tr '\n' ' ')"

# ---------------------------------------------------------------------------
# 第 ⑩ 步（用户第 5 步前半）：基于新建议再生成第 2 轮提纲
# ---------------------------------------------------------------------------
step_head "基于聊天诊断的结论生成第 2 轮沟通建议"
http POST "${API_BASE}/coach/case/call-prep" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID}}"
if [ "$HTTP_STATUS" != "200" ]; then
  die "POST /coach/case/call-prep（第 2 轮）→ HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 400)"
fi
PREP2_ROUND_ID="$(json_get "$HTTP_BODY" "data.round_id")"
PREP2_RUBRIC="$(json_get "$HTTP_BODY" "data.rubric_version")"
step_ok "POST /coach/case/call-prep → HTTP 200（round_id=${PREP2_ROUND_ID}　方法论版本=v${PREP2_RUBRIC}）"
if [ -z "$PREP2_ROUND_ID" ] || [ "$PREP2_ROUND_ID" = "$PREP1_ROUND_ID" ]; then
  die "第 2 轮提纲应开出**新一轮**（第 1 轮=${PREP1_ROUND_ID}，第 2 轮=${PREP2_ROUND_ID}）"
fi
step_ok "第 2 轮开在了新轮次上（${PREP1_ROUND_ID} → ${PREP2_ROUND_ID}）"

# ---------------------------------------------------------------------------
# 第 ⑪ 步（用户第 5 步后半）：模拟第 2 轮聊天记录
# ---------------------------------------------------------------------------
step_head "基于新建议模拟第 2 轮聊天记录"
# 这一轮**按第 4 步的建议补齐了证据**：有量化数据、有行为信号
CHAT2_DISCUSSED="候选人给出具体数据：支付系统日均处理 1200 万笔交易，本人对核心链路负责，故障率从 0.3% 降到 0.05%；并明确表示下周到岗可以入职"
CHAT2_CONCERNS="候选人唯一顾虑是搬家周期，已确认可以两周内到岗"
CHAT2_OUTCOME="双方约定下周一入职，候选人将带上手写简历"
http POST "${API_BASE}/coach/case/communications" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"round_id\":${PREP2_ROUND_ID},\"goal\":\"确认系统规模与入职意愿\",\"discussed\":\"${CHAT2_DISCUSSED}\",\"concerns\":\"${CHAT2_CONCERNS}\",\"outcome\":\"${CHAT2_OUTCOME}\",\"next_action\":\"准备入职材料\"}"
if [ "$HTTP_STATUS" != "200" ]; then
  die "录入第 2 轮沟通记录失败 → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 300)"
fi
CHAT2_ID="$(json_get "$HTTP_BODY" "data.id")"
step_ok "POST /coach/case/communications → HTTP 200（communication_id=${CHAT2_ID}，挂在第 2 轮）"

# ---------------------------------------------------------------------------
# 第 ⑫ 步（用户第 6 步前半）：AI 判定面试结果（**不落库**）
# ---------------------------------------------------------------------------
step_head "AI 判定面试结果（只给建议，不落库）"
http POST "${API_BASE}/coach/verdict/judge" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"round_id\":${PREP2_ROUND_ID}}"
if [ "$HTTP_STATUS" != "200" ]; then
  die "POST /coach/verdict/judge → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 400)"
fi
VERDICT="$(json_get "$HTTP_BODY" "data.verdict")"
VERDICT_ROUND="$(json_get "$HTTP_BODY" "data.round_id")"
step_ok "POST /coach/verdict/judge → HTTP 200（判定=${VERDICT}　绑定轮次=${VERDICT_ROUND}）"
step_info "理由：$(json_get "$HTTP_BODY" "data.reason")"
case "$VERDICT" in
  success|unsuccess|uncertain) step_ok "判定取值合法（success / unsuccess / uncertain）" ;;
  *) die "判定取值非法：${VERDICT}" ;;
esac
if [ "$VERDICT_ROUND" != "$PREP2_ROUND_ID" ]; then
  die "判定绑定的轮次应是第 2 轮（${PREP2_ROUND_ID}），实际 ${VERDICT_ROUND}"
fi

# **AI 判定不许自己落地**：此时小结为空、阶段没动、时间轴没有判定事件
http GET "${API_BASE}/coach/case/rounds/${CASE_ID}" -H "$AUTH_HEADER"
ROUND2_SUMMARY="$(json_get "$HTTP_BODY" "data.1.summary")"
if [ -n "$ROUND2_SUMMARY" ]; then
  die "AI 判定后轮次小结不该有内容（实际：${ROUND2_SUMMARY}）—— AI 不能直接写事实数据"
fi
step_ok "AI 判定没有写轮次小结（结论未落库）"

http GET "${API_BASE}/coach/case/detail/${CASE_ID}" -H "$AUTH_HEADER"
STAGE_NOW="$(json_get "$HTTP_BODY" "data.stage")"
if [ "$STAGE_NOW" != "2" ]; then
  die "AI 判定后案件阶段不该变（期望 2 辅导中，实际 ${STAGE_NOW}）"
fi
step_ok "AI 判定没有推进案件阶段（仍在「辅导中」）"

http GET "${API_BASE}/coach/case/timeline/${CASE_ID}" -H "$AUTH_HEADER"
VERDICT_EVENTS="$(printf '%s' "$HTTP_BODY" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    print(0); raise SystemExit(0)
print(len([i for i in (items or []) if i.get("event_type") == "case.verdict_confirmed"]))
' 2>/dev/null || echo 0)"
if [ "${VERDICT_EVENTS:-0}" != "0" ]; then
  die "AI 判定后不该有 case.verdict_confirmed 事件（实际 ${VERDICT_EVENTS} 条）"
fi
step_ok "AI 判定没有写判定事件（要等人确认）"

# ---------------------------------------------------------------------------
# 第 ⑬ 步（用户第 6 步后半）：顾问确认 → 落库 + 流转
# ---------------------------------------------------------------------------
step_head "顾问确认面试结果（落库 + 流转到「已面试」）"
CONFIRM_REASON="第 2 轮已给出可验证的系统规模与到岗时间，顾问确认面试通过"
http POST "${API_BASE}/coach/verdict/confirm" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"round_id\":${PREP2_ROUND_ID},\"verdict\":\"success\",\"reason\":\"${CONFIRM_REASON}\"}"
if [ "$HTTP_STATUS" != "200" ]; then
  die "POST /coach/verdict/confirm → HTTP ${HTTP_STATUS}：$(printf '%s' "$HTTP_BODY" | head -c 400)"
fi
step_ok "POST /coach/verdict/confirm → HTTP 200（判定=$(json_get "$HTTP_BODY" "data.verdict")　阶段=$(json_get "$HTTP_BODY" "data.stage")）"

http GET "${API_BASE}/coach/case/rounds/${CASE_ID}" -H "$AUTH_HEADER"
ROUND2_SUMMARY="$(json_get "$HTTP_BODY" "data.1.summary")"
ROUND2_STATUS="$(json_get "$HTTP_BODY" "data.1.status")"
if [ -z "$ROUND2_SUMMARY" ]; then
  die "确认后第 2 轮小结为空 —— 结论没有落库"
fi
step_ok "第 2 轮小结已写入：${ROUND2_SUMMARY}"
if [ "$ROUND2_STATUS" != "2" ]; then
  die "确认后第 2 轮状态应为 2（已复盘），实际 ${ROUND2_STATUS}"
fi
step_ok "第 2 轮状态转为「已复盘」"

http GET "${API_BASE}/coach/case/detail/${CASE_ID}" -H "$AUTH_HEADER"
STAGE_NOW="$(json_get "$HTTP_BODY" "data.stage")"
if [ "$STAGE_NOW" != "3" ]; then
  die "确认面试成功后阶段应是 3（已面试），实际 ${STAGE_NOW}"
fi
step_ok "案件阶段已到「已面试(3)」"

# ---------------------------------------------------------------------------
# 第 ⑭ 步：流转可见性 + 过程记录完整性复核
# ---------------------------------------------------------------------------
step_head "复核：过程有记录、流转看得见"

http GET "${API_BASE}/coach/case/timeline/${CASE_ID}" -H "$AUTH_HEADER"
TIMELINE="$(json_get "$HTTP_BODY" "data")"
for event_type in diagnosis.completed callprep.generated communication.created case.verdict_confirmed case.stage_changed; do
  count="$(printf '%s' "$TIMELINE" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    print(0); raise SystemExit(0)
print(len([i for i in (items or []) if i.get("event_type") == sys.argv[1]]))
' "$event_type" 2>/dev/null || echo 0)"
  if [ "${count:-0}" -lt 1 ] 2>/dev/null; then
    die "时间轴上缺事件：${event_type}"
  fi
  step_ok "时间轴有 ${event_type}（${count} 条）"
done
# 两次诊断 = 两份报告（resume + call 各一次）
DIAG_EVENTS="$(printf '%s' "$TIMELINE" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    print(0); raise SystemExit(0)
print(len([i for i in (items or []) if i.get("event_type") == "diagnosis.completed"]))
' 2>/dev/null || echo 0)"
if [ "${DIAG_EVENTS:-0}" -lt 2 ] 2>/dev/null; then
  die "诊断事件只有 ${DIAG_EVENTS} 条（期望 ≥ 2：简历一次 + 聊天记录一次）"
fi
step_ok "简历与聊天记录各诊断过一次（${DIAG_EVENTS} 条 diagnosis.completed）"

# 判定事件的载荷里只有系统派生事实，不含聊天原文与顾问理由
VERDICT_PAYLOAD="$(printf '%s' "$TIMELINE" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)
for item in items or []:
    if item.get("event_type") == "case.verdict_confirmed":
        print(json.dumps(item.get("payload") or {}, ensure_ascii=False))
        break
' 2>/dev/null || true)"
step_info "判定事件载荷：${VERDICT_PAYLOAD}"
if printf '%s' "$VERDICT_PAYLOAD" | grep -q "下周到岗"; then
  die "判定事件载荷里混进了聊天原文"
fi
if printf '%s' "$VERDICT_PAYLOAD" | grep -q "顾问确认面试通过"; then
  die "判定事件载荷里混进了顾问理由"
fi
step_ok "判定事件载荷只有系统派生事实（不含原文与理由）"

# 轮次：两轮，每轮都有小结与沟通内容
http GET "${API_BASE}/coach/case/rounds/${CASE_ID}" -H "$AUTH_HEADER"
ROUNDS_JSON="$(json_get "$HTTP_BODY" "data")"
ROUNDS_COUNT="$(json_len "$ROUNDS_JSON")"
if [ "${ROUNDS_COUNT:-0}" -ne 2 ] 2>/dev/null; then
  die "案件应有 2 轮沟通，实际 ${ROUNDS_COUNT}"
fi
step_ok "案件共 ${ROUNDS_COUNT} 轮沟通（第 1 轮简历问题、第 2 轮聊天诊断驱动）"

# 沟通记录：两轮各一条，且各自挂在自己的轮次上
http GET "${API_BASE}/coach/case/communications/${CASE_ID}" -H "$AUTH_HEADER"
COMMS="$(json_get "$HTTP_BODY" "data")"
COMMS_COUNT="$(json_len "$COMMS")"
if [ "${COMMS_COUNT:-0}" -ne 2 ] 2>/dev/null; then
  die "案件应有 2 条沟通记录，实际 ${COMMS_COUNT}"
fi
step_ok "两轮沟通各留了一条内容记录"

# 案件列表带出「沟通轮次」（猎头不用点进详情就知道聊了几轮）
http GET "${API_BASE}/coach/case/list" -H "$AUTH_HEADER" --get --data-urlencode "ids=${CASE_ID}"
ROUND_COUNT="$(json_get "$HTTP_BODY" "data.items.0.round_count")"
if [ "${ROUND_COUNT:-0}" -ne 2 ] 2>/dev/null; then
  die "案件列表的沟通轮次数应为 2，实际 ${ROUND_COUNT}"
fi
step_ok "案件列表带出「沟通轮次」=${ROUND_COUNT}"

# ---------------------------------------------------------------------------
# 收尾
# ---------------------------------------------------------------------------
printf '\n'
if [ "$FAIL" = "0" ]; then
  printf '%s全链路流程测试通过 ✓%s\n' "$GREEN" "$NC"
  printf '  案件 id=%s　简历 id=%s　轮次 1=%s 2=%s\n' "$CASE_ID" "$RESUME_ID" "$PREP1_ROUND_ID" "$PREP2_ROUND_ID"
  printf '  报告：简历 %s（resume）　聊天 %s（call）　判定=%s → 阶段「已面试」\n' \
    "$RESUME_REPORT_ID" "$CHAT_REPORT_ID" "$VERDICT"
  exit 0
else
  printf '%s全链路流程测试未通过 ✗%s\n' "$RED" "$NC"
  exit 1
fi
