"""诊断闭环（诊断 → 逐条审核 → 反馈反哺 rubric 候选）集成测试。

守护十条：

1. **诊断产出漏洞清单**：报告带方法论版本 + 指纹，漏洞逐条带证据与出处；
2. **幂等**：同案件 + 同方法论版本重复诊断不新建报告、不重复调用模型；
3. **审核即反馈**：猎头把某条判为「不采纳」→ 归因到方法论维度 → 生成**待审候选**；
4. **G9 硬边界**：AI 产出的候选 ``status`` **恒为 0**（待审），且**不改动任何方法论版本**；
5. **反馈通道**：``POST /coach/feedback`` 单独记录反馈，候选证据计数累加；
6. **案件维度可见性**：诊断/反馈/候选都不依赖前端传的 ``case_id`` 授权；
7. **越权读取被拒**：别人的诊断报告读不到（fail closed）；
8. **越权审核被拒**：别人的漏洞记录改不了；
9. **越权反馈被拒**：拿别人的漏洞 id 写反馈会被拒（否则能污染对方的候选计数）；
10. **客户端可修正 vs 服务端故障**：简历未解析出文本是 4xx；模型自创维度是上游故障（5xx）。

**修复轮 1 补的守护**（Task 5 review 的 Critical 1 + Important 4）：

11. **幂等键含 ``resume_id``**（裁决 O）：同一案件的**两份简历**必须各自出一份报告；
12. **候选不载用户自由文本**（裁决 P）：候选清单不得出现猎头备注的**任何**子串；
13. **案件维度反馈列表**（裁决 P 第二步）：猎头能看回自己的原话，别人看不到；
14. **证据计数按 ``target_id`` 去重**（裁决 Q）：同一漏洞的多次不采纳 / 双通道只计一份证据；
15. **越权 ``/run`` / ``target_type=2`` / 维度不一致** 三条契约守护；
16. **G9 UPDATE 分支自造前置条件**：不依赖用例执行顺序。

**修复轮 2 补的守护**（Task 5 独立复审：21 个变异 / 11 个存活 —— 生产代码是对的，
缺的是「用例没把契约钉住」）：

17. **C-1 采纳不计数**：采纳（decision=1）不得计入证据计数；
18. **C-2 维度隔离**：维度 X 的计数只算 X 自己的不采纳；
19. **C-3 软删除不计数**：被软删除的反馈不再代表「一次否决」；
20. **C-4 非诊断类不计数**：``target_type != 1`` 的反馈不得计入；
21. **C-5 精确 +1**：一次不采纳后计数恰好 +1；
22. **C-6 落点确定**：同维度多条待审候选时，计数落到 id 最小的那一条；
23. **C-7 列表按案件过滤**：给了 ``case_id`` 只返回该案件；
24. **C-8 列表条数有上限**：单次最多 200 条；
25. **C-9 换版重判**：方法论版本变了必须新建诊断报告。

需要真实 PostgreSQL：``RUN_INTEGRATION=1 TEST_DB_TYPE=postgres``。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy import delete, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.diagnosis.model import CoachDiagnosisFindingModel, CoachDiagnosisReportModel
from app.plugin.module_coach.feedback.model import CoachFeedbackModel, CoachRubricCandidateModel
from app.plugin.module_coach.resume.schema import ResumeStructure
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

# 诊断与反馈的权限串：必须与 initialize.py / controller 的声明逐字一致（裁决 J）
# A18：「案件维度反馈列表」与「方法论候选清单」是**两个不同的串** ——
# 前者顾问可用（自己案件的反馈，含自己写下的原话），后者管理员专属（平台级方法论资产）。
COACH_PERMISSIONS: tuple[str, ...] = (
    "module_coach:diagnosis:run",
    "module_coach:diagnosis:detail",
    "module_coach:diagnosis:patch",
    "module_coach:feedback:create",
    "module_coach:feedback:query",
    "module_coach:feedback:case:query",
)

# 顾问账号额外需要的权限串：建自己的案件 + 上传简历（可见性由 data_scope 决定，与功能权限无关）
CONSULTANT_EXTRA_PERMISSIONS: tuple[str, ...] = (
    "module_coach:case:query",
    "module_coach:case:detail",
    "module_coach:case:create",
    "module_coach:resume:query",
    "module_coach:resume:detail",
    "module_coach:resume:create",
)

CONSULTANT_PASSWORD = "Coach123456"

DEFAULT_DIMENSION_KEY = "impact_quantification"

# 另一个**未被任何用例使用过**的方法论维度：用它来断言「采纳不得归因 → 不得凭空造候选」
OTHER_DIMENSION_KEY = "job_alignment"

# 假模型名：用来验证「报告记录的是实际使用的模型」（模型名来自配置，代码不写死）
TEST_MODEL_NAME = "coach-test-model"


def build_minimal_pdf(text: str) -> bytes:
    """构造一个**最小合法 PDF**（1 页 + Helvetica + 一行文本 + 正确 xref 偏移）。

    为什么不用 ``b"%PDF-1.4\\ntext"``：那份字节流**解析不出文本**
    （``Stream has ended unexpectedly``）→ ``raw_text`` 为 None →
    诊断流程第一步就抛「简历尚未解析出文本」，测试会挂在跟诊断逻辑完全无关的地方。

    参数:
    - text (str): 写进 PDF 的文本（标准字体没有中文字形，用英文/拼音即可）。

    返回:
    - bytes: 最小合法 PDF 字节流。
    """
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET\n".encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref_at = len(out)
    out += b"xref\n0 %d\n" % (len(objs) + 1)
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref_at)
    return bytes(out)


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


async def _make_consultant(tag: str, permissions: tuple[str, ...] | None = None) -> tuple[str, str]:
    """建一个「仅本人」数据范围的顾问账号，并授予指定的 coach 权限串。

    用**专用角色**（不复用 USER 角色）：避免改动其他用例共用的角色授权。

    参数:
    - tag (str): 标识（用于角色编码与用户名后缀）。
    - permissions (tuple[str, ...] | None): 授予的权限串；None 表示只给诊断/反馈权限串。

    返回:
    - tuple[str, str]: (用户名, 口令)。
    """
    granted = permissions if permissions is not None else COACH_PERMISSIONS
    async with _db() as db:
        role = RoleModel(code=f"IT_COACH_{tag}", name=f"集成测试顾问{tag}", data_scope=1, status=0)
        db.add(role)
        await db.flush()
        menus = (await db.execute(select(MenuModel).where(MenuModel.permission.in_(list(granted))))).scalars().all()
        found = {menu.permission for menu in menus}
        assert found == set(granted), f"coach 权限串未注入（initialize.py 与 controller 必须逐字一致）: {sorted(set(granted) - found)}"
        for menu in menus:
            db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
        username = f"it_coach_{tag}_{uuid.uuid4().hex[:8]}"
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password(CONSULTANT_PASSWORD),
            name="集成测试顾问",
            is_superuser=False,
            status=0,
        )
        db.add(user)
        await db.flush()
        db.add(UserRolesModel(user_id=user.id, role_id=role.id))
        await db.commit()
        return username, CONSULTANT_PASSWORD


async def _snapshot_candidates() -> list[tuple[int, int, int, str]]:
    """读取候选表快照（id, status, evidence_count, dimension_key）。

    **带 dimension_key 是为了按维度断言**：候选表是**全局共享**的（不按用例隔离），
    不按维度过滤就会把别的用例造的候选算进来 → 断言变成「依赖执行顺序」。
    """
    async with _db() as db:
        rows = (
            await db.execute(
                select(
                    CoachRubricCandidateModel.id,
                    CoachRubricCandidateModel.status,
                    CoachRubricCandidateModel.evidence_count,
                    CoachRubricCandidateModel.dimension_key,
                )
            )
        ).all()
        return [
            (int(r.id), int(r.status), int(r.evidence_count or 0), str(r.dimension_key)) for r in rows
        ]


async def _count_rejected_findings(dimension_key: str) -> int:
    """该维度被否过的**不同漏洞**数（与生产口径一致：按 ``target_id`` 去重）。

    **为什么要自己数**：证据计数是**全局**的（跨案件、跨用例），
    直接断言绝对计数 = 依赖执行顺序（别的用例先跑就把数字冲高了）。
    """
    async with _db() as db:
        count = (
            await db.execute(
                select(func.count(distinct(CoachFeedbackModel.target_id))).where(
                    CoachFeedbackModel.target_type == 1,
                    CoachFeedbackModel.decision == 2,
                    CoachFeedbackModel.rubric_dim == dimension_key,
                    CoachFeedbackModel.is_deleted.is_(False),
                )
            )
        ).scalar_one()
        return int(count or 0)


async def _snapshot_reports(scene: str | None = None) -> list[tuple[int, int, str]]:
    """读取诊断报告表快照（id, rubric_version, rubric_checksum）。

    **按场景过滤**：报告表现在有两种场景（简历 / 聊天记录），
    两个场景的方法论**版本号会重号**（resume v1 与 call v1 都是 v1）→
    不按场景过滤就会拿 call 报告的指纹去比 resume 报告的指纹，
    断言挂在**别的场景**的头上。

    参数:
    - scene (str | None): 只取该场景的报告；None 表示全部。

    返回:
    - list[tuple[int, int, str]]: 报告快照列表。
    """
    async with _db() as db:
        sql = select(
            CoachDiagnosisReportModel.id,
            CoachDiagnosisReportModel.rubric_version,
            CoachDiagnosisReportModel.rubric_checksum,
        )
        if scene is not None:
            sql = sql.where(CoachDiagnosisReportModel.scene == scene)
        rows = (await db.execute(sql)).all()
        return [(int(r.id), int(r.rubric_version), str(r.rubric_checksum or "")) for r in rows]


async def _snapshot_feedbacks(target_id: int) -> list[tuple[int, int, int]]:
    """读取某目标上的反馈快照（id, decision, target_id）。"""
    async with _db() as db:
        rows = (
            await db.execute(
                select(CoachFeedbackModel.id, CoachFeedbackModel.decision, CoachFeedbackModel.target_id).where(
                    CoachFeedbackModel.target_id == target_id
                )
            )
        ).all()
        return [(int(r.id), int(r.decision), int(r.target_id)) for r in rows]


async def _snapshot_report_count() -> int:
    """读取诊断报告总行数（幂等/越权用例的「不得留下报告」断言用）。"""
    async with _db() as db:
        rows = (await db.execute(select(CoachDiagnosisReportModel.id))).scalars().all()
        return len(rows)


async def _snapshot_candidates_for_dimension(dimension_key: str) -> list[tuple[int, int, int]]:
    """读取某维度下的候选行（id, status, evidence_count），按 id 升序。

    **不过滤 status**：G9 守护要断言的是「候选 status 恒为 0」，
    过滤掉非 0 的行会让断言失去意义。
    """
    async with _db() as db:
        rows = (
            await db.execute(
                select(
                    CoachRubricCandidateModel.id,
                    CoachRubricCandidateModel.status,
                    CoachRubricCandidateModel.evidence_count,
                )
                .where(CoachRubricCandidateModel.dimension_key == dimension_key)
                .order_by(CoachRubricCandidateModel.id.asc())
            )
        ).all()
        return [(int(r.id), int(r.status), int(r.evidence_count or 0)) for r in rows]


async def _candidate_evidence_count(dimension_key: str) -> int:
    """读取某维度下第一条候选的证据计数（无候选则 0）。

    计数是**全局**的（候选是全局方法论资产），且集成库被所有用例共享 →
    断言一律用**增量**（before/after），不用绝对值。
    """
    rows = await _snapshot_candidates_for_dimension(dimension_key)
    return rows[0][2] if rows else 0


async def _user_id_by_username(username: str) -> int:
    """按用户名取用户 ID。"""
    async with _db() as db:
        row = (await db.execute(select(UserModel.id).where(UserModel.username == username))).scalars().first()
        assert row is not None, f"用户不存在：{username}"
        return int(row)


async def _transfer_case(case_id: int, owner_id: int) -> None:
    """把案件的**归属顾问**转交给指定用户（``created_id`` 保持不变）。

    为什么直接改库：本骨架**没有案件转交接口**（``CaseUpdateSchema`` 不含 ``owner_id``），
    而「scoped CRUD 与裸 CRUD 的差异」**只在转交场景下可观测**：
    底座条件是「创建人维度」，转交后新归属顾问**不是**创建人 ——
    裸 CRUD 会把ta挡在自己的案子外面，scoped CRUD 则按「归属人」放行。
    """
    async with _db() as db:
        row = await db.get(CoachCaseModel, case_id)
        assert row is not None, f"案件不存在：{case_id}"
        row.owner_id = owner_id
        row.updated_id = owner_id
        await db.commit()


def _assert_no_substring_of(body: str, marker: str, min_len: int = 6) -> None:
    """断言 ``body`` 里不含 ``marker`` 的任何较长子串（防「只脱敏一半」的泄露）。

    参数:
    - body (str): 待检查的响应体原文。
    - marker (str): 私密标记串。
    - min_len (int): 参与检查的最短子串长度。
    """
    for size in range(len(marker), min_len - 1, -1):
        for start in range(0, len(marker) - size + 1):
            chunk = marker[start : start + size]
            assert chunk not in body, f"响应体泄露了私密标记的子串：{chunk!r}"


def _install_fake_llm(
    monkeypatch: pytest.MonkeyPatch,
    *,
    findings: list[Any] | None = None,
    structure: ResumeStructure | None = None,
    findings_sequence: list[list[Any]] | None = None,
) -> dict[str, int]:
    """安装按 ``schema`` 分派的 LLM 假实现（裁决 F + G）。

    **必须按 schema 分派**：patch 打在 ``LLMClient`` **类**上，
    ``resume/structure.py`` 的抽取调用同样被 patch 到 → 一次诊断会走两次 ``chat_json``
    （``ResumeStructure`` 与 ``FindingList``），无条件返回同一个类型会让断言挂在无关地方。

    参数:
    - monkeypatch: pytest 补丁器。
    - findings: 诊断返回的漏洞清单；None 表示用默认清单。
    - structure: 抽取返回的结构化简历；None 表示用默认简历。
    - findings_sequence: **按次**返回的漏洞清单序列（每次诊断取一档）；
        None 表示每次都返回同一份清单。用于「同案件两份简历各自判一次」的用例。

    返回:
    - dict[str, int]: 调用计数（``extract`` / ``diagnose``）。
    """
    from app.plugin.module_coach.diagnosis.schema import Finding, FindingList
    from app.plugin.module_coach.setting import coach_settings

    calls = {"extract": 0, "diagnose": 0}
    # 报告要记录「实际使用的模型名」：模型名来自配置（代码不写死模型名，G3）
    monkeypatch.setattr(coach_settings, "LLM_MODEL", TEST_MODEL_NAME)
    monkeypatch.setattr(coach_settings, "LLM_MODEL_FAST", TEST_MODEL_NAME)
    default_findings = [
        Finding(
            dimension_key=DEFAULT_DIMENSION_KEY,
            severity=2,
            evidence="responsible for payment system",
            suggestion="add scale and latency metrics",
            before_text="responsible for payment system",
            after_text="responsible for payment system, 1M transactions per day",
            source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
        )
    ]
    default_structure = ResumeStructure(
        name="Zhang San",
        summary="backend engineer",
        experiences=[],
        education=[],
        skills=["Python"],
        projects=[],
    )

    async def _fake_chat(self, system: str, user: str, schema: type, model_tier: str = "default"):
        if schema is ResumeStructure:
            calls["extract"] += 1
            return structure if structure is not None else default_structure
        calls["diagnose"] += 1
        if findings_sequence is not None:
            batch = findings_sequence.pop(0) if findings_sequence else []
            return FindingList(findings=batch)
        return FindingList(findings=findings if findings is not None else default_findings)

    monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.LLMClient.chat_json", _fake_chat)
    return calls


def _ensure_rubric_published(test_client, auth_headers) -> tuple[int, str]:
    """确保 resume 场景有生效方法论，返回 ``(version, checksum)``。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。

    返回:
    - tuple[int, str]: 方法论版本号与内容指纹。
    """
    published = test_client.post(
        "/coach/rubric/publish",
        json={"scene": "resume", "file_path": "resume/v1.yaml"},
        headers=auth_headers,
    )
    assert published.status_code == 200, f"发布方法论失败: {published.text}"
    current = test_client.get("/coach/rubric/current/resume", headers=auth_headers)
    assert current.status_code == 200, current.text
    data = current.json()["data"]
    return int(data["version"]), str(data["checksum"])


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


def _upload_resume(test_client, auth_headers, case_id: int, payload: bytes) -> dict[str, Any]:
    """上传简历并返回上传结果。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。
    - payload (bytes): 文件字节。

    返回:
    - dict[str, Any]: 上传响应 data。
    """
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("cv.pdf", payload, "application/pdf")},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return dict(resp.json()["data"])


def _make_case_with_resume(test_client, auth_headers, name: str) -> tuple[int, int]:
    """建案件 + 上传**能解析出文本**的简历。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - name (str): 案件名称。

    返回:
    - tuple[int, int]: (案件 ID, 简历 ID)。
    """
    case_id = _create_case(test_client, auth_headers, name)
    data = _upload_resume(
        test_client,
        auth_headers,
        case_id,
        build_minimal_pdf("Zhang San backend engineer responsible for payment system"),
    )
    # 解析失败会让后续诊断挂在「简历尚未解析出文本」这种无关原因上
    assert data.get("raw_text"), f"最小合法 PDF 必须能解析出文本: {data}"
    return case_id, int(data["id"])


def _run_diagnosis(test_client, auth_headers, case_id: int, resume_id: int) -> dict[str, Any]:
    """跑一次诊断并返回报告数据。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 案件 ID。
    - resume_id (int): 简历 ID。

    返回:
    - dict[str, Any]: 诊断报告数据。
    """
    resp = test_client.post(
        "/coach/diagnosis/run",
        json={"case_id": case_id, "resume_id": resume_id},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    return dict(resp.json()["data"])


# ============================================================
# 基础闭环
# ============================================================


def test_diagnosis_run_returns_findings_with_rubric_snapshot(test_client, auth_headers, monkeypatch) -> None:
    """诊断产出漏洞清单，报告带上方法论版本与内容指纹。"""
    _install_fake_llm(monkeypatch)
    version, checksum = _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "诊断闭环")

    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)

    assert report["rubric_version"] == version, "报告必须记录当时生效的方法论版本"
    assert report["rubric_checksum"] == checksum, "报告必须记录方法论内容指纹（只存版本号解释不了按哪版内容判的）"
    assert report["case_id"] == case_id
    assert report["resume_id"] == resume_id
    assert report["model_name"] == TEST_MODEL_NAME, "报告必须记录实际使用的模型名（取自配置，不写死）"

    findings = report["findings"]
    assert len(findings) == 1
    finding = findings[0]
    assert finding["dimension_key"] == DEFAULT_DIMENSION_KEY
    assert finding["severity"] == 2
    assert finding["evidence"], "每条漏洞必须带证据原文，否则猎头无法审核"
    assert finding["source_ref"], "每条漏洞必须挂到方法论出处"
    assert finding["adopt_state"] == 0, "新产出的漏洞处于未审核状态"
    assert finding["case_id"] == case_id, "漏洞记录必须带案件维度（可见性靠它推导）"


def test_diagnose_is_idempotent(test_client, auth_headers, monkeypatch) -> None:
    """**同一份简历** + 同一方法论版本重复诊断不新建报告、不重复调用模型（裁决 O）。"""
    calls = _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "诊断幂等")

    before = asyncio_run(_snapshot_report_count())
    first = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    second = _run_diagnosis(test_client, auth_headers, case_id, resume_id)

    assert first["id"] == second["id"], "同一份简历 + 同一版本必须复用同一份报告"
    # 一次诊断走两次 LLM：抽取（fast）+ 诊断（default）；第二次不应再调模型
    assert calls["extract"] == 1
    assert calls["diagnose"] == 1
    assert asyncio_run(_snapshot_report_count()) == before + 1, "重复诊断不得再多建一份报告"


def test_diagnose_same_case_different_resumes_creates_two_reports(test_client, auth_headers, monkeypatch) -> None:
    """同一案件的**两份简历**必须各自出一份报告（裁决 O：幂等键含 ``resume_id``）。

    这是 Task 5 修复轮 1 的 Critical：猎头的常态是「一个岗位多个候选人」，
    幂等键若只到案件级，诊断候选人 B 会**静默**拿到候选人 A 的报告（连 LLM 都不再调）。
    """
    from app.plugin.module_coach.diagnosis.schema import Finding

    calls = _install_fake_llm(
        monkeypatch,
        findings_sequence=[
            [
                Finding(
                    dimension_key=DEFAULT_DIMENSION_KEY,
                    severity=2,
                    evidence="EVIDENCE_OF_RESUME_A",
                    suggestion="s",
                    before_text="a",
                    after_text="a2",
                    source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
                )
            ],
            [
                Finding(
                    dimension_key=DEFAULT_DIMENSION_KEY,
                    severity=2,
                    evidence="EVIDENCE_OF_RESUME_B",
                    suggestion="s",
                    before_text="b",
                    after_text="b2",
                    source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
                )
            ],
        ],
    )
    _ensure_rubric_published(test_client, auth_headers)

    case_id = _create_case(test_client, auth_headers, "同案件两份简历")
    resume_a = int(_upload_resume(test_client, auth_headers, case_id, build_minimal_pdf("resume A backend engineer"))["id"])
    resume_b = int(_upload_resume(test_client, auth_headers, case_id, build_minimal_pdf("resume B backend engineer"))["id"])
    assert resume_a != resume_b

    report_a = _run_diagnosis(test_client, auth_headers, case_id, resume_a)
    report_b = _run_diagnosis(test_client, auth_headers, case_id, resume_b)

    assert report_a["id"] != report_b["id"], "同一案件的两份简历必须各自新建报告"
    assert report_a["resume_id"] == resume_a, "报告 A 必须挂着自己的简历"
    assert report_b["resume_id"] == resume_b, "报告 B 必须挂着自己的简历"
    assert report_a["findings"][0]["evidence"] == "EVIDENCE_OF_RESUME_A"
    assert report_b["findings"][0]["evidence"] == "EVIDENCE_OF_RESUME_B", "两份简历必须各判一次（证据不得串味）"
    assert calls["diagnose"] == 2, "两份简历必须各调一次模型（不得被幂等短路）"


def test_diagnose_rejects_resume_of_other_case(test_client, auth_headers, monkeypatch) -> None:
    """简历与案件不匹配 → 4xx（客户端可修正）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_a, _ = _make_case_with_resume(test_client, auth_headers, "案件甲")
    _, resume_b = _make_case_with_resume(test_client, auth_headers, "案件乙")

    resp = test_client.post(
        "/coach/diagnosis/run",
        json={"case_id": case_a, "resume_id": resume_b},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    assert "不匹配" in resp.json()["msg"]


def test_diagnose_rejects_unparsed_resume(test_client, auth_headers, monkeypatch) -> None:
    """简历尚未解析出文本 → 4xx（客户端可修正，不是服务端故障）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id = _create_case(test_client, auth_headers, "未解析简历")
    data = _upload_resume(test_client, auth_headers, case_id, b"%PDF-1.4\ntext")
    assert not data.get("raw_text"), "本用例前提：这份字节流解析不出文本"

    resp = test_client.post(
        "/coach/diagnosis/run",
        json={"case_id": case_id, "resume_id": int(data["id"])},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    assert "文本" in resp.json()["msg"]


def test_diagnose_rejects_dimension_not_in_rubric(test_client, auth_headers, monkeypatch) -> None:
    """模型自创维度 → 5xx（上游故障，不是客户端错误）：AI 不得脱离方法论判断。"""
    from app.plugin.module_coach.diagnosis.schema import Finding

    _install_fake_llm(
        monkeypatch,
        findings=[
            Finding(
                dimension_key="self_invented_dimension",
                severity=2,
                evidence="e",
                suggestion="s",
                source_ref="手册 §9",
            )
        ],
    )
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "自创维度")

    resp = test_client.post(
        "/coach/diagnosis/run",
        json={"case_id": case_id, "resume_id": resume_id},
        headers=auth_headers,
    )
    assert resp.status_code == 502, resp.text


# ============================================================
# 审核 → 反馈 → 方法论修订候选（G9）
# ============================================================


def test_review_rejection_creates_pending_candidate(test_client, auth_headers, monkeypatch) -> None:
    """把漏洞判为「不采纳」→ 归因到方法论维度 → 生成**待审**候选（status 恒为 0）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "审核反哺")

    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    upd = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": "这条岗位不看重"},
        headers=auth_headers,
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["data"]["adopt_state"] == 2
    assert upd.json()["data"]["adopt_note"] == "这条岗位不看重"

    cands = test_client.get("/coach/feedback/candidates", params={"scene": "resume"}, headers=auth_headers)
    assert cands.status_code == 200, cands.text
    items = cands.json()["data"]
    matched = [c for c in items if c["dimension_key"] == DEFAULT_DIMENSION_KEY]
    assert matched, f"候选清单里应出现该维度: {items}"
    candidate = matched[0]
    assert candidate["status"] == 0, "G9：AI 产出的候选只能是待审（status=0）"
    assert candidate["evidence_count"] >= 1
    assert candidate["scene"] == "resume"


