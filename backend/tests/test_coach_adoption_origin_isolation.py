"""采纳率的「验收数据隔离」集成测试 —— 业务指标不能被验收脚本写脏。

**这个测试在守什么**

采纳率是本项目唯一在跑的效果指标（方案 §1.1 成功标准：采纳率 ≥ 60% → 付费转化率）。
验收脚本会造案件、跑诊断、写审核反馈，而且脚本按设计「**逐条不采纳**」（金路径第 ⑥ 步）——
这些反馈与真实业务反馈落在**同一张表**。隔离没做之前，实测：

- 229 行反馈里 **225 行来自验收脚本**，真实业务样本只剩 4 行；
- 其中 3 行「采纳」是脚本自测**采纳路径**造的，不是顾问的判断；
- 而接口还返回 ``sample_sufficient=true``（样本量 229 ≥ 门槛 20）——
  **样本「充足」，但样本几乎全部无效**。

守护清单（每条都配了「撤掉它就会红」的变异证据）：

1. **默认口径只算业务数据**：验收案件下的反馈不进 ``by_version`` / ``by_dimension``；
2. **被剔除的量必须报出来**：``excluded_acceptance_rows`` 如实给出剔除条数（不许静默丢）；
3. **口径说明必须写明剔了什么**：``notes`` 里出现「已剔除 N 条验收脚本数据」；
4. **区分力**：业务口径的 ``sample_size`` **严格小于**全量口径 —— 相等即隔离失效；
5. **``scope=all`` 保留给自检**：两种数据都算，但 ``notes`` 写明「不可作为业务指标引用」；
6. **只有管理员能标 acceptance**：顾问标了 → 403（否则顾问能把自己的数据从指标里摘出去）；
7. **不传就是 business**：默认落库值是业务数据；
8. **口径不可变**：``data_origin`` **不在更新接口里** —— 建完就锁死，不能翻案；
9. **非法 scope → 4xx**：口径写错要报错，不能悄悄回落成别的口径。

需要真实 PostgreSQL：``RUN_INTEGRATION=1 TEST_DB_TYPE=postgres``。
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from app.plugin.module_coach.feedback.model import CoachFeedbackModel
from app.plugin.module_coach.feedback.schema import DECISION_ADOPTED, DECISION_REJECTED, FEEDBACK_TARGET_DIAGNOSIS
from app.plugin.module_coach.rubric.model import CoachRubricVersionModel
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

METRICS_PERMISSION: str = "module_coach:feedback:query"
CASE_PERMISSION: str = "module_coach:case:create"
CONSULTANT_PERMISSIONS: tuple[str, ...] = (METRICS_PERMISSION, CASE_PERMISSION)

CONSULTANT_PASSWORD = "Coach123456"
DIM_A: str = "value_evidence"
DIM_B: str = "pitch_readiness"
VERSION_ISO: int = 990301
VERSION_ISO_B: int = 990302


# ============================================================
# 基础设施
# ============================================================


@asynccontextmanager
async def _db() -> AsyncIterator[AsyncSession]:
    """开一个走真实 PG 的会话。

    Yields:
    - AsyncSession: 数据库会话。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


def _login(test_client, username: str, password: str) -> dict[str, str]:
    """登录并返回认证头。

    参数:
    - test_client: 应用 TestClient。
    - username (str): 用户名。
    - password (str): 口令。

    返回:
    - dict[str, str]: Authorization 头。
    """
    resp = test_client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, f"{username} 登录失败: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


async def _make_consultant(tag: str) -> tuple[str, str]:
    """建一个「仅本人」数据范围的顾问账号（非超管、非管理员角色）。

    参数:
    - tag (str): 标识。

    返回:
    - tuple[str, str]: (用户名, 口令)。
    """
    async with _db() as db:
        role = RoleModel(
            code=f"IT_ISO_{tag}_{uuid.uuid4().hex[:8]}",
            name=f"集成测试隔离顾问{tag}",
            data_scope=1,
            status=0,
        )
        db.add(role)
        await db.flush()
        menus = (await db.execute(select(MenuModel).where(MenuModel.permission.in_(list(CONSULTANT_PERMISSIONS))))).scalars().all()
        found = {menu.permission for menu in menus}
        assert found == set(CONSULTANT_PERMISSIONS), f"coach 权限串未注入: {sorted(set(CONSULTANT_PERMISSIONS) - found)}"
        for menu in menus:
            db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
        username = f"iso_{tag[:8]}_{uuid.uuid4().hex[:8]}"
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(CONSULTANT_PASSWORD),
            name="集成测试隔离顾问",
            is_superuser=False,
            status=0,
        )
        db.add(user)
        await db.flush()
        db.add(UserRolesModel(user_id=user.id, role_id=role.id))
        await db.commit()
        return username, CONSULTANT_PASSWORD


