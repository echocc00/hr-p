#!/usr/bin/env bash
# ============================================================================
# hr-p 可迁移性检查（Task 7 · 裁决 A / B / C）
#
# 检查 5 件事（裁决 A 逐条实现，不许缩水）：
#   ① 代码与配置里无硬编码**宿主机**绝对路径
#   ② 镜像 tag 不用 latest
#   ③ compose 里**每个服务**都有 healthcheck（逐个服务查，不只查 PG）
#   ④ .env 模板的必需变量齐全（只查「键存在」，不查「值非空」）
#   ⑤ 镜像 tag 非空
#
# 退出码：0 = 全部通过；非 0 = 有项目没过。
#
# 约束：
#   G1 零硬编码绝对路径 —— 仓库根由脚本自身位置推导
#   G2 POSIX 路径风格
#   G3 配置全外置 —— 被检查的文件路径可用环境变量覆盖
#   G4 不依赖 macOS 特性 —— JSON/结构解析只用 python3 标准库，不用 jq
# ============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# 被检查的目标（G3：可用环境变量覆盖，默认指向本仓库）
COMPOSE_FILE="${HRP_COMPOSE_FILE:-$ROOT/docker/docker-compose.dev.yaml}"
ENV_TEMPLATE="${HRP_ENV_TEMPLATE:-$ROOT/docker/.env.development.example}"

# ③ compose 里必须存在、且必须带 healthcheck 的服务
REQUIRED_SERVICES="${HRP_REQUIRED_SERVICES:-postgres redis backend frontend}"

# ④ .env 模板里必须存在的键（清单来自裁决 A；注意 Redis 库名键是 REDIS_DB_NAME，不是 REDIS_DB）
REQUIRED_ENV_KEYS=(
  DATABASE_TYPE DATABASE_HOST DATABASE_PORT DATABASE_USER DATABASE_PASSWORD DATABASE_NAME
  REDIS_HOST REDIS_PORT REDIS_DB_NAME REDIS_USER REDIS_PASSWORD
  SECRET_KEY
  RUBRIC_DIR
  OPENAI_BASE_URL OPENAI_MODEL OPENAI_API_KEY
  LITELLM_BASE_URL LLM_MODEL LLM_MODEL_FAST
  RESUME_STORAGE_PROTOCOL RESUME_STORAGE_ROOT RESUME_STORAGE_HOST RESUME_STORAGE_PORT
  RESUME_STORAGE_USERNAME RESUME_STORAGE_PASSWORD RESUME_STORAGE_BUCKET RESUME_STORAGE_ENDPOINT
  RESUME_STORAGE_REGION RESUME_STORAGE_PATH_PREFIX RESUME_TEMP_DIR RESUME_MAX_SIZE
)

# ① 硬编码路径的扫描范围（include 列表来自裁决 B；**不含 *.md** —— 项目自己的文档里
#    有大量宿主家目录路径引用（形如 Users/... ），扫 *.md 会大面积误报，让脚本失去意义）
SCAN_INCLUDES=(--include='*.py' --include='*.ts' --include='*.vue' --include='*.sh'
               --include='*.yaml' --include='*.yml' --include='*.json'
               --include='*.sql' --include='*.conf')
SCAN_EXCLUDES=(--exclude-dir=.git --exclude-dir=node_modules --exclude-dir=__pycache__
               --exclude-dir=.venv --exclude-dir=dist --exclude-dir=build
               --exclude-dir=.idea --exclude-dir=.vscode
               --exclude-dir=fastapiadmin)

# 路径正则：**必须**是「以非标识符字符开头的宿主家目录前缀」，
#   即 Users/<用户名> 或 home/<用户名> 两种前缀（正则里带前导斜杠）。
#   - 前缀边界：排除 "@views/dashboard/home/index.vue" 这类前端别名（前一个字符是字母）；
#   - 段名要求：家目录前缀后必须跟一段标识符，否则普通相对路径会误伤。
#   ⚠️ 本文件自己也在扫描范围内 —— 注释里**不能**写出带前导斜杠的家目录字面量，
#      否则脚本会把自己扫成 ✗（本项目已经踩过一次）。
HOST_PATH_PATTERN='(^|[^A-Za-z0-9_.-])/(Users|home)/[A-Za-z0-9._-]+'

