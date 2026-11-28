"""采纳率埋点（Task 8）集成测试 —— 口径先钉死：去重、版本归因、样本不足。

端点：``GET /coach/metrics/adoption``（只读聚合，回答「AI 提的漏洞，人采纳了多少」，
并按**方法论版本**归因，使方法论改版后效果可分版本比较）。

守护清单（每条都配了「撤掉它就会红」的变异证据，见 ``task-8-report.md``；
第 13、14 条见 ``task-8-fix1-report.md``）：

1. **去重**：同一漏洞的多条反馈只计一份（裁决 Q）；
2. **取最新一条**：结论取 ``created_time`` 最大者，``created_time`` 相同时取 ``id`` 大者；
3. **版本归因**：按 ``rubric_version`` 分组、**升序**返回；
4. **场景归因**：``scene`` 经 ``coach_rubric_version`` 归因（``EXISTS``，不 JOIN）——
   跨场景重号时计数**不得翻倍**，且非本场景的版本号不进本场景的统计；
5. **软删版本行不参与归因**：``coach_rubric_version.is_deleted`` 为真的行不算数；
6. **样本不足**：样本 < 20 → ``sample_sufficient=False``，且同时给出 ``sample_size`` 本身；
7. **可见性**：只统计当前用户可见案件的数据（无跨用户泄露）；
8. **沟通类反馈**：``target_type=2`` 不进 ``by_version``，并被计入 ``excluded_null_case_rows``；
9. **维度归因**：``rubric_dim`` 为空的不进 ``by_dimension``，拒绝率按维度分组；
10. **``since_version``**：只统计 ``rubric_version >=`` 指定值的行；
11. **软删反馈不计数**；
12. **端点真的挂上了**（``app.openapi()`` 可查）+ **权限串复用** ``module_coach:feedback:query``；
13. **维度分组也去重**：同一漏洞的多条反馈在 ``by_dimension`` 里**只计一份**，结论取**最新一条**；
14. **不限场景不查版本表**：``scene=None`` 时**不查** ``coach_rubric_version`` →
    版本行被软删的历史报告**仍在**统计里（「不限」不是「漏」）。

**为什么测试直写 ORM**：``target_type=2``（沟通类反馈）**无法经 Service 产生**
（``FeedbackService.record`` 只接受 ``target_type=1``），沟通类反馈实体在本骨架内尚不存在 →
只走 Service 的守护会退化成「永远为 0」的空断言。故这里绕过 Service 的类型校验直写 ORM 行
（生产代码**不因此放宽**：``record`` 仍只接受 ``target_type=1``）。

需要真实 PostgreSQL：``RUN_INTEGRATION=1 TEST_DB_TYPE=postgres``。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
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
from app.plugin.module_coach.diagnosis.schema import DIAGNOSIS_SCENE
from app.plugin.module_coach.feedback.model import CoachFeedbackModel
from app.plugin.module_coach.feedback.schema import (
    DECISION_ADOPTED,
    DECISION_REJECTED,
    DECISION_REWRITTEN,
    FEEDBACK_TARGET_COMMUNICATION,
    FEEDBACK_TARGET_DIAGNOSIS,
)
from app.plugin.module_coach.rubric.model import CoachRubricVersionModel
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

# 端点用的权限串：**复用**既有的 module_coach:feedback:query（不新增权限串、不改种子）
METRICS_PERMISSION: str = "module_coach:feedback:query"

# 顾问账号额外需要的权限串：建自己的案件（可见性由 data_scope 决定，与功能权限无关）
CASE_PERMISSION: str = "module_coach:case:create"

CONSULTANT_PERMISSIONS: tuple[str, ...] = (METRICS_PERMISSION, CASE_PERMISSION)

CONSULTANT_PASSWORD = "Coach123456"

# 方法论维度 key（与 rubric/*.yaml 里的维度一致）
DIM_A: str = "impact_quantification"
DIM_B: str = "job_alignment"

# 非诊断场景（诊断只产 resume 场景的版本）
CALL_SCENE: str = "call"

# 各用例独占的方法论版本号（高段位，避免与其它用例的数据重号）
VERSION_DEDUP: int = 990101
VERSION_TIE_BREAK: int = 990102
VERSION_GROUP_LOW: int = 990103
VERSION_GROUP_HIGH: int = 990104
VERSION_SMALL_SAMPLE: int = 990105
VERSION_LARGE_SAMPLE: int = 990106
VERSION_SCOPE: int = 990107
VERSION_COMMUNICATION: int = 990108
VERSION_SCENE_RESUME: int = 990109
VERSION_SCENE_CALL_ONLY: int = 990110
VERSION_SCENE_COLLISION: int = 990111
VERSION_SINCE_LOW: int = 990112
VERSION_SINCE_HIGH: int = 990113
VERSION_DIMENSION: int = 990114
VERSION_SOFT_DELETED_RUBRIC: int = 990115
VERSION_SOFT_DELETED_FEEDBACK: int = 990116
VERSION_SCHEMA: int = 990117
VERSION_SCENE_MIX: int = 990118
VERSION_DIMENSION_DEDUP: int = 990118
VERSION_SOFT_DELETED_RUBRIC_UNSCOPED: int = 990119

# 样本量门槛（与实现同值：小于它就不许下结论）
SAMPLE_MIN: int = 20

# 本模块播种时用到的用户 id（模块结束时据此清残渣）
_SEEDED_USER_IDS: set[int] = set()


# ============================================================
# 基础设施
# ============================================================


def asyncio_run(coro):
    """在同步测试里跑协程（与 pytest-asyncio 的事件循环隔离，避免跨循环复用连接池）。

    参数:
    - coro: 待执行的协程。

    返回:
    - 协程的返回值。
    """
    return asyncio.run(coro)


@asynccontextmanager
async def _db() -> AsyncIterator[AsyncSession]:
    """自开一个数据库会话（与应用引擎的连接池隔离）。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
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


