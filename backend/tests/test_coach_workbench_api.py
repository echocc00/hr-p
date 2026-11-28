"""员工岗位工作台（workbench）的聚合接口 —— 集成测试。

四条承诺，每条一个用例：

1. **路由必须注册**（``test_workbench_routes_are_registered``）
   底座动态路由发现只扫文件名恰为 ``controller.py`` 的文件
   （``app/core/discover.py``）→ ``workbench_controller.py`` 自己不会被扫到 →
   端点必然 404。故这里在 openapi 上把「路由不存在」变成硬失败
   （绝不静默跳过 —— 跳过会让「路由没接上」伪装成「测试通过」）。

2. **聚合只含自己的案件**（``test_workbench_summary_only_contains_own_cases``）
   顾问 A 的工作台聚合里**不得出现**顾问 B 的任何 case_id（G8 + F7）：
   先算可见案件 id 集合、再用它过滤事件 / 轮次 / 候选 —— 不得先聚合再过滤。

3. **四类待办计数与造数一致**（``test_workbench_summary_counts_todos``）
   待诊断 / 待审核 / 待准备 / 待跟进。

4. **案件详情走案件维度闸门**（``test_workbench_case_detail_respects_case_visibility``）
   读别人的案件 → 4xx；读自己的案件 → 200。

**测试身份**：用**专用角色**（不复用 USER 角色）建「仅本人」数据范围的顾问账号 ——
避免改动其他用例共用的角色授权（与 ``test_coach_feedback_api.py`` 同款做法）。

**数据造法**：案件 / 轮次 / 诊断报告 / 漏洞 / 事件都**直插库**（不走 API）——
工作台是聚合视图，测试要精确控制「谁的案件、什么阶段、有什么下游数据」。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.event_model import CoachCaseEventModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.round_model import CoachCaseRoundModel
from app.plugin.module_coach.diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    not (os.getenv("RUN_INTEGRATION") == "1" and os.getenv("TEST_DB_TYPE", "sqlite").lower() == "postgres"),
    reason=(
        "需要真实 PostgreSQL：RUN_INTEGRATION=1 **且** TEST_DB_TYPE=postgres；"
        "且须先重建干净库（角色 fixture 建固定 code，脏库会撞 duplicate key）："
        'docker exec hrp-postgres psql -U hrp -d postgres -c "DROP DATABASE IF EXISTS hrp_test WITH (FORCE);" && '
        'docker exec hrp-postgres psql -U hrp -d postgres -c "CREATE DATABASE hrp_test;" && '
        "RUN_INTEGRATION=1 TEST_DB_TYPE=postgres TEST_DB_USER=hrp TEST_DB_PASSWORD=hrp_dev_pass "
        "TEST_DB_NAME=hrp_test uv run pytest -q tests/test_coach_workbench_api.py"
    ),
)

CONSULTANT_PASSWORD = "Coach123456"

# 工作台接口用的权限串：沿用既有的 module_coach:case:query（不新增权限串）。
WORKBENCH_PERMISSION = "module_coach:case:query"

# 案件阶段（与 coach_case.stage 注释一致）
STAGE_PENDING_SCREEN = 0
STAGE_PENDING_CONTACT = 1
STAGE_LOST = 5


# ============================================================
# 辅助
# ============================================================


def _with_db(fn):
    """在独立事件循环里跑一段数据库操作。

    **同步**入口（与 ``test_coach_case_events.py`` 同款）：``asyncio.run`` 不能在
    已经运行的事件循环里调用，故这些助手一律是普通函数，由用例直接调用。

    参数:
    - fn: 接收 ``AsyncSession`` 的协程函数。

    返回:
    - 协程函数的返回值。
    """

    async def _main():
        engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                return await fn(db)
        finally:
            await engine.dispose()

    return asyncio.run(_main())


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


def _make_consultant(tag: str) -> dict[str, int]:
    """建一个「仅本人」数据范围的顾问账号，并授予工作台所需权限串。

    用**专用角色**（不复用 USER 角色）：避免改动其他用例共用的角色授权。

    参数:
    - tag (str): 标识（用于角色编码与用户名后缀）。

    返回:
    - dict[str, int]: 顾问的用户 ID 与角色 ID。
    """

    async def _scenario(db: AsyncSession) -> dict[str, int]:
        role = RoleModel(code=f"IT_WB_{tag}", name=f"工作台测试顾问{tag}", data_scope=1, status=0)
        db.add(role)
        await db.flush()
        menus = (
            await db.execute(select(MenuModel).where(MenuModel.permission == WORKBENCH_PERMISSION))
        ).scalars().all()
        assert menus, f"权限串 {WORKBENCH_PERMISSION} 未注入（initialize.py 与 controller 必须逐字一致）"
        for menu in menus:
            db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
        username = f"it_wb_{tag}_{uuid.uuid4().hex[:8]}"
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(CONSULTANT_PASSWORD),
            name="工作台测试顾问",
            is_superuser=False,
            status=0,
        )
        db.add(user)
        await db.flush()
        db.add(UserRolesModel(user_id=user.id, role_id=role.id))
        await db.commit()
        return {"user_id": int(user.id), "role_id": int(role.id), "username": username}

    return _with_db(_scenario)


def _cleanup_consultants(*ids: dict[str, int]) -> None:
    """清理测试建的顾问账号（角色 / 角色授权 / 用户）。

    参数:
    - *ids (dict[str, int]): ``_make_consultant`` 的返回值。
    """

    async def _scenario(db: AsyncSession) -> None:
        user_ids = [i["user_id"] for i in ids]
        role_ids = [i["role_id"] for i in ids]
        if user_ids:
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id.in_(user_ids)))
            await db.execute(delete(UserModel).where(UserModel.id.in_(user_ids)))
        if role_ids:
            await db.execute(delete(RoleMenusModel).where(RoleMenusModel.role_id.in_(role_ids)))
            await db.execute(delete(RoleModel).where(RoleModel.id.in_(role_ids)))
        await db.commit()

    _with_db(_scenario)


async def _admin_id(db: AsyncSession) -> int:
    """取超管用户 ID（案件的 created_id 用它 —— 这样「可见」只可能来自 owner_id 维度）。

    参数:
    - db (AsyncSession): 数据库会话。

    返回:
    - int: 超管用户 ID。
    """
    return int((await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one())


def _make_case(owner_id: int, name: str, stage: int, *, updated_time: datetime | None = None) -> int:
    """建一个归属于某顾问的案件（created_id = 超管 → 可见性只可能来自 owner_id 维度）。

    参数:
    - owner_id (int): 归属顾问 ID。
    - name (str): 候选人姓名（唯一值，避免用例之间互相干扰）。
    - stage (int): 案件阶段。
    - updated_time (datetime | None): 显式指定「更新时间」（不给则用模型默认值）。
        工作台按「最近更新」排序，用例要造出确定的先后顺序 → 必须能显式指定。

    返回:
    - int: 案件 ID。
    """

    async def _scenario(db: AsyncSession) -> int:
        admin_id = await _admin_id(db)
        case = CoachCaseModel(name=name, stage=stage, created_id=admin_id, owner_id=owner_id)
        if updated_time is not None:
            case.updated_time = updated_time
        db.add(case)
        await db.flush()
        await db.commit()
        return int(case.id)

    return _with_db(_scenario)


def _make_downstream(case_id: int, *, report: bool, finding: bool, rounds: tuple[int, ...]) -> None:
    """给案件造下游数据（诊断报告 / 未审漏洞 / 各状态的沟通轮次）。

    参数:
    - case_id (int): 案件 ID。
    - report (bool): 是否造一条诊断报告。
    - finding (bool): 是否造一条**未审**漏洞（adopt_state=0）。
    - rounds (tuple[int, ...]): 轮次状态集合（0 准备中 / 1 沟通中 …）。
    """
    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        report_id = None
        if report:
            row = CoachDiagnosisReportModel(
                case_id=case_id,
                resume_id=1,
                rubric_version=1,
                rubric_checksum=f"checksum-{tag}",
                model_name="test-model",
                findings_json="[]",
                overall_score=60.0,
            )
            db.add(row)
            await db.flush()
            report_id = int(row.id)
        if finding:
            db.add(
                CoachDiagnosisFindingModel(
                    case_id=case_id,
                    report_id=report_id or 1,
                    dimension_key="impact_quantification",
                    severity=2,
                    evidence="负责支付系统开发",
                    suggestion="补充系统规模",
                    before_text="负责支付系统开发",
                    after_text="负责支付系统开发，日均百万笔交易",
                    source_ref="测试出处",
                    adopt_state=0,
                )
            )
        for index, status in enumerate(rounds, start=1):
            db.add(
                CoachCaseRoundModel(
                    case_id=case_id,
                    round_no=index,
                    status=status,
                    goal=f"第 {index} 轮目标",
                )
            )
        await db.commit()

    _with_db(_scenario)


def _make_event(case_id: int, event_type: str) -> None:
    """给案件造一条事件（最近事件流用）。

    参数:
    - case_id (int): 案件 ID。
    - event_type (str): 事件类型。
    """

    async def _scenario(db: AsyncSession) -> None:
        db.add(
            CoachCaseEventModel(
                case_id=case_id,
                event_type=event_type,
                payload=None,
                occurred_at=datetime.now(UTC),
            )
        )
        await db.commit()

    _with_db(_scenario)


def _cleanup_cases(*case_ids: int) -> None:
    """清理测试造的案件及其下游数据。

    参数:
    - *case_ids (int): 案件 ID。
    """
    if not case_ids:
        return

    async def _scenario(db: AsyncSession) -> None:
        await db.execute(delete(CoachCaseEventModel).where(CoachCaseEventModel.case_id.in_(list(case_ids))))
        await db.execute(delete(CoachCaseRoundModel).where(CoachCaseRoundModel.case_id.in_(list(case_ids))))
        await db.execute(delete(CoachDiagnosisFindingModel).where(CoachDiagnosisFindingModel.case_id.in_(list(case_ids))))
        await db.execute(delete(CoachDiagnosisReportModel).where(CoachDiagnosisReportModel.case_id.in_(list(case_ids))))
        await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id.in_(list(case_ids))))
        await db.commit()

    _with_db(_scenario)


# ============================================================
# 用例
# ============================================================


def test_workbench_routes_are_registered(test_client) -> None:
    """工作台的两个端点必须真的注册（否则前端点开就是 404）。

    底座动态路由发现只扫文件名恰为 ``controller.py`` 的文件 → ``workbench_controller.py``
    自己不会被扫到，必须由 ``case/controller.py`` import 进来。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    paths = test_client.get("/openapi.json").json()["paths"]
    assert "/coach/workbench/summary" in paths, f"路由未注册：/coach/workbench/summary（已注册的 coach 路由：{sorted(p for p in paths if '/coach' in p)}）"
    assert "/coach/workbench/case/{case_id}" in paths, f"路由未注册：/coach/workbench/case/{{case_id}}（已注册的 coach 路由：{sorted(p for p in paths if '/coach' in p)}）"