# ============================================================
# 维度中文名（A16）：顾问看到的是「成果量化」，不是 impact_quantification
# ============================================================


def _insert_candidate_row(dimension_key: str) -> int:
    """直接插一条候选行（模拟「当前方法论里已经没有这个维度」的历史候选）。

    **用完必须删**：候选表是**全局共享**的（不按用例隔离），
    留脏数据会让后面「同维度只有一条待审候选」的断言变成依赖执行顺序。

    参数:
    - dimension_key (str): 候选的维度标识。

    返回:
    - int: 新插入的候选 id（供清理用）。
    """

    async def _insert() -> int:
        async with _db() as db:
            row = CoachRubricCandidateModel(
                scene="resume",
                dimension_key=dimension_key,
                source_ref="历史出处",
                suggestion="历史候选",
                evidence_count=1,
                status=0,
            )
            db.add(row)
            await db.commit()
            await db.refresh(row)
            return int(row.id)

    return asyncio_run(_insert())


def _delete_candidate_row(candidate_id: int) -> None:
    """删掉用例自己造的候选行（不留脏数据给后面的用例）。"""

    async def _delete() -> None:
        async with _db() as db:
            await db.execute(
                delete(CoachRubricCandidateModel).where(CoachRubricCandidateModel.id == candidate_id)
            )
            await db.commit()

    asyncio_run(_delete())


