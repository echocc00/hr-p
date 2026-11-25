"""coach 案件数据权限（data_scope）测试。

底座 ``Permission`` 只看「创建人」维度；辅导案件还要看「当前归属顾问」
（案件可转交，转交后新顾问并非创建人）。
本文件覆盖两层：

- **CRUD 层**（``test_case_scope_owner_visibility``）：可见性规则本身
  （自己创建 ∪ 归属自己）；
- **Service 层**（``test_case_service_scope_enforcement``）：经
  ``CaseService`` / ``ResumeService`` 调用时，**每个**读写入口都不得越权
  —— 这是 G8「数据权限由 Service 层负责」的守护；
- **软删除**（``test_soft_deleted_records_are_invisible``）：软删记录对任何角色不可见。
"""

from __future__ import annotations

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
from app.plugin.module_coach.case.crud import CoachCaseCRUD
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.schema import CaseUpdateSchema
from app.plugin.module_coach.case.service import CaseService
from app.plugin.module_coach.resume.crud import CoachResumeCRUD
from app.plugin.module_coach.resume.model import CoachResumeModel
from app.plugin.module_coach.resume.service import ResumeService
from app.utils.password_util import PwdUtil


def _consultant_auth(user: UserModel) -> AuthSchema:
    """构造非超管顾问的认证上下文。

    参数:
    - user (UserModel): 顾问用户。

    返回:
    - AuthSchema: 认证上下文（data_scope=1 的「仅本人」角色）。
    """
    return AuthSchema(
        user=CoreUserSchema(
            id=user.id,
            username=user.username,
            name=user.name,
            dept_id=1,
            is_superuser=False,
        )
    )


def _admin_auth(admin_id: int) -> AuthSchema:
    """构造超管的认证上下文。

    参数:
    - admin_id (int): 管理员用户 ID。

    返回:
    - AuthSchema: 认证上下文。
    """
    return AuthSchema(
        user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True)
    )