def test_workbench_summary_only_contains_own_cases(test_client) -> None:
    """顾问 A 的工作台聚合不得出现顾问 B 的任何 case_id（G8 + F7）。

    **断言面覆盖聚合的每一个出口**（事件流 / 阶段分布 / **四类待办计数**）——
    只守事件流与阶段分布、不守待办计数，就是「覆盖不对称」：
    下一次把待办统计的可见性条件改坏（= 先聚合再过滤），CI 照样全绿，
    而顾问 A 的工作台上会直接出现顾问 B 的待办数字（跨顾问计数泄露）。

    参数:
    - test_client: 应用 TestClient。
    """
    tag = uuid.uuid4().hex[:8]
    consultant_a = _make_consultant(f"a{tag}")
    consultant_b = _make_consultant(f"b{tag}")
    case_a = _make_case(consultant_a["user_id"], f"工作台-A-{tag}", STAGE_PENDING_SCREEN)
    case_b = _make_case(consultant_b["user_id"], f"工作台-B-{tag}", STAGE_PENDING_CONTACT)
    try:
        # 顾问 A 的案件：无诊断报告（→ 待诊断 1）+ 一个准备中轮次（→ 待准备 1）
        _make_downstream(case_a, report=False, finding=False, rounds=(0,))
        # 顾问 B 的案件：**故意**带上全部三类下游数据 ——
        # 一条未审漏洞（→ 待审核）+ 一个准备中轮次（→ 待准备）+ 一个沟通中轮次（→ 待跟进）。
        # 可见性一旦失效，这三项都会跑到顾问 A 的计数里 → 断言立刻红。
        _make_downstream(case_b, report=True, finding=True, rounds=(0, 1))
        _make_event(case_a, "test.workbench.a")
        _make_event(case_b, "test.workbench.b")

        headers = _login(test_client, consultant_a["username"], CONSULTANT_PASSWORD)
        resp = test_client.get("/coach/workbench/summary", headers=headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]

        # 最近事件流：只可能出现顾问 A 的案件
        event_case_ids = {e["case_id"] for e in data["recent_events"]}
        assert case_b not in event_case_ids, f"可见性失效：顾问 A 读到了顾问 B 的案件事件（{event_case_ids}）"
        assert case_a in event_case_ids, "顾问 A 自己的案件事件应出现在最近事件流里"

        # 阶段分布：只统计顾问 A 看得见的案件
        total_by_stage = sum(int(v) for v in data["by_stage"].values())
        assert total_by_stage == 1, f"阶段分布应只含顾问 A 的 1 个案件，实际 {total_by_stage}"
        assert int(data["by_stage"][str(STAGE_PENDING_SCREEN)]) == 1
        assert int(data["by_stage"][str(STAGE_PENDING_CONTACT)]) == 0, "顾问 B 的案件不得计入阶段分布"

        # ④ 四类待办计数：**只含顾问 A 自己的案件**
        # （顾问 B 的案件带着未审漏洞 / 准备中轮次 / 沟通中轮次 —— 任何一条漏进来都算泄露）
        todo = data["todo"]
        assert int(todo["diagnose"]) == 1, f"待诊断应只算顾问 A 自己的无报告案件，实际 {todo['diagnose']}"
        assert int(todo["review"]) == 0, f"顾问 B 的未审漏洞不得计入顾问 A 的待审核，实际 {todo['review']}"
        assert int(todo["prep"]) == 1, f"待准备应只算顾问 A 自己的准备中轮次，实际 {todo['prep']}"
        assert int(todo["followup"]) == 0, f"顾问 B 的沟通中轮次不得计入顾问 A 的待跟进，实际 {todo['followup']}"

        # 案件摘要带出「已沟通轮次数」（顾问要一眼看出这个人聊了几轮）
        brief = next(item for item in data["cases"] if item["id"] == case_a)
        assert int(brief["round_count"]) == 1, f"顾问 A 的案件有 1 轮沟通，实际 {brief['round_count']}"
    finally:
        _cleanup_cases(case_a, case_b)
        _cleanup_consultants(consultant_a, consultant_b)