def test_finding_and_candidate_expose_dimension_name(test_client, auth_headers, monkeypatch) -> None:
    """漏洞与候选都要带**维度中文名** —— 只给英文 key 等于把方法论藏起来。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "维度中文名")

    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding = report["findings"][0]
    assert finding["dimension_name"] == "成果量化", f"维度名应取方法论里的中文名：{finding}"

    # 判「不采纳」→ 归因生成候选 → 候选同样要带中文名
    test_client.patch(
        f"/coach/diagnosis/finding/{finding['id']}",
        json={"adopt_state": 2, "adopt_note": "这条岗位不看重"},
        headers=auth_headers,
    )
    cands = test_client.get("/coach/feedback/candidates", params={"scene": "resume"}, headers=auth_headers)
    matched = [c for c in cands.json()["data"] if c["dimension_key"] == DEFAULT_DIMENSION_KEY]
    assert matched, f"候选清单里应出现该维度：{cands.json()['data']}"
    assert matched[0]["dimension_name"] == "成果量化", f"候选也要带中文名：{matched[0]}"


def test_dimension_name_falls_back_to_key_when_dimension_unknown(test_client, auth_headers, monkeypatch) -> None:
    """方法论里没有这个维度 → **回落成 key**（不报错、不空串，页面仍可读）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    unknown_key = "dimension_not_in_rubric"
    candidate_id = _insert_candidate_row(unknown_key)
    try:
        cands = test_client.get("/coach/feedback/candidates", params={"scene": "resume"}, headers=auth_headers)
        assert cands.status_code == 200, cands.text
        matched = [c for c in cands.json()["data"] if c["dimension_key"] == unknown_key]
        assert matched, "候选应当仍在清单里"
        assert matched[0]["dimension_name"] == unknown_key, "解析不到维度名时必须回落成 key"
    finally:
        # 候选表全局共享 → 用完必须删干净，不给后面的用例留脏数据
        _delete_candidate_row(candidate_id)


def test_finding_dimension_name_follows_the_reports_own_rubric_version(
    test_client, auth_headers, monkeypatch
) -> None:
    """维度名按**报告那一版**方法论解析：换了新版本，旧报告仍显示它当时的名字。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)  # v1 生效
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "按报告版本取名")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    try:
        published = test_client.post(
            "/coach/rubric/publish",
            json={"scene": "resume", "file_path": "resume/v2.yaml"},
            headers=auth_headers,
        )
        assert published.status_code == 200, published.text

        detail = test_client.get(f"/coach/diagnosis/detail/{report['id']}", headers=auth_headers)
        assert detail.status_code == 200, detail.text
        finding = detail.json()["data"]["findings"][0]
        assert finding["dimension_name"] == "成果量化", "旧报告必须显示它当时那一版的名字"
        assert finding["dimension_name"] != "价值证据", "不能拿当前生效版的名字回填旧报告"
    finally:
        # 恢复 v1 为生效版：方法论版本是**会话内共享**的状态，不恢复会污染后续用例
        test_client.post(
            "/coach/rubric/publish",
            json={"scene": "resume", "file_path": "resume/v1.yaml"},
            headers=auth_headers,
        )


def test_candidate_status_is_always_pending(test_client, auth_headers, monkeypatch) -> None:
    """G9 硬边界：候选 status 恒为 0（待审），AI 不得自动把候选变成生效方法论。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "G9 边界")

    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]
    test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": "不适用"},
        headers=auth_headers,
    )

    rows = asyncio_run(_snapshot_candidates())
    assert rows, "审核不采纳后应有候选记录"
    for row in rows:
        assert row[1] == 0, f"候选 status 必须恒为 0，实际 {row[1]}（G9：AI 不得自动改 rubric）"


