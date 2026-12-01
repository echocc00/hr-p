"""沟通前准备（call-prep）—— 集成测试。

守护九件事：

1. **输入完整性**：提纲里必须出现**上一轮**（``round_id`` 最大那轮）沟通的顾虑与
   **未审**漏洞的证据；更早一轮的顾虑、已被「不采纳」的漏洞**不得**出现；
2. **无诊断报告 → 4xx**（可读中文错误，不是 500）；
3. **留痕**：时间轴多一条 ``callprep.generated``，载荷**只有** ``round_id`` 与
   ``rubric_version`` —— 提纲正文绝不进事件（与「沟通原文不进事件」同一条纪律）；
4. **开轮次**：``round_id`` 为空时自动建一轮；重复生成会开出 ``round_no`` 递增的新一轮；
5. **案件维度可见性**：顾问 B 给顾问 A 的案件生成提纲 → 4xx，且**不留下任何行**；
6. **轮次归属**：给了别的案件的轮次 / 不存在的轮次 → 4xx；
7. **不许编造**：没有上轮沟通 / 没有未处理漏洞 / 没有 JD 时，提示词里显式写明
   「暂无上轮沟通」等 —— 而不是让模型自己编；
8. **AI 不得自创维度**：模型回了方法论之外的维度 → 502（上游产出不符合约定）；
9. **路由注册必须响亮**：底座动态路由发现只扫文件名恰为 ``controller.py`` 的文件。

**原文不入 Git（G10）**：用例里的沟通内容与漏洞证据都是**运行时随机**串（``uuid4``），
仓库里不可能预先存在 —— 断言「提纲回显的正是进了提示词的那几条」因此是真的端到端断言，
而不是把期望值写死进用例。

需要真实 PostgreSQL：``RUN_INTEGRATION=1 TEST_DB_TYPE=postgres``（且先重建干净库）。
"""

from __future__ import annotations

import asyncio
import json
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
from app.plugin.module_coach.callprep.model import CoachCallPrepModel
from app.plugin.module_coach.callprep.schema import CallPrepOut
from app.plugin.module_coach.diagnosis.model import CoachDiagnosisFindingModel
from app.plugin.module_coach.diagnosis.schema import Finding, FindingList
from app.plugin.module_coach.resume.model import CoachResumeModel
from app.plugin.module_coach.resume.schema import ResumeStructure
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    not (os.getenv("RUN_INTEGRATION") == "1" and os.getenv("TEST_DB_TYPE", "sqlite").lower() == "postgres"),
    reason=(
        "需要真实 PostgreSQL：RUN_INTEGRATION=1 **且** TEST_DB_TYPE=postgres；"
        "且须先重建干净库（角色 fixture 建随机 code，脏库也撞不到 duplicate key）："
        'docker exec hrp-postgres psql -U hrp -d postgres -c "DROP DATABASE IF EXISTS hrp_test WITH (FORCE);" && '
        'docker exec hrp-postgres psql -U hrp -d postgres -c "CREATE DATABASE hrp_test;" && '
        "RUN_INTEGRATION=1 TEST_DB_TYPE=postgres TEST_DB_USER=hrp TEST_DB_PASSWORD=hrp_dev_pass "
        "TEST_DB_NAME=hrp_test .venv/bin/python -m pytest -q tests/test_coach_callprep_api.py"
    ),
)

# 事件类型字面量（与后端实现逐字一致；这里独立写死，避免「实现改了常量、
# 用例跟着一起改」的同源漂移 —— 那会让守护失效）
EVENT_CALLPREP_GENERATED = "callprep.generated"

# 方法论（resume 场景）里的维度 key —— 模型只许用这些维度
DIMENSION_OPEN = "impact_quantification"
DIMENSION_REJECTED = "narrative_consistency"

# 方法论（call 场景）里的维度 key / 中文名 —— 聊天诊断与它的提纲只许用这些维度
CALL_DIMENSION_KEY = "coverage"
CALL_DIMENSION_NAME = "沟通覆盖度"

# 聊天诊断提示词里「沟通记录」材料块的标题（**独立写死**，与 diagnosis/prompt.py
# 逐字一致；不用生产代码的常量，避免「实现改了标题、用例跟着改」的同源漂移）
CHAT_PROMPT_MARKER = "沟通记录（聊天记录）："

# 审核状态取值（与后端 coach_diagnosis_finding.adopt_state 逐字一致）
ADOPT_STATE_UNREVIEWED = 0
ADOPT_STATE_ADOPTED = 1
ADOPT_STATE_REJECTED = 2

# 提示词里**材料块**的标题（与 callprep/prompt.py 的渲染逐字一致；独立写死，
# 避免「实现改了标题、用例跟着改」的同源漂移 —— 那会让守护失效）
PROMPT_HEADER_JD = "岗位 JD："
PROMPT_HEADER_FINDINGS = "未处理的诊断漏洞（adopt_state=未审）："
PROMPT_HEADER_COMMUNICATIONS = "上一轮沟通记录："

# 「材料缺失」的约定文案（独立写死，同上）
PROMPT_NO_JD = "暂无岗位JD"
PROMPT_NO_FINDINGS = "暂无未处理漏洞"
PROMPT_NO_COMMUNICATIONS = "暂无上轮沟通"

