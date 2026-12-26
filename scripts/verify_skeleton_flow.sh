#!/usr/bin/env bash
# ============================================================================
# hr-p 骨架端到端金路径验收（Task 7 · 裁决 E）
#
# 对着**本机最新代码的后端**跑完整金路径（默认 http://localhost:8002，
# 用 HRP_BACKEND_ROOT_URL 覆盖），每一步都有**可判定的断言**
# （不是「看起来对就行」）。退出码非 0 = 失败。
#
# ⚠️ **不能对着 compose 栈跑**：compose 的 `hrp-backend:0.0.1-scaffold` 是**骨架轮**
#    构建的旧镜像，不含第 ⑪–⑭ 步用到的端点 → 打在 8001 上第 ⑪ 步就是 **404 假失败**
#    （旧镜像实测 404，最新代码实测 401）。
#
#   ① 后端存活        ② 管理员登录        ③ 发布方法论
#   ④ 建案件 + 传简历（raw_text 非空）    ⑤ 跑诊断（findings 非空、每条带 source_ref）
#   ⑥ 逐条不采纳（写唯一标记串）          ⑦ 候选页出现该维度、evidence_count ≥ 1、
#                                            且**不含**第 ⑥ 步的标记串（裁决 P）
#   ⑧ 反馈可追溯（案件维度列表**含**标记串 —— 证据不丢）
#   ⑨ 幂等：同一份简历再诊断 → 报告 id 相同
#   ⑩ 换简历要新建：同案件再传一份简历 → 报告 id 不同（裁决 O）
#   ⑪ 案件时间轴：诊断完成后事件流里有 diagnosis.completed
#   ⑫ 阶段机：合法流转 200 / 非法流转**恰好 400**（不是「非 2xx」）/ 时间轴有 case.stage_changed
#   ⑬ 沟通提纲：五段齐全 + 沟通记录落库（communication.created）+ 轮次 round_no 递增
#   ⑭ 采纳率聚合：by_version 与 sample_sufficient 存在
#   ⑮ 档案作业面：客户信息写入回显 + 上传即 AI 抽取（structure_status=1）+ 应用只填空位
#   ⑯ 沟通闭环：建轮次 → 录沟通记录 → 轮次状态流转
#   ⑰ 顾问授权：顾问建档**不是 403** + 工作台待办带案件 id 列表
#      （需要 HRP_CONSULTANT_USERNAME / HRP_CONSULTANT_PASSWORD；未提供则跳过本步）
#   ⑱ 聊天记录材料（文字）：上传 → AI 抽草稿 → **确认前不落沟通记录** → 确认才落
#      （+ 重复确认幂等）
#   ⑲ 聊天记录材料（**录音**）：真 wav 上传 → ASR 转写 → AI 抽草稿 → 确认才落沟通记录
#      —— 需要后端配好 ASR（本地可用 scripts/mock_asr_gateway.py；接真实云端时
#      指向服务商即可，断言与服务商无关）
#
# 前置条件：
#   1. **本机后端已起**（默认 http://localhost:8002，用 HRP_BACKEND_ROOT_URL 覆盖）：
#      cd backend && SERVER_PORT=8002 OPENAI_BASE_URL=http://127.0.0.1:9099/v1 \
#        OPENAI_MODEL=mock-llm-gateway LLM_MODEL=mock-llm-gateway .venv/bin/python main.py run --env=dev
#      ⚠️ 不要用 compose 栈（`hrp-backend:0.0.1-scaffold` 是骨架轮旧镜像 → 第 ⑪–⑭ 步 404 假失败）
#   2. 假 LLM 网关已起（宿主机）：python3 scripts/mock_llm_gateway.py --port 9099
#      且后端的 OPENAI_BASE_URL 指向它 —— 否则第 ⑤ 步必然失败
#   3. 认证凭据二选一：
#      a) 环境变量 HRP_TOKEN=<已登录拿到的 access_token>（推荐，见 README）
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
BACKEND_ROOT_URL="${HRP_BACKEND_ROOT_URL:-http://localhost:8002}"
API_PREFIX="${HRP_API_PREFIX:-/api/v1}"
FRONTEND_BASE_URL="${HRP_FRONTEND_BASE_URL:-http://localhost:9527}"   # 仓库配置的 dev server 端口（frontend/web/.env:10 VITE_PORT）；端口被占时 vite 会自动顺延到下一个空闲端口
API_BASE="${BACKEND_ROOT_URL}${API_PREFIX}"
DOCS_URL="${BACKEND_ROOT_URL}/docs"

# 认证：token 优先，其次用户名口令
HRP_TOKEN="${HRP_TOKEN:-}"
HRP_USERNAME="${HRP_USERNAME:-admin}"
HRP_PASSWORD="${HRP_PASSWORD:-}"

# 假网关就绪探针（宿主视角）。探不通只**警告**不中止 —— 真正的判定在第 ⑤ 步。
MOCK_LLM_HEALTH_URL="${HRP_MOCK_LLM_HEALTH_URL:-http://localhost:9099/health}"

# 期望的模型名（可选）：设了就断言报告里的 model_name 与之相符
EXPECT_MODEL="${HRP_EXPECT_MODEL:-}"

HTTP_TIMEOUT="${HRP_HTTP_TIMEOUT:-30}"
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

# ---------------------------------------------------------------------------
# HTTP / JSON 工具
# ---------------------------------------------------------------------------

# 发一个请求，结果放进 HTTP_STATUS / HTTP_BODY
http() {
  local method="$1" url="$2"
  shift 2
  RESP_FILE="$(mktemp)"
  HTTP_STATUS="$(curl -s -o "$RESP_FILE" -w '%{http_code}' \
    --max-time "$HTTP_TIMEOUT" -X "$method" "$url" "$@" || echo "000")"
  HTTP_BODY="$(cat "$RESP_FILE" 2>/dev/null || true)"
}

# 从 JSON 文本里按点号路径取值（python3 标准库，不依赖 jq）
# 用法：json_get '<json文本>' 'data.id'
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

# 取 JSON 数组长度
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

# 生成最小合法 PDF（构造法与 backend/tests/test_coach_feedback_api.py 的
# build_minimal_pdf 一致 —— 假的 "%PDF-1.4\ntext" 解析不出文本，
# raw_text 会为空，诊断会在跟模型无关的地方失败）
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

# 生成最小合法 WAV（16kHz 单声道 16bit，1 秒 440Hz 正弦音）
#
# **必须是真 RIFF/WAVE 头**：后端会校验音频文件头（挡「改名成 .wav 的任意文件」），
# 所以这里用标准库 wave 模块真写一个合法 wav，而不是拼几行字节。
make_wav() {
  python3 - "$1" <<'PY'
import math
import struct
import sys
import wave

path = sys.argv[1]
rate = 16000
seconds = 1.0
frames = bytearray()
for index in range(int(rate * seconds)):
    sample = int(12000 * math.sin(2 * math.pi * 440 * index / rate))
    frames += struct.pack("<h", sample)
with wave.open(path, "wb") as handle:
    handle.setnchannels(1)
    handle.setsampwidth(2)
    handle.setframerate(rate)
    handle.writeframes(bytes(frames))
PY
}

# ---------------------------------------------------------------------------
# 第 ① 步：后端存活
# ---------------------------------------------------------------------------
step_head "后端存活"
http GET "$DOCS_URL"
if [ "$HTTP_STATUS" = "200" ]; then
  step_ok "GET ${DOCS_URL} → HTTP 200"
else
  step_fail "GET ${DOCS_URL} → HTTP ${HTTP_STATUS}（期望 200）"
  printf '\n%s本机后端没起来或没就绪。先执行：%s\n' "$YELLOW" "$NC"
  printf '  cd backend && SERVER_PORT=8002 OPENAI_BASE_URL=http://127.0.0.1:9099/v1 \\\n'
  printf '    OPENAI_MODEL=mock-llm-gateway LLM_MODEL=mock-llm-gateway .venv/bin/python main.py run --env=dev\n'
  printf '  # ⚠️ 不要用 compose 栈（hrp-backend:0.0.1-scaffold 是骨架轮旧镜像 → 第 ⑪–⑭ 步 404 假失败）\n'
  printf '  %s\n' "$NC"
  printf '\n%s骨架金路径验收未通过（第 ① 步就断了）%s\n' "$RED" "$NC"
  exit 2
