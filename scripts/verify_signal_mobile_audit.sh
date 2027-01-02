#!/usr/bin/env bash
# 市场信号三页 · 移动端等价审计（AC-9）
# 起隔离临时 SQLite → seed_demo → render_ui_snapshots --with-signals → 本地静态快照服务
# → scripts/ui_mobile_audit.mjs（390 / 844 横屏 / 200% 根字号横向溢出检查 + 截图）
# 产物：docs/reviews/2027-01-02-market-lead-signal-chain-mobile/（report.json / report.md / <page>/*.png）
# 不访问外网；不修改 django/db.sqlite3。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DJANGO_DIR="$ROOT/django"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hrp-signal-mobile-XXXXXX")"
SERVER_PID=""
PAGES="${UI_AUDIT_PAGES:-signal_list signal_new signal_detail}"
OUT="${UI_MOBILE_OUT:-$ROOT/docs/reviews/2027-01-02-market-lead-signal-chain-mobile}"

cleanup() {
  if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  rm -rf "$WORK_DIR"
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

command -v node >/dev/null 2>&1 || fail "未找到 node"
PORT="$(free_port)"
BASE="http://127.0.0.1:$PORT"

export DATABASE_URL="sqlite:///$WORK_DIR/ui.sqlite3"
export DJANGO_SETTINGS_MODULE=config.settings.test
export HRP_DISABLE_LOCAL_ENV=1
export HRP_DEMO_PASSWORD="${HRP_DEMO_PASSWORD:-demo-pass-12345}"
export PYTHONDONTWRITEBYTECODE=1

cd "$DJANGO_DIR"
uv run python manage.py migrate --noinput >"$WORK_DIR/migrate.log" 2>&1 || {
  cat "$WORK_DIR/migrate.log" >&2
  fail "migrate 失败"
}
uv run python manage.py seed_demo --force >"$WORK_DIR/seed.log" 2>&1 || {
  cat "$WORK_DIR/seed.log" >&2
  fail "seed_demo 失败"
}
uv run python manage.py render_ui_snapshots \
  --out "$WORK_DIR/snapshots" \
  --static-base "$BASE" \
  --username demo_consultant \
  --with-signals >"$WORK_DIR/snapshots.log" 2>&1 || {
  cat "$WORK_DIR/snapshots.log" >&2
  fail "render_ui_snapshots 失败"
}

uv run python "$ROOT/scripts/ui_snapshot_server.py" \
  --root "$WORK_DIR/snapshots" --port "$PORT" >"$WORK_DIR/server.log" 2>&1 &
SERVER_PID=$!
READY=0
for _ in $(seq 1 60); do
  if curl -fsS -o /dev/null "$BASE/login.html" 2>/dev/null; then
    READY=1
    break
  fi
  sleep 0.3
done
if [ "$READY" != "1" ]; then
  tail -n 30 "$WORK_DIR/server.log" >&2 || true
  fail "快照静态服务器未在 30s 内就绪"
fi

NODE_PATH="${NODE_PATH:-/Users/mac/.local/lib/node_modules}"
export NODE_PATH
UI_DESIGN_DIR="${UI_DESIGN_DIR:-/Users/mac/.hermes/skills/creative/ui-design}"
if [ -f "$UI_DESIGN_DIR/scripts/mobile-audit.mjs" ]; then
  # 外部 ui-design 的 mobile-audit 可用时优先用权威工具（安全区 / 键盘 / 200% 动态字号 / 横屏）
  rm -f "$OUT/report.json" "$OUT/report.md"
  for page in $PAGES; do
    mkdir -p "$OUT/$page"
    node "$UI_DESIGN_DIR/scripts/mobile-audit.mjs" \
      --url "$BASE/$page.html" \
      --out "$OUT/$page" >"$WORK_DIR/mobile-$page.log" 2>&1 || {
      tail -n 40 "$WORK_DIR/mobile-$page.log" >&2 || true
      fail "mobile-audit [$page] 存在 high/medium 级发现"
    }
    echo "PASS mobile-audit [$page]"
  done
  echo "PASS mobile audit (ui-design mobile-audit.mjs) -> $OUT"
else
  # 外部 mobile-audit.mjs 不可用时的等价检查（390 / 844 横屏 / 200% 根字号）
  PAGES_COMMA="$(echo "$PAGES" | tr ' ' ',')"
  node "$ROOT/scripts/ui_mobile_audit.mjs" \
    --base-url "$BASE" \
    --pages "$PAGES_COMMA" \
    --out "$OUT"
fi
