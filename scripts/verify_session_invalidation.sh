#!/usr/bin/env bash
# ============================================================================
# A14 验收：权限变更后主动失效相关用户会话
#
# 验的是什么（一句话）：**管理员改权限之后，受影响用户的旧令牌立刻作废**，
# 不再是「权限改了，但在线会话还拿着旧快照用到过期」。
#
# 步骤 ↔ 断言：
#   ① 管理员登录                        → 拿到管理端令牌
#   ② 造临时「菜单权限 + 角色 + 用户」   → 用户只拥有这一个角色的权限
#   ③ 临时用户登录                      → 旧令牌**能用**（GET 用户列表 200）
#   ④ 管理员收回该角色的菜单授权        → 触发「主动失效」（角色授权这条埋点路径）
#   ⑤ 旧 access_token 再请求           → **401**（会话已作废，不是「权限没生效」）
#   ⑥ 旧 refresh_token 换新令牌         → **401**（刷新令牌也作废，否则前端能续期复活）
#   ⑦ 临时用户重新登录                  → 新令牌**没有**那个权限（GET 用户列表 403）
#   ⑧ 重新授权 + 重新登录                → 权限回来了（新令牌 GET 用户列表 200）
#   ⑨ 改菜单权限串                     → 旧令牌**立刻 401**（菜单变更那条埋点路径）
#                                     → 再登一次：新权限串生效（新接口 200 / 旧接口 403）
#   ⑩ 无辜账号不受影响                  → 管理员自己的会话照常可用（200）
#
# 前置条件：
#   1. 后端已起（默认 http://localhost:8001，用 HRP_BACKEND_ROOT_URL 覆盖）；
#   2. 环境变量 HRP_USERNAME / HRP_PASSWORD（脚本自己登录）。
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

HRP_USERNAME="${HRP_USERNAME:-admin}"
HRP_PASSWORD="${HRP_PASSWORD:-}"

HTTP_TIMEOUT="${HRP_HTTP_TIMEOUT:-60}"
STEP=0
FAIL=0
WORK_DIR=""
RESP_FILE=""
HTTP_STATUS=""
HTTP_BODY=""

# 临时数据（结束前清理）
TMP_MENU_ID=""
TMP_ROLE_ID=""
TMP_USER_ID=""
TMP_SUFFIX=""

RED='\033[0;31m'; GREEN='\033[0;32m'; BLUE='\033[0;34m'; YELLOW='\033[0;33m'; NC='\033[0m'