fi

http GET "${API_BASE}/monitor/health/check"
if [ "$HTTP_STATUS" = "200" ]; then
  step_ok "健康检查 ${API_BASE}/monitor/health/check → HTTP 200"
else
  step_warn "健康检查 → HTTP ${HTTP_STATUS}（docs 已通，继续）"
fi

# 假网关就绪探针（只警告）
if [ -n "$MOCK_LLM_HEALTH_URL" ]; then
  http GET "$MOCK_LLM_HEALTH_URL"
  if [ "$HTTP_STATUS" = "200" ]; then
    step_info "假 LLM 网关就绪：${MOCK_LLM_HEALTH_URL} → HTTP 200"
  else
    step_warn "假 LLM 网关探不通（${MOCK_LLM_HEALTH_URL} → HTTP ${HTTP_STATUS}）"
    step_warn "第 ⑤ 步若失败，先确认网关已起且后端的 OPENAI_BASE_URL 指向它"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ② 步：管理员登录
# ---------------------------------------------------------------------------
step_head "管理员登录"
TOKEN=""
if [ -n "$HRP_TOKEN" ]; then
  TOKEN="$HRP_TOKEN"
  step_ok "使用环境变量 HRP_TOKEN（跳过登录）"
else
  if [ -z "$HRP_PASSWORD" ]; then
    step_fail "没有可用凭据：既没有 HRP_TOKEN，也没有 HRP_PASSWORD"
    step_info "拿 token 的办法（任选其一）："
    step_info "  a) 浏览器登录后从 devtools 里复制 access_token，然后 export HRP_TOKEN=<token>"
    step_info "  b) export HRP_USERNAME=admin HRP_PASSWORD=<口令>，让脚本自己登录"
    step_info "  c) curl -X POST ${API_BASE}/system/auth/login \\"
    step_info "       -H 'referer: ${DOCS_URL}' -d 'username=admin&password=<口令>'"
    printf '\n%s骨架金路径验收未通过（第 ② 步就断了）%s\n' "$RED" "$NC"
    exit 2
  fi
  # dev 环境底座自带的「docs 豁免」：Referer 以 docs/redoc 结尾时跳过滑块验证码
  # （底座 service.py 的 login_from_docs 分支；仅非生产环境生效，生产不可用）
  http POST "${API_BASE}/system/auth/login" \
    -H "referer: ${DOCS_URL}" \
    -H "Content-Type: application/x-www-form-urlencoded" \
    --data-urlencode "username=${HRP_USERNAME}" \
    --data-urlencode "password=${HRP_PASSWORD}"
  TOKEN="$(json_get "$HTTP_BODY" "access_token")"
  if [ -z "$TOKEN" ]; then
    TOKEN="$(json_get "$HTTP_BODY" "data.access_token")"
  fi
  if [ -n "$TOKEN" ]; then
    step_ok "登录成功（${HRP_USERNAME}）→ 拿到 access_token"
    step_info "token 前 16 位：${TOKEN:0:16}…（不打印全量）"
  else
    step_fail "登录失败 → HTTP ${HTTP_STATUS}"
    step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
    printf '\n%s骨架金路径验收未通过（第 ② 步就断了）%s\n' "$RED" "$NC"
    exit 2
  fi
fi

AUTH_HEADER="Authorization: Bearer ${TOKEN}"

# ---------------------------------------------------------------------------
# 第 ③ 步：发布方法论
#
# **发布「版本号最大」的那一份**，不写死 v1 ——
# 后端诊断会把模型返回的维度 key 对齐到**当前生效**的方法论
# （diagnosis/service.py::_align_to_rubric：对不上直接 502）。
# 仓库里出了 v2 之后还发布 v1，产品就会退回旧方法论 → 假网关与真方法论对不上 → 诊断 502。
# ---------------------------------------------------------------------------
step_head "发布方法论"

RUBRIC_FILE_PATH="$(python3 - "$ROOT" <<'PY'
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
best = None
for path in (root / "rubric" / "resume").glob("v*.yaml"):
    matched = re.fullmatch(r"v(\d+)\.yaml", path.name)
    if matched and (best is None or int(matched.group(1)) > best[0]):
        best = (int(matched.group(1)), path)
print(f"resume/v{best[0]}.yaml" if best else "")
PY
)"
RUBRIC_FILE_VERSION="$(printf '%s' "$RUBRIC_FILE_PATH" | sed -E 's#^resume/v([0-9]+)\.yaml$#\1#')"

http POST "${API_BASE}/coach/rubric/publish" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"scene\":\"resume\",\"file_path\":\"${RUBRIC_FILE_PATH}\"}"
if [ "$HTTP_STATUS" = "200" ]; then
  RUBRIC_VERSION="$(json_get "$HTTP_BODY" "data.version")"
  step_ok "POST /coach/rubric/publish → HTTP 200"
  step_info "生效版本：v${RUBRIC_VERSION}（scene=resume，file_path=${RUBRIC_FILE_PATH}）"
  if [ "$RUBRIC_VERSION" != "$RUBRIC_FILE_VERSION" ]; then
    step_fail "生效版本号 v${RUBRIC_VERSION} 与文件版本号 v${RUBRIC_FILE_VERSION} 不一致（发布记录与资产错位）"
  else
    step_ok "发布记录版本号与文件名版本号一致（v${RUBRIC_VERSION}）"
  fi
else
  step_fail "POST /coach/rubric/publish → HTTP ${HTTP_STATUS}（期望 200）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  RUBRIC_VERSION=""
fi

# ---------------------------------------------------------------------------
# 第 ④ 步：建案件 + 传简历
# ---------------------------------------------------------------------------
step_head "建案件 + 传简历"
RUN_TAG="$(date +%s)$$"
CASE_NAME="验收候选人-${RUN_TAG}"
# data_origin=acceptance：把这次验收造的案件标成**验收数据**。
# 这一列不进业务指标 —— 验收脚本按设计「逐条不采纳」，混进采纳率会把
# 分母撑大、把分子写脏（实测 229 行反馈里 225 行来自验收脚本，
# 而接口当时还返回 sample_sufficient=true）。
# 标 acceptance 仅管理员可用（case/service.py 的闸门）—— 脚本以 admin 登录。
http POST "${API_BASE}/coach/case/create" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"name\":\"${CASE_NAME}\",\"job_title\":\"后端工程师\",\"job_company\":\"验收公司\",\"jd_text\":\"负责支付系统的后端研发与稳定性建设\",\"data_origin\":\"acceptance\"}"
CASE_ID="$(json_get "$HTTP_BODY" "data.id")"
if [ -n "$CASE_ID" ]; then
  step_ok "POST /coach/case/create → case_id=${CASE_ID}（${CASE_NAME}）"
else
  step_fail "建案件失败 → HTTP ${HTTP_STATUS}"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  printf '\n%s骨架金路径验收未通过（第 ④ 步就断了）%s\n' "$RED" "$NC"
  exit 2
fi

WORK_DIR="$(mktemp -d)"
RESUME_TEXT_1="Zhang San backend engineer responsible for payment system"
RESUME_TEXT_2="Li Si frontend engineer led design system migration"
make_pdf "${WORK_DIR}/resume1.pdf" "$RESUME_TEXT_1"
make_pdf "${WORK_DIR}/resume2.pdf" "$RESUME_TEXT_2"

upload_resume() {
  # $1 = pdf 路径；输出 RESUME_ID / RESUME_RAW_TEXT
  local pdf="$1"
  http POST "${API_BASE}/coach/resume/upload" \
    -H "$AUTH_HEADER" \
    -F "file=@${pdf};type=application/pdf" \
    -F "case_id=${CASE_ID}"
  RESUME_ID="$(json_get "$HTTP_BODY" "data.id")"
  RESUME_RAW_TEXT="$(json_get "$HTTP_BODY" "data.raw_text")"
}
RESUME_ID=""
RESUME_RAW_TEXT=""
upload_resume "${WORK_DIR}/resume1.pdf"
if [ -z "$RESUME_ID" ]; then
  step_fail "上传简历失败 → HTTP ${HTTP_STATUS}"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  printf '\n%s骨架金路径验收未通过（第 ④ 步就断了）%s\n' "$RED" "$NC"
  exit 2
