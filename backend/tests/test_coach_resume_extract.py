"""coach 简历 AI 抽取落库 + 「应用到档案」测试（Task 2）。

**背景**：顾问上传一份简历后，系统应该把简历里的结构化信息抽出来**放在一边等着看**，
而不是直接改档案（用户决策② / N2：AI 不直接写档案）。

本文件覆盖四件事：

1. **上传即抽取**：上传简历 → 抽取结果落库（``structure_status=1``）；
2. **抽取失败不阻塞上传**：LLM 挂掉 → 简历照样上传成功，只记失败原因；
3. **只填空位**：应用抽取结果时，档案已有值不被覆盖（顾问手填的优先）；
4. **可见性**：越权案件不能被应用（数据权限在 Service 层，G8）。

不覆盖：抽取提示词本身（见 ``test_coach_resume_structure.py``）、前端（Task 3）。
"""

from __future__ import annotations

import io
import os
import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.service import CaseService
from app.plugin.module_coach.resume.schema import ResumeExperience, ResumeStructure
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# 抽取状态：0未抽取 1已抽取 2抽取失败
STATUS_NOT_EXTRACTED = 0
STATUS_EXTRACTED = 1
STATUS_EXTRACT_FAILED = 2


def _docx_bytes(text: str) -> bytes:
    """造一个带文本层的 DOCX 字节流（走 python-docx 真解析路径）。

    参数:
    - text (str): 文档正文。

    返回:
    - bytes: DOCX 文件字节。
    """
    import docx

    document = docx.Document()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _fake_structure() -> ResumeStructure:
    """构造一份假的抽取结果（含联系方式与一段工作经历）。

    返回:
    - ResumeStructure: 结构化简历。
    """
    return ResumeStructure(
        name="钱十一",
        phone="13500001111",
        email="qian@example.com",
        summary="后端工程师",
        experiences=[
            ResumeExperience(company="示例科技", title="后端工程师", period="2022-至今", bullets=["做过支付系统"]),
            ResumeExperience(company="旧公司", title="开发工程师", period="2018-2022", bullets=[]),
        ],
        skills=["Python"],
    )


async def _fake_extract_ok(raw_text: str) -> ResumeStructure:
    """假的抽取函数（成功）。

    **必须是协程**：真实的 ``extract_resume_structure`` 是 async，
    Service 侧 ``await`` 它 —— 写成同步函数会得到
    「object ResumeStructure can't be used in 'await' expression」。

    参数:
    - raw_text (str): 简历原文。

    返回:
    - ResumeStructure: 结构化简历。
    """
    return _fake_structure()


async def _fake_extract_fail(raw_text: str) -> ResumeStructure:
    """假的抽取函数（失败）。

    参数:
    - raw_text (str): 简历原文。

    返回:
    - ResumeStructure: 永远不会返回（抛异常）。

    异常:
    - RuntimeError: 模拟网关不可达。
    """
    msg = "LLM 网关不可达"
    raise RuntimeError(msg)


def _create_case(test_client, auth_headers, **payload) -> int:
    """建一个案件，返回其 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - **payload: 案件字段（name 必填）。

    返回:
    - int: 案件 ID。
    """
    body = {"name": payload.pop("name", f"抽取客户-{uuid.uuid4().hex[:8]}"), **payload}
    created = test_client.post("/coach/case/create", json=body, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _upload_resume(test_client, auth_headers, case_id: int) -> int:
    """上传一份可解析的 DOCX 简历，返回简历 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。

    返回:
    - int: 简历 ID。
    """
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("cv.docx", _docx_bytes("钱十一 后端工程师 13500001111 qian@example.com"), MIME_DOCX)},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return int(resp.json()["data"]["id"])