async def _user_id_by_username(username: str) -> int:
    """按用户名取用户 ID。

    参数:
    - username (str): 用户名。

    返回:
    - int: 用户 ID。
    """
    async with _db() as db:
        row = (await db.execute(select(UserModel.id).where(UserModel.username == username))).scalars().first()
        assert row is not None, f"用户不存在：{username}"
        return int(row)


async def _seed_rubric_version(user_id: int, version: int) -> None:
    """播种一条方法论版本行（场景归因要靠它）。

    参数:
    - user_id (int): 创建人 ID。
    - version (int): 版本号。
    """
    async with _db() as db:
        db.add(
            CoachRubricVersionModel(
                scene="resume",
                version=version,
                status=0,
                file_path=f"resume/v{version}.yaml",
                checksum="it-origin-isolation",
                is_deleted=False,
                created_id=user_id,
            )
        )
        await db.commit()


async def _seed_case(user_id: int, name: str, origin: str) -> int:
    """播种一个案件（直接指定来源标记，绕开接口的角色闸门）。

    参数:
    - user_id (int): 创建人 ID。
    - name (str): 案件名。
    - origin (str): 来源标记（business / acceptance）。

    返回:
    - int: 案件 ID。
    """
    async with _db() as db:
        case = CoachCaseModel(
            name=name,
            stage=0,
            owner_id=user_id,
            data_origin=origin,
            created_id=user_id,
        )
        db.add(case)
        await db.commit()
        return int(case.id)


async def _seed_feedback_chain(user_id: int, case_id: int, version: int, dimension_key: str, decision: int) -> int:
    """播种「报告 → 漏洞 → 反馈」一整条链，返回反馈 ID。

    参数:
    - user_id (int): 创建人 ID。
    - case_id (int): 所属案件 ID。
    - version (int): 诊断报告的方法论版本号。
    - dimension_key (str): 维度 key。
    - decision (int): 决策（1 采纳 / 2 不采纳）。

    返回:
    - int: 反馈 ID。
    """
    async with _db() as db:
        report = CoachDiagnosisReportModel(
            case_id=case_id,
            resume_id=1,
            scene="resume",
            round_id=None,
            rubric_version=version,
            rubric_checksum="it-origin-isolation",
            model_name="it-model",
            findings_json="[]",
            overall_score=1.0,
            created_id=user_id,
        )
        db.add(report)
        await db.flush()
        finding = CoachDiagnosisFindingModel(
            case_id=case_id,
            report_id=int(report.id),
            dimension_key=dimension_key,
            severity=2,
            evidence="it-evidence",
            suggestion="it-suggestion",
            before_text="it-before",
            after_text="it-after",
            source_ref="it-source",
            adopt_state=0,
            created_id=user_id,
        )
        db.add(finding)
        await db.flush()
        feedback = CoachFeedbackModel(
            case_id=case_id,
            target_type=FEEDBACK_TARGET_DIAGNOSIS,
            target_id=int(finding.id),
            decision=decision,
            reason=None,
            rubric_dim=dimension_key,
            created_id=user_id,
            created_time=datetime.now(UTC),
            is_deleted=False,
        )
        db.add(feedback)
        await db.commit()
        return int(feedback.id)


async def _cleanup(case_ids: list[int], user_ids: list[int]) -> None:
    """清掉本用例造的数据。

    参数:
    - case_ids (list[int]): 案件 ID 列表。
    - user_ids (list[int]): 用户 ID 列表。
    """
    async with _db() as db:
        if case_ids:
            finding_ids = (await db.execute(select(CoachDiagnosisFindingModel.id).where(CoachDiagnosisFindingModel.case_id.in_(case_ids)))).scalars().all()
            if finding_ids:
                await db.execute(delete(CoachFeedbackModel).where(CoachFeedbackModel.target_id.in_(finding_ids)))
                await db.execute(delete(CoachDiagnosisFindingModel).where(CoachDiagnosisFindingModel.id.in_(finding_ids)))
            report_ids = (await db.execute(select(CoachDiagnosisReportModel.id).where(CoachDiagnosisReportModel.case_id.in_(case_ids)))).scalars().all()
            if report_ids:
                await db.execute(delete(CoachDiagnosisReportModel).where(CoachDiagnosisReportModel.id.in_(report_ids)))
            await db.execute(delete(CoachFeedbackModel).where(CoachFeedbackModel.case_id.in_(case_ids)))
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id.in_(case_ids)))
        await db.execute(delete(CoachRubricVersionModel).where(CoachRubricVersionModel.version.in_([VERSION_ISO, VERSION_ISO_B])))
        for user_id in user_ids:
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user_id))
            await db.execute(delete(UserModel).where(UserModel.id == user_id))
        await db.commit()