fi
if [ -n "$RESUME_RAW_TEXT" ]; then
  step_ok "POST /coach/resume/upload → resume_id=${RESUME_ID}"
  RESUME_ID_1="$RESUME_ID"
  step_info "raw_text 非空（${#RESUME_RAW_TEXT} 字符）：${RESUME_RAW_TEXT:0:60}"
else
  step_fail "上传成功但 raw_text 为空 → 简历没解析出文本，后续诊断必然失败"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  printf '\n%s骨架金路径验收未通过（第 ④ 步就断了）%s\n' "$RED" "$NC"
  exit 2
fi

# ---------------------------------------------------------------------------
# 第 ⑤ 步：跑诊断
# ---------------------------------------------------------------------------
step_head "跑诊断"
http POST "${API_BASE}/coach/diagnosis/run" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"resume_id\":${RESUME_ID}}"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "POST /coach/diagnosis/run → HTTP ${HTTP_STATUS}（期望 200）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 400)"
  step_info "若报「模型网关不可达 / 未配置模型端点」→ 检查假网关与 OPENAI_BASE_URL"
  printf '\n%s骨架金路径验收未通过（第 ⑤ 步就断了）%s\n' "$RED" "$NC"
  exit 2
fi
REPORT_ID="$(json_get "$HTTP_BODY" "data.id")"
REPORT_MODEL="$(json_get "$HTTP_BODY" "data.model_name")"
REPORT_RUBRIC="$(json_get "$HTTP_BODY" "data.rubric_version")"
REPORT_SCORE="$(json_get "$HTTP_BODY" "data.overall_score")"
FINDINGS_JSON="$(json_get "$HTTP_BODY" "data.findings")"
FINDINGS_COUNT="$(json_len "$FINDINGS_JSON")"
step_ok "POST /coach/diagnosis/run → HTTP 200"
step_info "报告 id=${REPORT_ID}　模型=${REPORT_MODEL}　方法论版本=v${REPORT_RUBRIC}　得分=${REPORT_SCORE}"
step_info "findings 条数=${FINDINGS_COUNT}"
if [ "$FINDINGS_COUNT" -lt 1 ] 2>/dev/null; then
  step_fail "findings 为空（期望 ≥ 1 条）"
  printf '\n%s骨架金路径验收未通过（第 ⑤ 步就断了）%s\n' "$RED" "$NC"
  exit 2
fi
step_ok "findings 非空（${FINDINGS_COUNT} 条）"

# 每条 finding 必须带 source_ref（AI 的每条判断都要能回引到方法论出处）
MISSING_SRC="$(printf '%s' "$FINDINGS_JSON" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    print(-1); raise SystemExit(0)
missing = sum(1 for f in items if not (f.get("source_ref") or "").strip())
print(missing)
' 2>/dev/null || echo -1)"
if [ "$MISSING_SRC" = "0" ]; then
  step_ok "每条 finding 都带 source_ref"
else
  step_fail "有 ${MISSING_SRC} 条 finding 缺 source_ref"
fi

if [ -n "$EXPECT_MODEL" ] && [ "$REPORT_MODEL" != "$EXPECT_MODEL" ]; then
  step_fail "报告里的模型名是「${REPORT_MODEL}」，与期望的「${EXPECT_MODEL}」不符"
else
  step_ok "模型名符合预期（${REPORT_MODEL}）"
fi

# 记下第一条 finding 的 id 与维度（后面第 ⑥⑦ 步要用）
FIRST_FINDING_ID="$(json_get "$FINDINGS_JSON" "0.id")"
FIRST_DIMENSION="$(json_get "$FINDINGS_JSON" "0.dimension_key")"
step_info "首条 finding：id=${FIRST_FINDING_ID}　维度=${FIRST_DIMENSION}"

# 本次运行里，该维度一共否了几条（候选的证据计数应按这个数 +1）
REJECT_COUNT_THIS_DIM="$(printf '%s' "$FINDINGS_JSON" | python3 -c '
import json, sys
key = sys.argv[1]
try:
    items = json.load(sys.stdin)
except Exception:
    print("0"); raise SystemExit(0)
print(sum(1 for f in items if f.get("dimension_key") == key))
' "$FIRST_DIMENSION" 2>/dev/null || echo 0)"

# 第 ⑥ 步之前的候选基线（证据计数是**全局**的 → 断言必须看增量，
# 否则上一轮跑过的残留候选会让断言变成空断言 —— 守护没有区分力）
http GET "${API_BASE}/coach/feedback/candidates?scene=resume" -H "$AUTH_HEADER"
CAND_BASELINE="$(printf '%s' "$(json_get "$HTTP_BODY" "data")" | python3 -c '
import json, sys
key = sys.argv[1]
try:
    items = json.load(sys.stdin)
except Exception:
    print("0"); raise SystemExit(0)
for item in items:
    if item.get("dimension_key") == key:
        print(item.get("evidence_count") or 0); break
else:
    print("0")
' "$FIRST_DIMENSION" 2>/dev/null || echo 0)"
step_info "候选基线（维度 ${FIRST_DIMENSION} 的 evidence_count）：${CAND_BASELINE}；本次将否掉该维度 ${REJECT_COUNT_THIS_DIM} 条"

# ---------------------------------------------------------------------------
# 第 ⑥ 步：逐条不采纳（写唯一标记串）
# ---------------------------------------------------------------------------
step_head "逐条不采纳"
MARKER="HRP-ACCEPT-${RUN_TAG}"
REJECTED=0
FAILED_REJECT=0
for idx in $(seq 0 $((FINDINGS_COUNT - 1))); do
  fid="$(json_get "$FINDINGS_JSON" "${idx}.id")"
  [ -z "$fid" ] && continue
  http PATCH "${API_BASE}/coach/diagnosis/finding/${fid}" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"adopt_state\":2,\"adopt_note\":\"${MARKER}\"}"
  state="$(json_get "$HTTP_BODY" "data.adopt_state")"
  if [ "$HTTP_STATUS" = "200" ] && [ "$state" = "2" ]; then
    REJECTED=$((REJECTED + 1))
  else
    FAILED_REJECT=$((FAILED_REJECT + 1))
    step_info "finding ${fid} 不采纳失败 → HTTP ${HTTP_STATUS}，adopt_state=${state}"
  fi
done
if [ "$FAILED_REJECT" -eq 0 ] && [ "$REJECTED" -gt 0 ]; then
  step_ok "逐条 PATCH adopt_state=2 → ${REJECTED}/${FINDINGS_COUNT} 条成功"
  step_info "标记串：${MARKER}"
else
  step_fail "不采纳失败 ${FAILED_REJECT} 条（成功 ${REJECTED} 条）"
fi

# ---------------------------------------------------------------------------
# 第 ⑦ 步：候选页（该维度出现、evidence_count ≥ 1、**不含**标记串）
# ---------------------------------------------------------------------------
step_head "候选页"
http GET "${API_BASE}/coach/feedback/candidates?scene=resume" -H "$AUTH_HEADER"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "GET /coach/feedback/candidates → HTTP ${HTTP_STATUS}（期望 200）"
else
  CANDIDATES="$(json_get "$HTTP_BODY" "data")"
  CAND_COUNT="$(json_len "$CANDIDATES")"
  # 按维度精确取 evidence_count（维度 key 不在固定下标上 → 用 python3 取）
  CAND_EVIDENCE="$(printf '%s' "$CANDIDATES" | python3 -c '
import json, sys
key = sys.argv[1]
try:
    items = json.load(sys.stdin)
except Exception:
    print(""); raise SystemExit(0)
for item in items:
    if item.get("dimension_key") == key:
        print(item.get("evidence_count")); break
else:
    print("")