def test_workbench_summary_counts_todos(test_client) -> None:
    """四类待办计数与造数一致（待诊断 / 待审核 / 待准备 / 待跟进）。

    参数:
    - test_client: 应用 TestClient。
    """
    tag = uuid.uuid4().hex[:8]
    consultant = _make_consultant(f"t{tag}")
    case_no_report = _make_case(consultant["user_id"], f"工作台-待诊断-{tag}", STAGE_PENDING_SCREEN)
    case_full = _make_case(consultant["user_id"], f"工作台-全齐-{tag}", STAGE_PENDING_CONTACT)
    try:
        # 案件一：无诊断报告 → 待诊断 1
        _make_downstream(case_no_report, report=False, finding=False, rounds=())
        # 案件二：有报告 + 未审漏洞 + 准备中轮次 + 沟通中轮次 → 待审核 / 待准备 / 待跟进 各 1
        _make_downstream(case_full, report=True, finding=True, rounds=(0, 1))

        headers = _login(test_client, consultant["username"], CONSULTANT_PASSWORD)
        resp = test_client.get("/coach/workbench/summary", headers=headers)
        assert resp.status_code == 200, resp.text
        todo = resp.json()["data"]["todo"]

        assert int(todo["diagnose"]) == 1, f"待诊断应为 1（案件一），实际 {todo['diagnose']}"
        assert int(todo["review"]) == 1, f"待审核应为 1（案件二的未审漏洞），实际 {todo['review']}"
        assert int(todo["prep"]) == 1, f"待准备应为 1（案件二的准备中轮次），实际 {todo['prep']}"
        assert int(todo["followup"]) == 1, f"待跟进应为 1（案件二的沟通中轮次），实际 {todo['followup']}"
    finally:
        _cleanup_cases(case_no_report, case_full)
        _cleanup_consultants(consultant)