# 案件可见性闸门（case/scope.py::ensure_case_visible）的**自有文案**：
# 「案件不存在或无权查看」+ 动作名。本服务传的动作名是「无法生成沟通提纲」，
# 与沟通服务那道闸门（「无法查看该案件的沟通记录」）区分得开。
GATE_NO_VISIBILITY = "无权查看"
GATE_ACTION_CALL_PREP = "无法生成沟通提纲"

# 顾问账号需要的权限串（诊断 + 案件读写；call-prep 复用 ``module_coach:case:create``）
CONSULTANT_PERMISSIONS: tuple[str, ...] = (
    "module_coach:case:query",
    "module_coach:case:detail",
    "module_coach:case:create",
    "module_coach:diagnosis:run",
    "module_coach:diagnosis:detail",
    "module_coach:diagnosis:patch",
)

CONSULTANT_PASSWORD = "CoachPrep123456"


# ============================================================
# 辅助
# ============================================================


class Markers:
    """本次用例的**运行时随机**标记串。

    **全是不可读的随机串，不含任何可读原文**：沟通内容 / 简历证据 / JD 原文
    都是**用户自由文本**，按 G10 只入库、只经接口读出，**不落任何仓库文件** ——
    连用例里的「模板」都不该有（否则「原文不入 Git」只剩一半）。
    语义由**变量名**承担：``concern_latest`` = 最新一轮的顾虑，
    ``concern_older`` = 更早一轮的顾虑，``finding_open`` = 未审漏洞的证据，
    ``finding_rejected`` = 已结案漏洞的证据，``round_summary`` = 某一轮的**复盘小结**。

    随机后缀还保证「标记串本身在仓库里不存在」→ 用例里「提纲回显的正是进了提示词
    的那几条」因此是真断言，而不是把期望值写死进用例。
    """

    def __init__(self) -> None:
        """生成一组互不相同的标记串。"""
        token = uuid.uuid4().hex[:12]
        self.jd: str = f"marker-jd-{token}"
        self.concern_latest: str = f"marker-concern-latest-{token}"
        self.concern_older: str = f"marker-concern-older-{token}"
        self.finding_open: str = f"marker-finding-open-{token}"
        self.finding_rejected: str = f"marker-finding-rejected-{token}"
        self.round_summary: str = f"marker-round-summary-{token}"

    def all(self) -> tuple[str, ...]:
        """返回全部标记串。"""
        return (
            self.jd,
            self.concern_latest,
            self.concern_older,
            self.finding_open,
            self.finding_rejected,
            self.round_summary,
        )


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


def _run(coro):
    """在同步测试里跑协程（与应用的事件循环隔离，避免跨循环复用连接池）。

    参数:
    - coro: 待执行的协程。

    返回:
    - 协程的返回值。
    """
    return asyncio.run(coro)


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
        role = RoleModel(code=f"IT_PREP_{tag}", name=f"沟通提纲顾问{tag}", data_scope=1, status=0)
        db.add(role)
        await db.flush()
        menus = (await db.execute(select(MenuModel).where(MenuModel.permission.in_(list(CONSULTANT_PERMISSIONS))))).scalars().all()
        found = {menu.permission for menu in menus}
        assert found == set(CONSULTANT_PERMISSIONS), f"coach 权限串未注入（initialize.py 与 controller 必须逐字一致）: {sorted(set(CONSULTANT_PERMISSIONS) - found)}"
        for menu in menus:
            db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
        username = f"it_prep_{tag}_{uuid.uuid4().hex[:8]}"
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(CONSULTANT_PASSWORD),
            name="沟通提纲顾问",
            is_superuser=False,
            status=0,
        )
        db.add(user)
        await db.flush()
        db.add(UserRolesModel(user_id=user.id, role_id=role.id))
        await db.commit()
        return username, CONSULTANT_PASSWORD


async def _admin_id() -> int:
    """取超管用户 ID。"""
    async with _db() as db:
        row = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        return int(row)


async def _insert_resume(case_id: int, raw_text: str, created_id: int) -> int:
    """直接落一条已解析的简历（绕开 PDF 上传，专注本用例要守的东西）。

    参数:
    - case_id (int): 所属案件 ID。
    - raw_text (str): 简历原文。
    - created_id (int): 写入者 ID。

    返回:
    - int: 简历 ID。
    """
    async with _db() as db:
        resume = CoachResumeModel(
            case_id=case_id,
            file_name="cv.pdf",
            storage_path=f"coach/{uuid.uuid4().hex}.pdf",
            file_size=len(raw_text),
            mime_type="application/pdf",
            raw_text=raw_text,
            status=1,
            created_id=created_id,
        )
        db.add(resume)
        await db.commit()
        return int(resume.id)


async def _call_prep_count(case_id: int | None = None) -> int:
    """数一数提纲表里有多少行（越权请求「不得留下任何行」的断言用）。

    参数:
    - case_id (int | None): 限定案件；None 表示全表。

    返回:
    - int: 行数。
    """
    async with _db() as db:
        sql = select(func.count()).select_from(CoachCallPrepModel)
        if case_id is not None:
            sql = sql.where(CoachCallPrepModel.case_id == case_id)
        return int((await db.execute(sql)).scalar() or 0)