FAIL=0
PASS_COUNT=0

ok()   { printf '  \033[0;32m✓\033[0m %s\n' "$*"; PASS_COUNT=$((PASS_COUNT + 1)); }
bad()  { printf '  \033[0;31m✗\033[0m %s\n' "$*"; FAIL=1; }
head1() { printf '\n\033[0;34m%s\033[0m\n' "$*"; }

# ---------------------------------------------------------------------------
# 前置：被检查的文件必须存在
# ---------------------------------------------------------------------------
head1 "被检查的目标"
if [ ! -f "$COMPOSE_FILE" ]; then
  bad "compose 文件不存在：$COMPOSE_FILE"
  printf '\n可迁移性检查未通过（前置检查失败）\n'
  exit 1
fi
ok "compose 文件：${COMPOSE_FILE#"$ROOT"/}"

if [ ! -f "$ENV_TEMPLATE" ]; then
  bad "env 模板不存在：$ENV_TEMPLATE"
  printf '\n可迁移性检查未通过（前置检查失败）\n'
  exit 1
fi
ok "env 模板：${ENV_TEMPLATE#"$ROOT"/}"

# ---------------------------------------------------------------------------
# ① 无硬编码宿主绝对路径
# ---------------------------------------------------------------------------
head1 "① 代码与配置里无硬编码宿主绝对路径"
ABS_PATH_HITS="$(grep -rnE "$HOST_PATH_PATTERN" \
  "${SCAN_INCLUDES[@]}" "${SCAN_EXCLUDES[@]}" \
  "$ROOT" 2>/dev/null || true)"
if [ -z "$ABS_PATH_HITS" ]; then
  ok "未发现硬编码的宿主绝对路径"
else
  bad "发现硬编码的宿主绝对路径："
  printf '%s\n' "$ABS_PATH_HITS" | sed 's/^/      /'
  printf '      （提示：宿主路径请用环境变量或脚本自身位置推导）\n'
fi

# ---------------------------------------------------------------------------
# ② / ⑤ 镜像 tag：不用 latest（②）、tag 非空（⑤）—— 分开报
# ---------------------------------------------------------------------------
head1 "② 镜像 tag 不用 latest　/　⑤ 镜像 tag 非空"
IMAGE_LINES="$(grep -nE '^[[:space:]]*image:' "$COMPOSE_FILE" || true)"
if [ -z "$IMAGE_LINES" ]; then
  bad "compose 里没有找到任何 image: 行"
else
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    line_no="${line%%:*}"
    image_value="${line#*image:}"
    # 去掉行尾注释与首尾空白
    image_value="${image_value%%#*}"
    image_value="$(printf '%s' "$image_value" | tr -d '[:space:]' | sed 's/^"//; s/"$//')"
    label="$(printf '%s' "$image_value" | cut -c1-60)"

    # tag = 去掉 digest（@sha256:...）后，最后一个冒号之后的部分
    image_ref="${image_value%%@*}"
    tag="${image_ref##*:}"
    has_colon=0
    case "$image_ref" in
      *:*) has_colon=1 ;;
    esac

    if [ "$has_colon" -eq 0 ] || [ -z "$tag" ]; then
      bad "镜像 tag 为空或缺失（:${line_no} image: ${label}）"
      continue
    fi
    if [ "$tag" = "latest" ]; then
      bad "镜像用了 latest tag（:${line_no} image: ${label}）"
      continue
    fi
    ok "镜像 tag 非空且非 latest（:${line_no} image: ${label}）"
  done <<< "$IMAGE_LINES"
fi