async def _make_consultant(tag: str, permissions: tuple[str, ...]) -> tuple[str, str]:
    """建一个「仅本人」数据范围的顾问账号，并授予指定的权限串。

    用**专用角色**（不复用 USER 角色）：避免改动其它用例共用的角色授权。

    参数:
    - tag (str): 标识（用于角色编码与用户名后缀）。
    - permissions (tuple[str, ...]): 授予的权限串。

    返回:
    - tuple[str, str]: (用户名, 口令)。
    """
    async with _db() as db:
        role = RoleModel(code=f"IT_METRICS_{tag}_{uuid.uuid4().hex[:8]}", name=f"集成测试度量顾问{tag}", data_scope=1, status=0)
        db.add(role)
        await db.flush()
        menus = (await db.execute(select(MenuModel).where(MenuModel.permission.in_(list(permissions))))).scalars().all()
        found = {menu.permission for menu in menus}
        assert found == set(permissions), f"coach 权限串未注入（initialize.py 与 controller 必须逐字一致）: {sorted(set(permissions) - found)}"
        for menu in menus:
            db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
        # 用户名长度不得超过 32（``UserOutSchema.username``）—— 用户导出接口会校验全表用户名
        username = f"itm_{tag[:10]}_{uuid.uuid4().hex[:8]}"
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(CONSULTANT_PASSWORD),
            name="集成测试度量顾问",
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


