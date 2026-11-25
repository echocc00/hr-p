"""coach 案件数据权限（data_scope）测试。

底座 ``Permission`` 只看「创建人」维度；辅导案件还要看「当前归属顾问」
（案件可转交，转交后新顾问并非创建人）。
本文件覆盖三层：

- **CRUD 直调（fail closed）**：Service 未显式注入 scope 时，CRUD 退回**底座**权限条件
  （``created_id == 我``）—— 绕过 Service 只会看到**更少**的数据，绝不会更多；
- **不变式**：直接调 CRUD 的可见集 ⊆ 经 Service 的可见集，且两者不相等
  （这条把 G8「数据权限由 Service 层负责」钉死）；
- **软删除**：软删记录（案件与其下的简历）对任何角色不可见。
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

# 不变式比较需要「完整的可见集」：分页 size 取足够大，并断言未被截断
# （否则分页截断会让「直接可见集 ⊆ Service 可见集」因失真而假失败 —— 复审 M-1）
VISIBLE_SET_PAGE_SIZE = 10_000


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
    assert role.data_scope == 1, "测试前提：USER 角色应为「仅本人」数据范围"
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


async def test_direct_crud_scope_is_fail_closed(test_client) -> None:
    """不经 Service 直接调 CRUD（未注入 scope）：只看到「创建人是我」的记录。

    这是 CRUD 兜底路径的语义 —— 退回**底座**权限条件（``created_id == 我``），
    比 Service 的 owner-aware 口径更严格：绕过 Service 只会看到更少的数据。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user, admin_id = await _make_consultant(db, "direct", "顾问甲")

            # A：管理员创建、归属顾问（转交进来的案子）
            # B：顾问创建、归属管理员（自己创建的案子）
            # C：管理员创建、归属管理员（与顾问无关）
            case_a = CoachCaseModel(name="direct-A", stage=0, created_id=admin_id, owner_id=user.id)
            case_b = CoachCaseModel(name="direct-B", stage=0, created_id=user.id, owner_id=admin_id)
            case_c = CoachCaseModel(name="direct-C", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add_all([case_a, case_b, case_c])
            await db.commit()

            try:
                consultant_auth = _consultant_auth(user)
                visible = {obj.id for obj in await CoachCaseCRUD(consultant_auth, db).get_list()}
                assert case_b.id in visible, "直接调用应看到自己创建的案件"
                assert case_a.id not in visible, "直接调用不应看到他人创建、转交给我的案件（fail closed）"
                assert case_c.id not in visible, "与顾问无关的案件不应可见"

                admin_visible = {obj.id for obj in await CoachCaseCRUD(_admin_auth(admin_id), db).get_list()}
                assert {case_a.id, case_b.id, case_c.id}.issubset(admin_visible), "超管不受数据范围限制"

                # 简历同理：直接调用只看得到「上传人是我」的简历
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
                resume_b = CoachResumeModel(
                    case_id=case_b.id,
                    file_name="b.pdf",
                    storage_path="resumes/b.pdf",
                    file_size=1,
                    mime_type="application/pdf",
                    status=1,
                    raw_text="B",
                    created_id=user.id,
                )
                db.add_all([resume_a, resume_b])
                await db.commit()
                try:
                    resume_visible = {obj.id for obj in await CoachResumeCRUD(consultant_auth, db).get_list()}
                    assert resume_b.id in resume_visible, "直接调用应看到自己上传的简历"
                    assert resume_a.id not in resume_visible, "直接调用不应看到他人上传的简历（fail closed）"
                finally:
                    await db.execute(delete(CoachResumeModel).where(CoachResumeModel.id.in_([resume_a.id, resume_b.id])))
                    await db.commit()
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name.in_(["direct-A", "direct-B", "direct-C"])))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()