# ---------------------------------------------------------------------------
# ③ compose 每个服务都要有 healthcheck
# ---------------------------------------------------------------------------
head1 "③ compose 里每个服务都有 healthcheck"
# 用 python3 标准库解析 services 段（结构化解析，不靠脆弱的 grep）：
# 每个服务块（2 空格缩进的键）内是否出现 4 空格缩进的 healthcheck:。
SERVICE_TABLE="$(python3 - "$COMPOSE_FILE" <<'PY'
import re
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as handle:
    lines = handle.read().splitlines()

services = {}
current = None
in_services = False
for raw in lines:
    stripped = raw.strip()
    if stripped.startswith("#"):
        continue
    if raw and not raw[0].isspace():
        # 顶层键（services: / volumes: / name: ...）
        in_services = stripped == "services:"
        current = None
        continue
    if not in_services:
        continue
    match = re.match(r"^  ([A-Za-z0-9_.-]+):\s*$", raw)
    if match:
        current = match.group(1)
        services.setdefault(current, False)
        continue
    if current and re.match(r"^    healthcheck:", raw):
        services[current] = True

for name, healthy in services.items():
    print(f"{name}\t{'yes' if healthy else 'no'}")
PY
)"

if [ -z "$SERVICE_TABLE" ]; then
  bad "没能从 compose 里解析出任何服务"
else
  for svc in $REQUIRED_SERVICES; do
    row="$(printf '%s\n' "$SERVICE_TABLE" | awk -F'\t' -v s="$svc" '$1 == s {print $2; exit}')"
    if [ -z "$row" ]; then
      bad "compose 里缺少必需服务：${svc}"
    elif [ "$row" = "yes" ]; then
      ok "服务 ${svc} 有 healthcheck"
    else
      bad "服务 ${svc} 缺 healthcheck"
    fi
  done
  # compose 里出现但不在必需清单里的服务，也要求有 healthcheck（否则守护有缺口）
  while IFS=$'\t' read -r svc healthy; do
    [ -z "$svc" ] && continue
    case " $REQUIRED_SERVICES " in
      *" $svc "*) continue ;;
    esac
    if [ "$healthy" = "yes" ]; then
      ok "服务 ${svc}（非必需清单）有 healthcheck"
    else
      bad "服务 ${svc}（非必需清单）缺 healthcheck"
    fi
  done <<< "$SERVICE_TABLE"
fi

# ---------------------------------------------------------------------------
# ④ .env 模板必需变量齐全
# ---------------------------------------------------------------------------
head1 "④ .env 模板的必需变量齐全"
MISSING_KEYS=()
for key in "${REQUIRED_ENV_KEYS[@]}"; do
  if grep -qE "^${key}=" "$ENV_TEMPLATE"; then
    :
  else
    MISSING_KEYS+=("$key")
  fi
done
if [ "${#MISSING_KEYS[@]}" -eq 0 ]; then
  ok "${#REQUIRED_ENV_KEYS[@]} 个必需变量全部存在"
else
  bad "缺少必需变量（${#MISSING_KEYS[@]} 个）：${MISSING_KEYS[*]}"
fi

# ---------------------------------------------------------------------------
# 附加：方法论资产在位（骨架跑起来的必要条件）
# ---------------------------------------------------------------------------
head1 "附加检查"
if [ -f "$ROOT/rubric/resume/v1.yaml" ] && [ -f "$ROOT/rubric/call/v1.yaml" ]; then
  ok "方法论资产在位（rubric/resume/v1.yaml、rubric/call/v1.yaml）"
else
  bad "方法论资产缺失（rubric/resume/v1.yaml 或 rubric/call/v1.yaml）"
fi

# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
printf '\n'
if [ "$FAIL" -eq 0 ]; then
  printf '\033[0;32m可迁移性检查通过\033[0m（%d 项全部 ✓）\n' "$PASS_COUNT"
  exit 0
fi
printf '\033[0;31m可迁移性检查未通过\033[0m\n'
exit 1