' "$FIRST_DIMENSION" 2>/dev/null || true)"
  EXPECT_EVIDENCE=$((CAND_BASELINE + REJECT_COUNT_THIS_DIM))
  step_info "候选清单 ${CAND_COUNT} 条；本维度 ${FIRST_DIMENSION} 的 evidence_count=${CAND_EVIDENCE}（基线 ${CAND_BASELINE} + 本次否掉 ${REJECT_COUNT_THIS_DIM} 条 = 期望 ${EXPECT_EVIDENCE}）"
  if [ -z "$CAND_EVIDENCE" ]; then
    step_fail "候选清单里没有维度 ${FIRST_DIMENSION}"
  elif [ "$CAND_EVIDENCE" != "$EXPECT_EVIDENCE" ]; then
    step_fail "维度 ${FIRST_DIMENSION} 的 evidence_count=${CAND_EVIDENCE}，期望 ${EXPECT_EVIDENCE}（基线 ${CAND_BASELINE} + 本次否掉 ${REJECT_COUNT_THIS_DIM} 条）"
  elif [ "${CAND_EVIDENCE:-0}" -lt 1 ] 2>/dev/null; then
    step_fail "维度 ${FIRST_DIMENSION} 的 evidence_count < 1"
  else
    step_ok "候选清单出现维度 ${FIRST_DIMENSION}，evidence_count=${CAND_EVIDENCE}（≥ 1，且等于基线+本次否掉条数）"
  fi
  if printf '%s' "$HTTP_BODY" | grep -qF "$MARKER"; then
    step_fail "候选响应体里出现了第 ⑥ 步的标记串（裁决 P：候选表不得承载用户自由文本）"
  else
    step_ok "候选响应体不含标记串（裁决 P）"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑧ 步：反馈可追溯（案件维度列表**含**标记串）
# ---------------------------------------------------------------------------
step_head "反馈可追溯"
http GET "${API_BASE}/coach/feedback/list?case_id=${CASE_ID}" -H "$AUTH_HEADER"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "GET /coach/feedback/list → HTTP ${HTTP_STATUS}（期望 200）"
else
  FEEDBACK_COUNT="$(json_len "$(json_get "$HTTP_BODY" "data")")"
  step_info "案件 ${CASE_ID} 的反馈条数：${FEEDBACK_COUNT}"
  if printf '%s' "$HTTP_BODY" | grep -qF "$MARKER"; then
    step_ok "反馈列表含第 ⑥ 步的标记串（猎头原话没丢）"
  else
    step_fail "反馈列表里找不到标记串（证据丢了）"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑨ 步：幂等（同一份简历再诊断 → 报告 id 相同）
# ---------------------------------------------------------------------------
step_head "幂等"
http POST "${API_BASE}/coach/diagnosis/run" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"resume_id\":${RESUME_ID}}"
REPORT_ID_2="$(json_get "$HTTP_BODY" "data.id")"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "重复诊断 → HTTP ${HTTP_STATUS}（期望 200）"
elif [ "$REPORT_ID_2" = "$REPORT_ID" ]; then
  step_ok "同一份简历再诊断 → 报告 id 相同（${REPORT_ID}）"
else
  step_fail "同一份简历再诊断 → 报告 id 变了（${REPORT_ID} → ${REPORT_ID_2}）"
fi

# ---------------------------------------------------------------------------
# 第 ⑩ 步：换简历要新建（同案件再传一份简历 → 报告 id 不同）
# ---------------------------------------------------------------------------
step_head "换简历要新建"
RESUME_ID=""
RESUME_RAW_TEXT=""
upload_resume "${WORK_DIR}/resume2.pdf"
if [ -z "$RESUME_ID" ]; then
  step_fail "第二份简历上传失败 → HTTP ${HTTP_STATUS}"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  step_ok "第二份简历上传成功 → resume_id=${RESUME_ID}"
  http POST "${API_BASE}/coach/diagnosis/run" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"case_id\":${CASE_ID},\"resume_id\":${RESUME_ID}}"
  REPORT_ID_3="$(json_get "$HTTP_BODY" "data.id")"
  if [ "$HTTP_STATUS" != "200" ]; then
    step_fail "第二份简历诊断 → HTTP ${HTTP_STATUS}（期望 200）"
    step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 400)"
  elif [ "$REPORT_ID_3" != "$REPORT_ID" ] && [ -n "$REPORT_ID_3" ]; then
    step_ok "换一份简历 → 报告 id 不同（${REPORT_ID} → ${REPORT_ID_3}）"
  else
    step_fail "换一份简历 → 报告 id 没变（${REPORT_ID} → ${REPORT_ID_3}）—— 幂等键把简历维度吃掉了"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑪ 步：案件时间轴（诊断完成后）
# ---------------------------------------------------------------------------
step_head "案件时间轴"
http GET "${API_BASE}/coach/case/timeline/${CASE_ID}" -H "$AUTH_HEADER"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "GET /coach/case/timeline/${CASE_ID} → HTTP ${HTTP_STATUS}（期望 200）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  TIMELINE="$(json_get "$HTTP_BODY" "data")"
  TIMELINE_COUNT="$(json_len "$TIMELINE")"
  step_ok "GET /coach/case/timeline/${CASE_ID} → HTTP 200（事件 ${TIMELINE_COUNT} 条）"
  # 打印事件类型清单（可复核的实测输出，不是「应该能过」）
  EVENT_TYPES="$(printf '%s' "$TIMELINE" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    print(""); raise SystemExit(0)
print("、".join(str(e.get("event_type") or "") for e in items))
' 2>/dev/null || true)"
  step_info "事件类型清单：${EVENT_TYPES}"
  # 数一数 diagnosis.completed 出现了几次（不只看有没有 → 避免「恰好一次」的空断言）
  DIAG_EVENTS="$(printf '%s' "$TIMELINE" | python3 -c '
import json, sys
want = sys.argv[1]
try:
    items = json.load(sys.stdin)
except Exception:
    print("0"); raise SystemExit(0)
print(sum(1 for e in items if e.get("event_type") == want))
' "diagnosis.completed" 2>/dev/null || echo 0)"
  if [ "${DIAG_EVENTS:-0}" -ge 1 ] 2>/dev/null; then
    step_ok "时间轴里有 diagnosis.completed 事件（${DIAG_EVENTS} 条）"
  else
    step_fail "时间轴里没有 diagnosis.completed 事件（实测 ${DIAG_EVENTS} 条）"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑫ 步：阶段机（合法流转 → 非法流转）
# ---------------------------------------------------------------------------
step_head "阶段机"
# 先读当前阶段：断言的前提是「案件刚建、阶段为 0 待筛」→ 前提变了要看得见
http GET "${API_BASE}/coach/case/detail/${CASE_ID}" -H "$AUTH_HEADER"
CURRENT_STAGE="$(json_get "$HTTP_BODY" "data.stage")"
if [ "$CURRENT_STAGE" != "0" ]; then
  step_fail "案件 ${CASE_ID} 的当前阶段是「${CURRENT_STAGE}」，不是预期的 0（待筛）—— 第 ⑫ 步的前提不成立"
else
  step_ok "案件 ${CASE_ID} 当前阶段 = 0（待筛）"
fi

# 合法流转：待筛(0) → 待沟通(1)
http PATCH "${API_BASE}/coach/case/stage/${CASE_ID}" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d '{"stage":1}'
if [ "$HTTP_STATUS" = "200" ]; then
  step_ok "合法流转 待筛(0) → 待沟通(1) → HTTP 200"
  step_info "回显 stage=$(json_get "$HTTP_BODY" "data.stage")　allowed_next_stages=$(json_get "$HTTP_BODY" "data.allowed_next_stages")"
else
  step_fail "合法流转 待筛(0) → 待沟通(1) → HTTP ${HTTP_STATUS}（期望 200）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
fi

# 非法流转：待沟通(1) → 已面试(3)（跳过「辅导中(2)」）
http PATCH "${API_BASE}/coach/case/stage/${CASE_ID}" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d '{"stage":3}'
# 判定必须收紧到「状态码**恰好 400**」：阶段机非法流转抛 CustomException(msg=...)
# 用默认业务码 → core/exceptions.py 显式登记 RET.EXCEPTION.code → HTTP 400。
# 「4xx 区间」放得过宽 —— 404（路由不存在）也是 4xx，会让「阶段机坏了」的路径判绿。
if [ "$HTTP_STATUS" = "400" ]; then
  step_ok "非法流转 待沟通(1) → 已面试(3) → HTTP 400（阶段机拦下，状态码恰好 400）"
  step_info "错误文案：$(json_get "$HTTP_BODY" "msg")"
elif [ "$HTTP_STATUS" = "200" ]; then
  step_fail "非法流转 待沟通(1) → 已面试(3) 竟然返回 200 —— 阶段机没拦住"
else
  step_fail "非法流转没有得到阶段机的 400（实测 HTTP ${HTTP_STATUS}）—— 可能不是阶段机拦的（路由/鉴权/服务端异常）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
