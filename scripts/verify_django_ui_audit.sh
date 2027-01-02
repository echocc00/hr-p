#!/usr/bin/env bash
# UI 审计包装脚本（AC-6/7/8/9）
# 子命令：source | design | dark | mobile | 1280 | review | all
# 环境变量覆盖：UI_DESIGN_DIR、NODE_PATH、UI_REVIEW_FILE、UI_REVIEW_RUBRIC、UI_SNAPSHOT_USER、
#               UI_AUDIT_PREFIX、UI_AUDIT_PAGES、UI_SNAPSHOT_WITH_CHAIN、UI_SNAPSHOT_WITH_LEADS、UI_SNAPSHOT_WITH_OUTREACH
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$ROOT/django"
UI_DESIGN_DIR="${UI_DESIGN_DIR:-}"
NODE_PATH="${NODE_PATH:-}"
REVIEWS_DIR="$ROOT/docs/reviews"
PREFIX="${UI_AUDIT_PREFIX:-2026-12-26-django-rebuild}"
SOURCE_MD="$REVIEWS_DIR/$PREFIX-ui-source.md"
SOURCE_JSON="$REVIEWS_DIR/$PREFIX-ui-source.json"
DESIGN_OUT="$REVIEWS_DIR/$PREFIX-ui"
DARK_OUT="$REVIEWS_DIR/$PREFIX-dark"
MOBILE_OUT="$REVIEWS_DIR/$PREFIX-mobile"
REVIEW_FILE="${UI_REVIEW_FILE:-$REVIEWS_DIR/$PREFIX-ui-review.md}"
REVIEW_RUBRIC="${UI_REVIEW_RUBRIC:-$REVIEWS_DIR/$PREFIX-ui-rubric.json}"
SNAPSHOT_USER="${UI_SNAPSHOT_USER:-demo_consultant}"
PAGES="${UI_AUDIT_PAGES:-login home case_list case_detail first_call interview rubric_list case_detail_expanded first_call_expanded admin_login admin_index admin_case_list admin_case_change}"

export NODE_PATH
export PYTHONDONTWRITEBYTECODE=1

CMD="${1:-all}"
case "$CMD" in
  source | design | dark | mobile | 1280 | review | all) ;;
  *)
    echo "Usage: $0 [source|design|dark|mobile|1280|review|all]" >&2
    exit 2
    ;;
esac

WORK_DIR=""
SERVER_PID=""
cleanup() {
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  if [ -n "$WORK_DIR" ] && [ -d "$WORK_DIR" ]; then
    rm -rf "$WORK_DIR"
  fi
}
trap cleanup EXIT

