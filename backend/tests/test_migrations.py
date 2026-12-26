"""迁移一致性守卫 —— create_all 自举产物必须与模型 metadata 零漂移。

双轨制风险：新装用户走 create_all + stamp head 路径，存量用户走 alembic upgrade 路径。
若模型与自举产物漂移，两条路径会产出不同 schema 且无人发现（dev 启动时的自动迁移
只是隐式守卫，仅在开发者本机生效）。

覆盖范围说明：此处校验 SQLite 方言下 create_all 渲染产物 ≡ metadata；
MySQL 方言的 DDL 渲染差异由 dev 启动时的自动迁移（autogen 零差异检查）承担。
"""

import asyncio
import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.config.path_conf import ALEMBIC_VERSION_DIR, BASE_DIR

# 「场景列」迁移之前的旧 head —— 存量库升级守卫用它造「迁移前」的 schema
LEGACY_HEAD: str = "98ab9a8a670d"


def test_bootstrap_matches_metadata(test_client: TestClient, versions_before_layout: frozenset[str]) -> None:
    """守卫一：布局阶段不得产出迁移文件；守卫二：自举库与模型零漂移。"""
    cfg = Config(str(BASE_DIR / "alembic.ini"))

    # 守卫一：TestClient 布局（init_db）期间，dev 自动迁移不得向仓库 versions/ 写入文件。
    # 布局阶段产出 = create_all 产物与 metadata 存在漂移（被 dev autogen 消化），属污染信号。
    leaked = {p.name for p in ALEMBIC_VERSION_DIR.glob("*.py")} - versions_before_layout
    assert not leaked, f"测试布局阶段产出迁移文件（模型与自举库漂移）: {sorted(leaked)}"

    # 守卫二：显式跑一次 autogenerate，必须零产出（验证布局后的库 ≡ 模型，
    # 同时兜底布局阶段 autogen 失败被 warning 吞掉、库未真正对齐的场景）
    asyncio.run(asyncio.to_thread(command.revision, cfg, autogenerate=True, message="migration-guard"))
    produced = {p.name for p in ALEMBIC_VERSION_DIR.glob("*.py")} - versions_before_layout
    for name in produced:  # 清理守卫自身产物，避免污染仓库
        (ALEMBIC_VERSION_DIR / name).unlink()
    assert not produced, f"autogenerate 检出漂移并产出迁移文件: {sorted(produced)}"


@pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1" or os.getenv("TEST_DB_TYPE", "sqlite").lower() != "postgres",
    reason="需要真实 PostgreSQL：存量库升级守卫只在 PG 集成环境跑（SQLite 没有 CREATE DATABASE）",
)
def test_migration_upgrades_a_populated_legacy_database(test_client: TestClient) -> None:
    """**存量库**（有老行）升级到 head 必须成功 —— 这是部署库的真实形状。

    为什么必须有这条守卫：dev 的自动迁移只在**开发者本机**生效；
    部署库（``hrp``）里诊断报告表**已有上百行** → 迁移若在「有数据的表」上
    加 NOT NULL 列却**没带默认值**，老行全是 NULL → 直接违反 NOT NULL →
    **迁移失败 → 容器起不来 → 整栈不可用**（本轮实测踩过：
    ``NotNullViolationError: column "scene" ... contains null values``）。

    造法：独立 scratch 库 → 先升到**旧 head**（老 schema）→ 插一行老报告 →
    再升到 head → 断言新列存在、老行被正确回填、``resume_id`` 已改可空。
    """
    from sqlalchemy import text as sa_text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config.setting import settings

    scratch_name = "hrp_migration_scratch"
    original_name = settings.DATABASE_NAME
    admin_url = settings.ASYNC_DB_URI.rsplit("/", 1)[0] + "/postgres"
    scratch_url = settings.ASYNC_DB_URI.rsplit("/", 1)[0] + f"/{scratch_name}"

    async def _reset_scratch() -> None:
        admin = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
        async with admin.connect() as conn:
            await conn.execute(sa_text(f"drop database if exists {scratch_name} with (force)"))
            await conn.execute(sa_text(f"create database {scratch_name}"))
        await admin.dispose()

    async def _legacy_row_count() -> int:
        engine = create_async_engine(scratch_url)
        try:
            async with engine.connect() as conn:
                return int(
                    (
                        await conn.execute(
                            sa_text("select count(*) from coach_diagnosis_report where rubric_version = 1")
                        )
                    ).scalar_one()
                )
        finally:
            await engine.dispose()

    async def _insert_legacy_row() -> None:
        engine = create_async_engine(scratch_url)
        try:
            async with engine.connect() as conn:
                await conn.execute(
                    sa_text(
                        """
                        insert into coach_diagnosis_report
                            (case_id, resume_id, rubric_version, rubric_checksum, model_name,
                             findings_json, overall_score, is_deleted, uuid, created_time, updated_time)
                        values (1, 1, 1, 'legacy', 'legacy-model', '[]', 88.0, false,
                                gen_random_uuid(), now(), now())
                        """
                    )
                )
                await conn.commit()
        finally:
            await engine.dispose()

    async def _assert_migrated() -> None:
        """断言：老行被正确回填、新列可用、resume_id 已可空。"""
        engine = create_async_engine(scratch_url)
        try:
            async with engine.connect() as conn:
                scene = (
                    await conn.execute(
                        sa_text("select scene from coach_diagnosis_report where rubric_version = 1")
                    )
                ).scalar_one()
                assert scene == "resume", f"老报告行必须被回填成 resume 场景: {scene}"
                nullable = (
                    await conn.execute(
                        sa_text(
                            """
                            select is_nullable from information_schema.columns
                            where table_name = 'coach_diagnosis_report' and column_name = 'resume_id'
                            """
                        )
                    )
                ).scalar_one()
                assert nullable == "YES", "resume_id 必须改成可空（call 场景没有简历）"
                # `f4e8d1a76b32`：老库升级后必须有 data_origin，且默认值是 'business'
                origin_default = (
                    await conn.execute(
                        sa_text(
                            """
                            select column_default from information_schema.columns
                            where table_name = 'coach_case' and column_name = 'data_origin'
                            """
                        )
                    )
                ).scalar_one_or_none()
                assert origin_default is not None, "老库升级后缺 data_origin 列"
                assert "'business'" in str(origin_default), f"data_origin 默认值必须是 'business': {origin_default}"
        finally:
            await engine.dispose()

    async def _bootstrap_legacy_schema() -> None:
        """把 scratch 库造出「**迁移前**」的形状：当前表结构 → 回退到老结构。

        为什么这么造：本项目的迁移链假定**表已由 create_all 建好**（迁移只做 ALTER），
        空库直接 ``upgrade`` 会在更早的迁移上就炸（``example_demo`` 那条就依赖既有表）。
        故：先按模型建表 → 再**手工回退**成老结构（去掉 scene / round_id、
        把 resume_id 改回 NOT NULL、还原表注释）→ 这就是「老版本代码建出来的库」。

        ⚠️ **回退必须覆盖「LEGACY_HEAD 之后的每一条 schema 变更」**，
        否则老库里会残留新列 → 上游迁移的 ``ADD COLUMN`` 撞 DuplicateColumnError。
        本项目已踩过一次：``coach_case.data_origin``（``f4e8d1a76b32`` 加）没被回退，
        迁移直接炸 ``column "data_origin" of relation "coach_case" already exists``。
        **加新迁移 = 在这里补一条回退。**
        """
        from app.core.base_model import MappedBase

        engine = create_async_engine(scratch_url)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(MappedBase.metadata.create_all)
            async with engine.connect() as conn:
                await conn.execute(sa_text("alter table coach_diagnosis_report drop column scene"))
                await conn.execute(sa_text("alter table coach_diagnosis_report drop column round_id"))
                await conn.execute(
                    sa_text("alter table coach_diagnosis_report alter column resume_id set not null")
                )
                # `f4e8d1a76b32` 之后加的列：老库里必须不存在
                await conn.execute(sa_text("alter table coach_case drop column data_origin"))
                await conn.execute(
                    sa_text(
                        "comment on table coach_diagnosis_report is '简历诊断报告'"
                    )
                )
                await conn.commit()
        finally:
            await engine.dispose()

    cfg = Config(str(BASE_DIR / "alembic.ini"))
    try:
        asyncio.run(_reset_scratch())
        settings.DATABASE_NAME = scratch_name

        # ① 建出「迁移前」的老 schema（表已建、结构已回退），并把 alembic 版本钉在旧 head
        asyncio.run(_bootstrap_legacy_schema())
        asyncio.run(asyncio.to_thread(command.stamp, cfg, LEGACY_HEAD))
        # ② 插一行老报告（老 schema 没有 scene 列 —— 这正是要验证的场景）
        asyncio.run(_insert_legacy_row())

        # ③ 升到 head（应用新迁移）
        asyncio.run(asyncio.to_thread(command.upgrade, cfg, "head"))

        # ④ 断言：老行被正确回填、新列可用、resume_id 已可空
        assert asyncio.run(_legacy_row_count()) == 1, "迁移把老行弄丢了"
        asyncio.run(_assert_migrated())
    finally:
        settings.DATABASE_NAME = original_name
        asyncio.run(_reset_scratch())