fi

# 阶段流转要在时间轴上留痕
http GET "${API_BASE}/coach/case/timeline/${CASE_ID}" -H "$AUTH_HEADER"
STAGE_EVENTS="$(json_get "$HTTP_BODY" "data" | python3 -c '
import json, sys
want = sys.argv[1]
try:
    items = json.load(sys.stdin)
except Exception:
    print("0"); raise SystemExit(0)
print(sum(1 for e in items if e.get("event_type") == want))
' "case.stage_changed" 2>/dev/null || echo 0)"
if [ "${STAGE_EVENTS:-0}" -ge 1 ] 2>/dev/null; then
  step_ok "时间轴里有 case.stage_changed 事件（${STAGE_EVENTS} 条）"
else
  step_fail "时间轴里没有 case.stage_changed 事件（实测 ${STAGE_EVENTS} 条）"
fi

# ---------------------------------------------------------------------------
# 第 ⑬ 步：沟通提纲 + 沟通记录 + 轮次递增
# ---------------------------------------------------------------------------
step_head "沟通提纲与轮次"
PREP_ROUND_ID=""
# ① 生成提纲（不传 round_id → 服务端自动开一轮）
http POST "${API_BASE}/coach/case/call-prep" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID}}"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "POST /coach/case/call-prep → HTTP ${HTTP_STATUS}（期望 200）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 400)"
  step_info "若报「模型返回了不在当前生效方法论维度中的必问项」→ 假网关自创了维度（见 mock_llm_gateway.py 的 build_call_prep_payload）"
else
  PREP_ROUND_ID="$(json_get "$HTTP_BODY" "data.round_id")"
  step_ok "POST /coach/case/call-prep → HTTP 200（round_id=${PREP_ROUND_ID}　rubric_version=$(json_get "$HTTP_BODY" "data.rubric_version")）"
  # ② 五段齐全（对应 callprep/schema.py::CallPrepOutSchema 的五个文本字段）
  MISSING_SEG=""
  for seg in goals must_ask talking_points risks closings; do
    seg_value="$(json_get "$HTTP_BODY" "data.${seg}")"
    if [ -z "$seg_value" ]; then
      MISSING_SEG="${MISSING_SEG} ${seg}"
    fi
  done
  if [ -n "$MISSING_SEG" ]; then
    step_fail "沟通提纲缺段：${MISSING_SEG}"
  else
    step_ok "沟通提纲五段齐全（goals / must_ask / talking_points / risks / closings）"
    step_info "必问清单：$(json_get "$HTTP_BODY" "data.must_ask")"
  fi
fi

# ③ 轮次递增：记下当前最大 round_no → 再开一轮 → 必须 +1
http GET "${API_BASE}/coach/case/rounds/${CASE_ID}" -H "$AUTH_HEADER"
ROUNDS_BEFORE="$(json_get "$HTTP_BODY" "data")"
MAX_ROUND_NO="$(printf '%s' "$ROUNDS_BEFORE" | python3 -c '
import json, sys
try:
    items = json.load(sys.stdin)
except Exception:
    print(0); raise SystemExit(0)
print(max([int(r.get("round_no") or 0) for r in items], default=0))
' 2>/dev/null || echo 0)"
MAX_ROUND_NO="${MAX_ROUND_NO:-0}"
step_info "提纲自动开的那一轮之后，案件现有轮次 ${MAX_ROUND_NO}（最大 round_no）"
http POST "${API_BASE}/coach/case/rounds" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"goal\":\"验收用：验证轮次 round_no 递增\"}"
NEW_ROUND_ID="$(json_get "$HTTP_BODY" "data.id")"
NEW_ROUND_NO="$(json_get "$HTTP_BODY" "data.round_no")"
if [ -z "$NEW_ROUND_NO" ]; then
  step_fail "POST /coach/case/rounds → HTTP ${HTTP_STATUS}（期望 200），拿不到 round_no"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
elif [ "$NEW_ROUND_NO" -eq "$((MAX_ROUND_NO + 1))" ]; then
  step_ok "下一轮 round_no 递增（${MAX_ROUND_NO} → ${NEW_ROUND_NO}，round_id=${NEW_ROUND_ID}）"
else
  step_fail "下一轮 round_no 没有递增（现有最大 ${MAX_ROUND_NO} → 新轮 ${NEW_ROUND_NO}，期望 $((MAX_ROUND_NO + 1))）"
fi

# ④ 录一条沟通记录 → 时间轴上出现 communication.created
COMM_TARGET_ROUND="${PREP_ROUND_ID:-${NEW_ROUND_ID}}"
if [ -z "$COMM_TARGET_ROUND" ]; then
  step_fail "没有可用的 round_id，无法录入沟通记录"
else
  http POST "${API_BASE}/coach/case/communications" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"case_id\":${CASE_ID},\"round_id\":${COMM_TARGET_ROUND},\"kind\":0,\"goal\":\"验收用目标\",\"discussed\":\"验收用沟通原文\",\"concerns\":\"验收用顾虑\",\"outcome\":\"验收用结论\",\"next_action\":\"验收用下一步\"}"
  if [ "$HTTP_STATUS" != "200" ]; then
    step_fail "POST /coach/case/communications → HTTP ${HTTP_STATUS}（期望 200）"
    step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  else
    step_ok "POST /coach/case/communications → HTTP 200（communication_id=$(json_get "$HTTP_BODY" "data.id")，round_id=${COMM_TARGET_ROUND}）"
    http GET "${API_BASE}/coach/case/timeline/${CASE_ID}" -H "$AUTH_HEADER"
    COMM_EVENTS="$(json_get "$HTTP_BODY" "data" | python3 -c '
import json, sys
want = sys.argv[1]
try:
    items = json.load(sys.stdin)
except Exception:
    print("0"); raise SystemExit(0)
print(sum(1 for e in items if e.get("event_type") == want))
' "communication.created" 2>/dev/null || echo 0)"
    if [ "${COMM_EVENTS:-0}" -ge 1 ] 2>/dev/null; then
      step_ok "时间轴里有 communication.created 事件（${COMM_EVENTS} 条）"
    else
      step_fail "时间轴里没有 communication.created 事件（实测 ${COMM_EVENTS} 条）"
    fi
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑭ 步：采纳率聚合
# ---------------------------------------------------------------------------
step_head "采纳率聚合"
http GET "${API_BASE}/coach/metrics/adoption" -H "$AUTH_HEADER"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "GET /coach/metrics/adoption → HTTP ${HTTP_STATUS}（期望 200）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  step_ok "GET /coach/metrics/adoption → HTTP 200"
  BY_VERSION="$(json_get "$HTTP_BODY" "data.by_version")"
  BY_DIMENSION="$(json_get "$HTTP_BODY" "data.by_dimension")"
  SAMPLE_SIZE="$(json_get "$HTTP_BODY" "data.sample_size")"
  SAMPLE_SUFFICIENT="$(json_get "$HTTP_BODY" "data.sample_sufficient")"
  EXCLUDED_ROWS="$(json_get "$HTTP_BODY" "data.excluded_null_case_rows")"
  METRIC_SCOPE="$(json_get "$HTTP_BODY" "data.scope")"
  EXCLUDED_ACCEPTANCE="$(json_get "$HTTP_BODY" "data.excluded_acceptance_rows")"
  step_info "by_version=${BY_VERSION}"
  step_info "by_dimension=${BY_DIMENSION}"
  step_info "sample_size=${SAMPLE_SIZE}　sample_sufficient=${SAMPLE_SUFFICIENT}　excluded_null_case_rows=${EXCLUDED_ROWS}"
  step_info "scope=${METRIC_SCOPE}　excluded_acceptance_rows=${EXCLUDED_ACCEPTANCE}"
  if [ -z "$BY_VERSION" ]; then
    step_fail "响应里没有 by_version 字段"
  elif [ -z "$SAMPLE_SUFFICIENT" ]; then
    step_fail "响应里没有 sample_sufficient 字段"
  elif [ -z "$SAMPLE_SIZE" ]; then
    step_fail "响应里没有 sample_size 字段"
  elif [ "$METRIC_SCOPE" != "business" ]; then
    step_fail "默认口径不是 business（拿到 ${METRIC_SCOPE}）—— 验收数据会污染业务指标"
  elif [ -z "$EXCLUDED_ACCEPTANCE" ]; then
    step_fail "响应里没有 excluded_acceptance_rows 字段"
  else
    step_ok "by_version / sample_sufficient / sample_size 三个字段都在"
    step_ok "默认口径=business，验收数据被剔在业务指标外（excluded_acceptance_rows=${EXCLUDED_ACCEPTANCE}）"
  fi

  # ⑭.b 隔离的**区分力**断言：业务口径的样本量必须**小于**全量口径 ——
  # 若两者相等，说明验收数据没被隔离（本次跑造的反馈行混进了业务指标）。
  http GET "${API_BASE}/coach/metrics/adoption?scope=all" -H "$AUTH_HEADER"
  ALL_SAMPLE_SIZE="$(json_get "$HTTP_BODY" "data.sample_size")"
  if [ "$HTTP_STATUS" != "200" ] || [ -z "$ALL_SAMPLE_SIZE" ]; then
    step_fail "GET /coach/metrics/adoption?scope=all → HTTP ${HTTP_STATUS}（期望 200）"
  elif [ "$ALL_SAMPLE_SIZE" -le "$SAMPLE_SIZE" ] 2>/dev/null; then
    step_fail "业务口径 sample_size=${SAMPLE_SIZE} 不小于全量口径 ${ALL_SAMPLE_SIZE} → 验收数据没被隔离"
  else
    step_ok "隔离有区分力：业务口径 ${SAMPLE_SIZE} 条 < 全量口径 ${ALL_SAMPLE_SIZE} 条"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑮ 步：档案客户信息 + 简历 AI 抽取 + 应用到档案（档案作业面）