def _create_case(test_client, auth_headers: dict[str, str], name: str) -> int:
    """建案件并返回 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers (dict[str, str]): 认证头。
    - name (str): 案件名称。

    返回:
    - int: 案件 ID。
    """
    created = test_client.post("/coach/case/create", json={"name": name}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _consultant_with_case(
    test_client,
    tag: str,
    permissions: tuple[str, ...] = CONSULTANT_PERMISSIONS,
    *,
    with_case: bool = True,
) -> tuple[dict[str, str], int | None, int]:
    """建顾问账号（+ 自己的案件）：**可见性靠 data_scope=1 推导**，不是靠接口传 case_id。

    参数:
    - test_client: 应用 TestClient。
    - tag (str): 标识。
    - permissions (tuple[str, ...]): 授予的权限串。
    - with_case (bool): 是否建案件（无建案权限的账号传 False）。

    返回:
    - tuple[dict[str, str], int | None, int]: (认证头, 案件 ID, 用户 ID)。
    """
    username, password = asyncio_run(_make_consultant(tag, permissions))
    headers = _login(test_client, username, password)
    case_id = _create_case(test_client, headers, f"度量测试案件-{tag}") if with_case else None
    user_id = asyncio_run(_user_id_by_username(username))
    _SEEDED_USER_IDS.add(user_id)
    return headers, case_id, user_id


# ============================================================
# 残渣清理（集成库是共享的）
# ============================================================


@pytest.fixture(scope="module", autouse=True)
def _purge_module_residue():
    """模块结束时清掉本模块播种的业务数据。

    集成库是**共享**的：别的用例对「诊断报告表」「方法论版本表」有**全局**断言
    （例如「所有诊断报告的方法论版本都等于当前发布版本」），
    本模块留下的残渣会让那些用例莫名变红 —— 故本模块不留残渣。

    （只清业务数据，不删账号/角色：账号是别的用例也可能用到的公共资源。）
    """
    yield
    asyncio_run(_purge_seeded_rows())


async def _purge_seeded_rows() -> None:
    """删除本模块播种的业务数据（按创建人过滤 —— 本模块造的行都带自己的 created_id）。"""
    if not _SEEDED_USER_IDS:
        return
    user_ids = list(_SEEDED_USER_IDS)
    async with _db() as db:
        for model in (
            CoachFeedbackModel,
            CoachDiagnosisFindingModel,
            CoachDiagnosisReportModel,
            CoachRubricVersionModel,
            CoachCaseModel,
        ):
            await db.execute(delete(model).where(model.created_id.in_(user_ids)))
        await db.commit()


# ============================================================
# 数据播种（直写 ORM：绕开 Service 的类型校验，造出「Service 造不出来」的边界行）
# ============================================================


async def _seed_rubric_versions(user_id: int, versions: list[tuple[str, int]], *, is_deleted: bool = False) -> None:
    """播种方法论版本行。

    参数:
    - user_id (int): 创建人 ID（用于模块结束时清残渣）。
    - versions (list[tuple[str, int]]): (场景, 版本号) 列表。
    - is_deleted (bool): 是否软删除（软删的行不参与场景归因）。
    """
    async with _db() as db:
        for scene, version in versions:
            db.add(
                CoachRubricVersionModel(
                    scene=scene,
                    version=version,
                    status=0,
                    file_path=f"{scene}/v{version}.yaml",
                    checksum="it-adoption-metrics",
                    is_deleted=is_deleted,
                    created_id=user_id,
                )
            )
        await db.commit()


async def _seed_report(
    case_id: int,
    user_id: int,
    rubric_version: int,
    *,
    scene: str = "resume",
    round_id: int | None = None,
) -> int:
    """播种一条诊断报告（带方法论版本与**场景**），返回报告 ID。

    参数:
    - case_id (int): 所属案件 ID。
    - user_id (int): 创建人 ID。
    - rubric_version (int): 诊断时生效的方法论版本号。
    - scene (str): 诊断场景（``resume`` / ``call``）—— 报告必须记自己的场景，
      否则跨场景同号版本会互相串味（A11）。
    - round_id (int | None): 被诊断的沟通轮次（call 场景用；简历场景为空）。

    返回:
    - int: 报告 ID。
    """
    async with _db() as db:
        report = CoachDiagnosisReportModel(
            case_id=case_id,
            resume_id=1,
            scene=scene,
            round_id=round_id,
            rubric_version=rubric_version,
            rubric_checksum="it-adoption-metrics",
            model_name="it-model",
            findings_json="[]",
            overall_score=1.0,
            created_id=user_id,
        )
        db.add(report)
        await db.commit()
        return int(report.id)


async def _seed_findings(case_id: int, report_id: int, dimension_key: str, count: int, user_id: int) -> list[int]:
    """播种 ``count`` 条诊断漏洞，返回漏洞 ID 列表。

    参数:
    - case_id (int): 所属案件 ID。
    - report_id (int): 所属报告 ID。
    - dimension_key (str): 方法论维度 key。
    - count (int): 漏洞条数。
    - user_id (int): 创建人 ID。

    返回:
    - list[int]: 漏洞 ID 列表。
    """
    async with _db() as db:
        finding_ids: list[int] = []
        for _ in range(count):
            finding = CoachDiagnosisFindingModel(
                case_id=case_id,
                report_id=report_id,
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
            finding_ids.append(int(finding.id))
        await db.commit()
        return finding_ids


async def _seed_feedback(
    user_id: int,
    target_id: int,
    decision: int,
    *,
    case_id: int | None = None,
    rubric_dim: str | None = None,
    target_type: int = FEEDBACK_TARGET_DIAGNOSIS,
    created_time: datetime | None = None,
    is_deleted: bool = False,
) -> int:
    """播种一条反馈，返回反馈 ID。

    参数:
    - user_id (int): 创建人 ID。
    - target_id (int): 目标记录 ID。
    - decision (int): 决策（1 采纳 / 2 不采纳 / 3 改写）。
    - case_id (int | None): 所属案件 ID（沟通类反馈为 None）。
    - rubric_dim (str | None): 归因的方法论维度 key。
    - target_type (int): 目标类型（1 诊断 / 2 沟通）。
    - created_time (datetime | None): 创建时间（用于构造「最新一条」的顺序）。
    - is_deleted (bool): 是否软删除。

    返回:
    - int: 反馈 ID。
    """
    async with _db() as db:
        row = CoachFeedbackModel(
            case_id=case_id,
            target_type=target_type,
            target_id=target_id,
            decision=decision,
            reason=None,
            rubric_dim=rubric_dim,
            created_id=user_id,
            created_time=created_time or datetime.now(UTC),
            is_deleted=is_deleted,
        )
        db.add(row)
        await db.commit()
        return int(row.id)


# ============================================================
# 端点调用与断言辅助
# ============================================================


def _get_adoption(test_client, headers: dict[str, str], params: dict[str, Any] | None = None) -> dict[str, Any]:
    """调采纳率端点并返回 ``data`` 字段（原始 dict —— 断言的是**字段名**与数值）。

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


def _version_group(data: dict[str, Any], version: int) -> dict[str, Any] | None:
    """取某个方法论版本的分组（没有则 None）。

    参数:
    - data (dict[str, Any]): 响应 data。
    - version (int): 方法论版本号。

    返回:
    - dict[str, Any] | None: 该版本的分组。
    """
    for group in data["by_version"]:
        if int(group["rubric_version"]) == version:
            return dict(group)
    return None


def _scene_version_group(data: dict[str, Any], scene: str, version: int) -> dict[str, Any] | None:
    """取「某个场景的某个方法论版本」的分组（没有则 None）。

    参数:
    - data (dict[str, Any]): 响应 data。
    - scene (str): 方法论场景。
    - version (int): 方法论版本号。

    返回:
    - dict[str, Any] | None: 该分组的 dict。
    """
    for group in data["by_version"]:
        if int(group["rubric_version"]) == version and group.get("scene") == scene:
            return dict(group)
    return None


def _dimension_group(data: dict[str, Any], dimension_key: str) -> dict[str, Any] | None:
    """取某个方法论维度的分组（没有则 None）。

    参数:
    - data (dict[str, Any]): 响应 data。
    - dimension_key (str): 方法论维度 key。

    返回:
    - dict[str, Any] | None: 该维度的分组。
    """
    for group in data["by_dimension"]:
        if group["dimension_key"] == dimension_key:
            return dict(group)
    return None


# ============================================================
# 守护 1：去重 + 取最新一条结论
# ============================================================


def test_adoption_counts_each_finding_once_and_uses_latest_decision(test_client) -> None:
    """同一漏洞的多条反馈**只计一份**，且结论取**最新一条**的 decision（裁决 Q）。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "dedup")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_DEDUP)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_DEDUP))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 2, user_id))

    base = datetime.now(UTC)
    # 同一条漏洞的三条反馈：先采纳 → 后不采纳（结论应是「不采纳」）
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A, created_time=base))
    asyncio_run(
        _seed_feedback(
            user_id,
            findings[0],
            DECISION_REJECTED,
            case_id=case_id,
            rubric_dim=DIM_A,
            created_time=base + timedelta(seconds=10),
        )
    )
    # 另一条漏洞：一条不采纳
    asyncio_run(_seed_feedback(user_id, findings[1], DECISION_REJECTED, case_id=case_id, rubric_dim=DIM_A, created_time=base))

    data = _get_adoption(test_client, headers)

    group = _version_group(data, VERSION_DEDUP)
    assert group is not None, f"方法论版本 {VERSION_DEDUP} 的分组缺失: {data['by_version']}"
    assert group["total"] == 2, f"同一漏洞的多条反馈只能计一份（去重后漏洞数应为 2）: {group}"
    assert group["adopted"] == 0, f"结论应取最新一条反馈的 decision（最新一条是「不采纳」）: {group}"
    assert group["rejected"] == 2, f"不采纳数应为 2: {group}"
    assert group["rewritten"] == 0, f"改写数应为 0: {group}"
    assert group["adoption_rate"] == 0.0, f"采纳率应等于 adopted/total: {group}"