def _get_adoption(test_client, headers: dict[str, str], params: dict[str, Any] | None = None) -> dict[str, Any]:
    """调采纳率端点并返回 ``data`` 字段。

    参数:
    - test_client: 应用 TestClient。
    - headers (dict[str, str]): 认证头。
    - params (dict[str, Any] | None): 查询参数。

    返回:
    - dict[str, Any]: 响应 data。
    """
    resp = test_client.get("/coach/metrics/adoption", headers=headers, params=params or {})
    assert resp.status_code == 200, f"采纳率端点未就绪: {resp.status_code} {resp.text}"
    return dict(resp.json()["data"])


def _total(data: dict[str, Any]) -> int:
    """算 ``by_version`` 里的去重漏洞总数。

    参数:
    - data (dict[str, Any]): 响应 data。

    返回:
    - int: 总数。
    """
    return sum(int(group["total"]) for group in data["by_version"])


# ============================================================
# 用例
# ============================================================


def test_adoption_excludes_acceptance_data_by_default(test_client) -> None:
    """默认口径只算业务数据；验收数据被剔除且**条数如实报出**。"""
    admin_headers = _login(test_client, "admin", "admin123")
    case_ids: list[int] = []
    try:

        async def _seed() -> tuple[int, int]:
            async with _db() as db:
                admin_id = int((await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalars().first())
            await _seed_rubric_version(admin_id, VERSION_ISO)
            biz_case = await _seed_case(admin_id, f"iso-biz-{uuid.uuid4().hex[:8]}", "business")
            acc_case = await _seed_case(admin_id, f"iso-acc-{uuid.uuid4().hex[:8]}", "acceptance")
            await _seed_feedback_chain(admin_id, biz_case, VERSION_ISO, DIM_A, DECISION_ADOPTED)
            await _seed_feedback_chain(admin_id, acc_case, VERSION_ISO, DIM_A, DECISION_REJECTED)
            await _seed_feedback_chain(admin_id, acc_case, VERSION_ISO, DIM_B, DECISION_REJECTED)
            return biz_case, acc_case

        biz_case, acc_case = asyncio_run(_seed())
        case_ids.extend([biz_case, acc_case])

        data = _get_adoption(test_client, admin_headers)

        # ① 默认口径：只有业务案件的那 1 条
        assert data["scope"] == "business", f"默认口径应是 business: {data['scope']}"
        assert _total(data) == 1, f"业务口径只应计 1 条（业务案件），实际 {_total(data)}: {data['by_version']}"
        assert int(data["sample_size"]) == 1

        # ② 被剔除的量如实报出（2 条验收数据）
        assert int(data["excluded_acceptance_rows"]) == 2, data

        # ③ 口径说明写明剔了什么
        assert any("验收脚本数据" in note for note in data["notes"]), data["notes"]

        # ④ 区分力：业务口径严格小于全量口径
        all_data = _get_adoption(test_client, admin_headers, {"scope": "all"})
        assert _total(all_data) == 3, f"全量口径应计 3 条，实际 {_total(all_data)}"
        assert _total(data) < _total(all_data), "业务口径与全量口径相同 → 隔离失效"
    finally:
        asyncio_run(_cleanup(case_ids, []))


def test_scope_all_keeps_but_warns(test_client) -> None:
    """``scope=all`` 两种都算，但 notes 必须写明「不可作为业务指标引用」。"""
    admin_headers = _login(test_client, "admin", "admin123")
    case_ids: list[int] = []
    try:

        async def _seed() -> int:
            async with _db() as db:
                admin_id = int((await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalars().first())
            await _seed_rubric_version(admin_id, VERSION_ISO_B)
            case = await _seed_case(admin_id, f"iso-all-{uuid.uuid4().hex[:8]}", "acceptance")
            await _seed_feedback_chain(admin_id, case, VERSION_ISO_B, DIM_A, DECISION_REJECTED)
            return case

        case_id = asyncio_run(_seed())
        case_ids.append(case_id)

        data = _get_adoption(test_client, admin_headers, {"scope": "all"})
        assert data["scope"] == "all"
        assert _total(data) == 1, f"scope=all 应计验收数据: {data['by_version']}"
        assert any("不可作为业务指标引用" in note for note in data["notes"]), data["notes"]
    finally:
        asyncio_run(_cleanup(case_ids, []))


def test_only_admin_can_mark_acceptance(test_client) -> None:
    """只有管理员能把案件标成验收数据 —— 否则顾问能把自己的数据从指标里摘出去。"""
    consultant_username, consultant_password = asyncio_run(_make_consultant("admin"))
    consultant_id = asyncio_run(_user_id_by_username(consultant_username))
    try:
        headers = _login(test_client, consultant_username, consultant_password)
        resp = test_client.post(
            "/coach/case/create",
            json={"name": "iso-should-be-denied", "data_origin": "acceptance"},
            headers=headers,
        )
        assert resp.status_code == 403, f"顾问标 acceptance 应被拒（403），实际 {resp.status_code}: {resp.text}"

        # 标 business 是允许的（默认值）
        ok = test_client.post("/coach/case/create", json={"name": "iso-plain"}, headers=headers)
        assert ok.status_code in (200, 201), ok.text
        assert ok.json()["data"]["data_origin"] == "business", "默认落库值应是 business"
    finally:
        asyncio_run(_cleanup([], [consultant_id]))


def test_admin_can_mark_acceptance(test_client) -> None:
    """管理员可以标 acceptance，且真的落库。"""
    admin_headers = _login(test_client, "admin", "admin123")
    case_ids: list[int] = []
    try:
        resp = test_client.post(
            "/coach/case/create",
            json={"name": f"iso-admin-{uuid.uuid4().hex[:8]}", "data_origin": "acceptance"},
            headers=admin_headers,
        )
        assert resp.status_code in (200, 201), resp.text
        case_id = int(resp.json()["data"]["id"])
        case_ids.append(case_id)
        assert resp.json()["data"]["data_origin"] == "acceptance"

        async def _read() -> str:
            async with _db() as db:
                row = (await db.execute(select(CoachCaseModel.data_origin).where(CoachCaseModel.id == case_id))).scalars().first()
                return str(row)

        assert asyncio_run(_read()) == "acceptance", "来源标记没有真正落库"
    finally:
        asyncio_run(_cleanup(case_ids, []))


def test_data_origin_is_immutable(test_client) -> None:
    """来源标记建完就锁死 —— 更新接口不认它（口径不可翻案）。"""
    admin_headers = _login(test_client, "admin", "admin123")
    case_ids: list[int] = []
    try:
        created = test_client.post(
            "/coach/case/create",
            json={"name": f"iso-immutable-{uuid.uuid4().hex[:8]}", "data_origin": "acceptance"},
            headers=admin_headers,
        )
        assert created.status_code in (200, 201), created.text
        case_id = int(created.json()["data"]["id"])
        case_ids.append(case_id)

        updated = test_client.put(
            f"/coach/case/update/{case_id}",
            json={"data_origin": "business", "notes": "试图改来源"},
            headers=admin_headers,
        )
        assert updated.status_code in (200, 201), updated.text

        async def _read() -> str:
            async with _db() as db:
                row = (await db.execute(select(CoachCaseModel.data_origin).where(CoachCaseModel.id == case_id))).scalars().first()
                return str(row)

        assert asyncio_run(_read()) == "acceptance", "来源标记被改了 —— 口径可翻案，指标不可信"
    finally:
        asyncio_run(_cleanup(case_ids, []))


def test_invalid_scope_is_rejected(test_client) -> None:
    """非法 scope 必须报错，不能悄悄回落成别的口径。"""
    admin_headers = _login(test_client, "admin", "admin123")
    resp = test_client.get("/coach/metrics/adoption", headers=admin_headers, params={"scope": "bogus"})
    assert resp.status_code == 400, f"非法 scope 应 400，实际 {resp.status_code}: {resp.text}"


def asyncio_run(coro: Any) -> Any:
    """在同步测试里跑协程（与仓库既有集成测试同款写法）。

    参数:
    - coro (Any): 协程。

    返回:
    - Any: 协程返回值。
    """
    import asyncio

    return asyncio.run(coro)