cleanup() {
  # 临时数据也要清 —— **中途失败（die）时同样清**，别把垃圾留在库里
  if [ -n "${ADMIN_TOKEN:-}" ]; then
    cleanup_tmp_data "$ADMIN_TOKEN" || true
  fi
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

die() {
  step_fail "$*"
  printf '\n%sA14 验收未通过（第 %s 步断了）%s\n' "$RED" "$STEP" "$NC"
  exit 2
}

# ---------------------------------------------------------------------------
# HTTP / JSON 工具（不用 jq，G4）
# ---------------------------------------------------------------------------
http() {
  local method="$1" url="$2"
  shift 2
  RESP_FILE="$(mktemp)"
  HTTP_STATUS="$(curl -s -o "$RESP_FILE" -w '%{http_code}' \
    --max-time "$HTTP_TIMEOUT" -X "$method" "$url" "$@" || echo "000")"
  HTTP_BODY="$(cat "$RESP_FILE" 2>/dev/null || true)"
}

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

# 从 JWT 里取 sub（会话 ID），不做签名校验 —— 只用来在日志里定位会话
jwt_sub() {
  printf '%s' "$1" | python3 -c '
import base64, json, sys
token = sys.stdin.read().strip()
try:
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    print(json.loads(base64.urlsafe_b64decode(payload)).get("sub", ""))
except Exception:
    print("")
' 2>/dev/null || true
}

rand_suffix() {
  python3 -c 'import uuid; print(uuid.uuid4().hex[:10])'
}

# ---------------------------------------------------------------------------
# 临时数据清理（步骤 ⑩ 之后调用；中途失败也尽量清）
# ---------------------------------------------------------------------------
cleanup_tmp_data() {
  local token="$1"
  [ -z "$token" ] && return 0
  if [ -n "$TMP_USER_ID" ]; then
    curl -s --max-time 20 -X DELETE "${API_BASE}/system/user/delete" \
      -H "Authorization: Bearer ${token}" -H 'Content-Type: application/json' \
      -d "[${TMP_USER_ID}]" >/dev/null 2>&1 || true
  fi
  if [ -n "$TMP_ROLE_ID" ]; then
    curl -s --max-time 20 -X DELETE "${API_BASE}/system/role/delete" \
      -H "Authorization: Bearer ${token}" -H 'Content-Type: application/json' \
      -d "[${TMP_ROLE_ID}]" >/dev/null 2>&1 || true
  fi
  if [ -n "$TMP_MENU_ID" ]; then
    curl -s --max-time 20 -X DELETE "${API_BASE}/system/menu/delete" \
      -H "Authorization: Bearer ${token}" -H 'Content-Type: application/json' \
      -d "[${TMP_MENU_ID}]" >/dev/null 2>&1 || true
  fi
  if [ -n "$TMP_PAGE_ID" ]; then
    curl -s --max-time 20 -X DELETE "${API_BASE}/system/menu/delete" \
      -H "Authorization: Bearer ${token}" -H 'Content-Type: application/json' \
      -d "[${TMP_PAGE_ID}]" >/dev/null 2>&1 || true
  fi
  if [ -n "$TMP_DIR_ID" ]; then
    curl -s --max-time 20 -X DELETE "${API_BASE}/system/menu/delete" \
      -H "Authorization: Bearer ${token}" -H 'Content-Type: application/json' \
      -d "[${TMP_DIR_ID}]" >/dev/null 2>&1 || true
  fi
}

# ---------------------------------------------------------------------------
# 前置检查
# ---------------------------------------------------------------------------
step_head "前置检查"
if [ -z "$HRP_PASSWORD" ]; then
  die "缺少 HRP_PASSWORD（脚本需要自己登录管理端）"
fi
HTTP_STATUS="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "${DOCS_URL}" || echo "000")"
[ "$HTTP_STATUS" = "200" ] || die "后端不可达（${BACKEND_ROOT_URL} → HTTP ${HTTP_STATUS}）"
step_ok "后端可达：${BACKEND_ROOT_URL}"

# ---------------------------------------------------------------------------
# ① 管理员登录
# ---------------------------------------------------------------------------
step_head "管理员登录"
http POST "${API_BASE}/system/auth/login" \
  -H "referer: ${DOCS_URL}" \
  --data-urlencode "username=${HRP_USERNAME}" \
  --data-urlencode "password=${HRP_PASSWORD}"
[ "$HTTP_STATUS" = "200" ] || die "管理员登录失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
# 带 docs referer 登录时响应是**扁平**的 LoginOutSchema（不是 data 包裹）
ADMIN_TOKEN="$(json_get "$HTTP_BODY" "access_token")"
[ -n "$ADMIN_TOKEN" ] || die "没拿到管理员 access_token"
step_ok "管理员 ${HRP_USERNAME} 登录成功"

# ---------------------------------------------------------------------------
# ② 造临时「菜单权限 + 角色 + 用户」
# ---------------------------------------------------------------------------
step_head "造临时数据（菜单权限 + 角色 + 用户）"
TMP_SUFFIX="$(rand_suffix)"
TMP_USER_NAME="it_a14_${TMP_SUFFIX}"
TMP_ROLE_CODE="IT_A14_${TMP_SUFFIX}"
TMP_ROLE_NAME="A14验收角色_${TMP_SUFFIX}"
TMP_MENU_NAME="A14验收按钮_${TMP_SUFFIX}"
TMP_DIR_NAME="A14验收目录_${TMP_SUFFIX}"
TMP_PAGE_NAME="A14验收页面_${TMP_SUFFIX}"
TMP_DIR_ID=""
TMP_PAGE_ID=""
# 借用一个**真实存在**的接口权限串，这样「授权前能调、授权后调不了」是可判定的
TARGET_PERMISSION="module_system:user:query"
# 第 ⑨ 步把权限串换成另一个真实权限串（走「菜单变更」这条埋点路径）
NEW_PERMISSION="module_system:menu:query"

# 菜单层级规则：目录(1) → 菜单(2) → 按钮(3)。按钮不能挂在目录下，
# 所以这里造「目录 → 页面 → 按钮」三层，清理时删目录即可（子节点一并带走）。
http POST "${API_BASE}/system/menu/create" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"name\":\"${TMP_DIR_NAME}\",\"type\":1,\"order\":999,\"route_name\":\"IT_A14_${TMP_SUFFIX}\",\"route_path\":\"/it-a14-${TMP_SUFFIX}\",\"redirect\":\"/it-a14-${TMP_SUFFIX}\"}"
[ "$HTTP_STATUS" = "201" ] || [ "$HTTP_STATUS" = "200" ] || die "创建临时目录失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
TMP_DIR_ID="$(json_get "$HTTP_BODY" "data.id")"
[ -n "$TMP_DIR_ID" ] || die "创建临时目录后没拿到 id"
step_ok "临时目录 id=${TMP_DIR_ID}"

http POST "${API_BASE}/system/menu/create" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"name\":\"${TMP_PAGE_NAME}\",\"type\":2,\"order\":999,\"parent_id\":${TMP_DIR_ID},\"route_name\":\"IT_A14_PAGE_${TMP_SUFFIX}\",\"route_path\":\"/it-a14-${TMP_SUFFIX}/page\",\"component_path\":\"module_system/it-a14/index\",\"redirect\":\"/it-a14-${TMP_SUFFIX}/page\"}"
[ "$HTTP_STATUS" = "201" ] || [ "$HTTP_STATUS" = "200" ] || die "创建临时页面失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
TMP_PAGE_ID="$(json_get "$HTTP_BODY" "data.id")"
[ -n "$TMP_PAGE_ID" ] || die "创建临时页面后没拿到 id"
step_ok "临时页面 id=${TMP_PAGE_ID}"

http POST "${API_BASE}/system/menu/create" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"name\":\"${TMP_MENU_NAME}\",\"type\":3,\"order\":999,\"permission\":\"${TARGET_PERMISSION}\",\"parent_id\":${TMP_PAGE_ID}}"
[ "$HTTP_STATUS" = "201" ] || [ "$HTTP_STATUS" = "200" ] || die "创建临时按钮失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
TMP_MENU_ID="$(json_get "$HTTP_BODY" "data.id")"
[ -n "$TMP_MENU_ID" ] || die "创建临时按钮后没拿到 id"
step_ok "临时按钮 id=${TMP_MENU_ID}（权限串 ${TARGET_PERMISSION}）"

http POST "${API_BASE}/system/role/create" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"name\":\"${TMP_ROLE_NAME}\",\"code\":\"${TMP_ROLE_CODE}\",\"order\":999,\"status\":0}"
[ "$HTTP_STATUS" = "201" ] || [ "$HTTP_STATUS" = "200" ] || die "创建临时角色失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
TMP_ROLE_ID="$(json_get "$HTTP_BODY" "data.id")"
[ -n "$TMP_ROLE_ID" ] || die "创建临时角色后没拿到 id"
step_ok "临时角色 id=${TMP_ROLE_ID}"

http PUT "${API_BASE}/system/role/permission" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"role_ids\":[${TMP_ROLE_ID}],\"menu_ids\":[${TMP_MENU_ID}],\"data_scope\":1}"
[ "$HTTP_STATUS" = "200" ] || die "给临时角色授权失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
step_ok "临时角色已授权（menu_ids=[${TMP_MENU_ID}]）"

TMP_PASSWORD="${HRP_TMP_PASSWORD:-Aa123456!Aa}"
http POST "${API_BASE}/system/user/create" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"username\":\"${TMP_USER_NAME}\",\"password\":\"${TMP_PASSWORD}\",\"name\":\"A14验收用户\",\"role_ids\":[${TMP_ROLE_ID}],\"status\":0}"
[ "$HTTP_STATUS" = "201" ] || [ "$HTTP_STATUS" = "200" ] || die "创建临时用户失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
TMP_USER_ID="$(json_get "$HTTP_BODY" "data.id")"
[ -n "$TMP_USER_ID" ] || die "创建临时用户后没拿到 id"
step_ok "临时用户 id=${TMP_USER_ID}（账号 ${TMP_USER_NAME}）"

# ---------------------------------------------------------------------------
# ③ 临时用户登录 → 旧令牌确实能用
# ---------------------------------------------------------------------------
step_head "临时用户登录（旧令牌可用）"
http POST "${API_BASE}/system/auth/login" \
  -H "referer: ${DOCS_URL}" \
  --data-urlencode "username=${TMP_USER_NAME}" \
  --data-urlencode "password=${TMP_PASSWORD}"
[ "$HTTP_STATUS" = "200" ] || die "临时用户登录失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
USER_TOKEN="$(json_get "$HTTP_BODY" "access_token")"
USER_REFRESH="$(json_get "$HTTP_BODY" "refresh_token")"
[ -n "$USER_TOKEN" ] || die "没拿到临时用户的 access_token"
step_ok "临时用户登录成功（会话 $(jwt_sub "$USER_TOKEN")）"

http GET "${API_BASE}/system/user/list?page_no=1&page_size=1" -H "Authorization: Bearer ${USER_TOKEN}"
[ "$HTTP_STATUS" = "200" ] || die "授权后临时用户仍调不动用户列表（HTTP ${HTTP_STATUS}）—— 授权没生效，测的不是 A14"
step_ok "旧令牌此刻**可用**（GET 用户列表 200）"

# ---------------------------------------------------------------------------
# ④ 管理员收回该角色的菜单授权 → 触发主动失效
# ---------------------------------------------------------------------------
step_head "管理员收回该角色的授权（触发主动失效）"
http PUT "${API_BASE}/system/role/permission" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"role_ids\":[${TMP_ROLE_ID}],\"menu_ids\":[],\"data_scope\":1}"
[ "$HTTP_STATUS" = "200" ] || die "收回授权失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
step_ok "已收回（menu_ids=[]）"

# ---------------------------------------------------------------------------
# ⑤ 旧 access_token → 必须 401
# ---------------------------------------------------------------------------
step_head "旧 access_token 再请求 → 必须 401"
http GET "${API_BASE}/system/user/list?page_no=1&page_size=1" -H "Authorization: Bearer ${USER_TOKEN}"
if [ "$HTTP_STATUS" = "401" ]; then
  step_ok "旧令牌已被作废（HTTP 401）：${HTTP_BODY}"
else
  die "旧令牌仍然可用（HTTP ${HTTP_STATUS}）—— 权限变更没有主动失效会话：${HTTP_BODY}"
fi

# ---------------------------------------------------------------------------
# ⑥ 旧 refresh_token → 也必须 401（否则前端能续期复活）
# ---------------------------------------------------------------------------
step_head "旧 refresh_token 换令牌 → 必须 401"
# 刷新端点的 body 是**裸字符串**（FastAPI: payload: str = Body(...)）→ 要发 JSON 字符串
http POST "${API_BASE}/system/auth/token/refresh" \
  -H 'Content-Type: application/json' \
  -d "\"${USER_REFRESH}\""
if [ "$HTTP_STATUS" = "401" ]; then
  step_ok "刷新令牌也已作废（HTTP 401）"
else
  die "旧 refresh_token 还能换出新令牌（HTTP ${HTTP_STATUS}）—— 会话没被真正作废：${HTTP_BODY}"
fi

# ---------------------------------------------------------------------------
# ⑦ 重新登录 → 新快照里没有那个权限
# ---------------------------------------------------------------------------
step_head "重新登录 → 新快照里没有那个权限"
http POST "${API_BASE}/system/auth/login" \
  -H "referer: ${DOCS_URL}" \
  --data-urlencode "username=${TMP_USER_NAME}" \
  --data-urlencode "password=${TMP_PASSWORD}"
[ "$HTTP_STATUS" = "200" ] || die "临时用户重新登录失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
NEW_TOKEN="$(json_get "$HTTP_BODY" "access_token")"
[ -n "$NEW_TOKEN" ] || die "重新登录没拿到 access_token"

http GET "${API_BASE}/system/user/list?page_no=1&page_size=1" -H "Authorization: Bearer ${NEW_TOKEN}"
if [ "$HTTP_STATUS" = "403" ]; then
  step_ok "新令牌可用，但那个权限已收回（HTTP 403）"
else
  die "收回的权限仍然生效（HTTP ${HTTP_STATUS}）—— 收回没落地：${HTTP_BODY}"
fi

# ---------------------------------------------------------------------------
# ⑧ 重新授权 + 重新登录 → 权限回来了
# ---------------------------------------------------------------------------
step_head "重新授权 + 重新登录 → 权限回来了"
http PUT "${API_BASE}/system/role/permission" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"role_ids\":[${TMP_ROLE_ID}],\"menu_ids\":[${TMP_MENU_ID}],\"data_scope\":1}"
[ "$HTTP_STATUS" = "200" ] || die "重新授权失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
step_ok "已重新授权（menu_ids=[${TMP_MENU_ID}]）"

http POST "${API_BASE}/system/auth/login" \
  -H "referer: ${DOCS_URL}" \
  --data-urlencode "username=${TMP_USER_NAME}" \
  --data-urlencode "password=${TMP_PASSWORD}"
[ "$HTTP_STATUS" = "200" ] || die "临时用户重新登录失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
TOKEN_V2="$(json_get "$HTTP_BODY" "access_token")"
[ -n "$TOKEN_V2" ] || die "重新登录没拿到 access_token"

http GET "${API_BASE}/system/user/list?page_no=1&page_size=1" -H "Authorization: Bearer ${TOKEN_V2}"
[ "$HTTP_STATUS" = "200" ] || die "重新授权后仍调不动用户列表（HTTP ${HTTP_STATUS}）—— 授权没生效，测的不是 A14"
step_ok "新令牌可用（GET 用户列表 200）"

# ---------------------------------------------------------------------------
# ⑨ 改菜单权限串 → 旧令牌立刻 401（走「菜单变更」那条埋点路径）
# ---------------------------------------------------------------------------
step_head "改菜单权限串 → 旧令牌立刻 401"
# 权限串从 module_system:user:query 换成 module_system:menu:query：
# 命中的是 menu.update → _invalidate_menu_users 这条路径（不是角色授权那条）
http PUT "${API_BASE}/system/menu/update/${TMP_MENU_ID}" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H 'Content-Type: application/json' \
  -d "{\"permission\":\"${NEW_PERMISSION}\"}"
[ "$HTTP_STATUS" = "200" ] || die "改菜单权限串失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
step_ok "菜单权限串已改为 ${NEW_PERMISSION}"

http GET "${API_BASE}/system/user/list?page_no=1&page_size=1" -H "Authorization: Bearer ${TOKEN_V2}"
if [ "$HTTP_STATUS" = "401" ]; then
  step_ok "旧令牌已被作废（HTTP 401）：${HTTP_BODY}"
else
  die "改权限串后旧令牌仍可用（HTTP ${HTTP_STATUS}）—— 菜单路径没有主动失效会话：${HTTP_BODY}"
fi

# 再登一次：新快照应该是**新**权限串（旧串随快照一起换掉）
http POST "${API_BASE}/system/auth/login" \
  -H "referer: ${DOCS_URL}" \
  --data-urlencode "username=${TMP_USER_NAME}" \
  --data-urlencode "password=${TMP_PASSWORD}"
[ "$HTTP_STATUS" = "200" ] || die "临时用户第三次登录失败（HTTP ${HTTP_STATUS}）：${HTTP_BODY}"
TOKEN_V3="$(json_get "$HTTP_BODY" "access_token")"
[ -n "$TOKEN_V3" ] || die "第三次登录没拿到 access_token"

http GET "${API_BASE}/system/menu/tree" -H "Authorization: Bearer ${TOKEN_V3}"
[ "$HTTP_STATUS" = "200" ] || die "新权限串没生效（HTTP ${HTTP_STATUS}）—— 权限串没真正换掉：${HTTP_BODY}"
step_ok "新权限串生效（新令牌 GET 菜单树 200）"

http GET "${API_BASE}/system/user/list?page_no=1&page_size=1" -H "Authorization: Bearer ${TOKEN_V3}"
if [ "$HTTP_STATUS" = "403" ]; then
  step_ok "旧权限串已随快照一起失效（HTTP 403）"
else
  die "旧权限串仍然生效（HTTP ${HTTP_STATUS}）—— 权限串没真正换掉：${HTTP_BODY}"
fi

# ---------------------------------------------------------------------------
# ⑩ 无辜账号不受影响 + 清理
# ---------------------------------------------------------------------------
step_head "无辜账号不受影响 + 清理临时数据"
http GET "${API_BASE}/system/user/list?page_no=1&page_size=1" -H "Authorization: Bearer ${ADMIN_TOKEN}"
[ "$HTTP_STATUS" = "200" ] || die "管理员自己的会话被误伤（HTTP ${HTTP_STATUS}）"
step_ok "管理员会话未受影响（GET 用户列表 200）"

cleanup_tmp_data "$ADMIN_TOKEN"
step_ok "临时数据已清理（菜单 ${TMP_MENU_ID} / 角色 ${TMP_ROLE_ID} / 用户 ${TMP_USER_ID}）"
TMP_MENU_ID=""; TMP_ROLE_ID=""; TMP_USER_ID=""

# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
printf '\n%s━━ 汇总 ━━%s\n' "$BLUE" "$NC"
if [ "$FAIL" -eq 0 ]; then
  printf '  %s✓%s A14 验收通过：权限变更后旧会话**立刻作废**，重新登录即拿到新权限\n' "$GREEN" "$NC"
  exit 0
fi
printf '  %s✗%s A14 验收失败\n' "$RED" "$NC"
exit 1