def test_latest_feedback_tie_break_prefers_bigger_id(test_client) -> None:
    """``created_time`` 相同时取 **id 大者**（否则同刻并列的结论取决于行序，不可复现）。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "tiebreak")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_TIE_BREAK)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_TIE_BREAK))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 1, user_id))

    same_moment = datetime.now(UTC)
    # 先插入的（id 小）不采纳，后插入的（id 大）采纳 → 同刻并列时取 id 大者 → 采纳
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_REJECTED, case_id=case_id, rubric_dim=DIM_A, created_time=same_moment))
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A, created_time=same_moment))

    data = _get_adoption(test_client, headers)

    group = _version_group(data, VERSION_TIE_BREAK)
    assert group is not None, f"方法论版本 {VERSION_TIE_BREAK} 的分组缺失: {data['by_version']}"
    assert group["total"] == 1, f"同一条漏洞只计一份: {group}"
    assert group["adopted"] == 1, f"同刻并列时取 id 大者（后插入的那条是「采纳」）: {group}"
    assert group["rejected"] == 0, f"同刻并列时取 id 大者: {group}"


# ============================================================
# 守护 2：版本归因
# ============================================================


def test_adoption_is_grouped_by_rubric_version_in_ascending_order(test_client) -> None:
    """不同 ``rubric_version`` 的采纳率**分开统计**，且按版本号**升序**返回。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "grouping")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_GROUP_LOW), (DIAGNOSIS_SCENE, VERSION_GROUP_HIGH)]))
    low_report = asyncio_run(_seed_report(case_id, user_id, VERSION_GROUP_LOW))
    high_report = asyncio_run(_seed_report(case_id, user_id, VERSION_GROUP_HIGH))
    low_findings = asyncio_run(_seed_findings(case_id, low_report, DIM_A, 2, user_id))
    high_findings = asyncio_run(_seed_findings(case_id, high_report, DIM_A, 1, user_id))

    asyncio_run(_seed_feedback(user_id, low_findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))
    asyncio_run(_seed_feedback(user_id, low_findings[1], DECISION_REJECTED, case_id=case_id, rubric_dim=DIM_A))
    asyncio_run(_seed_feedback(user_id, high_findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    data = _get_adoption(test_client, headers)

    versions = [int(group["rubric_version"]) for group in data["by_version"]]
    assert versions == sorted(versions), f"by_version 必须按 rubric_version 升序返回: {versions}"
    low = _version_group(data, VERSION_GROUP_LOW)
    high = _version_group(data, VERSION_GROUP_HIGH)
    assert low is not None and high is not None, f"两个方法论版本必须各自成组: {versions}"
    assert (low["total"], low["adopted"], low["rejected"]) == (2, 1, 1), f"低版本的分组统计不对: {low}"
    assert low["adoption_rate"] == 0.5, f"低版本的采纳率应为 adopted/total: {low}"
    assert (high["total"], high["adopted"], high["rejected"]) == (1, 1, 0), f"高版本的分组统计不对: {high}"
    assert high["adoption_rate"] == 1.0, f"高版本的采纳率应为 adopted/total: {high}"


def test_since_version_only_counts_greater_or_equal_versions(test_client) -> None:
    """``since_version`` 只统计 ``rubric_version >=`` 该值的行（``None`` 不筛）。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "since")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_SINCE_LOW), (DIAGNOSIS_SCENE, VERSION_SINCE_HIGH)]))
    low_report = asyncio_run(_seed_report(case_id, user_id, VERSION_SINCE_LOW))
    high_report = asyncio_run(_seed_report(case_id, user_id, VERSION_SINCE_HIGH))
    low_findings = asyncio_run(_seed_findings(case_id, low_report, DIM_A, 1, user_id))
    high_findings = asyncio_run(_seed_findings(case_id, high_report, DIM_A, 1, user_id))
    asyncio_run(_seed_feedback(user_id, low_findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))
    asyncio_run(_seed_feedback(user_id, high_findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    data = _get_adoption(test_client, headers, params={"since_version": VERSION_SINCE_HIGH})

    assert _version_group(data, VERSION_SINCE_LOW) is None, f"低于 since_version 的版本不得计入: {data['by_version']}"
    assert _version_group(data, VERSION_SINCE_HIGH) is not None, f"since_version 自身的版本必须计入: {data['by_version']}"


# ============================================================
# 守护 3：样本量
# ============================================================


def test_small_sample_is_marked_insufficient(test_client) -> None:
    """样本 < 20 → ``sample_sufficient=False``（防止用 3 条数据下结论）。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "small")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_SMALL_SAMPLE)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_SMALL_SAMPLE))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 3, user_id))
    for finding_id in findings:
        asyncio_run(_seed_feedback(user_id, finding_id, DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    data = _get_adoption(test_client, headers)

    assert data["sample_size"] == 3, f"样本量必须可复核（等于实际计入的去重漏洞数）: {data}"
    assert data["sample_sufficient"] is False, f"样本 {data['sample_size']} < {SAMPLE_MIN} 时不许下结论: {data}"


def test_large_sample_is_marked_sufficient(test_client) -> None:
    """样本 >= 20 → ``sample_sufficient=True``（且样本量等于实际计入的去重漏洞数）。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "large")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_LARGE_SAMPLE)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_LARGE_SAMPLE))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 25, user_id))
    for index, finding_id in enumerate(findings):
        decision = DECISION_ADOPTED if index % 2 == 0 else DECISION_REJECTED
        asyncio_run(_seed_feedback(user_id, finding_id, decision, case_id=case_id, rubric_dim=DIM_A))

    data = _get_adoption(test_client, headers)

    assert data["sample_size"] == 25, f"样本量必须等于实际计入的去重漏洞总数: {data}"
    assert data["sample_sufficient"] is True, f"样本 {data['sample_size']} >= {SAMPLE_MIN} 时应允许下结论: {data}"
    group = _version_group(data, VERSION_LARGE_SAMPLE)
    assert group is not None
    assert group["total"] == 25, f"分组总数与样本量必须同源: {group}"
    assert group["adopted"] == 13 and group["rejected"] == 12, f"奇偶交替的决策应被逐条统计: {group}"


# ============================================================
# 守护 4：数据可见性
# ============================================================


def test_metrics_respect_case_scope(test_client) -> None:
    """聚合只统计当前用户可见案件的数据（无跨用户泄露）。"""
    headers_a, case_a, user_a = _consultant_with_case(test_client, "scope_a")
    headers_b, case_b, user_b = _consultant_with_case(test_client, "scope_b")
    assert case_a != case_b

    asyncio_run(_seed_rubric_versions(user_a, [(DIAGNOSIS_SCENE, VERSION_SCOPE)]))
    report_a = asyncio_run(_seed_report(case_a, user_a, VERSION_SCOPE))
    report_b = asyncio_run(_seed_report(case_b, user_b, VERSION_SCOPE))
    findings_a = asyncio_run(_seed_findings(case_a, report_a, DIM_A, 2, user_a))
    findings_b = asyncio_run(_seed_findings(case_b, report_b, DIM_A, 2, user_b))
    for finding_id in findings_a:
        asyncio_run(_seed_feedback(user_a, finding_id, DECISION_ADOPTED, case_id=case_a, rubric_dim=DIM_A))
    for finding_id in findings_b:
        asyncio_run(_seed_feedback(user_b, finding_id, DECISION_ADOPTED, case_id=case_b, rubric_dim=DIM_A))

    data_a = _get_adoption(test_client, headers_a)
    data_b = _get_adoption(test_client, headers_b)

    group_a = _version_group(data_a, VERSION_SCOPE)
    group_b = _version_group(data_b, VERSION_SCOPE)
    assert group_a is not None and group_b is not None, f"各自的数据必须可见: {data_a['by_version']} / {data_b['by_version']}"
    assert group_a["total"] == 2, f"顾问 A 只能看到自己案件的 2 条漏洞: {group_a}"
    assert group_b["total"] == 2, f"顾问 B 只能看到自己案件的 2 条漏洞: {group_b}"
    assert data_a["sample_size"] == 2, f"样本量同样只算可见案件: {data_a}"


def test_unrestricted_user_sees_every_visible_case(test_client, auth_headers) -> None:
    """超管（不受限）看到全部案件的数据 —— 证明上条守护不是「所有人都看不到」。"""
    headers_a, case_a, user_a = _consultant_with_case(test_client, "unscoped_a")
    headers_b, case_b, user_b = _consultant_with_case(test_client, "unscoped_b")

    asyncio_run(_seed_rubric_versions(user_a, [(DIAGNOSIS_SCENE, VERSION_SCOPE)]))
    report_a = asyncio_run(_seed_report(case_a, user_a, VERSION_SCOPE))
    report_b = asyncio_run(_seed_report(case_b, user_b, VERSION_SCOPE))
    findings_a = asyncio_run(_seed_findings(case_a, report_a, DIM_A, 1, user_a))
    findings_b = asyncio_run(_seed_findings(case_b, report_b, DIM_A, 1, user_b))
    asyncio_run(_seed_feedback(user_a, findings_a[0], DECISION_ADOPTED, case_id=case_a, rubric_dim=DIM_A))
    asyncio_run(_seed_feedback(user_b, findings_b[0], DECISION_ADOPTED, case_id=case_b, rubric_dim=DIM_A))

    scoped = _get_adoption(test_client, headers_a)
    unrestricted = _get_adoption(test_client, auth_headers)

    scoped_group = _version_group(scoped, VERSION_SCOPE)
    unrestricted_group = _version_group(unrestricted, VERSION_SCOPE)
    assert scoped_group is not None and unrestricted_group is not None
    assert scoped_group["total"] == 1, f"受限用户只看到自己的 1 条: {scoped_group}"
    assert unrestricted_group["total"] >= 2, f"不受限用户应看到两个案件的数据: {unrestricted_group}"


# ============================================================
# 守护 5：沟通类反馈（target_type=2）
# ============================================================


def test_communication_feedback_is_excluded_and_counted(test_client, auth_headers) -> None:
    """沟通类反馈（``target_type=2``）没有方法论版本，不进 ``by_version``；并被计入排除行数。

    用**不受限**视角（管理员）看这条守护：受限用户下 ``case_id`` 为空的行会被案件维度
    先滤掉，``target_type`` 判据就永远显不出作用（守护会退化成空断言）。
    """
    headers, case_id, user_id = _consultant_with_case(test_client, "communication")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_COMMUNICATION)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_COMMUNICATION))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 3, user_id))
    for finding_id in findings[:2]:
        asyncio_run(_seed_feedback(user_id, finding_id, DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    before = _get_adoption(test_client, auth_headers)
    # 沟通类反馈：case_id 为空、target_id 指向一条**真实漏洞**（若实现漏掉 target_type 判据，
    # 它会被当成诊断漏洞结论算进 by_version → 计数虚高）
    asyncio_run(
        _seed_feedback(
            user_id,
            findings[2],
            DECISION_ADOPTED,
            case_id=None,
            target_type=FEEDBACK_TARGET_COMMUNICATION,
        )
    )
    after = _get_adoption(test_client, auth_headers)

    group_before = _version_group(before, VERSION_COMMUNICATION)
    group_after = _version_group(after, VERSION_COMMUNICATION)
    assert group_before is not None and group_after is not None
    assert group_after["total"] == group_before["total"], f"沟通类反馈不得进入 by_version: {group_before} → {group_after}"
    assert group_after["adopted"] == group_before["adopted"], f"沟通类反馈不得进入采纳数: {group_before} → {group_after}"
    assert after["excluded_null_case_rows"] == before["excluded_null_case_rows"] + 1, (
        f"因 case_id 为空被排除的行数必须被记账（不要静默丢掉）: {before['excluded_null_case_rows']} → {after['excluded_null_case_rows']}"
    )
    assert any("无关联案件" in note for note in after["notes"]), f"排除行数必须在 notes 里说明白: {after['notes']}"


def test_communication_feedback_is_not_in_scoped_aggregation(test_client) -> None:
    """受限用户视角：沟通类反馈（无案件）不进聚合，且被计入排除行数。

    这条守护盯的是**案件维度过滤**：``case_id`` 为空的行自然不匹配「可见案件」，
    连维度分组都进不去（维度分组不按 ``target_type`` 过滤）。
    """
    headers, case_id, user_id = _consultant_with_case(test_client, "communication_scoped")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_COMMUNICATION)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_COMMUNICATION))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 1, user_id))
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    before = _get_adoption(test_client, headers)
    asyncio_run(
        _seed_feedback(
            user_id,
            findings[0] + 100000,
            DECISION_REJECTED,
            case_id=None,
            target_type=FEEDBACK_TARGET_COMMUNICATION,
            rubric_dim=DIM_B,
        )
    )
    after = _get_adoption(test_client, headers)

    group = _version_group(after, VERSION_COMMUNICATION)
    assert group is not None
    assert group["total"] == 1, f"沟通类反馈不得改变漏洞数: {group}"
    assert after["excluded_null_case_rows"] >= before["excluded_null_case_rows"], (
        f"被排除的行数不得被静默吞掉: {before['excluded_null_case_rows']} → {after['excluded_null_case_rows']}"
    )
    assert _dimension_group(after, DIM_B) is None, f"无案件的反馈不得进入维度分组: {after['by_dimension']}"


# ============================================================
# 守护 6：场景归因（EXISTS，不 JOIN）
# ============================================================


def test_scene_filter_uses_rubric_version_table(test_client, auth_headers) -> None:
    """``scene`` 经 ``coach_rubric_version`` 归因：非本场景的版本号不进本场景的统计。"""
    _headers, case_id, user_id = _consultant_with_case(test_client, "scene")
    asyncio_run(
        _seed_rubric_versions(
            user_id,
            [(DIAGNOSIS_SCENE, VERSION_SCENE_RESUME), (CALL_SCENE, VERSION_SCENE_CALL_ONLY)],
        )
    )
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_SCENE_RESUME))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 1, user_id))
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    resume_data = _get_adoption(test_client, auth_headers, params={"scene": DIAGNOSIS_SCENE})
    call_data = _get_adoption(test_client, auth_headers, params={"scene": CALL_SCENE})

    assert _version_group(resume_data, VERSION_SCENE_RESUME) is not None, f"resume 场景必须统计到自己的版本: {resume_data['by_version']}"
    assert _version_group(call_data, VERSION_SCENE_RESUME) is None, (
        f"该版本号只存在于 resume 场景，不得出现在 call 场景的统计里: {call_data['by_version']}"
    )


def test_scene_attribution_does_not_double_count_across_scenes(test_client, auth_headers) -> None:
    """跨场景重号（resume vX 与 call vX 并存）不得让计数**翻倍**（JOIN 的经典陷阱）。"""
    _headers, case_id, user_id = _consultant_with_case(test_client, "collision")
    asyncio_run(
        _seed_rubric_versions(
            user_id,
            [(DIAGNOSIS_SCENE, VERSION_SCENE_COLLISION), (CALL_SCENE, VERSION_SCENE_COLLISION)],
        )
    )
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_SCENE_COLLISION))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 3, user_id))
    for finding_id in findings:
        asyncio_run(_seed_feedback(user_id, finding_id, DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    data = _get_adoption(test_client, auth_headers, params={"scene": DIAGNOSIS_SCENE})

    group = _version_group(data, VERSION_SCENE_COLLISION)
    assert group is not None, f"方法论版本 {VERSION_SCENE_COLLISION} 的分组缺失: {data['by_version']}"
    assert group["total"] == 3, f"跨场景重号不得让 join 出行膨胀（计数翻倍）: {group}"
    assert group["adopted"] == 3, f"跨场景重号不得让求和翻倍: {group}"
    assert group["adoption_rate"] == 1.0, f"采纳率应等于 adopted/total: {group}"


def test_soft_deleted_rubric_version_is_not_attributed(test_client, auth_headers) -> None:
    """被软删除的方法论版本行**不参与**场景归因。"""
    _headers, case_id, user_id = _consultant_with_case(test_client, "softdelrubric")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_SOFT_DELETED_RUBRIC)]))
    asyncio_run(_seed_rubric_versions(user_id, [(CALL_SCENE, VERSION_SOFT_DELETED_RUBRIC)], is_deleted=True))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_SOFT_DELETED_RUBRIC))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 1, user_id))
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    resume_data = _get_adoption(test_client, auth_headers, params={"scene": DIAGNOSIS_SCENE})
    call_data = _get_adoption(test_client, auth_headers, params={"scene": CALL_SCENE})

    assert _version_group(resume_data, VERSION_SOFT_DELETED_RUBRIC) is not None, "resume 场景的正常版本行必须参与归因"
    assert _version_group(call_data, VERSION_SOFT_DELETED_RUBRIC) is None, (
        f"软删除的方法论版本行不得参与归因: {call_data['by_version']}"
    )


def test_same_version_number_across_scenes_is_not_mixed(test_client, auth_headers) -> None:
    """**同号版本跨场景不得串味**（A11）：报告要记自己的场景，聚合按场景归因。

    背景：``coach_diagnosis_report`` 原先**没有** scene 列 → 场景归因只能靠
    「EXISTS（版本号相同、且该场景有这一版）」来**猜** → 两个场景版本号撞车时
    （resume v1 与 call v1 **都存在**，这是常态）**互相被算进去** →
    采纳率失真、方法论改版的效果被污染。

    修法：报告落自己的 scene；聚合按 ``report.scene`` 归因
    （版本行有效性仍看软删 —— 撤回的方法论版本照旧不参与统计）。
    """
    headers, case_resume, user_id = _consultant_with_case(test_client, "scenemix")
    case_call = _create_case(test_client, headers, "度量测试案件-同号版本-沟通场景")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_SCENE_MIX), (CALL_SCENE, VERSION_SCENE_MIX)]))

    report_resume = asyncio_run(_seed_report(case_resume, user_id, VERSION_SCENE_MIX, scene=DIAGNOSIS_SCENE))
    finding_resume = asyncio_run(_seed_findings(case_resume, report_resume, DIM_A, 1, user_id))
    asyncio_run(
        _seed_feedback(user_id, finding_resume[0], DECISION_REJECTED, case_id=case_resume, rubric_dim=DIM_A)
    )

    report_call = asyncio_run(_seed_report(case_call, user_id, VERSION_SCENE_MIX, scene=CALL_SCENE))
    finding_call = asyncio_run(_seed_findings(case_call, report_call, "coverage", 1, user_id))
    asyncio_run(_seed_feedback(user_id, finding_call[0], DECISION_ADOPTED, case_id=case_call, rubric_dim="coverage"))

    # 只看 resume 场景 → 只数得到简历那一条
    resume_data = _get_adoption(test_client, auth_headers, params={"scene": DIAGNOSIS_SCENE})
    resume_group = _scene_version_group(resume_data, DIAGNOSIS_SCENE, VERSION_SCENE_MIX)
    assert resume_group is not None, f"resume 场景的版本分组缺失: {resume_data['by_version']}"
    assert resume_group["total"] == 1, f"resume 场景不得计入 call 场景的漏洞（版本号撞车）: {resume_group}"
    assert resume_group["rejected"] == 1, f"resume 场景的计数应是自己那一条: {resume_group}"

    # 只看 call 场景 → 只数得到沟通那一条
    call_data = _get_adoption(test_client, auth_headers, params={"scene": CALL_SCENE})
    call_group = _scene_version_group(call_data, CALL_SCENE, VERSION_SCENE_MIX)
    assert call_group is not None, f"call 场景的版本分组缺失: {call_data['by_version']}"
    assert call_group["total"] == 1, f"call 场景不得计入 resume 场景的漏洞（版本号撞车）: {call_group}"
    assert call_group["adopted"] == 1, f"call 场景的计数应是自己那一条: {call_group}"

    # 不限场景 → 必须按 (场景, 版本) 分开，**不得合并成一行**
    all_data = _get_adoption(test_client, auth_headers)
    mixed = [row for row in all_data["by_version"] if int(row["rubric_version"]) == VERSION_SCENE_MIX]
    assert len(mixed) == 2, f"同号版本跨场景必须分成两组（不得合并）: {mixed}"
    assert _scene_version_group(all_data, DIAGNOSIS_SCENE, VERSION_SCENE_MIX) is not None, f"分组必须带 scene: {mixed}"
    assert _scene_version_group(all_data, CALL_SCENE, VERSION_SCENE_MIX) is not None, f"分组必须带 scene: {mixed}"


def test_unscoped_query_keeps_report_whose_rubric_version_row_is_soft_deleted(test_client, auth_headers) -> None:
    """``scene=None``（不限场景）**不查**方法论版本表：版本行被软删的报告**仍在**统计里。

    裁决（``metrics/service.py`` 口径第 3 条）：「不限场景」不需要场景归因，也就不查
    ``coach_rubric_version``。若连「不限场景」也查这张表，「版本号在库里查无此行」的
    历史报告会**静默消失** —— 那是「漏」，不是「不限」。
    """
    _headers, case_id, user_id = _consultant_with_case(test_client, "softdelrubric_unscoped")
    # 该版本号**只有一行**版本行、且已被软删除（即「版本号在库里查无此行」的情形）
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_SOFT_DELETED_RUBRIC_UNSCOPED)], is_deleted=True))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_SOFT_DELETED_RUBRIC_UNSCOPED))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 1, user_id))
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    unscoped_data = _get_adoption(test_client, auth_headers)
    resume_data = _get_adoption(test_client, auth_headers, params={"scene": DIAGNOSIS_SCENE})

    group = _version_group(unscoped_data, VERSION_SOFT_DELETED_RUBRIC_UNSCOPED)
    assert group is not None, (
        f"scene=None（不限场景）不得查方法论版本表：版本行被软删的报告必须仍在统计里: {unscoped_data['by_version']}"
    )
    assert group["total"] == 1, f"该报告在不限场景下必须照常计入一份: {group}"
    assert _version_group(resume_data, VERSION_SOFT_DELETED_RUBRIC_UNSCOPED) is None, (
        f"scene=resume 时软删除的版本行不得参与归因: {resume_data['by_version']}"
    )


# ============================================================
# 守护 7：维度归因
# ============================================================


def test_by_dimension_reports_rejection_rate(test_client) -> None:
    """按方法论维度分组的**拒绝率**；``rubric_dim`` 为空的不进 ``by_dimension``。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "dimension")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_DIMENSION)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_DIMENSION))
    dim_a_findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 2, user_id))
    dim_b_findings = asyncio_run(_seed_findings(case_id, report_id, DIM_B, 1, user_id))

    asyncio_run(_seed_feedback(user_id, dim_a_findings[0], DECISION_REJECTED, case_id=case_id, rubric_dim=DIM_A))
    asyncio_run(_seed_feedback(user_id, dim_a_findings[1], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))
    asyncio_run(_seed_feedback(user_id, dim_b_findings[0], DECISION_REJECTED, case_id=case_id, rubric_dim=DIM_B))
    # 维度为空的反馈：不进 by_dimension（不静默计入「未知维度」）
    asyncio_run(_seed_feedback(user_id, dim_b_findings[0] + 100000, DECISION_REJECTED, case_id=case_id, rubric_dim=None))

    data = _get_adoption(test_client, headers)

    dim_a = _dimension_group(data, DIM_A)
    dim_b = _dimension_group(data, DIM_B)
    assert dim_a is not None, f"维度 {DIM_A} 的分组缺失: {data['by_dimension']}"
    assert dim_b is not None, f"维度 {DIM_B} 的分组缺失: {data['by_dimension']}"
    assert (dim_a["total"], dim_a["rejected"]) == (2, 1), f"维度 {DIM_A} 的计数不对: {dim_a}"
    assert dim_a["rejection_rate"] == 0.5, f"拒绝率应等于 rejected/total: {dim_a}"
    assert (dim_b["total"], dim_b["rejected"]) == (1, 1), f"维度 {DIM_B} 的计数不对: {dim_b}"
    assert dim_b["rejection_rate"] == 1.0, f"拒绝率应等于 rejected/total: {dim_b}"
    assert {group["dimension_key"] for group in data["by_dimension"]} == {DIM_A, DIM_B}, (
        f"rubric_dim 为空的反馈不得进 by_dimension（不得出现「未知维度」分组）: {data['by_dimension']}"
    )