async def test_service_scope_is_superset_of_direct_crud(test_client) -> None:
    """不变式：直接调 CRUD 的可见集 ⊆ 经 Service 的可见集，且两者**不相等**。

    这条把 G8「数据权限由 Service 层负责」钉死：
    - Service 摘掉 scope 注入 → 两者变得相等（Service 不再比直接调用更严）→ 失败；
    - CRUD 兜底改成更宽松的口径 → 直接可见集超出 Service 可见集 → 失败。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user, admin_id = await _make_consultant(db, "invariant", "顾问乙")

            case_a = CoachCaseModel(name="inv-A", stage=0, created_id=admin_id, owner_id=user.id)
            case_b = CoachCaseModel(name="inv-B", stage=0, created_id=user.id, owner_id=admin_id)
            case_c = CoachCaseModel(name="inv-C", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add_all([case_a, case_b, case_c])
            await db.commit()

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
            resume_b = CoachResumeModel(
                case_id=case_b.id,
                file_name="b.pdf",
                storage_path="resumes/b.pdf",
                file_size=1,
                mime_type="application/pdf",
                status=1,
                raw_text="B",
                created_id=user.id,
            )
            db.add_all([resume_a, resume_b])
            await db.commit()

            try:
                consultant_auth = _consultant_auth(user)
                case_service = CaseService(consultant_auth, db)
                resume_service = ResumeService(consultant_auth, db)

                service_page = await case_service.page(page_no=1, page_size=VISIBLE_SET_PAGE_SIZE)
                assert len(service_page.items) == service_page.total, "案件分页被截断，不变式比较会失真"
                service_cases = {item.id for item in service_page.items}
                direct_cases = {obj.id for obj in await CoachCaseCRUD(consultant_auth, db).get_list()}

                assert direct_cases <= service_cases, "直接调 CRUD 的可见集必须是 Service 可见集的子集"
                assert direct_cases != service_cases, "两者必须不相等（否则 Service 的 scope 注入没起作用）"
                assert case_a.id in service_cases, "归属顾问本人应能看到转交给他的案件"
                assert case_a.id not in direct_cases, "直接调用不应看到转交给我的案件（fail closed）"
                assert case_b.id in service_cases and case_b.id in direct_cases
                assert case_c.id not in service_cases, "与顾问无关的案件不应可见"

                resume_page = await resume_service.page(page_no=1, page_size=VISIBLE_SET_PAGE_SIZE)
                assert len(resume_page.items) == resume_page.total, "简历分页被截断，不变式比较会失真"
                service_resumes = {item.id for item in resume_page.items}
                direct_resumes = {obj.id for obj in await CoachResumeCRUD(consultant_auth, db).get_list()}

                assert direct_resumes <= service_resumes, "直接调 CRUD 的简历可见集必须是 Service 可见集的子集"
                assert direct_resumes != service_resumes, "两者必须不相等（否则 Service 的 scope 注入没起作用）"
                assert resume_a.id in service_resumes, "归属顾问应能看到自己案件的简历"
                assert resume_a.id not in direct_resumes, "直接调用不应看到他人上传的简历（fail closed）"
            finally:
                await db.execute(delete(CoachResumeModel).where(CoachResumeModel.id.in_([resume_a.id, resume_b.id])))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name.in_(["inv-A", "inv-B", "inv-C"])))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()


@pytest.mark.parametrize("scenario", ["transfer", "soft_delete"])
async def test_case_change_hides_resume_via_both_paths(test_client, scenario: str) -> None:
    """案件转交 / 软删后，其简历经 Service 与直接调 CRUD **都**不可见。

    复审反例（修复轮 2 的漏洞）：简历兜底走的是「上传人维度」
    （``resume.created_id == 我``），与 Service 的「随案件维度」
    （``resume.case_id IN (可见案件)``）**不是同一个维度**，不构成子集 ——
    案件转交或被软删后，直接调用仍能看到该简历，而经 Service 已看不到
    → ``direct ⊄ Service``，「fail closed」的承诺在简历侧落空。

    修复后的不变式：简历兜底 = 底座条件 AND 所属案件可见
    → direct ≡ Service 口径的子集。本用例是该不变式的直接回归测试。

    构造：顾问自己上传的简历，挂在「管理员创建、归属该顾问」的案件 A 上；
    ``transfer`` 场景把 A 转交给管理员，``soft_delete`` 场景把 A 软删除。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    - scenario (str): ``transfer``（案件转交他人）/ ``soft_delete``（案件被软删）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user, admin_id = await _make_consultant(db, f"hidden-{scenario}", "顾问戊")

            # 案件 A：管理员创建、归属该顾问（此时顾问可见）
            case = CoachCaseModel(name=f"hidden-A-{scenario}", stage=0, created_id=admin_id, owner_id=user.id)
            db.add(case)
            await db.flush()
            # 简历 R：顾问自己上传，挂在案件 A 下
            resume = CoachResumeModel(
                case_id=case.id,
                file_name="h.pdf",
                storage_path="resumes/h.pdf",
                file_size=1,
                mime_type="application/pdf",
                status=1,
                raw_text="H",
                created_id=user.id,
            )
            db.add(resume)
            await db.commit()

            try:
                auth = _consultant_auth(user)
                resume_service = ResumeService(auth, db)

                # 前置条件：变更前两侧都能看到该简历（否则本用例会假绿）
                before_service = {
                    item.id for item in (await resume_service.page(page_no=1, page_size=VISIBLE_SET_PAGE_SIZE)).items
                }
                before_direct = {obj.id for obj in await CoachResumeCRUD(auth, db).get_list()}
                assert resume.id in before_service, "前置条件：变更前经 Service 应能看到该简历"
                assert resume.id in before_direct, "前置条件：变更前直接调 CRUD 应能看到该简历"

                # 让案件 A 对该顾问不可见
                if scenario == "transfer":
                    case.owner_id = admin_id
                else:
                    case.is_deleted = True
                await db.commit()

                after_service = {
                    item.id for item in (await resume_service.page(page_no=1, page_size=VISIBLE_SET_PAGE_SIZE)).items
                }
                after_direct = {obj.id for obj in await CoachResumeCRUD(auth, db).get_list()}

                assert resume.id not in after_service, f"{scenario} 后经 Service 不应再看到该简历"
                assert resume.id not in after_direct, f"{scenario} 后直接调 CRUD 也不应再看到该简历（fail closed）"
                assert after_direct <= after_service, "直接调 CRUD 的可见集必须是 Service 可见集的子集"
            finally:
                await db.execute(delete(CoachResumeModel).where(CoachResumeModel.id == resume.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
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
            user, admin_id = await _make_consultant(db, "svc", "顾问丙")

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
    """软删除记录不可见：软删案件、软删案件下的简历、以及**软删简历本身**。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user, admin_id = await _make_consultant(db, "soft", "顾问丁")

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
            # 简历自身被软删除（coach 模块暂无简历删除入口，此状态当前不可达，
            # 但 resume/crud.py 的软删过滤是防御性代码，必须有覆盖）
            deleted_resume = CoachResumeModel(
                case_id=alive_case.id,
                file_name="dr.pdf",
                storage_path="resumes/dr.pdf",
                file_size=1,
                mime_type="application/pdf",
                status=1,
                raw_text="DR",
                created_id=admin_id,
                is_deleted=True,
            )
            alive_resume = CoachResumeModel(
                case_id=alive_case.id,
                file_name="ar.pdf",
                storage_path="resumes/ar.pdf",
                file_size=1,
                mime_type="application/pdf",
                status=1,
                raw_text="AR",
                created_id=admin_id,
            )
            db.add_all([resume_of_deleted, deleted_resume, alive_resume])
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

                # 简历自身被软删除 → 同样不可见
                with pytest.raises(CustomException):
                    await resume_service.detail(id=deleted_resume.id)

                resume_page = await resume_service.page(page_no=1, page_size=50)
                resume_ids = {item.id for item in resume_page.items}
                assert resume_of_deleted.id not in resume_ids, "软删除案件下的简历不应可见"
                assert deleted_resume.id not in resume_ids, "软删除的简历不应可见"
                assert alive_resume.id in resume_ids, "未删除的简历应在列表里"
            finally:
                await db.execute(
                    delete(CoachResumeModel).where(CoachResumeModel.id.in_([resume_of_deleted.id, deleted_resume.id, alive_resume.id]))
                )
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name.in_(["soft-deleted", "soft-alive"])))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()