async def test_case_scope_owner_visibility(test_client) -> None:
    """顾问可见 = 自己创建 或 归属自己；超管可见全部。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            # 准备：data_scope=1（仅本人）的角色 + 一个非超管顾问用户
            role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
            assert role.data_scope == 1, "测试前提：USER 角色应为「仅本人」数据范围"

            user = UserModel(
                username=f"it_scope_{uuid.uuid4().hex[:8]}",
                password=PwdUtil.hash_password("scope123456"),
                name="顾问甲",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()

            admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()

            # A：管理员创建、归属顾问（转交进来的案子）
            # B：顾问创建、归属管理员（自己创建的案子）
            # C：管理员创建、归属管理员（与顾问无关）
            case_a = CoachCaseModel(name="scope-A", stage=0, created_id=admin_id, owner_id=user.id)
            case_b = CoachCaseModel(name="scope-B", stage=0, created_id=user.id, owner_id=admin_id)
            case_c = CoachCaseModel(name="scope-C", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add_all([case_a, case_b, case_c])
            await db.commit()

            try:
                consultant_auth = _consultant_auth(user)
                visible = {obj.id for obj in await CoachCaseCRUD(consultant_auth, db).get_list()}
                assert case_a.id in visible, "归属顾问本人应能看到转交给他的案件"
                assert case_b.id in visible, "顾问应能看到自己创建的案件"
                assert case_c.id not in visible, "与顾问无关的案件不应可见"

                admin_visible = {obj.id for obj in await CoachCaseCRUD(_admin_auth(admin_id), db).get_list()}
                assert {case_a.id, case_b.id, case_c.id}.issubset(admin_visible), "超管不受数据范围限制"

                # 简历可见性随案件：案件 A 的简历顾问可见，案件 C 的简历不可见
                resume_a = CoachResumeModel(
                    case_id=case_a.id,
                    file_name="a.pdf",
                    storage_path="resumes/a.pdf",
                    file_size=1,
                    mime_type="application/pdf",
                    status=1,
                    raw_text="A",
                    created_id=admin_id,
                )
                resume_c = CoachResumeModel(
                    case_id=case_c.id,
                    file_name="c.pdf",
                    storage_path="resumes/c.pdf",
                    file_size=1,
                    mime_type="application/pdf",
                    status=1,
                    raw_text="C",
                    created_id=admin_id,
                )
                db.add_all([resume_a, resume_c])
                await db.commit()
                try:
                    resume_visible = {obj.id for obj in await CoachResumeCRUD(consultant_auth, db).get_list()}
                    assert resume_a.id in resume_visible, "归属顾问应能看到自己案件的简历"
                    assert resume_c.id not in resume_visible, "不可见案件的简历不应可见"
                finally:
                    await db.execute(delete(CoachResumeModel).where(CoachResumeModel.id.in_([resume_a.id, resume_c.id])))
                    await db.commit()
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name.in_(["scope-A", "scope-B", "scope-C"])))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()


async def test_case_service_scope_enforcement(test_client) -> None:
    """Service 层每个读写入口都不得越权（守护 G8）。

    顾问对「与己无关」的案件 C：
    - detail / update / update_stage / delete → 抛 CustomException；
    - page → 结果不含 C；
    - 同理，案件 C 下的简历：detail → 抛异常，page → 结果不含。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
            user = UserModel(
                username=f"it_svc_{uuid.uuid4().hex[:8]}",
                password=PwdUtil.hash_password("scope123456"),
                name="顾问乙",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()

            admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()

            owned = CoachCaseModel(name="svc-owned", stage=0, created_id=admin_id, owner_id=user.id)
            unrelated = CoachCaseModel(name="svc-unrelated", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add_all([owned, unrelated])
            await db.commit()

            resume_unrelated = CoachResumeModel(
                case_id=unrelated.id,
                file_name="u.pdf",
                storage_path="resumes/u.pdf",
                file_size=1,
                mime_type="application/pdf",
                status=1,
                raw_text="U",
                created_id=admin_id,
            )
            db.add(resume_unrelated)
            await db.commit()

            try:
                auth = _consultant_auth(user)
                case_service = CaseService(auth, db)
                resume_service = ResumeService(auth, db)

                # 可见的案件照常可读
                assert (await case_service.detail(id=owned.id)).id == owned.id

                # 不可见案件：detail 抛异常
                with pytest.raises(CustomException):
                    await case_service.detail(id=unrelated.id)

                # 不可见案件：page 结果不含它
                page = await case_service.page(page_no=1, page_size=50)
                page_ids = {item.id for item in page.items}
                assert owned.id in page_ids, "归属自己的案件应在列表里"
                assert unrelated.id not in page_ids, "不可见案件不应出现在列表里"

                # 不可见案件：update / update_stage / delete 抛异常
                with pytest.raises(CustomException):
                    await case_service.update(id=unrelated.id, data=CaseUpdateSchema(name="越权改名"))
                with pytest.raises(CustomException):
                    await case_service.update_stage(id=unrelated.id, stage=3)
                with pytest.raises(CustomException):
                    await case_service.delete(ids=[unrelated.id])

                # 不可见案件的简历：detail 抛异常，page 不含它
                with pytest.raises(CustomException):
                    await resume_service.detail(id=resume_unrelated.id)
                resume_page = await resume_service.page(page_no=1, page_size=50)
                resume_ids = {item.id for item in resume_page.items}
                assert resume_unrelated.id not in resume_ids, "不可见案件的简历不应出现在列表里"
            finally:
                await db.execute(delete(CoachResumeModel).where(CoachResumeModel.id == resume_unrelated.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name.in_(["svc-owned", "svc-unrelated"])))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()


async def test_soft_deleted_records_are_invisible(test_client) -> None:
    """软删除记录不可见：软删案件本身、以及它下面的简历。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
            user = UserModel(
                username=f"it_soft_{uuid.uuid4().hex[:8]}",
                password=PwdUtil.hash_password("scope123456"),
                name="顾问丙",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()

            admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()

            # 归属顾问的案件，但已被软删除
            deleted_case = CoachCaseModel(
                name="soft-deleted",
                stage=0,
                created_id=admin_id,
                owner_id=user.id,
                is_deleted=True,
            )
            alive_case = CoachCaseModel(name="soft-alive", stage=0, created_id=admin_id, owner_id=user.id)
            db.add_all([deleted_case, alive_case])
            await db.commit()

            resume_of_deleted = CoachResumeModel(
                case_id=deleted_case.id,
                file_name="d.pdf",
                storage_path="resumes/d.pdf",
                file_size=1,
                mime_type="application/pdf",
                status=1,
                raw_text="D",
                created_id=admin_id,
            )
            db.add(resume_of_deleted)
            await db.commit()

            try:
                auth = _consultant_auth(user)
                case_service = CaseService(auth, db)
                resume_service = ResumeService(auth, db)

                with pytest.raises(CustomException):
                    await case_service.detail(id=deleted_case.id)

                page = await case_service.page(page_no=1, page_size=50)
                page_ids = {item.id for item in page.items}
                assert deleted_case.id not in page_ids, "软删除案件不应出现在列表里"
                assert alive_case.id in page_ids, "未删除案件应在列表里"

                with pytest.raises(CustomException):
                    await resume_service.detail(id=resume_of_deleted.id)

                resume_page = await resume_service.page(page_no=1, page_size=50)
                resume_ids = {item.id for item in resume_page.items}
                assert resume_of_deleted.id not in resume_ids, "软删除案件下的简历不应可见"
            finally:
                await db.execute(delete(CoachResumeModel).where(CoachResumeModel.id == resume_of_deleted.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name.in_(["soft-deleted", "soft-alive"])))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()