def test_by_dimension_deduplicates_same_finding_and_uses_latest_decision(test_client) -> None:
    """维度分组**同样**按「一条漏洞一条结论」去重：同一漏洞的多条反馈只计一份，结论取**最新一条**。

    口径第 1 条（裁决 Q）对 ``by_version`` 与 ``by_dimension`` **同等适用**：
    否则同一漏洞被反馈多次时，维度分组会把拒绝率算成「多条反馈的合计」，
    而采纳率只算一份 → 同一份数据里两个口径互相打架（拒绝率被悄悄算错）。
    """
    headers, case_id, user_id = _consultant_with_case(test_client, "dimension_dedup")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_DIMENSION_DEDUP)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_DIMENSION_DEDUP))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 1, user_id))

    base = datetime.now(UTC)
    # 同一条漏洞的两条反馈：先采纳 → 后不采纳（结论应是「不采纳」）
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A, created_time=base))
    asyncio_run(
        _seed_feedback(
            user_id,
            findings[0],
            DECISION_REJECTED,
            case_id=case_id,
            rubric_dim=DIM_A,
            created_time=base + timedelta(seconds=10),
        )
    )

    data = _get_adoption(test_client, headers)

    dim_a = _dimension_group(data, DIM_A)
    assert dim_a is not None, f"维度 {DIM_A} 的分组缺失: {data['by_dimension']}"
    assert dim_a["total"] == 1, f"同一漏洞的多条反馈在维度分组里只能计一份（去重后漏洞数应为 1）: {dim_a}"
    assert dim_a["rejected"] == 1, f"维度分组的拒绝数应取**最新一条**反馈的 decision（最新一条是「不采纳」）: {dim_a}"
    assert dim_a["rejection_rate"] == 1.0, f"拒绝率应等于 rejected/total: {dim_a}"