fail() {
  echo "FAIL: $*" >&2
  exit 1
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

require_node() {
  command -v node >/dev/null 2>&1 || fail "未找到 node"
  if [ -z "$UI_DESIGN_DIR" ]; then
    fail "未设置 UI_DESIGN_DIR：本脚本依赖外部 ui-design 技能脚本（ui-source-audit.mjs / design-audit.mjs / mobile-audit.mjs 等），不在本仓库内。请设置 UI_DESIGN_DIR=/path/to/ui-design 后重试；仓库内金路径验收不依赖本脚本。"
  fi
  [ -d "$UI_DESIGN_DIR/scripts" ] || fail "UI_DESIGN_DIR 无效（缺少 scripts/）: $UI_DESIGN_DIR"
}

run_source() {
  require_node
  mkdir -p "$REVIEWS_DIR"
  echo "== ui_source_audit: $DJANGO_DIR"
  node "$UI_DESIGN_DIR/scripts/ui-source-audit.mjs" "$DJANGO_DIR" --out "$SOURCE_JSON" --max 200 >"$SOURCE_MD"
  python3 - "$SOURCE_JSON" <<'PY'
import json
import sys

data = json.load(open(sys.argv[1], encoding="utf-8"))
counts = data["counts"]
print(f"ui-source-audit scanned {data['filesScanned']} files: {counts}")
if counts.get("high", 0) > 0:
    print("FAIL: ui-source-audit 存在 high 级发现", file=sys.stderr)
    sys.exit(1)
PY
  echo "PASS source audit -> $SOURCE_MD ($SOURCE_JSON)"
}

start_server_and_snapshots() {
  WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-ui-XXXXXX")"
  local port base
  port="$(free_port)"
  base="http://127.0.0.1:$port"
  export BASE_URL="$base"
  export DATABASE_URL="sqlite:///$WORK_DIR/ui.sqlite3"
  export DJANGO_SETTINGS_MODULE=config.settings.test
  export HRP_DEMO_PASSWORD="${HRP_DEMO_PASSWORD:-demo-pass-12345}"
  cd "$DJANGO_DIR"
  uv run python manage.py migrate --noinput >"$WORK_DIR/migrate.log" 2>&1 || {
    cat "$WORK_DIR/migrate.log" >&2
    fail "migrate 失败"
  }
  uv run python manage.py seed_demo --force >"$WORK_DIR/seed.log" 2>&1 || {
    cat "$WORK_DIR/seed.log" >&2
    fail "seed_demo 失败"
  }
  local snapshot_extra=()
  if [ "${UI_SNAPSHOT_WITH_CHAIN:-0}" = "1" ]; then
    snapshot_extra+=(--with-chain)
  fi
  if [ "${UI_SNAPSHOT_WITH_LEADS:-0}" = "1" ]; then
    snapshot_extra+=(--with-leads)
  fi
  if [ "${UI_SNAPSHOT_WITH_OUTREACH:-0}" = "1" ]; then
    snapshot_extra+=(--with-outreach)
  fi
  if [ "${UI_SNAPSHOT_WITH_SIGNALS:-0}" = "1" ]; then
    snapshot_extra+=(--with-signals)
  fi
  uv run python manage.py render_ui_snapshots \
    --out "$WORK_DIR/snapshots" \
    --static-base "$base" \
    --username "$SNAPSHOT_USER" ${snapshot_extra[@]+"${snapshot_extra[@]}"} >"$WORK_DIR/snapshots.log" 2>&1 || {
    cat "$WORK_DIR/snapshots.log" >&2
    fail "render_ui_snapshots 失败"
  }
  # 同源静态服务器：快照 HTML + Django staticfiles（含本地 woff2 字体），
  # 避免 file:// 页面加载字体被 CORS 拦截（design-audit 会报 console-errors）。
  uv run python "$ROOT/scripts/ui_snapshot_server.py" \
    --root "$WORK_DIR/snapshots" --port "$port" >"$WORK_DIR/server.log" 2>&1 &
  SERVER_PID=$!
  local ready=0
  for _ in $(seq 1 60); do
    if curl -fsS -o /dev/null "$base/login.html" 2>/dev/null; then
      ready=1
      break
    fi
    sleep 0.5
  done
  if [ "$ready" != "1" ]; then
    tail -n 30 "$WORK_DIR/server.log" >&2 || true
    fail "快照静态服务器未在 30s 内就绪"
  fi
  echo "snapshots ready: $WORK_DIR/snapshots (server $base)"
}

summarize_design_report() { # report.json page
  python3 - "$1" "$2" <<'PY'
import json
import sys
from collections import Counter

report = json.load(open(sys.argv[1], encoding="utf-8"))
findings = report.get("findings", [])
counts = Counter(f.get("severity", "?") for f in findings)
print(f"design-audit [{sys.argv[2]}]: {dict(counts)} screenshots={report.get('screenshots', 0)}")
if counts.get("high", 0) or counts.get("critical", 0) or counts.get("blocker", 0):
    print("FAIL: design-audit 存在 high/critical/blocker 级发现", file=sys.stderr)
    sys.exit(1)
PY
}

run_design() {
  require_node
  start_server_and_snapshots
  mkdir -p "$DESIGN_OUT"
  local page
  for page in $PAGES; do
    echo "== design-audit: $page"
    node "$UI_DESIGN_DIR/scripts/design-audit.mjs" \
      --url "$BASE_URL/$page.html" \
      --out "$DESIGN_OUT/$page" >"$WORK_DIR/design-$page.log"
    summarize_design_report "$DESIGN_OUT/$page/report.json" "$page"
  done
  echo "PASS design audit -> $DESIGN_OUT"
}

run_dark() {
  require_node
  start_server_and_snapshots
  # design-audit 没有 colorScheme 参数：复制到临时 WORK_DIR 并只在 newContext 注入 dark 仿真，
  # 其余规则、阈值与产物格式与正式 design-audit 完全一致。
  local dark_audit="$WORK_DIR/design-audit-dark.mjs" mod
  for mod in thresholds waivers rules trust; do
    cp "$UI_DESIGN_DIR/scripts/$mod.mjs" "$WORK_DIR/$mod.mjs"
  done
  python3 - "$UI_DESIGN_DIR/scripts/design-audit.mjs" "$dark_audit" <<'PY'
import sys

src = open(sys.argv[1], encoding="utf-8").read()
needle = "reducedMotion: 'no-preference',"
if src.count(needle) != 1:
    raise SystemExit("design-audit.mjs 中未找到唯一的 reducedMotion 配置，无法注入暗色仿真")
out = src.replace(needle, needle + "\n        colorScheme: 'dark',", 1)
open(sys.argv[2], "w", encoding="utf-8").write(out)
PY
  mkdir -p "$DARK_OUT"
  node "$ROOT/scripts/ui_dark_probe.mjs" --base-url "$BASE_URL" --out "$DARK_OUT/probe.json"
  local page
  for page in $PAGES; do
    echo "== dark design-audit: $page"
    node "$dark_audit" \
      --url "$BASE_URL/$page.html" \
      --out "$DARK_OUT/$page" >"$WORK_DIR/dark-$page.log"
    summarize_design_report "$DARK_OUT/$page/report.json" "$page"
  done
  echo "PASS dark design audit -> $DARK_OUT"
}

run_mobile() {
  require_node
  start_server_and_snapshots
  mkdir -p "$MOBILE_OUT"
  local page
  for page in $PAGES; do
    echo "== mobile-audit: $page"
    if ! node "$UI_DESIGN_DIR/scripts/mobile-audit.mjs" \
      --url "$BASE_URL/$page.html" \
      --out "$MOBILE_OUT/$page" >"$WORK_DIR/mobile-$page.log"; then
      tail -n 40 "$WORK_DIR/mobile-$page.log" >&2 || true
      fail "mobile-audit [$page] 存在 high/medium 级发现"
    fi
    python3 - "$MOBILE_OUT/$page/report.json" "$page" <<'PY'
import json
import sys
from collections import Counter

report = json.load(open(sys.argv[1], encoding="utf-8"))
counts = Counter(f.get("severity", "?") for f in report.get("findings", []))
print(f"mobile-audit [{sys.argv[2]}]: {dict(counts)} screenshots={report.get('screenshots', 0)}")
PY
  done
  echo "PASS mobile audit -> $MOBILE_OUT"
}

run_1280() {
  require_node
  local prev_chain="${UI_SNAPSHOT_WITH_CHAIN:-0}"
  export UI_SNAPSHOT_WITH_CHAIN=1
  start_server_and_snapshots
  export UI_SNAPSHOT_WITH_CHAIN="$prev_chain"
  local files=()
  local page
  # 节点 4 默认折叠（全部已生成时），1280 守卫需用 ?expand=all 的快照检查判定表。
  for page in case_detail_expanded first_call_expanded; do
    [ -f "$WORK_DIR/snapshots/$page.html" ] || fail "缺少快照: $page.html"
    files+=(--url "$BASE_URL/$page.html")
  done
  node "$ROOT/scripts/ui_1280_guard.mjs" "${files[@]}"
  echo "PASS 1280 guard -> case_detail_expanded, first_call_expanded"
}

run_review() {
  local file="$REVIEW_FILE" rubric="$REVIEW_RUBRIC"
  [ -f "$file" ] || fail "视觉评审报告不存在: $file"
  local marker
  for marker in "## 截图路径" "## 六轴评分" "## 首屏落点" "## accent 数量" "## 是否通用" "## 遗留问题"; do
    if ! grep -qF -- "$marker" "$file"; then
      fail "视觉评审报告缺少必需章节: $marker"
    fi
  done
  local png count=0
  while IFS= read -r png; do
    count=$((count + 1))
    if [ ! -f "$ROOT/$png" ]; then
      fail "视觉评审报告引用的截图不存在: $png"
    fi
  done < <(grep -oE '[A-Za-z0-9_./-]+\.png' "$file" | sort -u)
  [ "$count" -ge 6 ] || fail "视觉评审报告引用截图数不足 6（实际 $count）"

  if [ ! -f "$rubric" ]; then
    fail "六轴评分文件不存在: $rubric"
  fi
  require_node
  local log
  log="$(mktemp "${TMPDIR:-/tmp}/hrp-rubric-XXXXXX.log")"
  if ! node "$UI_DESIGN_DIR/scripts/judge-rubric.mjs" --rubric "$rubric" --check >"$log" 2>&1; then
    cat "$log" >&2 || true
    rm -f "$log"
    fail "judge-rubric --check 未通过: $rubric"
  fi
  rm -f "$log"
  echo "PASS review -> $file (截图引用 $count 张，六轴评分通过 judge-rubric --check)"
}

case "$CMD" in
  source)
    run_source
    ;;
  design)
    run_design
    ;;
  dark)
    run_dark
    ;;
  mobile)
    run_mobile
    ;;
  1280)
    run_1280
    ;;
  review)
    run_review
    ;;
  all)
    run_source
    run_design
    run_mobile
    run_1280
    ;;
esac