def test_diagnosis_does_not_touch_rubric_versions(test_client, auth_headers, monkeypatch) -> None:
    """诊断与审核**不产生也不修改任何方法论版本**（生效只走 RubricService.publish）。"""
    _install_fake_llm(monkeypatch)
    version, checksum = _ensure_rubric_published(test_client, auth_headers)

    async def _rubric_versions() -> list[tuple[int, int, str, int]]:
        """读取方法论版本表快照（id, scene, checksum, status）。"""
        from app.plugin.module_coach.rubric.model import CoachRubricVersionModel

        async with _db() as db:
            rows = (
                await db.execute(
                    select(
                        CoachRubricVersionModel.id,
                        CoachRubricVersionModel.scene,
                        CoachRubricVersionModel.checksum,
                        CoachRubricVersionModel.status,
                    )
                )
            ).all()
            return [(int(r.id), int(r.scene == "resume"), str(r.checksum), int(r.status)) for r in rows]

    before = asyncio_run(_rubric_versions())

    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "不动方法论")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]
    test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": "不适用"},
        headers=auth_headers,
    )

    after = asyncio_run(_rubric_versions())
    assert after == before, "诊断与审核不得改动方法论版本表（AI 不得自动改 rubric）"

    # 报告里存着方法论版本 + 指纹（可解释「当时按哪版判的」）
    # **只取 resume 场景的报告**：另一个场景（聊天记录）的报告也在同一张表里，
    # 且两个场景的版本号重号（都是 v1）→ 不按场景过滤就会比错对象
    reports = asyncio_run(_snapshot_reports(scene="resume"))
    assert reports, "应有诊断报告"
    for row in reports:
        assert row[1] == version
        assert row[2] == checksum


def test_feedback_endpoint_increments_candidate_evidence(test_client, auth_headers, monkeypatch) -> None:
    """反馈通道独立可用：同维度的多条不采纳反馈累加到同一条候选上。

    **按维度过滤 + 相对计数**：候选表与证据计数都是**全局**的（跨案件、跨用例），
    断言绝对条数/绝对计数 = 依赖执行顺序（别的用例先跑就把数字冲高）。
    同一条漏洞的多次不采纳**只计 1 份证据**（裁决 Q）→ 相对基线恰好 +1。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    baseline = asyncio_run(_count_rejected_findings(DEFAULT_DIMENSION_KEY))

    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "反馈累加")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    for i in range(2):
        resp = test_client.post(
            "/coach/feedback",
            json={
                "target_type": 1,
                "target_id": finding_id,
                "decision": 2,
                "reason": f"第 {i + 1} 次不采纳",
                "rubric_dim": DEFAULT_DIMENSION_KEY,
            },
            headers=auth_headers,
        )
        assert resp.status_code in (200, 201), resp.text
        assert resp.json()["data"]["decision"] == 2

    rows = asyncio_run(_snapshot_candidates())
    matched = [r for r in rows if r[1] == 0 and r[3] == DEFAULT_DIMENSION_KEY]
    assert matched, "应有待审候选"
    assert len(matched) == 1, f"同一维度只应累加到同一条待审候选，实际 {len(matched)} 条"
    assert matched[0][2] == baseline + 1, (
        f"证据计数必须累加且按漏洞去重：期望 {baseline + 1}，实际 {matched[0][2]}"
    )

    feedbacks = asyncio_run(_snapshot_feedbacks(finding_id))
    assert len(feedbacks) == 2, "每条反馈都要落库（反馈不丢失）"


def test_feedback_rejects_unknown_target(test_client, auth_headers, monkeypatch) -> None:
    """目标不存在 → 4xx（不能凭空写反馈污染候选计数）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)

    resp = test_client.post(
        "/coach/feedback",
        json={"target_type": 1, "target_id": 99999999, "decision": 2, "reason": "x"},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text


# ============================================================
# 可见性（G8：可见性经案件维度推导）
# ============================================================


def test_other_consultant_cannot_read_or_review_report(test_client, auth_headers, monkeypatch) -> None:
    """别人的诊断报告读不到、改不了（可见性由案件维度推导，不靠前端传的 case_id）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "越权用例")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    username, password = asyncio_run(_make_consultant("vis"))
    other = _login(test_client, username, password)

    detail = test_client.get(f"/coach/diagnosis/detail/{report['id']}", headers=other)
    assert detail.status_code == 400, detail.text
    assert "无权" in detail.json()["msg"]

    patch = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 1, "adopt_note": "我替他采纳"},
        headers=other,
    )
    assert patch.status_code == 400, patch.text

    feedback = test_client.post(
        "/coach/feedback",
        json={"target_type": 1, "target_id": finding_id, "decision": 2, "reason": "污染计数"},
        headers=other,
    )
    assert feedback.status_code == 400, feedback.text


def test_consultant_can_review_own_case(test_client, auth_headers, monkeypatch) -> None:
    """自己名下的案件走完整闭环（可见性不是一刀切拒绝）—— 含**真实的审核调用**。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)

    username, password = asyncio_run(
        _make_consultant("own", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS)
    )
    own = _login(test_client, username, password)

    case_id = _create_case(test_client, own, "我自己的案件")
    data = _upload_resume(
        test_client,
        own,
        case_id,
        build_minimal_pdf("Zhang San backend engineer responsible for payment system"),
    )
    assert data.get("raw_text")

    report = _run_diagnosis(test_client, own, case_id, int(data["id"]))
    assert report["findings"]

    # M-1：这条用例原先只到 assert findings 就结束，**从未调用 PATCH** ——
    # 「自己名下可审核」这条正向路径其实没被测到 → 补上真实审核调用
    finding_id = report["findings"][0]["id"]
    reviewed = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": "这条岗位不看重成果量化"},
        headers=own,
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["data"]["adopt_state"] == 2
    assert reviewed.json()["data"]["adopt_note"] == "这条岗位不看重成果量化"


# ============================================================
# A18：案件维度反馈列表的权限串，要跟「方法论候选」清单分开
# ============================================================

# 顾问角色的权限集：**除管理员专属的 feedback:query 外**的 coach 权限串
# （案件维度反馈列表 feedback:case:query 已在 COACH_PERMISSIONS 里，顾问要能用）
# ＋ 建自己的案件 / 传简历那几串（用例要真的建出案件来读它的反馈列表）
CONSULTANT_ROLE_PERMISSIONS: tuple[str, ...] = (
    tuple(permission for permission in COACH_PERMISSIONS if permission != "module_coach:feedback:query")
    + CONSULTANT_EXTRA_PERMISSIONS
)


def test_consultant_can_read_own_case_feedback_list(test_client, auth_headers, monkeypatch) -> None:
    """顾问要能读**自己案件**的审核反馈（含自己写下的原话）。

    背景（A18）：这个接口原先挂着管理员专属的 `module_coach:feedback:query`
    —— 那个串**同时**管着「方法论候选」清单 → 提交 3245f31 收回 rubric 读时
    一并收走 → 顾问在诊断工作台看到红色「无权限操作」，自己写的审核原话也读不出来。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    username, password = asyncio_run(_make_consultant("fblist", CONSULTANT_ROLE_PERMISSIONS))
    headers = _login(test_client, username, password)
    case_id, _ = _consultant_own_case(test_client, headers, "读自己反馈的顾问")

    resp = test_client.get("/coach/feedback/list", params={"case_id": case_id}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == [], "自己案件的反馈列表应可读（空列表也是 200）"


def test_consultant_still_cannot_read_rubric_candidates(test_client, auth_headers, monkeypatch) -> None:
    """拆权限串**不能**顺手把「方法论候选」清单也放给顾问 —— 那是平台级资产（裁决 K-3）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    username, password = asyncio_run(_make_consultant("fbcand", CONSULTANT_ROLE_PERMISSIONS))
    headers = _login(test_client, username, password)

    resp = test_client.get("/coach/feedback/candidates", params={"scene": "resume"}, headers=headers)
    assert resp.status_code == 403, resp.text


# ============================================================
# 修复轮 1：候选不载用户自由文本 + 案件维度反馈列表（F-2 / 裁决 P）
# ============================================================

# 私密标记串：足够独特，任何子串泄露都算泄露
SECRET_MARKER = "PROBE_A_SECRET_REASON_9f3c"


def _consultant_own_case(test_client, headers: dict[str, str], name: str) -> tuple[int, int]:
    """用给定认证头建案件 + 传简历 + 跑诊断，返回 ``(案件ID, finding_id)``。

    参数:
    - test_client: 应用 TestClient。
    - headers (dict[str, str]): 认证头。
    - name (str): 案件名称。

    返回:
    - tuple[int, int]: (案件 ID, 漏洞记录 ID)。
    """
    case_id = _create_case(test_client, headers, name)
    data = _upload_resume(
        test_client,
        headers,
        case_id,
        build_minimal_pdf("Zhang San backend engineer responsible for payment system"),
    )
    assert data.get("raw_text")
    report = _run_diagnosis(test_client, headers, case_id, int(data["id"]))
    assert report["findings"]
    return case_id, int(report["findings"][0]["id"])


def test_candidate_list_carries_no_user_free_text(test_client, auth_headers, monkeypatch) -> None:
    """候选清单**不得返回任何用户自由文本**（裁决 P）。

    候选表刻意不套 data_scope（裁决 K-3：它是全局方法论资产），但那条论证
    **只覆盖** ``dimension_key`` / ``source_ref`` / ``evidence_count`` ——
    猎头自己写的审核备注**不是**方法论资产，跨用户可见即泄露。
    """
    from app.plugin.module_coach.diagnosis.schema import Finding

    _install_fake_llm(
        monkeypatch,
        findings=[
            Finding(
                dimension_key=DEFAULT_DIMENSION_KEY,
                severity=2,
                evidence="evidence one",
                suggestion="s",
                source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
            ),
            Finding(
                dimension_key=DEFAULT_DIMENSION_KEY,
                severity=2,
                evidence="evidence two",
                suggestion="s",
                source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
            ),
        ],
    )
    _ensure_rubric_published(test_client, auth_headers)

    username_a, password_a = asyncio_run(_make_consultant("alice", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS))
    alice = _login(test_client, username_a, password_a)
    _, finding_a = _consultant_own_case(test_client, alice, "A 的案件")

    rejected = test_client.patch(
        f"/coach/diagnosis/finding/{finding_a}",
        json={"adopt_state": 2, "adopt_note": SECRET_MARKER},
        headers=alice,
    )
    assert rejected.status_code == 200, rejected.text

    username_b, password_b = asyncio_run(_make_consultant("bob", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS))
    bob = _login(test_client, username_b, password_b)

    cands = test_client.get("/coach/feedback/candidates", params={"scene": "resume"}, headers=bob)
    assert cands.status_code == 200, cands.text
    # 不得出现私密标记的**任何**子串（不裁剪、不截断、不脱敏原话）
    _assert_no_substring_of(cands.text, SECRET_MARKER)

    matched = [c for c in cands.json()["data"] if c["dimension_key"] == DEFAULT_DIMENSION_KEY]
    assert matched, f"候选清单里应出现该维度: {cands.json()['data']}"
    candidate = matched[0]
    assert candidate["suggestion"], "候选文案恒非空"
    assert DEFAULT_DIMENSION_KEY in candidate["suggestion"], "候选文案必须带方法论维度标识"
    assert str(candidate["evidence_count"]) in candidate["suggestion"], "候选文案必须随证据计数变化"

    # 文案必须**随计数变化**：再否一次（同维度、不同漏洞 → 走 UPDATE 分支）→ 计数 +1 → 文案随之变化
    first_suggestion = candidate["suggestion"]
    _, finding_a2 = _consultant_own_case(test_client, alice, "A 的第二个案件")
    again = test_client.patch(
        f"/coach/diagnosis/finding/{finding_a2}",
        json={"adopt_state": 2, "adopt_note": SECRET_MARKER},
        headers=alice,
    )
    assert again.status_code == 200, again.text
    cands2 = test_client.get("/coach/feedback/candidates", params={"scene": "resume"}, headers=bob)
    assert cands2.status_code == 200, cands2.text
    _assert_no_substring_of(cands2.text, SECRET_MARKER)
    matched2 = [c for c in cands2.json()["data"] if c["dimension_key"] == DEFAULT_DIMENSION_KEY]
    assert matched2, "候选清单里应出现该维度"
    assert matched2[0]["suggestion"] != first_suggestion, "候选文案必须随证据计数变化"