def test_rewritten_decisions_are_counted_separately(test_client) -> None:
    """「改写」既不是采纳也不是不采纳，必须单列（否则采纳率被悄悄抬高）。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "rewritten")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_DIMENSION)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_DIMENSION))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 2, user_id))
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_REWRITTEN, case_id=case_id, rubric_dim=DIM_A))
    asyncio_run(_seed_feedback(user_id, findings[1], DECISION_ADOPTED, case_id=case_id, rubric_dim=DIM_A))

    data = _get_adoption(test_client, headers)

    group = _version_group(data, VERSION_DIMENSION)
    assert group is not None
    assert group["total"] == 2, f"改写同样计入漏洞总数: {group}"
    assert group["rewritten"] == 1, f"改写数必须单列: {group}"
    assert group["adopted"] == 1, f"改写不得算成采纳: {group}"
    assert group["adoption_rate"] == 0.5, f"采纳率只算真正采纳的那部分: {group}"


# ============================================================
# 守护 8：软删除
# ============================================================


def test_soft_deleted_feedback_is_not_counted(test_client) -> None:
    """软删除的反馈不再是一次结论（否则删了就改不了历史口径）。"""
    headers, case_id, user_id = _consultant_with_case(test_client, "softdelfeedback")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_SOFT_DELETED_FEEDBACK)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_SOFT_DELETED_FEEDBACK))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 1, user_id))
    asyncio_run(
        _seed_feedback(
            user_id,
            findings[0],
            DECISION_ADOPTED,
            case_id=case_id,
            rubric_dim=DIM_A,
            is_deleted=True,
        )
    )

    data = _get_adoption(test_client, headers)

    group = _version_group(data, VERSION_SOFT_DELETED_FEEDBACK)
    assert group is None, f"软删除的反馈不得计入统计: {group}"
    assert data["sample_size"] == 0, f"软删除的反馈不得计入样本量: {data}"


# ============================================================
# 守护 9：端点挂载与权限串
# ============================================================


def test_endpoint_is_registered(test_client) -> None:
    """端点 ``GET /coach/metrics/adoption`` 真的挂上了（``app.openapi()`` 可查）。"""
    paths = test_client.app.openapi().get("paths", {})
    assert "/coach/metrics/adoption" in paths, f"端点未挂载: {sorted(paths)[:20]}"
    assert "get" in paths["/coach/metrics/adoption"], "端点必须支持 GET"


def test_endpoint_requires_feedback_query_permission(test_client) -> None:
    """权限串**复用** ``module_coach:feedback:query``：没有它就进不来（不新增权限串）。"""
    headers, _case_id, _user_id = _consultant_with_case(
        test_client,
        "nopermission",
        permissions=("module_coach:case:query",),
        with_case=False,
    )

    resp = test_client.get("/coach/metrics/adoption", headers=headers)

    assert resp.status_code != 200, f"无权限用户不得读到采纳率: {resp.status_code} {resp.text}"
    assert resp.status_code in (400, 403), f"无权限应返回 4xx: {resp.status_code} {resp.text}"
    assert "权限" in resp.text, f"错误文案应说明是权限问题: {resp.text}"


def test_response_payload_matches_declared_schema(test_client) -> None:
    """响应体必须符合声明的 schema（字段名写错 —— 如两个 rate 写反 —— 在这里现形）。"""
    from app.plugin.module_coach.metrics.schema import AdoptionMetrics

    headers, case_id, user_id = _consultant_with_case(test_client, "schema")
    asyncio_run(_seed_rubric_versions(user_id, [(DIAGNOSIS_SCENE, VERSION_SCHEMA)]))
    report_id = asyncio_run(_seed_report(case_id, user_id, VERSION_SCHEMA))
    findings = asyncio_run(_seed_findings(case_id, report_id, DIM_A, 1, user_id))
    asyncio_run(_seed_feedback(user_id, findings[0], DECISION_REJECTED, case_id=case_id, rubric_dim=DIM_A))

    resp = test_client.get("/coach/metrics/adoption", headers=headers)
    assert resp.status_code == 200, resp.text

    payload = AdoptionMetrics.model_validate(resp.json()["data"])
    assert payload.sample_size == 1
    assert payload.by_version and payload.by_version[0].adoption_rate == 0.0
    assert payload.by_dimension and payload.by_dimension[0].rejection_rate == 1.0