def test_upload_stores_extracted_structure(test_client, auth_headers, monkeypatch) -> None:
    """上传简历 → 抽取结果落库（structure_status=1，结构里有联系方式）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr(
        "app.plugin.module_coach.resume.service.extract_resume_structure",
        _fake_extract_ok,
    )
    case_id = _create_case(test_client, auth_headers)
    rid = _upload_resume(test_client, auth_headers, case_id)

    detail = test_client.get(f"/coach/resume/detail/{rid}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    assert data["structure_status"] == STATUS_EXTRACTED, "上传后应已抽取"
    structure = data.get("structure") or {}
    assert structure.get("phone") == "13500001111", "抽取结果里应有手机号"
    assert structure.get("experiences"), "抽取结果里应有工作经历"


def test_upload_succeeds_even_when_extraction_fails(test_client, auth_headers, monkeypatch) -> None:
    """LLM 挂掉 → 简历照样上传成功，只记失败原因（不能因为 AI 挂了传不进简历）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr(
        "app.plugin.module_coach.resume.service.extract_resume_structure",
        _fake_extract_fail,
    )
    case_id = _create_case(test_client, auth_headers)
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("cv.docx", _docx_bytes("钱十一 后端工程师"), MIME_DOCX)},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    rid = int(resp.json()["data"]["id"])

    detail = test_client.get(f"/coach/resume/detail/{rid}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    assert data["structure_status"] == STATUS_EXTRACT_FAILED, "抽取失败应有明确状态"
    assert data["structure_error"], "抽取失败应有可读原因"


def test_extract_endpoint_retries_failed_extraction(test_client, auth_headers, monkeypatch) -> None:
    """抽取失败后可手动重试 → 状态从失败翻成已抽取。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr(
        "app.plugin.module_coach.resume.service.extract_resume_structure",
        _fake_extract_fail,
    )
    case_id = _create_case(test_client, auth_headers)
    rid = _upload_resume(test_client, auth_headers, case_id)

    # 换成能用的抽取函数再重试
    monkeypatch.setattr(
        "app.plugin.module_coach.resume.service.extract_resume_structure",
        _fake_extract_ok,
    )
    retried = test_client.post(f"/coach/resume/{rid}/extract", headers=auth_headers)
    assert retried.status_code == 200, retried.text
    assert retried.json()["data"]["structure_status"] == STATUS_EXTRACTED


def test_apply_profile_only_fills_empty_fields(test_client, auth_headers, monkeypatch) -> None:
    """应用抽取结果：**只填空位**，顾问手填的值不被覆盖。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr(
        "app.plugin.module_coach.resume.service.extract_resume_structure",
        _fake_extract_ok,
    )
    # 档案里手机号已由顾问手填
    case_id = _create_case(test_client, auth_headers, phone="13800009999")
    rid = _upload_resume(test_client, auth_headers, case_id)

    applied = test_client.post(
        "/coach/case/apply-profile",
        json={"case_id": case_id, "resume_id": rid},
        headers=auth_headers,
    )
    assert applied.status_code == 200, applied.text
    data = applied.json()["data"]

    # 已有值不被覆盖
    assert data["phone"] == "13800009999", "已有手机号被 AI 抽取结果覆盖了"
    # 空位被填上
    assert data["email"] == "qian@example.com", "空白的邮箱没被填上"
    assert data["current_company"] == "示例科技", "空白的当前公司没被填上"
    assert data["current_title"] == "后端工程师", "空白的当前职位没被填上"


def test_apply_profile_requires_extracted_structure(test_client, auth_headers, monkeypatch) -> None:
    """简历没抽取出结果时应用 → 4xx（不静默什么都不做）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr(
        "app.plugin.module_coach.resume.service.extract_resume_structure",
        _fake_extract_fail,
    )
    case_id = _create_case(test_client, auth_headers)
    rid = _upload_resume(test_client, auth_headers, case_id)

    applied = test_client.post(
        "/coach/case/apply-profile",
        json={"case_id": case_id, "resume_id": rid},
        headers=auth_headers,
    )
    assert applied.status_code == 400, applied.text


async def _make_consultant(db, tag: str, name: str) -> tuple[UserModel, int]:
    """建一个 data_scope=1 角色的非超管顾问，并返回（用户, 管理员ID）。

    参数:
    - db (AsyncSession): 数据库会话。
    - tag (str): 用户名后缀（避免唯一键冲突）。
    - name (str): 顾问昵称。

    返回:
    - tuple[UserModel, int]: 顾问用户与管理员用户 ID。
    """
    role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
    user = UserModel(
        username=f"it_{tag}_{uuid.uuid4().hex[:8]}",
        password=PwdUtil.hash_password("scope123456"),
        name=name,
        is_superuser=False,
    )
    db.add(user)
    await db.flush()
    db.add(UserRolesModel(user_id=user.id, role_id=role.id))
    await db.flush()
    admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
    return user, admin_id


async def test_apply_profile_is_scope_checked(test_client) -> None:
    """越权案件不能被应用（G8：档案信息与案件同一可见性维度）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user, admin_id = await _make_consultant(db, "apply-scope", "顾问庚")

            unrelated = CoachCaseModel(name="apply-unrelated", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(unrelated)
            await db.commit()

            try:
                auth = AuthSchema(
                    user=CoreUserSchema(
                        id=user.id,
                        username=user.username,
                        name=user.name,
                        dept_id=1,
                        is_superuser=False,
                    )
                )
                service = CaseService(auth, db)
                with pytest.raises(CustomException):
                    await service.apply_extracted_profile(case_id=unrelated.id, resume_id=1)
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name == "apply-unrelated"))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()