def test_feedback_list_returns_own_feedback_and_hides_others(test_client, auth_headers, monkeypatch) -> None:
    """案件维度的反馈列表：自己看得到自己的原话，别人看不到（裁决 P 的第二步）。

    「猎头原话只留在 ``coach_feedback.reason``」→ 必须有一个**受 scope 约束**的读出口，
    否则原话虽然不再跨用户泄露，却也被**彻底埋掉**（反馈不丢失的另一半）。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)

    username_a, password_a = asyncio_run(_make_consultant("alice2", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS))
    alice = _login(test_client, username_a, password_a)
    case_a, finding_a = _consultant_own_case(test_client, alice, "A 的案件")

    rejected = test_client.patch(
        f"/coach/diagnosis/finding/{finding_a}",
        json={"adopt_state": 2, "adopt_note": SECRET_MARKER},
        headers=alice,
    )
    assert rejected.status_code == 200, rejected.text

    username_b, password_b = asyncio_run(_make_consultant("bob2", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS))
    bob = _login(test_client, username_b, password_b)

    # A 看得到自己那条反馈，且原话原样返回（证据不丢）
    own = test_client.get("/coach/feedback/list", headers=alice)
    assert own.status_code == 200, own.text
    matched = [row for row in own.json()["data"] if row["target_id"] == finding_a]
    assert matched, "猎头必须能看回自己写下的理由"
    assert matched[0]["reason"] == SECRET_MARKER
    assert matched[0]["decision"] == 2
    assert matched[0]["rubric_dim"] == DEFAULT_DIMENSION_KEY
    assert matched[0]["case_id"] == case_a

    # 按案件过滤也能取到
    own_by_case = test_client.get("/coach/feedback/list", params={"case_id": case_a}, headers=alice)
    assert own_by_case.status_code == 200, own_by_case.text
    assert any(row["target_id"] == finding_a for row in own_by_case.json()["data"])

    # B 看不到 A 的行
    other = test_client.get("/coach/feedback/list", headers=bob)
    assert other.status_code == 200, other.text
    assert all(row["target_id"] != finding_a for row in other.json()["data"]), "别人的反馈行不得可见"
    _assert_no_substring_of(other.text, SECRET_MARKER)

    # B 指定 A 的案件 → 4xx（不可见案件不能被当作查询入口）
    other_case = test_client.get("/coach/feedback/list", params={"case_id": case_a}, headers=bob)
    assert other_case.status_code == 400, other_case.text


# ============================================================
# 修复轮 1：证据计数按 target_id 去重（F-3 / 裁决 Q）
# ============================================================


def test_same_params_review_does_not_duplicate_feedback(test_client, auth_headers, monkeypatch) -> None:
    """同一审核重复提交（参数相同）→ 只落一条反馈，计数只 +1。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "重复审核")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    before = asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY))
    for _ in range(2):
        resp = test_client.patch(
            f"/coach/diagnosis/finding/{finding_id}",
            json={"adopt_state": 2, "adopt_note": "同一个理由"},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text

    feedbacks = asyncio_run(_snapshot_feedbacks(finding_id))
    assert len(feedbacks) == 1, "参数相同的重复审核不得重复落反馈行"
    assert asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY)) == before + 1


def test_repeated_rejection_with_different_note_counts_one_evidence(test_client, auth_headers, monkeypatch) -> None:
    """同一条漏洞的多次不采纳：反馈**留痕两条**，但证据**只计一份**（按 target_id 去重）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "改备注重提")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    before = asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY))
    for note in ("第一条理由", "第二条理由"):
        resp = test_client.patch(
            f"/coach/diagnosis/finding/{finding_id}",
            json={"adopt_state": 2, "adopt_note": note},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text

    feedbacks = asyncio_run(_snapshot_feedbacks(finding_id))
    assert len(feedbacks) == 2, "备注变化仍要留痕（反馈不丢失）"
    assert all(row[1] == 2 for row in feedbacks)
    assert asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY)) == before + 1, (
        "同一条漏洞的多次不采纳只计一份证据（按 target_id 去重）"
    )


def test_patch_and_post_double_channel_counts_one_evidence(test_client, auth_headers, monkeypatch) -> None:
    """PATCH 审核 + POST 反馈（同一业务动作的两条通道）→ 证据只计一份。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "双通道")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    before = asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY))
    patched = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": "同一次审核"},
        headers=auth_headers,
    )
    assert patched.status_code == 200, patched.text
    posted = test_client.post(
        "/coach/feedback",
        json={
            "target_type": 1,
            "target_id": finding_id,
            "decision": 2,
            "reason": "同一次审核",
            "rubric_dim": DEFAULT_DIMENSION_KEY,
        },
        headers=auth_headers,
    )
    assert posted.status_code in (200, 201), posted.text

    feedbacks = asyncio_run(_snapshot_feedbacks(finding_id))
    assert len(feedbacks) == 2, "两条通道都要留痕"
    assert asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY)) == before + 1, (
        "同一业务动作的两条通道只计一份证据"
    )


def test_adoption_does_not_count_evidence(test_client, auth_headers, monkeypatch) -> None:
    """「采纳」不归因：落一条 ``decision=1`` 的反馈，但**既不计数、也不造候选**。

    用一个**未被任何用例用过**的维度来断言「没有候选行」——
    否则在共享集成库里无法区分「没造候选」与「更新了别人的候选」。
    """
    from app.plugin.module_coach.diagnosis.schema import Finding

    _install_fake_llm(
        monkeypatch,
        findings=[
            Finding(
                dimension_key=OTHER_DIMENSION_KEY,
                severity=2,
                evidence="evidence",
                suggestion="s",
                source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
            )
        ],
    )
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "采纳不归因")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]
    assert report["findings"][0]["dimension_key"] == OTHER_DIMENSION_KEY

    assert asyncio_run(_snapshot_candidates_for_dimension(OTHER_DIMENSION_KEY)) == [], "本用例前提：该维度尚无候选"
    resp = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 1, "adopt_note": "这条判断准确"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text

    feedbacks = asyncio_run(_snapshot_feedbacks(finding_id))
    assert len(feedbacks) == 1, "采纳也要留痕"
    assert feedbacks[0][1] == 1, "采纳的反馈决策是 1"
    assert asyncio_run(_snapshot_candidates_for_dimension(OTHER_DIMENSION_KEY)) == [], "采纳不得归因 → 不得凭空造出候选"


# ============================================================
# 修复轮 1：契约守护用例（F-4）
# ============================================================


def test_concurrent_rejections_do_not_lose_evidence(test_client, auth_headers, monkeypatch) -> None:
    """两个**并发**「不采纳」（不同漏洞）→ 证据计数不丢（各 +1）。

    真并发在**服务层**构造（任务书 §4 的建议口径）：两个**独立**的数据库会话
    （各自一个 NullPool 引擎 → 不受应用连接池限制）用 ``asyncio.gather`` 并发执行。

    **为什么不用 HTTP 层并发**：测试环境的应用连接池只有 2 个连接
    （``POOL_SIZE=1`` + ``MAX_OVERFLOW=1``），而每个请求还要**额外**占用 1 个连接
    写后台操作日志（``OperationLogRoute``）→ 两个并发请求会被**连接池串行化**
    （实测等待 30s 触发 pool_timeout）→ 测出来的其实是「串行」，**没有区分力**。

    前置条件（刻意）：先用**串行**的一次不采纳把候选行造出来 ——
    「行还不存在时并发创建」锁不住不存在的行（H-3 残余风险，本轮不修），
    那样会产生两条候选行、计数分到两条上，测的是另一个问题。
    """
    from app.core.base_schema import AuthSchema, CoreUserSchema
    from app.plugin.module_coach.diagnosis.schema import Finding
    from app.plugin.module_coach.feedback.schema import DECISION_REJECTED, FEEDBACK_TARGET_DIAGNOSIS
    from app.plugin.module_coach.feedback.service import FeedbackService

    _install_fake_llm(
        monkeypatch,
        findings=[
            Finding(
                dimension_key=DEFAULT_DIMENSION_KEY,
                severity=2,
                evidence=f"evidence {index}",
                suggestion="s",
                source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
            )
            for index in range(3)
        ],
    )
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "并发归因")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_ids = [int(finding["id"]) for finding in report["findings"]]
    assert len(finding_ids) == 3, "本用例前提：一条报告里有 3 条同维度漏洞"

    # 串行一次 → 造出候选行（后续并发走 UPDATE 分支）
    first = test_client.patch(
        f"/coach/diagnosis/finding/{finding_ids[0]}",
        json={"adopt_state": 2, "adopt_note": "串行那一次"},
        headers=auth_headers,
    )
    assert first.status_code == 200, first.text

    before = asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY))
    assert before >= 1, "本用例前提：串行那一次已经计了 1 份证据"

    # 服务层用的是超管认证（不受 data_scope 约束）——这里只测并发下的计数，不测权限
    auth = AuthSchema(user=CoreUserSchema(id=1, username="admin", is_superuser=True))

    async def _reject(finding_id: int, note: str) -> None:
        """在**独立**的数据库会话里否掉一条漏洞（并提交事务）。"""
        async with _db() as db:
            await FeedbackService(auth, db).record(
                target_type=FEEDBACK_TARGET_DIAGNOSIS,
                target_id=finding_id,
                decision=DECISION_REJECTED,
                reason=note,
            )
            await db.commit()

    async def _reject_both() -> None:
        await asyncio.gather(
            _reject(finding_ids[1], "并发一"),
            _reject(finding_ids[2], "并发二"),
        )

    asyncio_run(_reject_both())

    assert asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY)) == before + 2, (
        "两个并发的不采纳各计一份证据，一条都不许丢"
    )


