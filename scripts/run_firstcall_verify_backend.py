#!/usr/bin/env python3
# ============================================================================
# ⚠️⚠️⚠️ 仅供本地验收使用，绝不进生产 ⚠️⚠️⚠️
#
# 首轮深度沟通（firstcall）隔离验收用的**后端启动器**：
#
# 本机没有 Docker / PostgreSQL / Redis 时，也能把**真实后端 HTTP 服务**拉起来
# 跑通首轮沟通金路径（scripts/verify_firstcall_flow.sh 与独立走查共用）：
#   ① 数据库用隔离的临时 SQLite 文件（FIRSTCALL_DB_PATH，不碰任何真实库）；
#   ② Redis 用 fakeredis 替身（只在本启动器里替换 redis_connect，不改产品代码）；
#   ③ 每次启动把 admin 口令重置为调用方传入的随机口令（FIRSTCALL_ADMIN_PASSWORD）
#      —— 口令不写死在脚本里（G10），调用方每次随机生成；
#      传 FIRSTCALL_SECOND_PASSWORD（+ 可选 FIRSTCALL_SECOND_USERNAME，默认 user）
#      时同时重置种子顾问账号口令，用于验证「他人案件不可见」；
#   ④ CAPTCHA 关闭（本地验收不需要图形验证码）；
#   ⑤ 规避底座 D8（仅本启动器）：在 SQLite 上请求会话持有写事务期间，审计日志
#      （操作日志后台任务 / 登录日志）会另开一个会话写同一库，双方互等满
#      busy_timeout 才解开，写请求固定卡 30s 甚至 500。这里把「另开会话写审计
#      日志」的两个落库函数替换为空操作（不改产品代码），并把 SQLite 锁等待
#      收敛到 1.5s（FIRSTCALL_SQLITE_BUSY_TIMEOUT_MS 可调）作为兜底。
#      审计日志不属于首轮业务契约，业务事件（case_event）仍照常写入。
#
# 边界（不要越界）：
#   - 不做任何业务逻辑、不改产品代码、不落任何仓库文件；
#   - 永远不要把本脚本用于生产或真实数据；它只认识临时 SQLite + 假 LLM 网关；
#   - 假 LLM 网关返回的是编造内容（仅本地验收）。
#
# 用法（由 scripts/verify_firstcall_flow.sh 调用）：
#   FIRSTCALL_DB_PATH=/tmp/x.db FIRSTCALL_BACKEND_PORT=8199 \
#   FIRSTCALL_MOCK_LLM_URL=http://127.0.0.1:9199/v1 \
#   FIRSTCALL_ADMIN_PASSWORD=<随机口令> \
#   backend/.venv/bin/python scripts/run_firstcall_verify_backend.py
# ============================================================================
"""本地验收用的隔离后端启动器（SQLite + fakeredis + 假 LLM 网关）。"""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"


def _require_env(name: str) -> str:
    """读取必填环境变量；缺失时打印明确报错并退出。"""
    value = os.environ.get(name, "").strip()
    if not value:
        print(f"[firstcall-verify] 缺少必填环境变量：{name}", file=sys.stderr)
        raise SystemExit(2)
    return value