# ---------------------------------------------------------------------------
step_head "档案客户信息与 AI 抽取"

# ⑮.1 客户信息可写可读（档案 = 案件：客户信息挂在档案上）
http PUT "${API_BASE}/coach/case/update/${CASE_ID}" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d '{"phone":"13800001234","source":"猎头推荐","current_company":"示例科技","current_title":"后端工程师","notes":"金路径写入的备注"}'
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "PUT /coach/case/update/${CASE_ID} → HTTP ${HTTP_STATUS}（期望 200）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  CASE_PHONE="$(json_get "$HTTP_BODY" "data.phone")"
  CASE_COMPANY="$(json_get "$HTTP_BODY" "data.current_company")"
  if [ "$CASE_PHONE" = "13800001234" ] && [ "$CASE_COMPANY" = "示例科技" ]; then
    step_ok "档案客户信息写入并回显（phone=${CASE_PHONE}　current_company=${CASE_COMPANY}）"
  else
    step_fail "客户信息没写进去：phone=${CASE_PHONE}　current_company=${CASE_COMPANY}"
  fi
fi

# ⑮.2 上传即 AI 抽取：简历详情里 structure_status 应为 1（已抽取）
http GET "${API_BASE}/coach/resume/detail/${RESUME_ID}" -H "$AUTH_HEADER"
STRUCTURE_STATUS="$(json_get "$HTTP_BODY" "data.structure_status")"
STRUCTURE_COMPANY="$(json_get "$HTTP_BODY" "data.structure.experiences.0.company")"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "GET /coach/resume/detail/${RESUME_ID} → HTTP ${HTTP_STATUS}（期望 200）"
elif [ "$STRUCTURE_STATUS" != "1" ]; then
  step_fail "简历没有结构化抽取结果（structure_status=${STRUCTURE_STATUS}，期望 1）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  step_ok "上传即 AI 抽取：structure_status=1"
  step_info "抽取到的最近一段经历：company=${STRUCTURE_COMPANY}"
fi

# ⑮.3 应用到档案：只填空位（current_company 已填 → 不该被覆盖）
http POST "${API_BASE}/coach/case/apply-profile" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"resume_id\":${RESUME_ID}}"
if [ "$HTTP_STATUS" != "200" ]; then
  step_fail "POST /coach/case/apply-profile → HTTP ${HTTP_STATUS}（期望 200）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  APPLIED_COMPANY="$(json_get "$HTTP_BODY" "data.current_company")"
  APPLIED_PHONE="$(json_get "$HTTP_BODY" "data.phone")"
  if [ "$APPLIED_COMPANY" = "示例科技" ] && [ "$APPLIED_PHONE" = "13800001234" ]; then
    step_ok "应用抽取结果：只填空位，已有值未被覆盖（phone=${APPLIED_PHONE}）"
  else
    step_fail "应用结果不对：current_company=${APPLIED_COMPANY}　phone=${APPLIED_PHONE}"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑯ 步：沟通闭环（建轮次 → 录沟通 → 流转轮次状态）
# ---------------------------------------------------------------------------
step_head "沟通闭环"

http POST "${API_BASE}/coach/case/rounds" \
  -H "$AUTH_HEADER" -H "Content-Type: application/json" \
  -d "{\"case_id\":${CASE_ID},\"goal\":\"金路径建轮次\"}"
NEW_ROUND_ID="$(json_get "$HTTP_BODY" "data.id")"
if [ "$HTTP_STATUS" != "201" ] && [ "$HTTP_STATUS" != "200" ]; then
  step_fail "POST /coach/case/rounds → HTTP ${HTTP_STATUS}（期望 201）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  step_ok "POST /coach/case/rounds → round_id=${NEW_ROUND_ID}"
fi

if [ -n "$NEW_ROUND_ID" ]; then
  # 录一条沟通记录（挂在刚建的轮次上）
  http POST "${API_BASE}/coach/case/communications" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"case_id\":${CASE_ID},\"round_id\":${NEW_ROUND_ID},\"kind\":0,\"goal\":\"对齐岗位画像\",\"discussed\":\"金路径写入的沟通内容\",\"concerns\":\"担心项目深度\",\"outcome\":\"约下周复盘\",\"next_action\":\"改写项目描述\"}"
  if [ "$HTTP_STATUS" != "201" ] && [ "$HTTP_STATUS" != "200" ]; then
    step_fail "POST /coach/case/communications → HTTP ${HTTP_STATUS}（期望 201）"
    step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  else
    step_ok "POST /coach/case/communications → 沟通记录已落库"
  fi

  # 轮次状态流转：准备中 → 沟通中 → 已复盘
  http PATCH "${API_BASE}/coach/case/round/${NEW_ROUND_ID}" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d '{"status":1,"summary":"金路径流转到沟通中"}'
  ROUND_STATUS_AFTER="$(json_get "$HTTP_BODY" "data.status")"
  if [ "$HTTP_STATUS" != "200" ] || [ "$ROUND_STATUS_AFTER" != "1" ]; then
    step_fail "PATCH /coach/case/round/${NEW_ROUND_ID} → HTTP ${HTTP_STATUS}　status=${ROUND_STATUS_AFTER}（期望 200 / 1）"
    step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  else
    step_ok "PATCH /coach/case/round/${NEW_ROUND_ID} → 轮次状态=沟通中"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑰ 步：顾问授权冒烟（顾问能建档 = 不再 403）
# ---------------------------------------------------------------------------
step_head "顾问授权"

CONSULTANT_USERNAME="${HRP_CONSULTANT_USERNAME:-}"
CONSULTANT_PASSWORD="${HRP_CONSULTANT_PASSWORD:-}"
if [ -z "$CONSULTANT_USERNAME" ] || [ -z "$CONSULTANT_PASSWORD" ]; then
  step_warn "未提供 HRP_CONSULTANT_USERNAME / HRP_CONSULTANT_PASSWORD → 跳过顾问授权冒烟"
  step_info "提供后本步会：以顾问身份建档，断言不是 403（只授页面菜单时员工能看不能干）"