def test_workbench_todo_exposes_case_ids_for_drilldown(test_client) -> None:
    """四类待办同时给出**案件 id 列表**（供前端点待办卡直达对应档案）。

    **为什么要 id 列表**：计数只说「有 3 件待诊断」，顾问得点进去才知道是哪 3 件。
    id 列表由后端给出 —— 前端不该自己猜「哪几个案件算待诊断」（那是后端口径）。

    参数:
    - test_client: 应用 TestClient。
    """
    tag = uuid.uuid4().hex[:8]
    consultant = _make_consultant(f"i{tag}")
    case_no_report = _make_case(consultant["user_id"], f"工作台-下钻-待诊断-{tag}", STAGE_PENDING_SCREEN)
    case_full = _make_case(consultant["user_id"], f"工作台-下钻-全齐-{tag}", STAGE_PENDING_CONTACT)
    try:
        _make_downstream(case_no_report, report=False, finding=False, rounds=())
        _make_downstream(case_full, report=True, finding=True, rounds=(0, 1))

        headers = _login(test_client, consultant["username"], CONSULTANT_PASSWORD)
        resp = test_client.get("/coach/workbench/summary", headers=headers)
        assert resp.status_code == 200, resp.text
        todo = resp.json()["data"]["todo"]

        case_ids = todo.get("case_ids")
        assert isinstance(case_ids, dict), f"待办应带 case_ids，实际 {type(case_ids)}"
        assert list(case_ids.get("diagnose", [])) == [case_no_report], f"待诊断 id 集合不对：{case_ids.get('diagnose')}"
        assert list(case_ids.get("review", [])) == [case_full], f"待审核 id 集合不对：{case_ids.get('review')}"
        assert list(case_ids.get("prep", [])) == [case_full], f"待准备 id 集合不对：{case_ids.get('prep')}"
        assert list(case_ids.get("followup", [])) == [case_full], f"待跟进 id 集合不对：{case_ids.get('followup')}"
        # id 列表长度必须与计数一致（否则前端按 id 下钻会漏）
        assert len(case_ids.get("diagnose", [])) == int(todo["diagnose"])
    finally:
        _cleanup_cases(case_no_report, case_full)
        _cleanup_consultants(consultant)