async def _set_adopt_state(finding_id: int, adopt_state: int) -> None:
    """直接改漏洞的审核状态（**不走** PATCH 接口）。

    **为什么不用接口**：PATCH 的「不采纳」会顺带生成一条**全局**的「方法论修订候选」
    （诊断反馈闭环，G9 边界）—— 那会污染别的用例对候选表的全局断言。
    本用例要守的是「提纲按 ``adopt_state`` 取未处理漏洞」这条契约，不是反馈闭环；
    审核动作本身由 ``test_coach_feedback_api.py`` 守。

    参数:
    - finding_id (int): 漏洞记录 ID。
    - adopt_state (int): 审核状态（0 未审 / 1 采纳 / 2 不采纳 / 3 改写）。
    """
    async with _db() as db:
        row = await db.get(CoachDiagnosisFindingModel, finding_id)
        assert row is not None, f"漏洞不存在：{finding_id}"
        row.adopt_state = adopt_state
        await db.commit()


def _material_block(prompt: str, header: str) -> str:
    """取提示词里某个**材料块**的内容（标题之后、下一个空行之前）。

    **为什么必须按块取**：规则区里「暂无上轮沟通 / 暂无未处理漏洞 / 暂无岗位JD」
    这三个文案是**无条件**出现的（规则 #3 逐字写着「没有…就按「…」处理」）。
    在整条 prompt 里搜这几个字**恒真** → 断言成了同义反复，
    挡不住「材料区把缺失的输入编造成一段内容」的变异。

    参数:
    - prompt (str): 完整提示词。
    - header (str): 材料块标题（如「上一轮沟通记录：」）。

    返回:
    - str: 该材料块的内容（已去首尾空白）。
    """
    if header not in prompt:
        raise AssertionError(f"提示词里找不到材料块标题：{header!r}")
    start = prompt.rindex(header) + len(header)
    return prompt[start:].split("\n\n", 1)[0].strip()


def _api_path(test_client, path: str) -> str:
    """断言路由已注册并返回该路径。

    参数:
    - test_client: 应用 TestClient。
    - path (str): 期望存在的路由路径。

    返回:
    - str: 原样返回该路径。
    """
    paths = test_client.get("/openapi.json").json()["paths"]
    assert path in paths, f"路由未注册：{path}（已注册的 coach 路由：{sorted(p for p in paths if '/coach' in p)}）"
    return path


def _ensure_rubric_published(test_client, auth_headers) -> int:
    """确保 resume 场景有生效方法论，返回版本号。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。

    返回:
    - int: 方法论版本号。
    """
    published = test_client.post(
        "/coach/rubric/publish",
        json={"scene": "resume", "file_path": "resume/v1.yaml"},
        headers=auth_headers,
    )
    assert published.status_code == 200, f"发布方法论失败: {published.text}"
    current = test_client.get("/coach/rubric/current/resume", headers=auth_headers)
    assert current.status_code == 200, current.text
    return int(current.json()["data"]["version"])


def _ensure_call_rubric_published(test_client, auth_headers) -> int:
    """确保 call 场景有生效方法论，返回版本号。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。

    返回:
    - int: 方法论版本号。
    """
    published = test_client.post(
        "/coach/rubric/publish",
        json={"scene": "call", "file_path": "call/v1.yaml"},
        headers=auth_headers,
    )
    assert published.status_code == 200, f"发布 call 方法论失败: {published.text}"
    current = test_client.get("/coach/rubric/current/call", headers=auth_headers)
    assert current.status_code == 200, current.text
    return int(current.json()["data"]["version"])