else
  http POST "${API_BASE}/system/auth/login" \
    -H "referer: ${DOCS_URL}" \
    -H "Content-Type: application/x-www-form-urlencoded" \
    --data-urlencode "username=${CONSULTANT_USERNAME}" \
    --data-urlencode "password=${CONSULTANT_PASSWORD}"
  CONSULTANT_TOKEN="$(json_get "$HTTP_BODY" "access_token")"
  if [ -z "$CONSULTANT_TOKEN" ]; then
    CONSULTANT_TOKEN="$(json_get "$HTTP_BODY" "data.access_token")"
  fi
  if [ -z "$CONSULTANT_TOKEN" ]; then
    step_fail "顾问登录失败 → HTTP ${HTTP_STATUS}"
    step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  else
    step_ok "顾问登录成功（${CONSULTANT_USERNAME}）"
    CONSULTANT_AUTH="Authorization: Bearer ${CONSULTANT_TOKEN}"
    http POST "${API_BASE}/coach/case/create" \
      -H "$CONSULTANT_AUTH" -H "Content-Type: application/json" \
      -d "{\"name\":\"金路径-顾问建档-${RUN_TAG}\",\"job_title\":\"后端工程师\"}"
    CONSULTANT_CASE_ID="$(json_get "$HTTP_BODY" "data.id")"
    if [ "$HTTP_STATUS" = "200" ] || [ "$HTTP_STATUS" = "201" ]; then
      step_ok "顾问建档成功 → case_id=${CONSULTANT_CASE_ID}（此前只授页面菜单时这里是 403）"
    else
      step_fail "顾问建档 → HTTP ${HTTP_STATUS}（期望 200/201；403 = 顾问没被授按钮权限）"
      step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
    fi

    # 工作台聚合：顾问能看到自己的待办，且待办带案件 id 列表（供点卡片下钻）
    http GET "${API_BASE}/coach/workbench/summary" -H "$CONSULTANT_AUTH"
    if [ "$HTTP_STATUS" != "200" ]; then
      step_fail "GET /coach/workbench/summary（顾问） → HTTP ${HTTP_STATUS}（期望 200）"
    else
      CONSULTANT_CASE_IDS="$(json_get "$HTTP_BODY" "data.todo.case_ids.diagnose")"
      if [ -n "$CONSULTANT_CASE_IDS" ] && [ "$CONSULTANT_CASE_IDS" != "[]" ]; then
        step_ok "顾问工作台聚合可读，待办带案件 id 列表（待诊断：${CONSULTANT_CASE_IDS}）"
      else
        step_fail "顾问工作台的待办没带 case_ids（点待办卡无法下钻）"
      fi
    fi

    # A18 守护：「案件维度的反馈列表」顾问要能读（自己案件的，含自己写下的原话）——
    # 这个接口曾挂管理员专属的 feedback:query → 顾问在诊断页看到红色「无权限操作」。
    if [ -n "$CONSULTANT_CASE_ID" ]; then
      http GET "${API_BASE}/coach/feedback/list?case_id=${CONSULTANT_CASE_ID}" -H "$CONSULTANT_AUTH"
      if [ "$HTTP_STATUS" = "200" ]; then
        step_ok "顾问能读自己案件的反馈列表 → 200（曾经 403，A18）"
      else
        step_fail "GET /coach/feedback/list（顾问） → HTTP ${HTTP_STATUS}（期望 200；403 = 权限串没拆开）"
        step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
      fi
    fi

    # A18 守护（另一半）：「方法论候选」是**平台级资产** → 顾问必须**仍然**读不到
    # （拆权限串时不能顺手把它一起放给顾问）
    http GET "${API_BASE}/coach/feedback/candidates?scene=resume" -H "$CONSULTANT_AUTH"
    if [ "$HTTP_STATUS" = "403" ]; then
      step_ok "顾问读不到方法论候选清单 → 403（平台级资产，管理员专属）"
    else
      step_fail "GET /coach/feedback/candidates（顾问） → HTTP ${HTTP_STATUS}（期望 403；200 = 顾问越权读了平台资产）"
      step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
    fi
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑱ 步：聊天记录材料（文字）→ 抽取草稿 → 顾问确认 → 落沟通记录
#
# **为什么用文字材料而不是录音**：录音要走 ASR（需要真实云端端点与密钥），
# 本地验收没有 → 走文字材料（kind=0）这条**不需要 ASR** 的路径，
# 验收的是「上传 → AI 抽草稿 → 顾问确认才落沟通记录」这条主链。
# 语音路径由 backend/tests/test_coach_recording.py（假 ASR 适配器）覆盖。
# ---------------------------------------------------------------------------
step_head "聊天记录材料（文字）"

# 上传**前**的沟通记录条数（后面用来断言「上传不写事实数据 / 确认才写」）
http GET "${API_BASE}/coach/case/communications/${CASE_ID}" -H "$AUTH_HEADER"
COMM_COUNT_BEFORE="$(json_len "$(json_get "$HTTP_BODY" "data")")"

http POST "${API_BASE}/coach/recording/upload" \
  -H "$AUTH_HEADER" \
  -F "case_id=${CASE_ID}" \
  -F "text=金路径文字聊天记录：候选人关心团队规模与项目深度。"
RECORDING_ID="$(json_get "$HTTP_BODY" "data.id")"
RECORDING_STATUS="$(json_get "$HTTP_BODY" "data.status")"
RECORDING_GOAL="$(json_get "$HTTP_BODY" "data.draft.goal")"
if [ "$HTTP_STATUS" != "200" ] && [ "$HTTP_STATUS" != "201" ]; then
  step_fail "POST /coach/recording/upload → HTTP ${HTTP_STATUS}（期望 200/201）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
elif [ "$RECORDING_STATUS" != "2" ]; then
  step_fail "材料状态=${RECORDING_STATUS}（期望 2 已抽取）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
elif [ -z "$RECORDING_GOAL" ]; then
  step_fail "抽取草稿为空（data.draft.goal 缺失）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  step_ok "POST /coach/recording/upload → 材料 id=${RECORDING_ID}　草稿目标=${RECORDING_GOAL}"
fi

if [ -n "$RECORDING_ID" ]; then
  # **上传后不该多出沟通记录** —— AI 只给草稿，事实由顾问确认后才落
  http GET "${API_BASE}/coach/case/communications/${CASE_ID}" -H "$AUTH_HEADER"
  COMM_COUNT_AFTER_UPLOAD="$(json_len "$(json_get "$HTTP_BODY" "data")")"
  if [ "${COMM_COUNT_AFTER_UPLOAD:-0}" -eq "${COMM_COUNT_BEFORE:-0}" ]; then
    step_ok "上传只给草稿，沟通记录条数没变（${COMM_COUNT_AFTER_UPLOAD} 条）"
  else
    step_fail "上传后沟通记录从 ${COMM_COUNT_BEFORE} 变成 ${COMM_COUNT_AFTER_UPLOAD}（AI 不该直接写事实数据）"
  fi

  http POST "${API_BASE}/coach/recording/${RECORDING_ID}/confirm" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"case_id\":${CASE_ID}}"
  CONFIRMED_COMM_ID="$(json_get "$HTTP_BODY" "data.id")"
  CONFIRMED_KIND="$(json_get "$HTTP_BODY" "data.kind")"
  if [ "$HTTP_STATUS" != "200" ] && [ "$HTTP_STATUS" != "201" ]; then
    step_fail "POST /coach/recording/{id}/confirm → HTTP ${HTTP_STATUS}（期望 200/201）"
    step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  elif [ "$CONFIRMED_KIND" != "1" ]; then
    step_fail "落下的沟通记录 kind=${CONFIRMED_KIND}（期望 1 AI 产出）"
  else
    step_ok "POST /coach/recording/{id}/confirm → 沟通记录 id=${CONFIRMED_COMM_ID}（kind=1）"
  fi

  http GET "${API_BASE}/coach/case/communications/${CASE_ID}" -H "$AUTH_HEADER"
  COMM_COUNT_AFTER_CONFIRM="$(json_len "$(json_get "$HTTP_BODY" "data")")"
  if [ "${COMM_COUNT_AFTER_CONFIRM:-0}" -eq $(( ${COMM_COUNT_BEFORE:-0} + 1 )) ]; then
    step_ok "确认后沟通记录 +1（${COMM_COUNT_BEFORE} → ${COMM_COUNT_AFTER_CONFIRM}）"
  else
    step_fail "确认后沟通记录应为 ${COMM_COUNT_BEFORE}+1 条，实际 ${COMM_COUNT_AFTER_CONFIRM} 条"
  fi

  # 幂等：再确认一次应落同一条（顾问手滑点两次不该产生两条）
  http POST "${API_BASE}/coach/recording/${RECORDING_ID}/confirm" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"case_id\":${CASE_ID}}"
  RECONFIRMED_COMM_ID="$(json_get "$HTTP_BODY" "data.id")"
  http GET "${API_BASE}/coach/case/communications/${CASE_ID}" -H "$AUTH_HEADER"
  COMM_COUNT_AFTER_RECONFIRM="$(json_len "$(json_get "$HTTP_BODY" "data")")"
  if [ "$RECONFIRMED_COMM_ID" = "$CONFIRMED_COMM_ID" ] && [ -n "$CONFIRMED_COMM_ID" ] \
     && [ "${COMM_COUNT_AFTER_RECONFIRM:-0}" -eq "${COMM_COUNT_AFTER_CONFIRM:-0}" ]; then
    step_ok "重复确认落同一条沟通记录（幂等，条数没变）"
  else
    step_fail "重复确认落了两条（第一次=${CONFIRMED_COMM_ID}　第二次=${RECONFIRMED_COMM_ID}）"
  fi