def test_cross_user_cannot_run_diagnosis_on_other_case(test_client, auth_headers, monkeypatch) -> None:
    """拿别人的 ``case_id`` + ``resume_id`` 跑诊断 → 4xx，且**不产生任何报告**（裁决 K-0）。

    这条用例在原实现里**没有任何守护**：既有的越权用例只覆盖「读报告 / 改漏洞 / 写反馈」，
    没有一条让 B 拿 A 的 ``resume_id`` 去跑 ``/run`` → 简历改用裸 CRUD 的变异存活。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "越权诊断")

    username, password = asyncio_run(_make_consultant("run", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS))
    other = _login(test_client, username, password)

    before = asyncio_run(_snapshot_report_count())
    resp = test_client.post(
        "/coach/diagnosis/run",
        json={"case_id": case_id, "resume_id": resume_id},
        headers=other,
    )
    assert resp.status_code == 400, resp.text
    assert "无权" in resp.json()["msg"]
    assert asyncio_run(_snapshot_report_count()) == before, "越权诊断不得留下任何报告"


def test_feedback_rejects_unsupported_target_type(test_client, auth_headers, monkeypatch) -> None:
    """``target_type=2`` → 4xx，且**不落反馈行、不动候选计数**（F2）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "目标类型")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    before = asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY))
    resp = test_client.post(
        "/coach/feedback",
        json={"target_type": 2, "target_id": finding_id, "decision": 2, "reason": "x"},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    assert asyncio_run(_snapshot_feedbacks(finding_id)) == [], "被拒的反馈不得落库"
    assert asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY)) == before, "被拒的反馈不得写候选计数"


def test_feedback_rejects_dimension_mismatch(test_client, auth_headers, monkeypatch) -> None:
    """归因维度与目标漏洞的维度不一致 → 4xx（防误归因，裁决 K-4）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "维度不一致")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    before = asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY))
    resp = test_client.post(
        "/coach/feedback",
        json={
            "target_type": 1,
            "target_id": finding_id,
            "decision": 2,
            "reason": "归错维度",
            "rubric_dim": "not_the_real_dimension",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    assert "维度" in resp.json()["msg"]
    assert asyncio_run(_snapshot_feedbacks(finding_id)) == [], "被拒的反馈不得落库"
    assert asyncio_run(_candidate_evidence_count(DEFAULT_DIMENSION_KEY)) == before


def test_other_consultant_diagnose_creates_own_report(test_client, auth_headers, monkeypatch) -> None:
    """另一个顾问用**自己的**案件跑诊断（同一 rubric_version）→ 必须新建自己的报告（裁决 K-2）。"""
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)

    case_a, resume_a = _make_case_with_resume(test_client, auth_headers, "A 的案件")
    report_a = _run_diagnosis(test_client, auth_headers, case_a, resume_a)

    username, password = asyncio_run(_make_consultant("ownreport", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS))
    other = _login(test_client, username, password)
    case_b = _create_case(test_client, other, "B 的案件")
    data_b = _upload_resume(
        test_client,
        other,
        case_b,
        build_minimal_pdf("Zhang San backend engineer responsible for payment system"),
    )
    assert data_b.get("raw_text")
    report_b = _run_diagnosis(test_client, other, case_b, int(data_b["id"]))

    assert report_b["id"] != report_a["id"], "B 必须拿到自己的报告，不得命中 A 的报告"
    assert report_b["case_id"] == case_b
    assert report_b["resume_id"] == int(data_b["id"])
    assert report_b["findings"], "B 的报告必须有漏洞清单"

    # B 也读不到 A 的报告
    detail = test_client.get(f"/coach/diagnosis/detail/{report_a['id']}", headers=other)
    assert detail.status_code == 400, detail.text


def test_transferred_case_owner_can_reuse_report(test_client, auth_headers, monkeypatch) -> None:
    """案件**转交**后：归属顾问能看到该案件下的简历与报告（幂等命中，不新建报告）。

    这是「可见性经案件维度推导」（裁决 K-0 / K-2）唯一**可观测**的场景：
    转交后新归属顾问**不是创建人** —— 底座条件（创建人维度）看不见ta，
    只有「归属人」口径才看得见。因此：
    - 简历读取若改用**裸 CRUD** → 读不到 → 400（用例挂掉）；
    - 幂等查询若改用**裸 CRUD** → 读不到别人的报告 → 会**新建第二份**（用例挂掉）。

    ⚠️ 本用例直接改库做转交：本骨架**没有案件转交接口**（``CaseUpdateSchema`` 不含 ``owner_id``）。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)

    # A 建案件 + 传简历 + 跑诊断（报告由 A 创建）
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "转交案件")
    report_a = _run_diagnosis(test_client, auth_headers, case_id, resume_id)

    # B 是另一个顾问（仅本人数据范围）
    username_b, password_b = asyncio_run(_make_consultant("transfer", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS))
    bob = _login(test_client, username_b, password_b)
    bob_id = asyncio_run(_user_id_by_username(username_b))

    # 案件转交给 B（created_id 仍归 A）
    asyncio_run(_transfer_case(case_id, owner_id=bob_id))

    # B 用自己的 token 跑诊断：简历可见（案件归属 B）→ 命中 A 的报告（幂等）→ 不新建
    report_b = _run_diagnosis(test_client, bob, case_id, resume_id)
    assert report_b["id"] == report_a["id"], "案件转交后，归属顾问必须命中已有报告（不得新建第二份）"
    assert report_b["findings"], "转交后归属顾问必须能看到漏洞清单"


