"""coach 简历上传大小预检的「顺序」守护（修复轮 2 · Min-1，修复轮 3 · M-2）。

M-3 的修复语义是「超限文件在**读进内存之前**被拒绝」，但守护不能绑死在某一个读 API 上：
复审实测「实现改用 ``file.file.getvalue()`` 绕过 ``UploadFile.read()``」时，
绑在 ``UploadFile.read`` 调用次数上的主用例会**假绿**。

因此本文件的观测点选在**底层文件流**上：任何读取动作（``read`` / ``readinto`` /
``getvalue``）都要经过底层流，都会被同一条断言抓住。

两条用例的分工：

- **主用例** ``test_oversized_upload_is_rejected_before_read``：
  超限文件 → 抛 ``CustomException``（文案含「超过」），且**底层流零读取**
  （``read_calls == 0`` 且 ``tell() == 0``）。覆盖「删掉预检调用」、
  「校验挪到 read 之后」、「改用别的读 API」三种变异。
- **配套用例** ``test_within_limit_upload_reads_content``：
  未超限文件 → 底层流**确实被读取**（``read_calls == 1``）。
  它证明主用例的「零读取」不是「观测点根本没生效」的假绿。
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
    """底层文件流被**按框架读法**读取时的哨兵异常（``read`` / ``readinto``）。"""


class _BypassedCalled(Exception):
    """绕过 ``UploadFile`` 直接掏底层缓冲区（``getvalue``）时的哨兵异常。

    与 ``_ReadCalled`` **互不为子类** —— 配套用例靠这个区分把
    「读 API 绕开 ``UploadFile.read()``」的变异抓住（复审 M-2）。
    """


class _SpyBytesIO(io.BytesIO):
    """记录读取次数的底层文件流替身；任何读取动作都会抛哨兵异常。

    观测点放在**底层文件**而不是 ``UploadFile.read()`` —— 实现无论用
    ``file.read()``、``file.file.read()`` 还是 ``file.file.getvalue()``，
    都要经过这一层 → 都能被抓住。
    """

    # 让 Starlette 判定为「仍在内存中」（``_in_memory`` 为 True）→ 直接调用 self.file.read()
    _rolled = False

    def __init__(self, content: bytes) -> None:
        """初始化替身。

        参数:
        - content (bytes): 文件内容。
        """
        super().__init__(content)
        self.read_calls = 0
        self.bypass_calls = 0

    def read(self, *args, **kwargs) -> bytes:
        """记录读取并中断流程。

        参数:
        - *args: 透传参数（忽略）。
        - **kwargs: 透传参数（忽略）。

        返回:
        - bytes: 不会返回 —— 总是抛 ``_ReadCalled``。

        异常:
        - _ReadCalled: 总是抛出，表示底层流被读取了。
        """
        self.read_calls += 1
        raise _ReadCalled("底层文件流被读取")

    def readinto(self, *args, **kwargs) -> int:
        """记录读取并中断流程（``readinto`` 也是一种读法）。

        参数:
        - *args: 透传参数（忽略）。
        - **kwargs: 透传参数（忽略）。

        返回:
        - int: 不会返回 —— 总是抛 ``_ReadCalled``。

        异常:
        - _ReadCalled: 总是抛出。
        """
        self.read_calls += 1
        raise _ReadCalled("底层文件流被读取")

    def getvalue(self) -> bytes:
        """记录「绕过 UploadFile 直接掏缓冲区」并中断流程。

        注意：``getvalue()`` **不推进**读取位置（``tell()`` 仍为 0），
        所以只盯 ``tell()`` 的断言抓不到它 —— 必须单独计数。

        返回:
        - bytes: 不会返回 —— 总是抛 ``_BypassedCalled``。

        异常:
        - _BypassedCalled: 总是抛出。
        """
        self.read_calls += 1
        self.bypass_calls += 1
        raise _BypassedCalled("底层缓冲区被绕过 UploadFile 直接读取")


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


async def _make_case(db, admin_id: int, name: str) -> CoachCaseModel:
    """建一条超管可见的案件（上传链路的前置：案件必须在可见范围内）。

    参数:
    - db (AsyncSession): 数据库会话。
    - admin_id (int): 管理员用户 ID（案件创建人/归属人）。
    - name (str): 案件名。

    返回:
    - CoachCaseModel: 已落库的案件。
    """
    case = CoachCaseModel(name=name, stage=0, created_id=admin_id, owner_id=admin_id)
    db.add(case)
    await db.commit()
    return case


async def test_oversized_upload_is_rejected_before_read(test_client, monkeypatch) -> None:
    """超限文件：抛「超过」且**底层文件流零读取**（无论走哪个读 API）。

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
            case = await _make_case(db, admin_id, f"order-{uuid.uuid4().hex[:8]}")

            try:
                content = b"%PDF-1.4\n" + b"x" * (MAX_SIZE * 4)
                stream = _SpyBytesIO(content)
                file = UploadFile(
                    file=stream,
                    size=len(content),
                    filename="big.pdf",
                    headers=Headers({"content-type": "application/pdf"}),
                )

                with pytest.raises(CustomException) as exc:
                    await ResumeService(_admin_auth(admin_id), db).upload(case_id=case.id, file=file)

                assert "超过" in exc.value.msg, f"超限应报「超过」，实际：{exc.value.msg}"
                assert stream.read_calls == 0, "超限文件的内容不得被读出（无论走哪个读 API）"
                assert stream.bypass_calls == 0, "超限文件的缓冲区不得被绕过 UploadFile 直接掏取"
                assert stream.tell() == 0, "底层文件流的读取位置不应被推进"
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


async def test_within_limit_upload_reads_content(test_client, monkeypatch) -> None:
    """未超限文件：底层文件流**按框架读法**被读取 —— 反证主用例不是「观测点失效」的假绿。

    这条同时守住「读 API 不得绕开 ``UploadFile``」：实现若改用
    ``file.file.getvalue()`` 直接掏缓冲区（真实 multipart 路径下那是
    ``SpooledTemporaryFile``，根本没有 ``getvalue()``），哨兵异常类型不同 → 用例失败。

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
            case = await _make_case(db, admin_id, f"order-ok-{uuid.uuid4().hex[:8]}")

            try:
                content = b"%PDF-1.4\nsmall"
                stream = _SpyBytesIO(content)
                file = UploadFile(
                    file=stream,
                    size=len(content),
                    filename="ok.pdf",
                    headers=Headers({"content-type": "application/pdf"}),
                )

                with pytest.raises(_ReadCalled):
                    await ResumeService(_admin_auth(admin_id), db).upload(case_id=case.id, file=file)

                assert stream.read_calls == 1, "未超限文件应走到读取底层流（证明主用例的观测点是活的）"
                assert stream.bypass_calls == 0, "内容必须经 UploadFile 的读法取得，不得绕过 UploadFile 直接掏缓冲区"
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()