def test_workbench_case_detail_respects_case_visibility(test_client) -> None:
    """案件详情走案件维度闸门：读别人的案件 4xx，读自己的 200。

    参数:
    - test_client: 应用 TestClient。
    """
    tag = uuid.uuid4().hex[:8]
    consultant_a = _make_consultant(f"d{tag}")
    consultant_b = _make_consultant(f"e{tag}")
    case_a = _make_case(consultant_a["user_id"], f"工作台-详情A-{tag}", STAGE_PENDING_SCREEN)
    case_b = _make_case(consultant_b["user_id"], f"工作台-详情B-{tag}", STAGE_PENDING_SCREEN)
    try:
        headers = _login(test_client, consultant_a["username"], CONSULTANT_PASSWORD)

        own = test_client.get(f"/coach/workbench/case/{case_a}", headers=headers)
        assert own.status_code == 200, own.text
        assert int(own.json()["data"]["case"]["id"]) == case_a

        other = test_client.get(f"/coach/workbench/case/{case_b}", headers=headers)
        assert 400 <= other.status_code < 500, f"读别人的案件必须 4xx，实际 {other.status_code}：{other.text}"
    finally:
        _cleanup_cases(case_a, case_b)
        _cleanup_consultants(consultant_a, consultant_b)


def test_workbench_case_list_shows_most_recently_touched_cases(test_client) -> None:
    """工作台的「我的案件」必须**按最近更新倒序** —— 截断到 20 条时不能只留下最早的。

    **要守住的真实后果**：工作台只列 20 条（``WORKBENCH_CASE_LIMIT``），
    而查询原先没有 ``ORDER BY`` → 数据库按插入序返回 → 顾问看到的是**最早的 20 个案件**。
    于是「刚聊完两轮、刚判定面试成功」的案件永远不在工作台表格里，
    可阶段分布饼图统计的却是全部可见案件 —— 表格与饼图自相矛盾，
    「谁现在什么状态、已经聊了几轮」这件事在工作台上直接断了。

    参数:
    - test_client: 应用 TestClient。
    """
    tag = uuid.uuid4().hex[:8]
    consultant = _make_consultant(f"o{tag}")
    base = datetime(2026, 1, 1, tzinfo=UTC)
    case_ids: list[int] = []
    try:
        # 造 21 个案件（超过工作台 20 条上限），updated_time 依次递增
        # → 最后造的那个是「最近动的」，它必须出现在工作台第一行。
        for index in range(21):
            case_ids.append(
                _make_case(
                    consultant["user_id"],
                    f"工作台-排序-{index}-{tag}",
                    STAGE_PENDING_CONTACT,
                    updated_time=base + timedelta(minutes=index),
                )
            )
        newest_id = case_ids[-1]
        oldest_id = case_ids[0]
        _make_downstream(newest_id, report=False, finding=False, rounds=(0, 1))

        headers = _login(test_client, consultant["username"], CONSULTANT_PASSWORD)
        resp = test_client.get("/coach/workbench/summary", headers=headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]

        cases = data["cases"]
        assert len(cases) == 20, f"工作台仍应只列 20 条，实际 {len(cases)}"
        assert int(data["total_cases"]) == 21, f"可见案件总数应为 21，实际 {data['total_cases']}"

        brief = next((item for item in cases if int(item["id"]) == newest_id), None)
        assert brief is not None, "最近更新的案件不在工作台列表里 —— 表格只显示了最早的 20 个"
        assert int(brief["round_count"]) == 2, f"最近更新的案件应有 2 轮沟通，实际 {brief['round_count']}"

        # 排序口径钉死：**最近更新的排第一**，被截掉的是最久没动的那条
        assert int(cases[0]["id"]) == newest_id, f"最近更新的案件应排第一，实际首行是 {cases[0]['id']}"
        listed = {int(item["id"]) for item in cases}
        assert oldest_id not in listed, "最久没动的案件应被截掉 —— 截断掉的必须是最旧的那批"
    finally:
        _cleanup_cases(*case_ids)
        _cleanup_consultants(consultant)