def test_candidate_status_stays_pending_when_candidate_already_exists(test_client, auth_headers, monkeypatch) -> None:
    """G9 UPDATE 分支：候选**已存在**时再次不采纳 → status 仍恒为 0。

    **本用例自造前置条件**（不依赖执行顺序）：审查实测
    ``test_candidate_status_is_always_pending`` 整文件跑被杀、单独跑存活 ——
    因为 UPDATE 分支只在同维度**已有**待审候选时才会走到。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "G9 UPDATE 分支")
    report = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    finding_id = report["findings"][0]["id"]

    # 第一次不采纳 → 走 CREATE 分支，造出同维度的待审候选
    first = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": "第一次不采纳"},
        headers=auth_headers,
    )
    assert first.status_code == 200, first.text
    before_rows = asyncio_run(_snapshot_candidates_for_dimension(DEFAULT_DIMENSION_KEY))
    assert before_rows, "第一次不采纳必须造出待审候选"

    # 第二次不采纳（备注不同 → 必定走 UPDATE 分支）
    second = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": "第二次不采纳"},
        headers=auth_headers,
    )
    assert second.status_code == 200, second.text

    after_rows = asyncio_run(_snapshot_candidates_for_dimension(DEFAULT_DIMENSION_KEY))
    assert len(after_rows) == len(before_rows), "同维度再次不采纳必须落到同一条候选，不得新建"
    assert [row[0] for row in after_rows] == [row[0] for row in before_rows], "候选行 id 必须不变（证明走的是 UPDATE 分支）"
    for row in after_rows:
        assert row[1] == 0, f"候选 status 必须恒为 0，实际 {row[1]}（G9：AI 不得自动改 rubric）"


# ============================================================
# 修复轮 2：9 条契约的守护用例（C-1 ~ C-9）
#
# 背景：Task 5 修复轮 1 的**生产代码是对的**，但独立复审打出 21 个变异、11 个存活 ——
# 控制器逐条读过代码，代码本身全都正确，**缺的全是「用例没把这条契约钉住」**。
# 本块把 9 条契约用行为用例钉死（用例表达的是「行为应该是什么」，不是「怎么杀掉某个变异」）。
#
# 为什么这些用例用「**只有本轮在用的维度 key**」：
# 证据计数是**全局**的（候选是全局方法论资产，不按案件/用户隔离），集成库又是所有用例共享的
# → 既有断言只能用**增量**。用一个别的用例碰不到的维度，就能把断言变成**绝对值**：
# 既确定，又能直接说明「多算了哪一条 / 少算了哪一条」。
#
# 为什么可以直接改库造数：这些用例守的是「反馈 → 证据计数」「反馈列表」的**查询契约**，
# 需要「方法论里没有的维度」来把计数与其它用例彻底隔开 —— 而维度 key 必须落在方法论里
# 才能过诊断的 ``_align_to_rubric`` 校验，所以只能直接插（``_insert_finding``）。
# ============================================================

# 本轮用例独占的维度 key（不在方法论文件里 → 与其它用例的数据零交集）
IT_DIM_ADOPTED = "it_round2_c1_adopted_not_counted"
IT_DIM_X = "it_round2_c2_dim_x"
IT_DIM_Y = "it_round2_c2_dim_y"
IT_DIM_SOFT_DELETED = "it_round2_c3_soft_deleted"
IT_DIM_NON_DIAGNOSIS = "it_round2_c4_non_diagnosis"
IT_DIM_EXACT_ONE = "it_round2_c5_exact_plus_one"
IT_DIM_LOWEST_ID = "it_round2_c6_lowest_id"
IT_DIM_BULK = "it_round2_c8_bulk_rows"

# 反馈列表单次返回上限（与服务层常量一致，见 ``feedback/service.py``）
FEEDBACK_LIST_MAX_ROWS = 200


async def _insert_finding(case_id: int, report_id: int, dimension_key: str) -> int:
    """直接插入一条诊断漏洞记录（**不经过模型**），返回漏洞 ID。

    为什么直接改库：维度 key 必须落在方法论里才能过诊断的 ``_align_to_rubric`` 校验，
    而本轮用例需要「方法论里没有的维度」才能把证据计数与其它用例彻底隔开。

    参数:
    - case_id (int): 所属案件 ID（**可见性**靠它推导 → 必须是当前用户可见的案件）。
    - report_id (int): 所属报告 ID。
    - dimension_key (str): 方法论维度 key。

    返回:
    - int: 新建的漏洞记录 ID。
    """
    async with _db() as db:
        row = CoachDiagnosisFindingModel(
            case_id=case_id,
            report_id=report_id,
            dimension_key=dimension_key,
            severity=2,
            evidence="round2 evidence",
            suggestion="round2 suggestion",
            before_text="round2 before",
            after_text="round2 after",
            source_ref="",
            adopt_state=0,
        )
        db.add(row)
        await db.commit()
        return int(row.id)


async def _insert_feedback_row(
    *,
    case_id: int,
    target_id: int,
    target_type: int = 1,
    decision: int = 2,
    rubric_dim: str | None = None,
) -> int:
    """直接插入一条反馈行（造出「业务路径到不了、但库里存在」的数据），返回反馈 ID。

    参数:
    - case_id (int): 所属案件 ID。
    - target_id (int): 目标记录 ID。
    - target_type (int): 目标类型（1 诊断漏洞 / 2 沟通记录）。
    - decision (int): 决策（1 采纳 / 2 不采纳 / 3 改写）。
    - rubric_dim (str | None): 归因维度 key。

    返回:
    - int: 新建的反馈行 ID。
    """
    async with _db() as db:
        row = CoachFeedbackModel(
            case_id=case_id,
            target_type=target_type,
            target_id=target_id,
            decision=decision,
            reason="round2 直接造行",
            rubric_dim=rubric_dim,
        )
        db.add(row)
        await db.commit()
        return int(row.id)


async def _soft_delete_feedback(feedback_id: int) -> None:
    """走底座 CRUD 的**真实软删除路径**（置 ``is_deleted=True``），不直接改库。

    参数:
    - feedback_id (int): 反馈行 ID。
    """
    from app.core.base_schema import AuthSchema, CoreUserSchema
    from app.plugin.module_coach.feedback.crud import CoachFeedbackCRUD

    auth = AuthSchema(user=CoreUserSchema(id=1, username="admin", is_superuser=True))
    async with _db() as db:
        await CoachFeedbackCRUD(auth, db).delete([feedback_id])
        await db.commit()


async def _feedback_is_deleted(feedback_id: int) -> bool:
    """读某条反馈行的软删除标记。

    参数:
    - feedback_id (int): 反馈行 ID。

    返回:
    - bool: 是否已软删除。
    """
    async with _db() as db:
        row = await db.get(CoachFeedbackModel, feedback_id)
        assert row is not None, f"反馈行不存在：{feedback_id}"
        return bool(row.is_deleted)


async def _insert_pending_candidates(dimension_key: str) -> tuple[int, int]:
    """造两条**待审**候选（同 scene、同维度），返回 ``(id 较大者, id 较小者)``。

    ⚠️ 为什么要显式指定 id：契约要求「落点确定在 id 最小的那一条」。
    若两条候选的 id 顺序与**物理插入顺序**一致，那么「按 id 排序取第一条」与
    「不排序取第一条」落点相同 → 用例对「去掉 order_by」这个变异**没有区分力**。
    这里让 **id 最小的那条最后插入** → 两种取法落在**不同的行**上，用例才有区分力。

    同时把主键序列推到最大值之后：显式插 id 不会推进序列，不推的话迟早撞主键。

    参数:
    - dimension_key (str): 方法论维度 key。

    返回:
    - tuple[int, int]: (id 较大者, id 较小者)。
    """
    from sqlalchemy import text

    async with _db() as db:
        hi = CoachRubricCandidateModel(
            id=900000001,
            scene="resume",
            dimension_key=dimension_key,
            source_ref="",
            suggestion="id 较大的一条",
            evidence_count=4242,
            status=0,
        )
        db.add(hi)
        await db.commit()
        lo = CoachRubricCandidateModel(
            id=900000000,
            scene="resume",
            dimension_key=dimension_key,
            source_ref="",
            suggestion="id 最小的一条（契约要求的落点）",
            evidence_count=4243,
            status=0,
        )
        db.add(lo)
        await db.commit()

        sequence = (await db.execute(text("SELECT pg_get_serial_sequence('coach_rubric_candidate', 'id')"))).scalar()
        assert sequence, "找不到 coach_rubric_candidate 的主键序列（显式插 id 后必须推进序列，否则后面会撞主键）"
        await db.execute(text(f"SELECT setval('{sequence}', (SELECT MAX(id) FROM coach_rubric_candidate))"))
        await db.commit()
        return int(hi.id), int(lo.id)


async def _insert_feedback_rows(case_id: int, count: int, rubric_dim: str) -> int:
    """批量插入反馈行（同一个可见案件），返回插入条数。

    参数:
    - case_id (int): 所属案件 ID。
    - count (int): 插入条数。
    - rubric_dim (str): 归因维度 key。

    返回:
    - int: 实际插入条数。
    """
    async with _db() as db:
        db.add_all(
            [
                CoachFeedbackModel(
                    case_id=case_id,
                    target_type=1,
                    target_id=900000000 + index,
                    decision=2,
                    reason="round2 批量造行",
                    rubric_dim=rubric_dim,
                )
                for index in range(count)
            ]
        )
        await db.commit()
        return count


def _reject(test_client, auth_headers, finding_id: int, note: str = "不适用") -> None:
    """把一条漏洞判为「不采纳」（走审核 → 反馈 → 归因的完整链路）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - finding_id (int): 漏洞记录 ID。
    - note (str): 审核备注。
    """
    resp = test_client.patch(
        f"/coach/diagnosis/finding/{finding_id}",
        json={"adopt_state": 2, "adopt_note": note},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text


def test_adopted_feedback_is_not_counted_as_evidence(test_client, auth_headers, monkeypatch) -> None:
    """C-1：采纳的反馈**不得**计入证据计数（只有「不采纳」才算一份证据）。

    契约：一条漏洞被**采纳**也会落一条 ``decision=1`` 的反馈行（事件留痕），
    但采纳**不得**计入任何维度的证据计数；只有 ``decision=2``（不采纳）才计。

    序列缺一不可：先**采纳** A（同维度 → 落一条 decision=1 的反馈行），
    再**不采纳** B（**同维度**）→ 触发重算 → 该维度的计数必须是 **1**（只有 B）。
    只断言「采纳那一刻计数不变」是**不够**的：采纳时压根没触发重算，
    「去掉 decision 过滤」这个变异照样能活下来。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "C1 采纳不计数")
    report_id = int(_run_diagnosis(test_client, auth_headers, case_id, resume_id)["id"])

    finding_a = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_ADOPTED))
    finding_b = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_ADOPTED))

    # 采纳 A → 落一条 decision=1 的反馈行（留痕），但不归因、不计数
    adopted = test_client.patch(
        f"/coach/diagnosis/finding/{finding_a}",
        json={"adopt_state": 1, "adopt_note": "这条判断准确"},
        headers=auth_headers,
    )
    assert adopted.status_code == 200, adopted.text
    feedbacks_a = asyncio_run(_snapshot_feedbacks(finding_a))
    assert len(feedbacks_a) == 1, "采纳也要留痕（反馈不丢失）"
    assert feedbacks_a[0][1] == 1, "采纳的反馈决策是 1"

    # 不采纳 B（同维度）→ 触发重算
    _reject(test_client, auth_headers, finding_b, "这条不适用")

    count = asyncio_run(_candidate_evidence_count(IT_DIM_ADOPTED))
    assert count == 1, f"证据计数只能统计「不采纳」的反馈，实际 {count}（采纳的那条被误算进来了）"


def test_evidence_count_only_counts_rejections_of_the_same_dimension(test_client, auth_headers, monkeypatch) -> None:
    """C-2：维度 X 的证据计数只算 ``rubric_dim == X`` 的不采纳；别的维度不得计入 X。

    前置条件刻意做成**两个维度、条数不同**（X 否 2 条、Y 否 1 条）：
    只钉一个维度 → 「去掉维度过滤」这个变异看不出来（单维度的数字对得上）；
    两个维度条数相同 → 两边数字相等 → 同样看不出来。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "C2 维度隔离")
    report_id = int(_run_diagnosis(test_client, auth_headers, case_id, resume_id)["id"])

    x1 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_X))
    x2 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_X))
    y1 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_Y))

    _reject(test_client, auth_headers, x1, "X 的第一条")
    _reject(test_client, auth_headers, x2, "X 的第二条")
    _reject(test_client, auth_headers, y1, "Y 的唯一一条")

    count_x = asyncio_run(_candidate_evidence_count(IT_DIM_X))
    count_y = asyncio_run(_candidate_evidence_count(IT_DIM_Y))
    assert count_x == 2, f"维度 X 只该算自己被否的 2 条，实际 {count_x}"
    assert count_y == 1, f"维度 Y 只该算自己被否的 1 条，实际 {count_y}"
    assert count_x != count_y, "两个维度的计数必须各自独立（去掉维度过滤会让它们混成同一个数）"


def test_soft_deleted_feedback_is_not_counted_as_evidence(test_client, auth_headers, monkeypatch) -> None:
    """C-3：被软删除的反馈行不再代表「一次否决」→ 不得计入证据计数。

    序列：否掉 F1（计数 1）→ 把 F1 的反馈行**软删除** → 再否掉 F2（触发重算）
    → 计数必须仍是 **1**（F1 那条已经不算数了），不是 2。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "C3 软删除")
    report_id = int(_run_diagnosis(test_client, auth_headers, case_id, resume_id)["id"])

    finding_1 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_SOFT_DELETED))
    finding_2 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_SOFT_DELETED))

    _reject(test_client, auth_headers, finding_1, "第一条不采纳")
    feedbacks = asyncio_run(_snapshot_feedbacks(finding_1))
    assert len(feedbacks) == 1, "不采纳必须留痕"
    assert asyncio_run(_candidate_evidence_count(IT_DIM_SOFT_DELETED)) == 1

    # 走底座 CRUD 的真实软删除路径
    asyncio_run(_soft_delete_feedback(feedbacks[0][0]))
    assert asyncio_run(_feedback_is_deleted(feedbacks[0][0])), "本用例前提：反馈行已被软删除"

    # 再否一条 → 触发重算：软删除的那条不再算数
    _reject(test_client, auth_headers, finding_2, "第二条不采纳")

    count = asyncio_run(_candidate_evidence_count(IT_DIM_SOFT_DELETED))
    assert count == 1, f"软删除的反馈不得计入证据计数，实际 {count}（被删的那条还在算）"


