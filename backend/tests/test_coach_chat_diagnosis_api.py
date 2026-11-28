"""聊天记录诊断（call 场景）—— 集成测试。

守护十一条：

1. **端点已注册**：``POST /coach/diagnosis/chat`` 不是 404
   （底座动态路由发现只扫文件名恰为 ``controller.py`` 的文件）；
2. **报告归属**：报告 ``scene='call'``、``resume_id`` 为空、``round_id`` 指向被诊断的轮次；
3. **按 call 方法论判**：漏洞维度必须落在 call 方法论里；
   模型自创维度 → 502（上游产出不符合约定）；
4. **幂等**：同案件 + 同轮次 + 同方法论版本重复诊断 → 同一份报告、模型只被调一次；
5. **案件维度可见性**：顾问 B 诊断顾问 A 的案件 → 4xx，且**不留下任何行**；
6. **轮次归属**：给了别的案件的轮次 → 4xx；
7. **没有沟通记录 → 4xx**（可读中文，不是 500）；
8. **留痕**：时间轴多一条 ``diagnosis.completed``，载荷只有系统派生事实
   （``report_id`` / ``rubric_version`` / ``scene`` / ``round_id``）—— 聊天原文绝不进事件；
9. **维度名同源**：漏洞的 ``dimension_name`` 取 **call 方法论那一版**的中文名
   （不是 resume 方法论的，也不是回落成 key）；
10. **提示词带上了真实原文**：该轮沟通的原话进了提示词（运行时随机标记串 → 真端到端断言）；
11. **反馈归因同场景**：call 场景的漏洞「不采纳」→ 候选落在 **call** 场景（不落 resume）。

**原文不入 Git（G10）**：沟通内容与证据都是**运行时随机**串（``uuid4``），
仓库里不可能预先存在 → 「提示词里带上了原话」这条断言是真的端到端断言。

**场景同源是本用例的主线**：两个场景的方法论版本号会重号（resume v1 与 call v1
**都存在**是常态）→ 任何「按版本号反查方法论」的地方都会串味。

需要真实 PostgreSQL：``RUN_INTEGRATION=1 TEST_DB_TYPE=postgres``（且须先重建干净库）。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.event_model import CoachCaseEventModel
from app.plugin.module_coach.diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from app.plugin.module_coach.feedback.model import CoachRubricCandidateModel
from app.plugin.module_coach.resume.schema import ResumeStructure
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    not (os.getenv("RUN_INTEGRATION") == "1" and os.getenv("TEST_DB_TYPE", "sqlite").lower() == "postgres"),
    reason=(
        "需要真实 PostgreSQL：RUN_INTEGRATION=1 **且** TEST_DB_TYPE=postgres；"
        "且须先重建干净库（角色 fixture 建随机 code，脏库也撞不到 duplicate key）"
    ),
)

# call 场景方法论（rubric/call/v1.yaml）里的维度 key / 中文名 —— 模型只许用这些维度
CALL_DIMENSION_KEY = "coverage"
CALL_DIMENSION_NAME = "沟通覆盖度"
CALL_SECOND_DIMENSION_KEY = "concern_discovery"

# resume 场景的维度 key：它**不在** call 方法论里 → 模型返回它 = 自创维度（应 502）
RESUME_ONLY_DIMENSION_KEY = "impact_quantification"

# 事件类型字面量（与后端实现逐字一致；独立写死，避免「实现改了常量、用例跟着改」的同源漂移）
EVENT_DIAGNOSIS_COMPLETED = "diagnosis.completed"

# 权限串：必须与 initialize.py / controller 的声明逐字一致
CONSULTANT_PERMISSIONS: tuple[str, ...] = (
    "module_coach:case:query",
    "module_coach:case:detail",
    "module_coach:case:create",
    "module_coach:diagnosis:run",
    "module_coach:diagnosis:detail",
    "module_coach:diagnosis:patch",
)

CONSULTANT_PASSWORD = "CoachChat123456"

# 假模型名（模型名来自配置，代码不写死模型名）
TEST_MODEL_NAME = "coach-chat-test-model"


# ============================================================
# 辅助
# ============================================================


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


async def _make_consultant(tag: str) -> tuple[str, str]:
    """建一个「仅本人」数据范围的顾问账号，并授予 coach 权限串。

    用**专用角色**（不复用 USER 角色）：避免改动其他用例共用的角色授权。
    角色编码带随机后缀 → 脏库也不会撞 duplicate key。

    参数:
    - tag (str): 标识（用于角色编码与用户名后缀）。

    返回:
    - tuple[str, str]: (用户名, 口令)。
    """
    async with _db() as db:
        # 角色编码带随机后缀 → 脏库 / 反复重跑都不会撞 duplicate key
        role = RoleModel(
            code=f"IT_CHAT_{tag}_{uuid.uuid4().hex[:8]}",
            name=f"聊天诊断顾问{tag}",
            data_scope=1,
            status=0,
        )
        db.add(role)
        await db.flush()
        menus = (
            await db.execute(select(MenuModel).where(MenuModel.permission.in_(list(CONSULTANT_PERMISSIONS))))
        ).scalars().all()
        found = {menu.permission for menu in menus}
        assert found == set(CONSULTANT_PERMISSIONS), (
            f"coach 权限串未注入（initialize.py 与 controller 必须逐字一致）: {sorted(set(CONSULTANT_PERMISSIONS) - found)}"
        )
        for menu in menus:
            db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
        username = f"it_chat_{tag}_{uuid.uuid4().hex[:8]}"
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(CONSULTANT_PASSWORD),
            name="聊天诊断顾问",
            is_superuser=False,
            status=0,
        )
        db.add(user)
        await db.flush()
        db.add(UserRolesModel(user_id=user.id, role_id=role.id))
        await db.commit()
        return username, CONSULTANT_PASSWORD


def _publish_rubric(test_client, auth_headers, scene: str, file_path: str) -> int:
    """发布某个场景的方法论，返回版本号。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - scene (str): 场景（resume / call）。
    - file_path (str): 相对方法论根目录的文件路径。

    返回:
    - int: 方法论版本号。
    """
    published = test_client.post(
        "/coach/rubric/publish",
        json={"scene": scene, "file_path": file_path},
        headers=auth_headers,
    )
    assert published.status_code == 200, f"发布 {scene} 方法论失败: {published.text}"
    return int(published.json()["data"]["version"])


def _create_case(test_client, auth_headers, name: str) -> int:
    """建案件并返回 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - name (str): 案件名称。

    返回:
    - int: 案件 ID。
    """
    created = test_client.post("/coach/case/create", json={"name": name}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _create_round(test_client, auth_headers, case_id: int, goal: str | None = None) -> int:
    """建沟通轮次并返回 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。
    - goal (str | None): 本轮目标。

    返回:
    - int: 轮次 ID。
    """
    created = test_client.post(
        "/coach/case/rounds",
        json={"case_id": case_id, "goal": goal},
        headers=auth_headers,
    )
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _create_communication(
    test_client,
    auth_headers,
    case_id: int,
    round_id: int | None,
    payload: dict[str, Any],
) -> int:
    """录入一条沟通记录并返回 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。
    - round_id (int | None): 所属轮次 ID。
    - payload (dict[str, Any]): 沟通内容字段。

    返回:
    - int: 沟通记录 ID。
    """
    created = test_client.post(
        "/coach/case/communications",
        json={"case_id": case_id, "round_id": round_id, **payload},
        headers=auth_headers,
    )
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _install_fake_llm(
    monkeypatch: pytest.MonkeyPatch,
    *,
    findings: list[Any] | None = None,
) -> dict[str, Any]:
    """安装按 ``schema`` 分派的 LLM 假实现。

    **必须按 schema 分派**：patch 打在 ``LLMClient`` **类**上，
    简历抽取调用同样会被 patch 到 → 无条件返回同一个类型会让断言挂在无关地方。

    同时**捕获提示词**：守护「沟通原话真的进了提示词」这条契约。

    参数:
    - monkeypatch: pytest 补丁器。
    - findings: 诊断返回的漏洞清单；None 表示用默认清单（call 场景维度）。

    返回:
    - dict[str, Any]: 调用计数与捕获到的提示词列表。
    """
    from app.plugin.module_coach.diagnosis.schema import Finding, FindingList
    from app.plugin.module_coach.setting import coach_settings

    calls: dict[str, Any] = {"diagnose": 0, "prompts": []}
    monkeypatch.setattr(coach_settings, "LLM_MODEL", TEST_MODEL_NAME)
    monkeypatch.setattr(coach_settings, "LLM_MODEL_FAST", TEST_MODEL_NAME)
    default_findings = [
        Finding(
            dimension_key=CALL_DIMENSION_KEY,
            severity=2,
            evidence="mock evidence",
            suggestion="mock suggestion",
            before_text="mock evidence",
            after_text="mock evidence (mock)",
            source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
        )
    ]

    async def _fake_chat(self, system: str, user: str, schema: type, model_tier: str = "default"):
        if schema is ResumeStructure:
            return ResumeStructure(name="Zhang San", summary="s", experiences=[], education=[], skills=[], projects=[])
        calls["diagnose"] += 1
        calls["prompts"].append(user)
        batch = findings if findings is not None else default_findings
        return FindingList(findings=list(batch))

    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.LLMClient.chat_json", _fake_chat)
    return calls


async def _report_count(case_id: int | None = None) -> int:
    """数一数诊断报告有多少行（越权请求「不得留下任何行」的断言用）。

    参数:
    - case_id (int | None): 限定案件；None 表示全表。

    返回:
    - int: 行数。
    """
    async with _db() as db:
        sql = select(func.count()).select_from(CoachDiagnosisReportModel)
        if case_id is not None:
            sql = sql.where(CoachDiagnosisReportModel.case_id == case_id)
        return int((await db.execute(sql)).scalar() or 0)


async def _finding_count(report_id: int) -> int:
    """数一数某份报告下有多少条漏洞。

    参数:
    - report_id (int): 报告 ID。

    返回:
    - int: 行数。
    """
    async with _db() as db:
        sql = select(func.count()).select_from(CoachDiagnosisFindingModel).where(
            CoachDiagnosisFindingModel.report_id == report_id
        )
        return int((await db.execute(sql)).scalar() or 0)


async def _events(case_id: int) -> list[CoachCaseEventModel]:
    """取某案件的事件时间轴。

    参数:
    - case_id (int): 案件 ID。

    返回:
    - list[CoachCaseEventModel]: 事件列表（按 id 升序）。
    """
    async with _db() as db:
        rows = (
            await db.execute(
                select(CoachCaseEventModel)
                .where(CoachCaseEventModel.case_id == case_id)
                .order_by(CoachCaseEventModel.id)
            )
        ).scalars().all()
        return list(rows)


async def _candidates(dimension_key: str | None = None) -> list[CoachRubricCandidateModel]:
    """取方法论修订候选。

    参数:
    - dimension_key (str | None): 只取该维度的候选；None 表示全部。

    返回:
    - list[CoachRubricCandidateModel]: 候选列表。
    """
    async with _db() as db:
        sql = select(CoachRubricCandidateModel).order_by(CoachRubricCandidateModel.id)
        if dimension_key is not None:
            sql = sql.where(CoachRubricCandidateModel.dimension_key == dimension_key)
        rows = (await db.execute(sql)).scalars().all()
        return list(rows)


async def _purge_candidates(dimension_key: str) -> None:
    """清掉某个维度的待审候选（**残留清理**）。

    **为什么必须清**：候选是**全局方法论资产**（不套 data_scope），
    上一轮跑测试留下的候选会一直留在库里 —— 用例若只断言「call 场景有一条候选」，
    就会在**代码已经写错**（落到 resume 场景）的情况下**依然通过**（上一轮的残留替它兜了底）。
    断言必须是「这一维度的候选**只有一条**，且落在 call 场景」。

    参数:
    - dimension_key (str): 要清理的维度 key。
    """
    async with _db() as db:
        await db.execute(
            delete(CoachRubricCandidateModel).where(CoachRubricCandidateModel.dimension_key == dimension_key)
        )
        await db.commit()


def _marker() -> str:
    """生成一个运行时随机的标记串（保证仓库里不存在，用来做真断言）。"""
    return f"marker-chat-{uuid.uuid4().hex[:12]}"


# ============================================================
# 用例
# ============================================================


def test_chat_diagnosis_route_exists(test_client, auth_headers):
    """守护 1：端点已注册（底座动态路由发现只扫 controller.py）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    """
    resp = test_client.post("/coach/diagnosis/chat", json={"case_id": 1}, headers=auth_headers)
    assert resp.status_code != 404, "POST /coach/diagnosis/chat 未注册"


def test_chat_diagnosis_uses_call_rubric_and_binds_round(test_client, auth_headers, monkeypatch):
    """守护 2 / 3 / 9 / 10：报告落在 call 场景、绑住轮次、维度取 call 方法论、提示词带原话。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - monkeypatch: pytest 补丁器。
    """
    from app.plugin.module_coach.diagnosis.schema import Finding

    calls = _install_fake_llm(
        monkeypatch,
        findings=[
            Finding(
                dimension_key=CALL_DIMENSION_KEY,
                severity=3,
                evidence="mock evidence",
                suggestion="mock suggestion",
                before_text="mock evidence",
                after_text="mock evidence (mock)",
                source_ref="占位",
            ),
            Finding(
                dimension_key=CALL_SECOND_DIMENSION_KEY,
                severity=1,
                evidence="mock evidence 2",
                suggestion="mock suggestion 2",
                before_text="mock evidence 2",
                after_text="mock evidence 2 (mock)",
                source_ref="占位",
            ),
        ],
    )
    _publish_rubric(test_client, auth_headers, "call", "call/v1.yaml")

    username, password = asyncio.run(_make_consultant("main"))
    auth = _login(test_client, username, password)
    case_id = _create_case(test_client, auth, f"聊天诊断案件-{uuid.uuid4().hex[:8]}")
    round_id = _create_round(test_client, auth, case_id, goal="核实项目深度")
    marker = _marker()
    _create_communication(
        test_client,
        auth,
        case_id,
        round_id,
        {"discussed": f"候选人说 {marker}", "concerns": f"候选人担心 {marker}"},
    )

    resp = test_client.post(
        "/coach/diagnosis/chat",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]

    # 守护 2：报告归属
    assert data["scene"] == "call", data
    assert data["resume_id"] is None, data
    assert data["round_id"] == round_id, data

    # 守护 3：维度必须落在 call 方法论里
    assert {item["dimension_key"] for item in data["findings"]} == {
        CALL_DIMENSION_KEY,
        CALL_SECOND_DIMENSION_KEY,
    }, data

    # 守护 9：维度名取 call 方法论那一版的中文名（不是 resume 的，也不是回落成 key）
    names = {item["dimension_key"]: item["dimension_name"] for item in data["findings"]}
    assert names[CALL_DIMENSION_KEY] == CALL_DIMENSION_NAME, names
    assert names[CALL_SECOND_DIMENSION_KEY] == "顾虑挖掘", names

    # 守护 10：该轮沟通的原话真的进了提示词
    assert calls["prompts"], "没有调用模型"
    assert marker in calls["prompts"][0], "沟通原话没有进提示词"


def test_chat_diagnosis_rejects_dimension_outside_call_rubric(test_client, auth_headers, monkeypatch):
    """守护 3：模型返回 call 方法论之外的维度 → 502（上游产出不符合约定）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - monkeypatch: pytest 补丁器。
    """
    from app.plugin.module_coach.diagnosis.schema import Finding

    _install_fake_llm(
        monkeypatch,
        findings=[
            Finding(
                dimension_key=RESUME_ONLY_DIMENSION_KEY,
                severity=2,
                evidence="mock evidence",
                suggestion="mock suggestion",
                before_text="mock evidence",
                after_text="mock evidence (mock)",
                source_ref="占位",
            )
        ],
    )
    _publish_rubric(test_client, auth_headers, "call", "call/v1.yaml")

    username, password = asyncio.run(_make_consultant("dim"))
    auth = _login(test_client, username, password)
    case_id = _create_case(test_client, auth, f"自创维度案件-{uuid.uuid4().hex[:8]}")
    round_id = _create_round(test_client, auth, case_id)
    _create_communication(test_client, auth, case_id, round_id, {"discussed": _marker()})

    resp = test_client.post(
        "/coach/diagnosis/chat",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth,
    )
    assert resp.status_code == 502, resp.text


def test_chat_diagnosis_is_idempotent(test_client, auth_headers, monkeypatch):
    """守护 4：同案件 + 同轮次 + 同方法论版本重复诊断 → 同一份报告、模型只调一次。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - monkeypatch: pytest 补丁器。
    """
    calls = _install_fake_llm(monkeypatch)
    _publish_rubric(test_client, auth_headers, "call", "call/v1.yaml")

    username, password = asyncio.run(_make_consultant("idem"))
    auth = _login(test_client, username, password)
    case_id = _create_case(test_client, auth, f"幂等案件-{uuid.uuid4().hex[:8]}")
    round_id = _create_round(test_client, auth, case_id)
    _create_communication(test_client, auth, case_id, round_id, {"discussed": _marker()})

    first = test_client.post("/coach/diagnosis/chat", json={"case_id": case_id, "round_id": round_id}, headers=auth)
    second = test_client.post("/coach/diagnosis/chat", json={"case_id": case_id, "round_id": round_id}, headers=auth)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["data"]["id"] == second.json()["data"]["id"], "重复诊断应命中同一份报告"
    assert calls["diagnose"] == 1, f"重复诊断不应重复调用模型（实际 {calls['diagnose']} 次）"


def test_chat_diagnosis_rejects_other_consultants_case(test_client, auth_headers, monkeypatch):
    """守护 5：顾问 B 诊断顾问 A 的案件 → 4xx，且不留下任何行。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - monkeypatch: pytest 补丁器。
    """
    _install_fake_llm(monkeypatch)
    _publish_rubric(test_client, auth_headers, "call", "call/v1.yaml")

    owner_name, owner_password = asyncio.run(_make_consultant("owner"))
    owner_auth = _login(test_client, owner_name, owner_password)
    case_id = _create_case(test_client, owner_auth, f"属主案件-{uuid.uuid4().hex[:8]}")
    round_id = _create_round(test_client, owner_auth, case_id)
    _create_communication(test_client, owner_auth, case_id, round_id, {"discussed": _marker()})

    other_name, other_password = asyncio.run(_make_consultant("other"))
    other_auth = _login(test_client, other_name, other_password)

    before = asyncio.run(_report_count(case_id=case_id))
    resp = test_client.post(
        "/coach/diagnosis/chat",
        json={"case_id": case_id, "round_id": round_id},
        headers=other_auth,
    )
    assert 400 <= resp.status_code < 500, resp.text
    after = asyncio.run(_report_count(case_id=case_id))
    assert after == before, "越权诊断不得留下任何行"


def test_chat_diagnosis_rejects_round_of_another_case(test_client, auth_headers, monkeypatch):
    """守护 6：给了别的案件的轮次 → 4xx。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - monkeypatch: pytest 补丁器。
    """
    _install_fake_llm(monkeypatch)
    _publish_rubric(test_client, auth_headers, "call", "call/v1.yaml")

    username, password = asyncio.run(_make_consultant("crossround"))
    auth = _login(test_client, username, password)
    case_a = _create_case(test_client, auth, f"轮次归属A-{uuid.uuid4().hex[:8]}")
    case_b = _create_case(test_client, auth, f"轮次归属B-{uuid.uuid4().hex[:8]}")
    round_a = _create_round(test_client, auth, case_a)
    _create_communication(test_client, auth, case_b, None, {"discussed": _marker()})

    resp = test_client.post(
        "/coach/diagnosis/chat",
        json={"case_id": case_b, "round_id": round_a},
        headers=auth,
    )
    assert 400 <= resp.status_code < 500, resp.text


def test_chat_diagnosis_without_communication_is_client_error(test_client, auth_headers, monkeypatch):
    """守护 7：没有沟通记录 → 4xx（可读中文，不是 500）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - monkeypatch: pytest 补丁器。
    """
    _install_fake_llm(monkeypatch)
    _publish_rubric(test_client, auth_headers, "call", "call/v1.yaml")

    username, password = asyncio.run(_make_consultant("nocomm"))
    auth = _login(test_client, username, password)
    case_id = _create_case(test_client, auth, f"无沟通案件-{uuid.uuid4().hex[:8]}")
    round_id = _create_round(test_client, auth, case_id)

    resp = test_client.post(
        "/coach/diagnosis/chat",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth,
    )
    assert 400 <= resp.status_code < 500, resp.text
    assert "沟通" in resp.text, f"错误信息应指出缺沟通记录: {resp.text}"


def test_chat_diagnosis_records_event_without_chat_content(test_client, auth_headers, monkeypatch):
    """守护 8：留痕一条 diagnosis.completed，载荷只有系统派生事实（不含聊天原文）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - monkeypatch: pytest 补丁器。
    """
    _install_fake_llm(monkeypatch)
    _publish_rubric(test_client, auth_headers, "call", "call/v1.yaml")

    username, password = asyncio.run(_make_consultant("event"))
    auth = _login(test_client, username, password)
    case_id = _create_case(test_client, auth, f"事件案件-{uuid.uuid4().hex[:8]}")
    round_id = _create_round(test_client, auth, case_id)
    marker = _marker()
    _create_communication(test_client, auth, case_id, round_id, {"discussed": f"候选人说 {marker}"})

    resp = test_client.post(
        "/coach/diagnosis/chat",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth,
    )
    assert resp.status_code == 200, resp.text
    report_id = int(resp.json()["data"]["id"])

    events = asyncio.run(_events(case_id))
    diagnosis_events = [item for item in events if item.event_type == EVENT_DIAGNOSIS_COMPLETED]
    assert len(diagnosis_events) == 1, [item.event_type for item in events]
    payload = diagnosis_events[0].payload or {}
    assert payload.get("report_id") == report_id, payload
    assert payload.get("scene") == "call", payload
    assert payload.get("round_id") == round_id, payload
    assert "rubric_version" in payload, payload
    # 聊天原文绝不进事件
    assert marker not in str(payload), payload


def test_rejecting_call_finding_creates_candidate_in_call_scene(test_client, auth_headers, monkeypatch):
    """守护 11：call 场景漏洞「不采纳」→ 候选落在 call 场景（不落 resume）。

    **断言的是「这一维度只有一条候选，且它在 call 场景」** ——
    不是「call 场景有一条候选」（那样上一轮测试留下的残留会替错误的实现兜底）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。
    - monkeypatch: pytest 补丁器。
    """
    _install_fake_llm(monkeypatch)
    _publish_rubric(test_client, auth_headers, "call", "call/v1.yaml")
    # 残留清理：候选是全局资产，上一轮留下的候选必须先清掉
    asyncio.run(_purge_candidates(CALL_DIMENSION_KEY))

    username, password = asyncio.run(_make_consultant("feedback"))
    auth = _login(test_client, username, password)
    case_id = _create_case(test_client, auth, f"反馈案件-{uuid.uuid4().hex[:8]}")
    round_id = _create_round(test_client, auth, case_id)
    _create_communication(test_client, auth, case_id, round_id, {"discussed": _marker()})

    resp = test_client.post(
        "/coach/diagnosis/chat",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth,
    )
    assert resp.status_code == 200, resp.text
    finding_id = int(resp.json()["data"]["findings"][0]["id"])

    patched = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": "这条判据不适用"},
        headers=auth,
    )
    assert patched.status_code == 200, patched.text

    candidates = asyncio.run(_candidates(CALL_DIMENSION_KEY))
    assert len(candidates) == 1, [
        (item.scene, item.dimension_key) for item in candidates
    ]
    assert candidates[0].scene == "call", f"候选应归到 call 场景，实际 {candidates[0].scene}"
