"""coach 简历上传大小预检的「顺序」守护（修复轮 2 · Min-1）。

M-3 的修复语义是「超限文件在**读进内存之前**被拒绝」，但上一轮的测试只覆盖了孤立的
``check_upload_size()`` helper —— 从不经过 ``ResumeService.upload()`` 全链路。
于是两种变异都不会让测试变红：

- **F1**：删掉 ``upload()`` 里的 ``check_upload_size()`` 调用；
- **F2**：把大小校验挪到 ``await file.read()`` 之后。

本文件用一个「``read()`` 一被调用就抛哨兵异常」的 ``UploadFile`` 替身走完整上传链路：

- 超限文件 → 抛 ``CustomException``（文案含「超过」），且 read **一次都没被调用**；
- 未超限文件 → 流程必然走到 read（哨兵异常被抛出），证明上一条不是
  「因为替身没跑起来 / 链路提前短路」导致的假绿。
"""

from __future__ import annotations

import io
import uuid

import pytest
from fastapi import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.datastructures import Headers

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.system.user.model import UserModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.resume.service import ResumeService

MAX_SIZE = 1024


class _ReadCalled(Exception):
    """``read()`` 被调用时的哨兵异常（截断上传流程，避免产生存储副作用）。"""


class _TrackedUploadFile(UploadFile):
    """记录 ``read()`` 调用次数的 UploadFile 替身；``read()`` 一被调用就抛哨兵异常。"""

    def __init__(self, **kwargs) -> None:
        """初始化替身。

        参数:
        - **kwargs: 透传给 ``UploadFile`` 的构造参数（file / size / filename / headers）。
        """
        super().__init__(**kwargs)
        self.read_calls = 0

    async def read(self, size: int = -1) -> bytes:
        """记录调用并中断上传流程。

        参数:
        - size (int): 读取字节数（忽略）。

        返回:
        - bytes: 不会返回 —— 总是抛 ``_ReadCalled``。

        异常:
        - _ReadCalled: 总是抛出，表示流程走到了读文件这一步。
        """
        self.read_calls += 1
        raise _ReadCalled("read() 被调用")


def _admin_auth(admin_id: int) -> AuthSchema:
    """构造超管的认证上下文（超管不受 data_scope 限制，案件必然可见）。

    参数:
    - admin_id (int): 管理员用户 ID。

    返回:
    - AuthSchema: 认证上下文。
    """
    return AuthSchema(
        user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True)
    )


async def test_oversized_upload_is_rejected_before_read(test_client, monkeypatch) -> None:
    """超限文件：抛「超过」且 read 从未被调用（大小预检必须发生在读文件之前）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    - monkeypatch: pytest 夹具（用于压小上限，避免真的读 20MB）。
    """
    from app.plugin.module_coach.setting import coach_settings

    monkeypatch.setattr(coach_settings, "RESUME_MAX_SIZE", MAX_SIZE)

    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
            case = CoachCaseModel(
                name=f"order-{uuid.uuid4().hex[:8]}",
                stage=0,
                created_id=admin_id,
                owner_id=admin_id,
            )
            db.add(case)
            await db.commit()

            try:
                content = b"%PDF-1.4\n" + b"x" * (MAX_SIZE * 4)
                file = _TrackedUploadFile(
                    file=io.BytesIO(content),
                    size=len(content),
                    filename="big.pdf",
                    headers=Headers({"content-type": "application/pdf"}),
                )

                with pytest.raises(CustomException) as exc:
                    await ResumeService(_admin_auth(admin_id), db).upload(case_id=case.id, file=file)

                assert "超过" in exc.value.msg, f"超限应报「超过」，实际：{exc.value.msg}"
                assert file.read_calls == 0, "超限文件不得被读入内存：大小预检必须发生在 read() 之前"
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


async def test_within_limit_upload_reaches_read(test_client, monkeypatch) -> None:
    """未超限文件：流程必然走到 read —— 反证上一条不是「链路没跑起来」的假绿。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    - monkeypatch: pytest 夹具（用于压小上限）。
    """
    from app.plugin.module_coach.setting import coach_settings

    monkeypatch.setattr(coach_settings, "RESUME_MAX_SIZE", MAX_SIZE)

    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
            case = CoachCaseModel(
                name=f"order-ok-{uuid.uuid4().hex[:8]}",
                stage=0,
                created_id=admin_id,
                owner_id=admin_id,
            )
            db.add(case)
            await db.commit()

            try:
                content = b"%PDF-1.4\nsmall"
                file = _TrackedUploadFile(
                    file=io.BytesIO(content),
                    size=len(content),
                    filename="ok.pdf",
                    headers=Headers({"content-type": "application/pdf"}),
                )

                with pytest.raises(_ReadCalled):
                    await ResumeService(_admin_auth(admin_id), db).upload(case_id=case.id, file=file)

                assert file.read_calls == 1, "未超限文件应走到 read（证明上一条确实是预检拦下的）"
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()