def test_non_diagnosis_feedback_is_not_counted_as_evidence(test_client, auth_headers, monkeypatch) -> None:
    """C-4：非诊断类反馈（``target_type != 1``）不计入证据计数。

    ``record()`` 当前拒绝 ``target_type=2``（本版本只支持对诊断漏洞提交反馈），
    所以这条契约**只能直接钉住查询条件**：库里存在一条 ``target_type=2`` 的反馈行时，
    证据计数**不得**把它算进去。

    ⚠️ 造的这条行的 ``target_id`` 必须是一个**不会与真实漏洞撞号**的 id ——
    计数按 ``target_id`` 去重，撞号了就算不出差别（会变成假通过）。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "C4 目标类型")
    report_id = int(_run_diagnosis(test_client, auth_headers, case_id, resume_id)["id"])

    finding_1 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_NON_DIAGNOSIS))
    finding_2 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_NON_DIAGNOSIS))

    _reject(test_client, auth_headers, finding_1, "第一条不采纳")
    assert asyncio_run(_candidate_evidence_count(IT_DIM_NON_DIAGNOSIS)) == 1

    # 库里塞一条「沟通类」反馈（target_type=2）：业务路径到不了，但查询条件必须挡住它
    non_diagnosis_id = asyncio_run(
        _insert_feedback_row(
            case_id=case_id,
            target_id=987654321,
            target_type=2,
            decision=2,
            rubric_dim=IT_DIM_NON_DIAGNOSIS,
        )
    )
    assert non_diagnosis_id > 0

    # 再否一条 → 触发重算：那条 target_type=2 的行不得被算进来
    _reject(test_client, auth_headers, finding_2, "第二条不采纳")

    count = asyncio_run(_candidate_evidence_count(IT_DIM_NON_DIAGNOSIS))
    assert count == 2, f"只有诊断类反馈才算证据，实际 {count}（非诊断类的反馈被算进去了）"


def test_rejection_is_counted_in_evidence_count_exactly_once(test_client, auth_headers, monkeypatch) -> None:
    """C-5：一次「不采纳」之后，候选的证据计数必须**恰好 +1**（不能少 1）。

    断言写成**精确值**（基线 +1 / +2），不能只断言「≥1」或「比基线大」：
    「少算 1」这类变异恰恰是「比基线大」抓不住的。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "C5 精确 +1")
    report_id = int(_run_diagnosis(test_client, auth_headers, case_id, resume_id)["id"])

    finding_1 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_EXACT_ONE))
    finding_2 = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_EXACT_ONE))

    before = asyncio_run(_candidate_evidence_count(IT_DIM_EXACT_ONE))
    assert before == 0, "本用例前提：该维度还没有任何反馈"

    _reject(test_client, auth_headers, finding_1, "第一次不采纳")
    after_first = asyncio_run(_candidate_evidence_count(IT_DIM_EXACT_ONE))
    assert after_first == before + 1, f"一次不采纳必须恰好计 1 份证据，实际 {after_first}"

    _reject(test_client, auth_headers, finding_2, "第二次不采纳")
    after_second = asyncio_run(_candidate_evidence_count(IT_DIM_EXACT_ONE))
    assert after_second == before + 2, f"两次不采纳必须恰好计 2 份证据，实际 {after_second}"


def test_evidence_count_lands_on_the_lowest_id_pending_candidate(test_client, auth_headers, monkeypatch) -> None:
    """C-6：同一维度存在**多条**待审候选时，证据计数必须累加到 **id 最小**的那一条。

    契约：``(scene, dimension_key, status=0)`` 有多条待审候选时，落点必须**确定**
    （实现按 ``order_by(id)`` 取第一条），且**其余候选的计数不变**。

    前置条件由 ``_insert_pending_candidates`` 造：两条待审候选，**id 最小的那条最后插入**
    → 「按 id 排序取第一条」与「不排序取第一条」落在**不同的行**上，
    这样「去掉 order_by」这个变异才会被本用例发现。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "C6 落点确定")
    report_id = int(_run_diagnosis(test_client, auth_headers, case_id, resume_id)["id"])

    hi_id, lo_id = asyncio_run(_insert_pending_candidates(IT_DIM_LOWEST_ID))
    finding_id = asyncio_run(_insert_finding(case_id, report_id, IT_DIM_LOWEST_ID))

    _reject(test_client, auth_headers, finding_id, "触发一次归因")

    rows = asyncio_run(_snapshot_candidates_for_dimension(IT_DIM_LOWEST_ID))
    by_id = {row[0]: row[2] for row in rows}
    assert lo_id in by_id and hi_id in by_id, f"本用例前提：两条待审候选都要在：{rows}"
    assert by_id[lo_id] == 1, f"证据计数必须落到 id 最小的那条（{lo_id}），实际 {by_id[lo_id]}"
    assert by_id[hi_id] == 4242, f"其余候选的计数不得变，实际 {by_id[hi_id]}"


def test_feedback_list_filters_by_case_id(test_client, auth_headers, monkeypatch) -> None:
    """C-7：``GET /coach/feedback/list`` 给了 ``case_id`` 时**只返回该案件**的反馈。

    前置条件：同一个顾问名下建**两个都可见**的案件，各写一条反馈。
    「不可见案件 → 4xx」那条既有用例走的是 ``_ensure_case_visible``，杀不掉这个变异。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)

    username, password = asyncio_run(_make_consultant("c7list", COACH_PERMISSIONS + CONSULTANT_EXTRA_PERMISSIONS))
    consultant = _login(test_client, username, password)
    case_a, finding_a = _consultant_own_case(test_client, consultant, "C7 案件甲")
    case_b, finding_b = _consultant_own_case(test_client, consultant, "C7 案件乙")
    assert case_a != case_b

    rejected_a = test_client.patch(
        f"/coach/diagnosis/finding/{finding_a}",
        json={"adopt_state": 2, "adopt_note": "案件甲的不采纳"},
        headers=consultant,
    )
    assert rejected_a.status_code == 200, rejected_a.text
    rejected_b = test_client.patch(
        f"/coach/diagnosis/finding/{finding_b}",
        json={"adopt_state": 2, "adopt_note": "案件乙的不采纳"},
        headers=consultant,
    )
    assert rejected_b.status_code == 200, rejected_b.text

    resp = test_client.get("/coach/feedback/list", params={"case_id": case_a}, headers=consultant)
    assert resp.status_code == 200, resp.text
    rows = resp.json()["data"]
    assert rows, "本案件自己的反馈必须在列表里"
    assert all(row["case_id"] == case_a for row in rows), "给了 case_id 就只能返回该案件的反馈"
    assert all(row["target_id"] != finding_b for row in rows), "另一个案件的反馈不得混进来"


def test_feedback_list_returns_at_most_max_rows(test_client, auth_headers, monkeypatch) -> None:
    """C-8：反馈列表单次返回的条数**有上限**（``FEEDBACK_LIST_MAX_ROWS`` = 200）。

    造 > 200 条反馈（同一个可见案件），断言返回条数 ≤ 200：
    ``list_feedbacks`` 走 ``page(offset=0, limit=上限)`` → **SQL 层 LIMIT**。
    """
    _install_fake_llm(monkeypatch)
    _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "C8 条数上限")

    inserted = asyncio_run(_insert_feedback_rows(case_id, 250, IT_DIM_BULK))
    assert inserted > FEEDBACK_LIST_MAX_ROWS, "本用例前提：造的条数必须超过上限"

    resp = test_client.get("/coach/feedback/list", params={"case_id": case_id}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    rows = resp.json()["data"]
    assert len(rows) <= FEEDBACK_LIST_MAX_ROWS, f"单次最多返回 {FEEDBACK_LIST_MAX_ROWS} 条，实际 {len(rows)}"
    assert len(rows) == FEEDBACK_LIST_MAX_ROWS, "上限之内应当取满（否则这条断言测不出上限失效）"


def test_new_rubric_version_forces_a_new_diagnosis_report(test_client, auth_headers, monkeypatch) -> None:
    """C-9：方法论**换版**后，同一份简历必须**重新诊断**（新建报告，而不是返回旧版本那份）。

    幂等键 = ``(case_id, resume_id, rubric_version)``：少了 ``rubric_version``，
    换版后就会静默返回旧版本的那份报告（模型压根不再调）。

    为什么用「控制方法论快照」而不是真的再发布一版：发布是**全局**动作 →
    会改掉同库其它用例的版本假设。这里只替换诊断读到的**快照版本号**
    （其余内容不变），精确控制幂等键里的 ``rubric_version`` 这一个变量，
    且不留下任何全局副作用。
    """
    from app.plugin.module_coach.diagnosis.service import DiagnosisService
    from app.plugin.module_coach.rubric.loader import RubricLoader
    from app.plugin.module_coach.rubric.schema import RubricSnapshot

    calls = _install_fake_llm(monkeypatch)
    version, _ = _ensure_rubric_published(test_client, auth_headers)
    case_id, resume_id = _make_case_with_resume(test_client, auth_headers, "C9 换版重判")

    first = _run_diagnosis(test_client, auth_headers, case_id, resume_id)
    assert first["rubric_version"] == version, "本用例前提：第一份报告用的是当前版本"

    # 方法论换版：诊断读到的方法论快照换成**新版本号**（内容不变）
    snapshot = RubricLoader().load("resume", version)
    newer = snapshot.model_copy(update={"version": snapshot.version + 1})

    async def _fake_current_rubric(self, scene: str) -> RubricSnapshot:
        """替换诊断读方法论的口子：返回**新版本**的快照。

        **带 scene 参数**：诊断按场景取方法论（简历 / 聊天记录两套），
        这里只覆盖简历场景 —— 断言它拿到的正是 resume 那一套。
        """
        assert scene == "resume", f"简历诊断应当取 resume 场景的方法论，实际 {scene}"
        return newer

    monkeypatch.setattr(DiagnosisService, "_current_rubric", _fake_current_rubric)

    second = _run_diagnosis(test_client, auth_headers, case_id, resume_id)

    assert second["id"] != first["id"], "方法论换版后必须重新诊断（新建报告），不得返回旧版本那一份"
    assert second["rubric_version"] == version + 1, "新报告必须记新的方法论版本号"
    assert calls["diagnose"] == 2, "换版后必须真的再判一次（不得被幂等短路）"
