"""coach 案件数据权限（data_scope）测试。

底座 ``Permission`` 只看「创建人」维度；辅导案件还要看「当前归属顾问」
（案件可转交，转交后新顾问并非创建人）。
本测试验证可见性规则：顾问（data_scope=1）能看到「自己创建的」+「归属自己的」案件，
看不到与自己无关的案件；超管不受限。
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.crud import CoachCaseCRUD
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.resume.crud import CoachResumeCRUD
from app.plugin.module_coach.resume.model import CoachResumeModel
from app.utils.password_util import PwdUtil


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
                consultant_auth = AuthSchema(
                    user=CoreUserSchema(
                        id=user.id,
                        username=user.username,
                        name=user.name,
                        dept_id=1,
                        is_superuser=False,
                    )
                )
                visible = {obj.id for obj in await CoachCaseCRUD(consultant_auth, db).get_list()}
                assert case_a.id in visible, "归属顾问本人应能看到转交给他的案件"
                assert case_b.id in visible, "顾问应能看到自己创建的案件"
                assert case_c.id not in visible, "与顾问无关的案件不应可见"

                admin_auth = AuthSchema(
                    user=CoreUserSchema(
                        id=admin_id,
                        username="admin",
                        name="管理员",
                        dept_id=1,
                        is_superuser=True,
                    )
                )
                admin_visible = {obj.id for obj in await CoachCaseCRUD(admin_auth, db).get_list()}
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
