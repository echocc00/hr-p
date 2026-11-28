"""面试结果判定（AI 判定 + 顾问确认）—— 集成测试。

守护十二条：

1. **端点已注册**：``POST /coach/verdict/judge`` 与 ``POST /coach/verdict/confirm``
   都不是 404（底座动态路由发现只扫文件名恰为 ``controller.py`` 的文件）；
2. **AI 判定不落库**（N2 + U1）：跑完 judge，轮次小结 / 事件 / 案件阶段**一律不变** ——
   AI 只能给建议，判定结论必须等人确认；
3. **判定的取值域**：``success`` / ``unsuccess`` / ``uncertain``；模型返回别的 → 502；
4. **判定用的是 call 场景方法论**（判沟通记录就该用沟通那一套标准）；
5. **提示词带上了该轮沟通的原话**（运行时随机标记串 → 真端到端断言）；
6. **顾问确认才落库**：confirm 后轮次小结写入判定结论、轮次状态转「已复盘」；
7. **确认「面试成功」→ 阶段流转到「已面试(3)」**（且要求当前阶段是「辅导中(2)」——
   不许跳过中间阶段）；
8. **确认「未成功 / 待定」→ 不流转阶段**（不是成功就不许动阶段）；
9. **留痕**：时间轴多一条 ``case.verdict_confirmed``，载荷只有系统派生事实
   （``round_id`` / ``verdict``）—— 聊天原文与顾问理由都不进事件；
10. **案件维度可见性**：顾问 B 确认顾问 A 的案件 → 4xx，且**不留下任何痕迹**；
11. **轮次归属**：给了别的案件的轮次 → 4xx；
12. **确认必须填理由**：空理由 → 4xx（理由是治理记录，不是装饰）。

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
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.event_model import CoachCaseEventModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.round_model import CoachCaseRoundModel
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    not (os.getenv("RUN_INTEGRATION") == "1" and os.getenv("TEST_DB_TYPE", "sqlite").lower() == "postgres"),
    reason=(
        "需要真实 PostgreSQL：RUN_INTEGRATION=1 **且** TEST_DB_TYPE=postgres；"
        "且须先重建干净库（角色 fixture 建随机 code，脏库也撞不到 duplicate key）"
    ),
)

# 事件类型字面量（与后端实现逐字一致；独立写死，避免同源漂移）
EVENT_VERDICT_CONFIRMED = "case.verdict_confirmed"

# 判定取值域（与后端 schema 的常量逐字一致）
VERDICT_SUCCESS = "success"
VERDICT_UNSUCCESS = "unsuccess"
VERDICT_UNCERTAIN = "uncertain"

# 阶段取值（与 case/stage.py 逐字一致）
STAGE_TODO_CONTACT = 1
STAGE_COACHING = 2
STAGE_INTERVIEWED = 3

# 轮次状态（与 case/round_schema.py 逐字一致）
ROUND_STATUS_REVIEWED = 2

# call 场景方法论里的维度 key / 中文名
CALL_DIMENSION_KEY = "coverage"
CALL_DIMENSION_NAME = "沟通覆盖度"

CONSULTANT_PERMISSIONS: tuple[str, ...] = (
    "module_coach:case:query",
    "module_coach:case:detail",
    "module_coach:case:create",
    "module_coach:case:patch",
    "module_coach:diagnosis:run",
    "module_coach:diagnosis:detail",
    "module_coach:diagnosis:patch",
)

CONSULTANT_PASSWORD = "CoachVerdict123456"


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
    """登录并返回认证头。"""
    resp = test_client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, f"{username} 登录失败: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


async def _make_consultant(tag: str) -> tuple[str, str]:
    """建一个「仅本人」数据范围的顾问账号，并授予 coach 权限串。"""
    async with _db() as db:
        role = RoleModel(
            code=f"IT_VERDICT_{tag}_{uuid.uuid4().hex[:8]}",
            name=f"判定顾问{tag}",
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
        username = f"it_verdict_{tag}_{uuid.uuid4().hex[:8]}"
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(CONSULTANT_PASSWORD),
            name="判定顾问",
            is_superuser=False,
            status=0,
        )
        db.add(user)
        await db.flush()
        db.add(UserRolesModel(user_id=user.id, role_id=role.id))
        await db.commit()
        return username, CONSULTANT_PASSWORD


def _publish_call_rubric(test_client, auth_headers) -> int:
    """发布 call 场景方法论，返回版本号。"""
    published = test_client.post(
        "/coach/rubric/publish",
        json={"scene": "call", "file_path": "call/v1.yaml"},
        headers=auth_headers,
    )
    assert published.status_code == 200, f"发布 call 方法论失败: {published.text}"
    return int(published.json()["data"]["version"])


def _create_case(test_client, auth_headers, name: str) -> int:
    """建案件并返回 ID。"""
    created = test_client.post("/coach/case/create", json={"name": name}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _set_stage(test_client, auth_headers, case_id: int, stage: int) -> None:
    """把案件推进到指定阶段。"""
    resp = test_client.patch(f"/coach/case/stage/{case_id}", json={"stage": stage}, headers=auth_headers)
    assert resp.status_code == 200, resp.text


def _create_round(test_client, auth_headers, case_id: int) -> int:
    """建沟通轮次并返回 ID。"""
    created = test_client.post("/coach/case/rounds", json={"case_id": case_id}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _create_communication(test_client, auth_headers, case_id: int, round_id: int, discussed: str) -> int:
    """录入一条沟通记录并返回 ID。"""
    created = test_client.post(
        "/coach/case/communications",
        json={"case_id": case_id, "round_id": round_id, "discussed": discussed},
        headers=auth_headers,
    )
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _install_fake_llm(
    monkeypatch: pytest.MonkeyPatch,
    *,
    verdict: str = VERDICT_SUCCESS,
    reason: str = "候选人给出了可验证的行为信号",
    evidence: str = "mock evidence",
) -> dict[str, Any]:
    """安装按 ``schema`` 分派的 LLM 假实现，并捕获提示词。

    参数:
    - monkeypatch: pytest 补丁器。
    - verdict: 模型返回的判定取值（用于制造非法取值的用例）。
    - reason: 模型返回的理由。
    - evidence: 模型返回的证据。

    返回:
    - dict[str, Any]: 调用计数与捕获到的提示词列表。
    """
    from app.plugin.module_coach.setting import coach_settings
    from app.plugin.module_coach.verdict.schema import VerdictLLMOut

    calls: dict[str, Any] = {"judge": 0, "prompts": []}
    monkeypatch.setattr(coach_settings, "LLM_MODEL", "coach-verdict-test-model")
    monkeypatch.setattr(coach_settings, "LLM_MODEL_FAST", "coach-verdict-test-model")

    async def _fake_chat(self, system: str, user: str, schema: type, model_tier: str = "default"):
        calls["judge"] += 1
        calls["prompts"].append(user)
        if schema is VerdictLLMOut:
            return VerdictLLMOut.model_validate(
                {"verdict": verdict, "reason": reason, "evidence": evidence}
            )
        raise AssertionError(f"出现未预期的 LLM schema：{schema}")

    monkeypatch.setattr("app.plugin.module_coach.verdict.service.LLMClient.chat_json", _fake_chat)
    return calls


async def _case_stage(case_id: int) -> int:
    """取案件当前阶段。"""
    async with _db() as db:
        row = await db.get(CoachCaseModel, case_id)
        assert row is not None
        return int(row.stage)


async def _round_row(round_id: int) -> CoachCaseRoundModel:
    """取轮次行。"""
    async with _db() as db:
        row = await db.get(CoachCaseRoundModel, round_id)
        assert row is not None
        return row


async def _events(case_id: int) -> list[CoachCaseEventModel]:
    """取案件事件时间轴。"""
    async with _db() as db:
        rows = (
            await db.execute(
                select(CoachCaseEventModel)
                .where(CoachCaseEventModel.case_id == case_id)
                .order_by(CoachCaseEventModel.id)
            )
        ).scalars().all()
        return list(rows)


async def _event_count(event_type: str, case_id: int) -> int:
    """数某案件某类型的事件条数。"""
    async with _db() as db:
        sql = select(func.count()).select_from(CoachCaseEventModel).where(
            CoachCaseEventModel.case_id == case_id,
            CoachCaseEventModel.event_type == event_type,
        )
        return int((await db.execute(sql)).scalar() or 0)


def _marker() -> str:
    """生成运行时随机的标记串。"""
    return f"marker-verdict-{uuid.uuid4().hex[:12]}"


def _prepare_case(test_client, auth_headers, name: str) -> tuple[int, int, str]:
    """建案 → 推进到「辅导中」→ 建一轮并录一条沟通。

    返回:
    - tuple[int, int, str]: (案件 ID, 轮次 ID, 沟通原话标记串)。
    """
    case_id = _create_case(test_client, auth_headers, name)
    _set_stage(test_client, auth_headers, case_id, STAGE_TODO_CONTACT)
    _set_stage(test_client, auth_headers, case_id, STAGE_COACHING)
    round_id = _create_round(test_client, auth_headers, case_id)
    marker = _marker()
    _create_communication(test_client, auth_headers, case_id, round_id, f"候选人说 {marker}")
    return case_id, round_id, marker


# ============================================================
# 用例
# ============================================================


def test_verdict_routes_exist(test_client, auth_headers):
    """守护 1：两个端点都已注册。"""
    for path, payload in (
        ("/coach/verdict/judge", {"case_id": 1}),
        ("/coach/verdict/confirm", {"case_id": 1, "verdict": VERDICT_SUCCESS, "reason": "x"}),
    ):
        resp = test_client.post(path, json=payload, headers=auth_headers)
        assert resp.status_code != 404, f"{path} 未注册"


def test_judge_does_not_persist_anything(test_client, auth_headers, monkeypatch):
    """守护 2：AI 判定**不落库**（N2 + U1）—— 小结 / 事件 / 阶段一律不变。"""
    _install_fake_llm(monkeypatch)
    _publish_call_rubric(test_client, auth_headers)
    username, password = asyncio.run(_make_consultant("judge"))
    auth = _login(test_client, username, password)
    case_id, round_id, _marker_text = _prepare_case(test_client, auth, f"判定不落库-{uuid.uuid4().hex[:8]}")

    events_before = len(asyncio.run(_events(case_id)))
    resp = test_client.post(
        "/coach/verdict/judge",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth,
    )
    assert resp.status_code == 200, resp.text

    assert asyncio.run(_case_stage(case_id)) == STAGE_COACHING, "AI 判定不得改阶段"
    row = asyncio.run(_round_row(round_id))
    assert not row.summary, "AI 判定不得写轮次小结"
    assert len(asyncio.run(_events(case_id))) == events_before, "AI 判定不得写事件"


def test_judge_returns_verdict_from_call_methodology(test_client, auth_headers, monkeypatch):
    """守护 3 / 4 / 5：取值合法、按 call 方法论判、提示词带上了沟通原话。"""
    calls = _install_fake_llm(monkeypatch)
    _publish_call_rubric(test_client, auth_headers)
    username, password = asyncio.run(_make_consultant("judge2"))
    auth = _login(test_client, username, password)
    case_id, round_id, marker_text = _prepare_case(test_client, auth, f"判定内容-{uuid.uuid4().hex[:8]}")

    resp = test_client.post(
        "/coach/verdict/judge",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["verdict"] in (VERDICT_SUCCESS, VERDICT_UNSUCCESS, VERDICT_UNCERTAIN), data
    assert data["round_id"] == round_id, data
    assert data["scene"] == "call", data

    prompt = calls["prompts"][0]
    assert marker_text in prompt, "提示词必须带上该轮沟通的原话"
    assert CALL_DIMENSION_KEY in prompt, "判定必须按 call 场景的方法论维度"
    assert CALL_DIMENSION_NAME in prompt, "判定必须带上 call 方法论的维度名"


def test_judge_rejects_verdict_outside_the_value_set(test_client, auth_headers, monkeypatch):
    """守护 3：模型返回取值域之外的判定 → 502（上游产出不符合约定）。"""
    _install_fake_llm(monkeypatch, verdict="maybe")
    _publish_call_rubric(test_client, auth_headers)
    username, password = asyncio.run(_make_consultant("judge3"))
    auth = _login(test_client, username, password)
    case_id, round_id, _marker_text = _prepare_case(test_client, auth, f"判定非法-{uuid.uuid4().hex[:8]}")

    resp = test_client.post(
        "/coach/verdict/judge",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth,
    )
    assert resp.status_code == 502, resp.text


def test_confirm_records_verdict_and_moves_to_interviewed(test_client, auth_headers, monkeypatch):
    """守护 6 / 7 / 9：确认「面试成功」→ 小结落库 + 轮次已复盘 + 阶段到「已面试」+ 留痕。"""
    _install_fake_llm(monkeypatch)
    _publish_call_rubric(test_client, auth_headers)
    username, password = asyncio.run(_make_consultant("confirm"))
    auth = _login(test_client, username, password)
    case_id, round_id, _marker_text = _prepare_case(test_client, auth, f"确认成功-{uuid.uuid4().hex[:8]}")

    resp = test_client.post(
        "/coach/verdict/confirm",
        json={
            "case_id": case_id,
            "round_id": round_id,
            "verdict": VERDICT_SUCCESS,
            "reason": "候选人已给出可验证的行为信号，顾问确认面试通过",
        },
        headers=auth,
    )
    assert resp.status_code == 200, resp.text

    row = asyncio.run(_round_row(round_id))
    assert row.summary, "确认后必须写入轮次小结"
    assert "面试成功" in row.summary, row.summary
    assert int(row.status) == ROUND_STATUS_REVIEWED, row.summary

    assert asyncio.run(_case_stage(case_id)) == STAGE_INTERVIEWED, "确认面试成功后阶段必须到「已面试」"
    assert asyncio.run(_event_count(EVENT_VERDICT_CONFIRMED, case_id)) == 1, "确认必须留痕"


def test_confirm_event_payload_carries_no_original_text(test_client, auth_headers, monkeypatch):
    """守护 9：事件载荷只有系统派生事实（round_id / verdict），不含原文与理由。"""
    _install_fake_llm(monkeypatch)
    _publish_call_rubric(test_client, auth_headers)
    username, password = asyncio.run(_make_consultant("payload"))
    auth = _login(test_client, username, password)
    case_id, round_id, marker_text = _prepare_case(test_client, auth, f"确认载荷-{uuid.uuid4().hex[:8]}")

    reason = f"顾问理由-{uuid.uuid4().hex[:12]}"
    resp = test_client.post(
        "/coach/verdict/confirm",
        json={"case_id": case_id, "round_id": round_id, "verdict": VERDICT_SUCCESS, "reason": reason},
        headers=auth,
    )
    assert resp.status_code == 200, resp.text

    events = [item for item in asyncio.run(_events(case_id)) if item.event_type == EVENT_VERDICT_CONFIRMED]
    assert len(events) == 1, events
    payload = events[0].payload or {}
    assert payload.get("round_id") == round_id, payload
    assert payload.get("verdict") == VERDICT_SUCCESS, payload
    assert marker_text not in str(payload), "聊天原文绝不进事件"
    assert reason not in str(payload), "顾问理由不进事件（它进轮次小结）"


def test_confirm_non_success_does_not_move_stage(test_client, auth_headers, monkeypatch):
    """守护 8：确认「未成功 / 待定」→ 阶段不动（不是成功就不许动阶段）。"""
    _install_fake_llm(monkeypatch, verdict=VERDICT_UNSUCCESS)
    _publish_call_rubric(test_client, auth_headers)
    username, password = asyncio.run(_make_consultant("unsuccess"))
    auth = _login(test_client, username, password)
    case_id, round_id, _marker_text = _prepare_case(test_client, auth, f"确认未成功-{uuid.uuid4().hex[:8]}")

    resp = test_client.post(
        "/coach/verdict/confirm",
        json={"case_id": case_id, "round_id": round_id, "verdict": VERDICT_UNSUCCESS, "reason": "证据不足"},
        headers=auth,
    )
    assert resp.status_code == 200, resp.text
    assert asyncio.run(_case_stage(case_id)) == STAGE_COACHING, "未成功的确认不得改阶段"
    row = asyncio.run(_round_row(round_id))
    assert row.summary, "未成功的确认也要留小结"


def test_confirm_requires_reason(test_client, auth_headers, monkeypatch):
    """守护 12：确认必须填理由（空理由 → 4xx）。"""
    _install_fake_llm(monkeypatch)
    _publish_call_rubric(test_client, auth_headers)
    username, password = asyncio.run(_make_consultant("reason"))
    auth = _login(test_client, username, password)
    case_id, round_id, _marker_text = _prepare_case(test_client, auth, f"确认无理由-{uuid.uuid4().hex[:8]}")

    resp = test_client.post(
        "/coach/verdict/confirm",
        json={"case_id": case_id, "round_id": round_id, "verdict": VERDICT_SUCCESS, "reason": "  "},
        headers=auth,
    )
    assert 400 <= resp.status_code < 500, resp.text
    assert asyncio.run(_case_stage(case_id)) == STAGE_COACHING, "被拒的确认不得改阶段"


def test_confirm_rejects_other_consultants_case(test_client, auth_headers, monkeypatch):
    """守护 10：顾问 B 确认顾问 A 的案件 → 4xx，且不留任何痕迹。"""
    _install_fake_llm(monkeypatch)
    _publish_call_rubric(test_client, auth_headers)
    owner_name, owner_password = asyncio.run(_make_consultant("owner"))
    owner_auth = _login(test_client, owner_name, owner_password)
    case_id, round_id, _marker_text = _prepare_case(test_client, owner_auth, f"判定属主-{uuid.uuid4().hex[:8]}")

    other_name, other_password = asyncio.run(_make_consultant("other"))
    other_auth = _login(test_client, other_name, other_password)
    events_before = len(asyncio.run(_events(case_id)))

    resp = test_client.post(
        "/coach/verdict/confirm",
        json={"case_id": case_id, "round_id": round_id, "verdict": VERDICT_SUCCESS, "reason": "越权确认"},
        headers=other_auth,
    )
    assert 400 <= resp.status_code < 500, resp.text
    assert asyncio.run(_case_stage(case_id)) == STAGE_COACHING, "越权确认不得改阶段"
    assert len(asyncio.run(_events(case_id))) == events_before, "越权确认不得留下事件"
    row = asyncio.run(_round_row(round_id))
    assert not row.summary, "越权确认不得写轮次小结"


def test_confirm_rejects_round_from_another_case(test_client, auth_headers, monkeypatch):
    """守护 11：给了别的案件的轮次 → 4xx。"""
    _install_fake_llm(monkeypatch)
    _publish_call_rubric(test_client, auth_headers)
    username, password = asyncio.run(_make_consultant("crossround"))
    auth = _login(test_client, username, password)
    case_a, round_a, _m = _prepare_case(test_client, auth, f"轮次A-{uuid.uuid4().hex[:8]}")
    case_b, round_b, _m2 = _prepare_case(test_client, auth, f"轮次B-{uuid.uuid4().hex[:8]}")

    resp = test_client.post(
        "/coach/verdict/confirm",
        json={"case_id": case_b, "round_id": round_a, "verdict": VERDICT_SUCCESS, "reason": "串味"},
        headers=auth,
    )
    assert 400 <= resp.status_code < 500, resp.text
    assert asyncio.run(_case_stage(case_b)) == STAGE_COACHING, "被拒的确认不得改阶段"
    assert round_a != round_b