def _create_case(test_client, auth_headers, name: str, jd_text: str | None = None) -> int:
    """建案并返回案件 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - name (str): 候选人姓名。
    - jd_text (str | None): 岗位 JD 原文。

    返回:
    - int: 案件 ID。
    """
    body: dict[str, Any] = {"name": name}
    if jd_text is not None:
        body["jd_text"] = jd_text
    created = test_client.post("/coach/case/create", json=body, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _create_round(test_client, auth_headers, case_id: int) -> int:
    """建一轮沟通，返回轮次 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。

    返回:
    - int: 轮次 ID。
    """
    resp = test_client.post("/coach/case/rounds", json={"case_id": case_id}, headers=auth_headers)
    assert resp.status_code in (200, 201), resp.text
    return int(resp.json()["data"]["id"])


def _create_communication(test_client, auth_headers, case_id: int, round_id: int, concerns: str) -> int:
    """录入一条沟通记录，返回沟通 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。
    - round_id (int): 所属轮次 ID。
    - concerns (str): 候选人顾虑（运行时随机串）。

    返回:
    - int: 沟通记录 ID。
    """
    resp = test_client.post(
        "/coach/case/communications",
        json={"case_id": case_id, "round_id": round_id, "concerns": concerns},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return int(resp.json()["data"]["id"])


def _set_round_summary(test_client, auth_headers, round_id: int, summary: str) -> None:
    """给某轮写**复盘小结**（轮次 ``summary``）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - round_id (int): 轮次 ID。
    - summary (str): 小结正文（运行时随机串）。
    """
    resp = test_client.patch(
        f"/coach/case/round/{round_id}",
        json={"status": 2, "summary": summary},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 204), resp.text


def _install_fake_llm(
    monkeypatch: pytest.MonkeyPatch,
    markers: Markers,
    *,
    dimension_key: str = DIMENSION_OPEN,
) -> list[str]:
    """安装按 ``schema`` 分派的 LLM 假实现，并记录每次收到的提示词。

    **必须按 schema 分派**：patch 打在 ``LLMClient`` **类**上，一次诊断会走两次
    ``chat_json``（``ResumeStructure`` 与 ``FindingList``），提纲那次是第三种 schema。

    **提纲的回声**：假实现把**提示词里出现过的标记串**原样带回产出 ——
    于是「提纲里有没有上轮顾虑 / 未审漏洞」变成**端到端**断言：
    服务层若没把某条材料送进提示词，回声里就不会有它。

    参数:
    - monkeypatch: pytest 补丁器。
    - markers: 本次用例的标记串。
    - dimension_key: 提纲产出里使用的维度 key（默认取方法论里真实存在的那个）。

    返回:
    - list[str]: 记录下来的提示词（按调用顺序）。
    """
    prompts: list[str] = []

    async def _fake_chat(self, system: str, user: str, schema: type, model_tier: str = "default"):
        prompts.append(user)
        if schema is ResumeStructure:
            return ResumeStructure(name="Zhang San", summary="backend engineer", experiences=[], education=[], skills=["Python"], projects=[])
        if schema is FindingList:
            return FindingList(
                findings=[
                    Finding(
                        dimension_key=DIMENSION_OPEN,
                        severity=2,
                        evidence=markers.finding_open,
                        suggestion="补上量化指标",
                        before_text=markers.finding_open,
                        after_text=f"{markers.finding_open}-rewritten",
                        source_ref="手册 §1",
                    ),
                    Finding(
                        dimension_key=DIMENSION_REJECTED,
                        severity=1,
                        evidence=markers.finding_rejected,
                        suggestion="改写职责描述",
                        before_text=markers.finding_rejected,
                        after_text=f"{markers.finding_rejected}-rewritten",
                        source_ref="手册 §2",
                    ),
                ]
            )
        assert schema is CallPrepOut, f"出现未预期的 LLM schema：{schema}"
        echo = "；".join(marker for marker in markers.all() if marker in user) or "【提示词里没有任何标记】"
        return CallPrepOut.model_validate(
            {
                "goals": [f"本次目标：确认候选人与岗位的匹配度（回声：{echo}）"],
                "must_ask": [
                    {
                        "question": "追问项目的量化结果",
                        "basis": f"依据：{echo}",
                        "dimension_key": dimension_key,
                    }
                ],
                "talking_points": [f"先复述上轮的顾虑：{echo}"],
                "risks": ["候选人可能仍在职"],
                "closings": ["确认下次沟通时间"],
            }
        )

    monkeypatch.setattr("app.plugin.module_coach.llm.client.LLMClient.chat_json", _fake_chat)
    return prompts


def _install_scene_aware_fake_llm(
    monkeypatch: pytest.MonkeyPatch,
    *,
    call_evidence: str,
    resume_evidence: str,
    call_dimension: str,
) -> list[str]:
    """安装一个**分得清两个场景**的 LLM 假实现，并记录每次收到的提示词。

    **为什么要另装一个**：简历诊断与聊天诊断**用的是同一个 schema**（``FindingList``），
    只按 schema 分派就分不出这次判的是简历还是聊天记录 →
    假实现必须**按提示词里的材料块**分派（简历提示词有「简历原文」，
    聊天提示词有「沟通记录（聊天记录）」）。

    参数:
    - monkeypatch: pytest 补丁器。
    - call_evidence: 聊天诊断返回的漏洞证据（运行时随机串）。
    - resume_evidence: 简历诊断返回的漏洞证据（运行时随机串）。
    - call_dimension: 提纲产出里使用的 **call 场景**维度 key。

    返回:
    - list[str]: 记录下来的提示词（按调用顺序）。
    """
    prompts: list[str] = []

    async def _fake_chat(self, system: str, user: str, schema: type, model_tier: str = "default"):
        prompts.append(user)
        if schema is ResumeStructure:
            return ResumeStructure(
                name="Zhang San", summary="backend engineer", experiences=[], education=[], skills=[], projects=[]
            )
        if schema is FindingList:
            if CHAT_PROMPT_MARKER in user:
                return FindingList(
                    findings=[
                        Finding(
                            dimension_key=call_dimension,
                            severity=2,
                            evidence=call_evidence,
                            suggestion="补充可验证的行为证据",
                            before_text=call_evidence,
                            after_text=f"{call_evidence}-rewritten",
                            source_ref="手册 §call",
                        )
                    ]
                )
            return FindingList(
                findings=[
                    Finding(
                        dimension_key=DIMENSION_OPEN,
                        severity=2,
                        evidence=resume_evidence,
                        suggestion="补上量化指标",
                        before_text=resume_evidence,
                        after_text=f"{resume_evidence}-rewritten",
                        source_ref="手册 §1",
                    )
                ]
            )
        assert schema is CallPrepOut, f"出现未预期的 LLM schema：{schema}"
        return CallPrepOut.model_validate(
            {
                "goals": ["本次目标：核实候选人的意向与顾虑"],
                "must_ask": [
                    {
                        "question": "追问这一项的证据",
                        "basis": f"依据：方法论维度 {call_dimension}",
                        "dimension_key": call_dimension,
                    }
                ],
                "talking_points": ["先复述候选人的原话"],
                "risks": ["候选人可能仍在职"],
                "closings": ["确认下次沟通时间"],
            }
        )

    monkeypatch.setattr("app.plugin.module_coach.llm.client.LLMClient.chat_json", _fake_chat)
    return prompts


def _diagnose(test_client, auth_headers, case_id: int, resume_id: int) -> dict[str, Any]:
    """跑一次诊断，返回报告数据（含逐条漏洞）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 案件 ID。
    - resume_id (int): 简历 ID。

    返回:
    - dict[str, Any]: 诊断报告数据。
    """
    resp = test_client.post("/coach/diagnosis/run", json={"case_id": case_id, "resume_id": resume_id}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    return dict(resp.json()["data"])


def _prepare_case_with_diagnosis(test_client, auth_headers, markers: Markers) -> tuple[int, dict[str, Any]]:
    """建案 + 落简历 + 跑诊断，返回 (案件 ID, 诊断报告数据)。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - markers: 标记串。

    返回:
    - tuple[int, dict[str, Any]]: (案件 ID, 诊断报告数据)。
    """
    _ensure_rubric_published(test_client, auth_headers)
    case_id = _create_case(test_client, auth_headers, f"提纲-{uuid.uuid4().hex[:8]}", jd_text=markers.jd)
    resume_id = _run(_insert_resume(case_id, "Zhang San backend engineer responsible for payment system", _run(_admin_id())))
    report = _diagnose(test_client, auth_headers, case_id, resume_id)
    return case_id, report


# ============================================================
# 用例
# ============================================================


def test_call_prep_uses_previous_communication_and_open_findings(test_client, auth_headers, monkeypatch) -> None:
    """提纲必须包含上轮沟通记录里的顾虑与未审的 finding（输入完整性）。

    「上一轮」= ``round_id`` **最大**那轮；「未处理」= ``adopt_state == 0``（未审）。
    更早一轮的顾虑、已被「不采纳」的漏洞**不得**进提纲。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    _api_path(test_client, "/coach/case/call-prep")
    markers = Markers()
    _install_fake_llm(monkeypatch, markers)

    case_id, report = _prepare_case_with_diagnosis(test_client, auth_headers, markers)

    # 两轮沟通：第 1 轮是「更早一轮」，第 2 轮才是「上一轮」
    older_round = _create_round(test_client, auth_headers, case_id)
    _create_communication(test_client, auth_headers, case_id, older_round, markers.concern_older)
    latest_round = _create_round(test_client, auth_headers, case_id)
    _create_communication(test_client, auth_headers, case_id, latest_round, markers.concern_latest)

    # 把其中一条漏洞标为「不采纳」（已结案 → 不得进提纲）
    rejected = next(f for f in report["findings"] if f["dimension_key"] == DIMENSION_REJECTED)
    _run(_set_adopt_state(int(rejected["id"]), ADOPT_STATE_REJECTED))
    still_open = next(f for f in report["findings"] if f["dimension_key"] == DIMENSION_OPEN)
    assert still_open["adopt_state"] == ADOPT_STATE_UNREVIEWED, "本用例前提：另一条漏洞仍是未审"

    resp = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = json.dumps(resp.json()["data"], ensure_ascii=False)

    # 上轮顾虑与未审漏洞必须在场
    assert markers.concern_latest in body, "提纲必须回显上一轮沟通的顾虑"
    assert markers.finding_open in body, "提纲必须回显未审漏洞的证据"
    # 更早一轮的顾虑、已结案的漏洞不得在场
    assert markers.concern_older not in body, "「上一轮」只能取 round_id 最大的那轮，更早一轮的顾虑不得进提纲"
    assert markers.finding_rejected not in body, "已「不采纳」的漏洞不得进提纲"


def test_call_prep_for_a_target_round_uses_the_round_before_it(test_client, auth_headers, monkeypatch) -> None:
    """给第 2 轮生成提纲 → 用**第 1 轮**的沟通与复盘小结，**不用**第 2 轮自己的。

    旧口径是「``round_id`` **最大**的那轮」且**无视**调用方传入的本次轮次 →
    给第 2 轮生成提纲时会拿**第 2 轮自己**当上一轮（自指）；
    而且上一轮的**复盘小结**根本进不了提示词 → 这一轮的沟通没有衔接材料。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    _api_path(test_client, "/coach/case/call-prep")
    markers = Markers()
    _install_fake_llm(monkeypatch, markers)

    case_id, report = _prepare_case_with_diagnosis(test_client, auth_headers, markers)

    # 第 1 轮：有沟通 + **有复盘小结**（小结是这一轮真正的复盘产出）
    first_round = _create_round(test_client, auth_headers, case_id)
    _create_communication(test_client, auth_headers, case_id, first_round, markers.concern_older)
    _set_round_summary(test_client, auth_headers, first_round, markers.round_summary)
    # 第 2 轮：也有沟通（**不得**被当成本次的「上一轮」）
    second_round = _create_round(test_client, auth_headers, case_id)
    _create_communication(test_client, auth_headers, case_id, second_round, markers.concern_latest)

    resp = test_client.post(
        "/coach/case/call-prep",
        json={"case_id": case_id, "round_id": second_round},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = json.dumps(resp.json()["data"], ensure_ascii=False)

    assert markers.concern_older in body, "第 2 轮的提纲必须用第 1 轮的沟通"
    assert markers.round_summary in body, "第 1 轮的复盘小结必须作为这一轮沟通的材料"
    assert markers.concern_latest not in body, "第 2 轮自己的沟通不得被当成上一轮"


def test_call_prep_rejects_case_without_diagnosis(test_client, auth_headers) -> None:
    """无诊断报告 → 4xx 且给出可读中文错误。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    _api_path(test_client, "/coach/case/call-prep")
    case_id = _create_case(test_client, auth_headers, f"提纲-无诊断-{uuid.uuid4().hex[:8]}")
    before = _run(_call_prep_count(case_id))

    resp = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=auth_headers)

    assert 400 <= resp.status_code < 500, f"无诊断报告必须是 4xx，实际 {resp.status_code}：{resp.text}"
    msg = str(resp.json().get("msg", ""))
    # 钉住**是哪道闸门**：缺诊断报告这道闸门的文案与「案件可见性」那道**互斥**
    # （后者写「无权查看」，前者写「尚无诊断报告」）→ 两道闸门不会互相冒充。
    assert "尚无诊断报告" in msg, f"必须由「尚无诊断报告」这道闸门拦下，实际：{msg}"
    assert GATE_NO_VISIBILITY not in msg, f"不该是案件可见性那道闸门（可见性闸门写「{GATE_NO_VISIBILITY}」），实际：{msg}"
    assert _run(_call_prep_count(case_id)) == before, "被拒的请求不得留下提纲行"


def test_call_prep_writes_event_and_creates_round(test_client, auth_headers, monkeypatch) -> None:
    """生成提纲 → 时间轴有 callprep.generated 事件、案件有一轮。

    事件载荷**只有** ``round_id`` 与 ``rubric_version`` —— 提纲正文绝不进事件。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    _api_path(test_client, "/coach/case/call-prep")
    _api_path(test_client, "/coach/case/timeline/{case_id}")
    markers = Markers()
    _install_fake_llm(monkeypatch, markers)
    version = _ensure_rubric_published(test_client, auth_headers)

    case_id, _report = _prepare_case_with_diagnosis(test_client, auth_headers, markers)

    resp = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["round_id"], "生成提纲必须落到某一轮上"
    assert data["rubric_version"] == version, "提纲必须记录装配它所用的方法论版本"

    # 案件多了一轮
    rounds = test_client.get(f"/coach/case/rounds/{case_id}", headers=auth_headers)
    assert rounds.status_code == 200, rounds.text
    round_list = rounds.json()["data"]
    assert len(round_list) == 1, f"round_id 为空时应自动开一轮，实际 {len(round_list)} 轮"
    assert round_list[0]["id"] == data["round_id"]

    # 时间轴留痕
    timeline = test_client.get(f"/coach/case/timeline/{case_id}", headers=auth_headers)
    assert timeline.status_code == 200, timeline.text
    events = timeline.json()["data"]
    generated = [e for e in events if e["event_type"] == EVENT_CALLPREP_GENERATED]
    assert generated, f"生成提纲必须留痕：{[e['event_type'] for e in events]}"
    payload = generated[-1]["payload"]
    assert set(payload) == {"round_id", "rubric_version"}, f"事件载荷只允许 round_id 与 rubric_version，实际 {payload}"
    assert payload["round_id"] == data["round_id"]

    # 提纲正文绝不进事件
    payload_text = json.dumps(payload, ensure_ascii=False)
    assert data["goals"] not in payload_text, "提纲正文不得进事件载荷"
    assert data["must_ask"] not in payload_text, "提纲正文不得进事件载荷"
    assert markers.concern_latest not in payload_text, "沟通原文不得进事件载荷"


def test_call_prep_creates_a_new_round_each_time(test_client, auth_headers, monkeypatch) -> None:
    """重复生成 → 每次都产出一份新提纲，并开出 ``round_no`` 递增的新一轮。

    **幂等口径（本 Task 定版）**：沟通提纲**不幂等** —— 它是「本次沟通」的快照，
    而上轮沟通记录与未处理漏洞都会随时间变化，重生成是合法动作；
    与「诊断按 (简历, 方法论版本) 幂等」不是同一回事（诊断的输入只由版本号决定）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    markers = Markers()
    _install_fake_llm(monkeypatch, markers)
    case_id, _report = _prepare_case_with_diagnosis(test_client, auth_headers, markers)

    first = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=auth_headers)
    assert first.status_code == 200, first.text
    second = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=auth_headers)
    assert second.status_code == 200, second.text

    assert first.json()["data"]["id"] != second.json()["data"]["id"], "每次生成都应是新的一份提纲"

    rounds = test_client.get(f"/coach/case/rounds/{case_id}", headers=auth_headers).json()["data"]
    assert [r["round_no"] for r in rounds] == [1, 2], f"轮次序号应案件内递增，实际 {[r['round_no'] for r in rounds]}"
    assert rounds[0]["id"] == first.json()["data"]["round_id"]
    assert rounds[1]["id"] == second.json()["data"]["round_id"]

    timeline = test_client.get(f"/coach/case/timeline/{case_id}", headers=auth_headers).json()["data"]
    generated = [e for e in timeline if e["event_type"] == EVENT_CALLPREP_GENERATED]
    assert len(generated) == 2, f"每次生成都要留痕，实际 {len(generated)} 条"


def test_call_prep_is_scoped_to_own_case(test_client, auth_headers, monkeypatch) -> None:
    """对别人的案件生成提纲 → 4xx，且不留下任何行。

    两位顾问**权限串相同**（都带 ``module_coach:case:create``）——
    否则被拦下的是功能权限层，根本证明不了案件维度的可见性。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    markers = Markers()
    _install_fake_llm(monkeypatch, markers)

    owner_name, _ = _run(_make_consultant(uuid.uuid4().hex[:8]))
    other_name, _ = _run(_make_consultant(uuid.uuid4().hex[:8]))
    owner_headers = _login(test_client, owner_name, CONSULTANT_PASSWORD)
    other_headers = _login(test_client, other_name, CONSULTANT_PASSWORD)

    # 案件归顾问 A 所有：建案 + 诊断都走 A 的身份
    _ensure_rubric_published(test_client, auth_headers)
    case_id = _create_case(test_client, owner_headers, f"提纲-越权-{uuid.uuid4().hex[:8]}", jd_text=markers.jd)
    resume_id = _run(_insert_resume(case_id, "Zhang San backend engineer responsible for payment system", _run(_admin_id())))
    _diagnose(test_client, owner_headers, case_id, resume_id)
    before = _run(_call_prep_count(case_id))

    # 前提：案件对归属顾问可见、对入侵者**不可见** —— 否则这条用例测的不是可见性
    owner_view = test_client.get(f"/coach/case/detail/{case_id}", headers=owner_headers)
    assert owner_view.status_code == 200, owner_view.text
    intruder_view = test_client.get(f"/coach/case/detail/{case_id}", headers=other_headers)
    assert 400 <= intruder_view.status_code < 500, f"前提：入侵者本就看不见该案件，实际 {intruder_view.status_code}：{intruder_view.text}"

    resp = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=other_headers)

    assert 400 <= resp.status_code < 500, f"别人的案件必须 4xx，实际 {resp.status_code}：{resp.text}"
    msg = str(resp.json().get("msg", ""))
    # 必须钉住**是哪道闸门**拦的：断言**闸门自己的**文案，而不是「含『案件』」。
    # ① 「无权查看」是 ensure_case_visible 独有的措辞（别的 4xx 闸门都不这么写）；
    # ② 「无法生成沟通提纲」是本服务传给闸门的**动作名** —— 把沟通服务自己那道
    #    ensure_case_visible（「无法查看该案件的沟通记录」）区分开。
    # 只断言「含『案件』」是不够的：诊断报告对入侵者不可见时也会 4xx，
    # 且那条消息里同样有「案件」二字 → 把 ensure_case_visible 整行删掉，用例照样绿。
    assert GATE_NO_VISIBILITY in msg, f"必须由 ensure_case_visible 这道闸门拦下（它的文案是「案件不存在或无权查看，无法生成沟通提纲」），实际：{msg}"
    assert GATE_ACTION_CALL_PREP in msg, f"必须是本服务自己的闸门（动作名「{GATE_ACTION_CALL_PREP}」），实际：{msg}"
    assert _run(_call_prep_count(case_id)) == before, "越权请求不得留下提纲行"


def test_call_prep_rejects_round_from_another_case(test_client, auth_headers, monkeypatch) -> None:
    """给了别的案件的轮次 → 4xx；给了不存在的轮次 → 4xx。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    markers = Markers()
    _install_fake_llm(monkeypatch, markers)

    case_id, _report = _prepare_case_with_diagnosis(test_client, auth_headers, markers)
    other_case = _create_case(test_client, auth_headers, f"提纲-他案-{uuid.uuid4().hex[:8]}")
    other_round = _create_round(test_client, auth_headers, other_case)
    before = _run(_call_prep_count(case_id))

    mismatched = test_client.post(
        "/coach/case/call-prep",
        json={"case_id": case_id, "round_id": other_round},
        headers=auth_headers,
    )
    assert 400 <= mismatched.status_code < 500, f"跨案件的轮次必须 4xx，实际 {mismatched.status_code}：{mismatched.text}"

    unknown = test_client.post(
        "/coach/case/call-prep",
        json={"case_id": case_id, "round_id": 987654321},
        headers=auth_headers,
    )
    assert 400 <= unknown.status_code < 500, f"不存在的轮次必须 4xx，实际 {unknown.status_code}：{unknown.text}"
    assert _run(_call_prep_count(case_id)) == before, "被拒的请求不得留下提纲行"


def test_call_prep_prompt_says_when_input_is_missing(test_client, auth_headers, monkeypatch) -> None:
    """没有上轮沟通 / 没有未处理漏洞 / 没有 JD 时，提示词的**材料块**要显式写明 —— 不许编造。

    **断言必须打在材料块上**（不能只看「整条 prompt 里有没有这几个字」）：
    规则 #3 逐字写着「没有上轮沟通就按「暂无上轮沟通」处理…」→ 那三个文案
    **无条件**出现在 prompt 里，整条搜索恒真 → 断言成了同义反复，
    挡不住「材料区把缺失的输入编造成一段内容」（如「上轮沟通已回顾（候选人关心薪资…）」）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    markers = Markers()
    prompts = _install_fake_llm(monkeypatch, markers)

    # 案件有诊断，但没有 JD、没有上轮沟通；所有漏洞都标成「已处理」
    _ensure_rubric_published(test_client, auth_headers)
    case_id = _create_case(test_client, auth_headers, f"提纲-空输入-{uuid.uuid4().hex[:8]}")
    resume_id = _run(_insert_resume(case_id, "Zhang San backend engineer responsible for payment system", _run(_admin_id())))
    report = _diagnose(test_client, auth_headers, case_id, resume_id)
    for finding in report["findings"]:
        _run(_set_adopt_state(int(finding["id"]), ADOPT_STATE_ADOPTED))

    resp = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=auth_headers)
    assert resp.status_code == 200, resp.text

    prompt = prompts[-1]
    assert _material_block(prompt, PROMPT_HEADER_COMMUNICATIONS) == PROMPT_NO_COMMUNICATIONS, (
        f"「{PROMPT_HEADER_COMMUNICATIONS}」这一块必须**只有**「{PROMPT_NO_COMMUNICATIONS}」——"
        f"没有上轮沟通时不得编造出任何内容，实际：{_material_block(prompt, PROMPT_HEADER_COMMUNICATIONS)!r}"
    )
    assert _material_block(prompt, PROMPT_HEADER_FINDINGS) == PROMPT_NO_FINDINGS, (
        f"「{PROMPT_HEADER_FINDINGS}」这一块必须**只有**「{PROMPT_NO_FINDINGS}」，"
        f"实际：{_material_block(prompt, PROMPT_HEADER_FINDINGS)!r}"
    )
    assert _material_block(prompt, PROMPT_HEADER_JD) == PROMPT_NO_JD, (
        f"「{PROMPT_HEADER_JD}」这一块必须**只有**「{PROMPT_NO_JD}」，"
        f"实际：{_material_block(prompt, PROMPT_HEADER_JD)!r}"
    )


def test_call_prep_rejects_dimension_outside_the_methodology(test_client, auth_headers, monkeypatch) -> None:
    """模型回了方法论之外的维度 → 502（上游产出不符合约定，不是客户端的错）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    markers = Markers()
    _install_fake_llm(monkeypatch, markers, dimension_key="self_invented_dimension")
    case_id, _report = _prepare_case_with_diagnosis(test_client, auth_headers, markers)
    before = _run(_call_prep_count(case_id))

    resp = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=auth_headers)

    assert resp.status_code == 502, f"模型自创维度必须是 502，实际 {resp.status_code}：{resp.text}"
    assert _run(_call_prep_count(case_id)) == before, "被拒的请求不得留下提纲行"


def test_call_prep_consumes_the_call_scene_report(test_client, auth_headers, monkeypatch) -> None:
    """提纲必须吃**最新一份报告**，且方法论与那份报告**同源（同场景同版本）**。

    **场景同源是硬要求**：两个场景的方法论版本号会重号（resume v1 与 call v1 都是 v1）→
    提纲若按「固定取 resume 场景」去加载方法论，拿到的就是**另一套标准**：
    call 报告的维度（coverage / concern_discovery / intent_signal）不在 resume 方法论里 →
    模型按 call 维度产出的必问项会被判成「自创维度」→ 502，
    或者更糟：模型改口按 resume 维度问，猎头拿到一套与聊天诊断结论对不上的话术。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 补丁器。
    """
    markers = Markers()
    call_evidence = f"marker-call-evidence-{uuid.uuid4().hex[:12]}"
    resume_evidence = f"marker-resume-evidence-{uuid.uuid4().hex[:12]}"
    prompts = _install_scene_aware_fake_llm(
        monkeypatch,
        call_evidence=call_evidence,
        resume_evidence=resume_evidence,
        call_dimension=CALL_DIMENSION_KEY,
    )

    _ensure_rubric_published(test_client, auth_headers)
    _ensure_call_rubric_published(test_client, auth_headers)
    case_id = _create_case(test_client, auth_headers, f"提纲-吃call报告-{uuid.uuid4().hex[:8]}")
    resume_id = _run(_insert_resume(case_id, "Zhang San backend engineer", _run(_admin_id())))

    # 第 1 份：简历诊断（resume 场景）
    _diagnose(test_client, auth_headers, case_id, resume_id)
    # 第 2 份：聊天记录诊断（call 场景）—— 后建的那份才是「最新一份报告」
    round_id = _create_round(test_client, auth_headers, case_id)
    _create_communication(test_client, auth_headers, case_id, round_id, markers.concern_latest)
    chat = test_client.post(
        "/coach/diagnosis/chat",
        json={"case_id": case_id, "round_id": round_id},
        headers=auth_headers,
    )
    assert chat.status_code == 200, chat.text
    assert chat.json()["data"]["scene"] == "call", chat.text

    resp = test_client.post("/coach/case/call-prep", json={"case_id": case_id}, headers=auth_headers)

    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["must_ask"], "提纲必须有必问清单"

    # 提纲用的**方法论**必须是 call 场景那一套（维度 key 与维度名都在提示词里）
    prep_prompt = prompts[-1]
    assert CALL_DIMENSION_KEY in prep_prompt, "提纲必须按 call 场景的方法论维度提问"
    assert CALL_DIMENSION_NAME in prep_prompt, "提纲必须带上 call 场景方法论的维度名"
    assert DIMENSION_OPEN not in prep_prompt, "提纲不得按 resume 场景的方法论提问（两个场景版本号重号，极易串味）"

    # 提纲的**漏洞依据**必须来自 call 场景那份报告，而不是更早的简历诊断
    assert call_evidence in prep_prompt, "提纲必须吃 call 场景报告里的未审漏洞"
    assert resume_evidence not in prep_prompt, "提纲不得吃更早那份简历报告的漏洞"