fi

# ---------------------------------------------------------------------------
# 第 ⑲ 步：聊天记录材料（录音）→ ASR 转写 → 抽草稿 → 顾问确认 → 落沟通记录
#
# **为什么单独一步**：第 ⑱ 步走的是文字材料（kind=0），压根不过 ASR；
# 这一步上传**真录音文件**（真 RIFF/WAVE 头，过得了后端的文件头校验），
# 把「存储适配器 → ASR 适配器 → 协议报文 → 响应解析」整条语音链路走一遍。
#
# **前置**：后端必须配好 ASR（ASR_BASE_URL 指向可用端点）。
#   - 本地验收：scripts/mock_asr_gateway.py（假网关，只返固定文本）；
#   - 接真实云端：把 ASR_BASE_URL / ASR_MODEL / ASR_API_KEY 指到服务商即可
#     —— 断言与服务商无关（只断言「有转写文本」和「有草稿」，不断言文本内容）。
#
# **失败语义**：转写失败 → 材料状态=3（失败）+ 原因，**录音仍在库里**；
# 这一步不把「ASR 没配」当成脚本崩掉，而是报出失败原因（提示去配 ASR_*）。
# ---------------------------------------------------------------------------
step_head "聊天记录材料（录音）"

AUDIO_WAV="${WORK_DIR}/goldpath-recording.wav"
make_wav "$AUDIO_WAV"

# 上传**前**的沟通记录条数（断言「上传不写事实数据 / 确认才写」）
http GET "${API_BASE}/coach/case/communications/${CASE_ID}" -H "$AUTH_HEADER"
AUDIO_COMM_BEFORE="$(json_len "$(json_get "$HTTP_BODY" "data")")"

http POST "${API_BASE}/coach/recording/upload" \
  -H "$AUTH_HEADER" \
  -F "case_id=${CASE_ID}" \
  -F "file=@${AUDIO_WAV};type=audio/wav"
AUDIO_RECORDING_ID="$(json_get "$HTTP_BODY" "data.id")"
AUDIO_STATUS="$(json_get "$HTTP_BODY" "data.status")"
AUDIO_TRANSCRIPT="$(json_get "$HTTP_BODY" "data.transcript")"
AUDIO_GOAL="$(json_get "$HTTP_BODY" "data.draft.goal")"
AUDIO_ERROR="$(json_get "$HTTP_BODY" "data.error")"

if [ "$HTTP_STATUS" != "200" ] && [ "$HTTP_STATUS" != "201" ]; then
  step_fail "POST /coach/recording/upload（录音）→ HTTP ${HTTP_STATUS}（期望 200/201）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
elif [ "$AUDIO_STATUS" = "3" ]; then
  step_fail "录音材料转写失败（status=3）：${AUDIO_ERROR}"
  step_info "→ 后端要有可用的 ASR：ASR_BASE_URL / ASR_MODEL / ASR_API_KEY（本地可用 scripts/mock_asr_gateway.py）"
elif [ "$AUDIO_STATUS" != "2" ]; then
  step_fail "录音材料状态=${AUDIO_STATUS}（期望 2 已抽取）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
elif [ -z "$AUDIO_TRANSCRIPT" ]; then
  step_fail "转写文本为空（data.transcript 缺失）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
elif [ -z "$AUDIO_GOAL" ]; then
  step_fail "抽取草稿为空（data.draft.goal 缺失）"
  step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
else
  step_ok "POST /coach/recording/upload（录音）→ 材料 id=${AUDIO_RECORDING_ID}　转写 ${#AUDIO_TRANSCRIPT} 字　草稿目标=${AUDIO_GOAL}"
fi

if [ -n "$AUDIO_RECORDING_ID" ] && [ "$AUDIO_STATUS" = "2" ]; then
  # 上传后不该多出沟通记录（AI 只给草稿）
  http GET "${API_BASE}/coach/case/communications/${CASE_ID}" -H "$AUTH_HEADER"
  AUDIO_COMM_AFTER_UPLOAD="$(json_len "$(json_get "$HTTP_BODY" "data")")"
  if [ "${AUDIO_COMM_AFTER_UPLOAD:-0}" -eq "${AUDIO_COMM_BEFORE:-0}" ]; then
    step_ok "上传录音只给草稿，沟通记录条数没变（${AUDIO_COMM_AFTER_UPLOAD} 条）"
  else
    step_fail "上传录音后沟通记录从 ${AUDIO_COMM_BEFORE} 变成 ${AUDIO_COMM_AFTER_UPLOAD}（AI 不该直接写事实数据）"
  fi

  # 顾问确认 → 落沟通记录（kind=1）
  http POST "${API_BASE}/coach/recording/${AUDIO_RECORDING_ID}/confirm" \
    -H "$AUTH_HEADER" -H "Content-Type: application/json" \
    -d "{\"case_id\":${CASE_ID}}"
  AUDIO_CONFIRMED_ID="$(json_get "$HTTP_BODY" "data.id")"
  AUDIO_CONFIRMED_KIND="$(json_get "$HTTP_BODY" "data.kind")"
  if [ "$HTTP_STATUS" != "200" ] && [ "$HTTP_STATUS" != "201" ]; then
    step_fail "POST /coach/recording/{id}/confirm（录音）→ HTTP ${HTTP_STATUS}（期望 200/201）"
    step_info "响应：$(printf '%s' "$HTTP_BODY" | head -c 300)"
  elif [ "$AUDIO_CONFIRMED_KIND" != "1" ]; then
    step_fail "落下的沟通记录 kind=${AUDIO_CONFIRMED_KIND}（期望 1 AI 产出）"
  else
    step_ok "确认录音草稿 → 沟通记录 id=${AUDIO_CONFIRMED_ID}（kind=1）"
  fi

  http GET "${API_BASE}/coach/case/communications/${CASE_ID}" -H "$AUTH_HEADER"
  AUDIO_COMM_AFTER_CONFIRM="$(json_len "$(json_get "$HTTP_BODY" "data")")"
  if [ "${AUDIO_COMM_AFTER_CONFIRM:-0}" -eq $(( ${AUDIO_COMM_BEFORE:-0} + 1 )) ]; then
    step_ok "确认后沟通记录 +1（${AUDIO_COMM_BEFORE} → ${AUDIO_COMM_AFTER_CONFIRM}）"
  else
    step_fail "确认后沟通记录应为 ${AUDIO_COMM_BEFORE}+1 条，实际 ${AUDIO_COMM_AFTER_CONFIRM} 条"
  fi

  # 录音文件确实落进了存储适配器（材料不只在库里，文件也在）
  http GET "${API_BASE}/coach/recording/detail/${AUDIO_RECORDING_ID}" -H "$AUTH_HEADER"
  AUDIO_STORAGE_PATH="$(json_get "$HTTP_BODY" "data.storage_path")"
  if [ -n "$AUDIO_STORAGE_PATH" ]; then
    step_ok "录音已落存储适配器：${AUDIO_STORAGE_PATH}"
  else
    step_fail "录音的 storage_path 为空（文件没落存储）"
  fi
fi

# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
printf '\n'
if [ "$FAIL" -eq 0 ]; then
  printf '%s骨架金路径验收通过：19 步全 ✓%s\n' "$GREEN" "$NC"
  printf '  案件 id=%s　简历 id=%s（第二份 %s）　报告 id=%s　维度=%s\n' \
    "$CASE_ID" "${RESUME_ID_1:-}" "${RESUME_ID:-}" "$REPORT_ID" "$FIRST_DIMENSION"
  exit 0
fi
printf '%s骨架金路径验收未通过%s\n' "$RED" "$NC"
exit 1