def main() -> int:
    """启动隔离后端。"""
    db_path = _require_env("FIRSTCALL_DB_PATH")
    mock_llm_url = _require_env("FIRSTCALL_MOCK_LLM_URL")
    admin_password = _require_env("FIRSTCALL_ADMIN_PASSWORD")
    port = int(os.environ.get("FIRSTCALL_BACKEND_PORT", "8199"))
    model_name = os.environ.get("FIRSTCALL_MODEL_NAME", "mock-llm-gateway")
    second_username = os.environ.get("FIRSTCALL_SECOND_USERNAME", "user").strip() or "user"
    second_password = os.environ.get("FIRSTCALL_SECOND_PASSWORD", "").strip()

    # 在导入 app 之前把配置钉死（settings 读取环境变量优先于 .env.dev）
    os.environ["ENVIRONMENT"] = "dev"
    os.environ["DATABASE_TYPE"] = "sqlite"
    os.environ["DATABASE_NAME"] = db_path
    os.environ["SERVER_HOST"] = "127.0.0.1"
    os.environ["SERVER_PORT"] = str(port)
    os.environ["DEBUG"] = "false"
    os.environ["CAPTCHA_ENABLE"] = "false"
    os.environ["OPENAI_BASE_URL"] = mock_llm_url
    os.environ["OPENAI_MODEL"] = model_name
    os.environ["LLM_MODEL"] = model_name
    os.environ.setdefault("LOGGER_LEVEL", "WARNING")

    # 工作目录必须是 backend（alembic.ini 里的脚本路径 app/alembic 是相对路径）
    os.chdir(BACKEND_DIR)
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    try:
        import fakeredis.aioredis as fake_redis
    except ImportError:
        print(
            "[firstcall-verify] 缺少 fakeredis（backend 开发依赖）；无法在无 Redis 的本机拉起隔离后端",
            file=sys.stderr,
        )
        return 2

    import app.core.redis_crud as redis_crud

    async def fake_redis_connect(app_obj: Any, status: bool) -> Any:
        """用 fakeredis 替换真实 Redis 连接（仅本启动器使用）。"""
        if status:
            client = fake_redis.FakeRedis(decode_responses=True)
            await client.ping()
            app_obj.state.redis = client
            return client
        try:
            await app_obj.state.redis.aclose()
        except Exception:  # noqa: BLE001 - 关闭失败不影响退出
            pass
        return None

    redis_crud.redis_connect = fake_redis_connect

    from sqlalchemy import event, update

    import app as app_package
    from app.core.database import async_db_session, async_engine
    from app.modules.system.user.model import UserModel
    from app.utils.password_util import PwdUtil

    app_package.redis_connect = fake_redis_connect

    # ------------------------------------------------------------------
    # 隔离验收专用：停用「另开会话写审计日志」（不改产品代码）
    #
    # 底座在 SQLite 上存在已知环境特性（D8）：请求会话持有写事务时，
    # 操作日志（BackgroundTask）与登录日志另开会话写同一库，互等满
    # busy_timeout 才解开 —— 每个写请求固定卡 30s，或直接 500。
    # 这里把两个纯审计落库函数换成空操作，保证业务请求在 SQLite 上可用。
    # ------------------------------------------------------------------
    import app.core.router_class as router_class
    import app.modules.system.auth.service as auth_service

    async def _noop_operation_log(log_data: Any) -> None:
        """隔离验收不落操作日志（规避 SQLite 审计写锁自等待）。"""
        return None

    async def _noop_login_log(*args: Any, **kwargs: Any) -> None:
        """隔离验收不落登录日志（规避 SQLite 审计写锁自等待）。"""
        return None

    router_class._write_operation_log_async = _noop_operation_log
    auth_service._write_login_log = _noop_login_log

    # 兜底：万一仍有别的第二会话写库，把等待锁超时收敛到 1.5s（可用
    # FIRSTCALL_SQLITE_BUSY_TIMEOUT_MS 覆盖），避免整条验收卡 30s。
    busy_timeout_ms = int(os.environ.get("FIRSTCALL_SQLITE_BUSY_TIMEOUT_MS", "1500"))

    @event.listens_for(async_engine.sync_engine, "connect")
    def _shrink_sqlite_busy_timeout(dbapi_connection: Any, connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute(f"PRAGMA busy_timeout={busy_timeout_ms}")
        cursor.close()

    application = app_package.create_app()
    original_lifespan = application.router.lifespan_context

    @asynccontextmanager
    async def lifespan_with_admin_reset(app_obj: Any):
        """启动后把 admin（及可选第二账号）口令重置为本次随机口令（仅隔离验收用）。"""
        async with original_lifespan(app_obj) as state:
            async with async_db_session() as db:
                await db.execute(
                    update(UserModel).where(UserModel.username == "admin").values(password=PwdUtil.hash_password(admin_password))
                )
                if second_password:
                    # 第二账号（默认种子账号 user，data_scope=1 顾问）用于验证「他人案件不可见」
                    await db.execute(
                        update(UserModel).where(UserModel.username == second_username).values(password=PwdUtil.hash_password(second_password))
                    )
                await db.commit()
            yield state

    application.router.lifespan_context = lifespan_with_admin_reset

    import uvicorn

    print(f"[firstcall-verify] 隔离后端启动：http://127.0.0.1:{port} （SQLite={db_path}）", file=sys.stderr)
    uvicorn.run(application, host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
