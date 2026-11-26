"""coach 案件事件流 + 阶段机 —— 集成测试。

四条承诺，每条一个用例：

1. **事件不漏写**（``test_diagnosis_completion_writes_a_case_event``）
   诊断完成后，案件时间轴**必须**有一条 ``diagnosis.completed`` ——
   「客户停在某个阶段，却没有任何记录说明发生过什么」会直接摧毁流水线的可信度。
2. **阶段不能乱跳**（``test_illegal_stage_transition_is_rejected``）
   把「已成交」(4) 直接改成「待筛」(0) 必须 4xx，且原阶段不变。
3. **合法流转留痕**（``test_legal_stage_transition_is_allowed_and_recorded``）
   0→1 成功，且时间轴多一条 ``case.stage_changed``（payload 记 from/to）。
4. **事件表只追加**（``test_event_table_rejects_update_and_delete``）
   对已写入事件 update/delete 必须**抛错**（不是静默忽略、也不是静默生效）。

另有一条**纯函数**守护（``test_stage_transition_table_*``）：阶段机表本身
（不跳阶段、不从已成交回退），不碰数据库。

两条实现约定在本文件里被钉死：

- **路由注册必须响亮**：底座动态路由发现只扫文件名恰为 ``controller.py`` 的文件，
  ``event_controller.py`` 不会被扫到 → 端点 404。故这里用 openapi 断言路由**存在**，
  路由没注册 = 用例直接失败（绝不静默跳过 —— 跳过会让「路由没接上」伪装成「测试通过」）。
- **简历用直插而不是走上传接口**：上传会把简历字节落到存储目录 ——
  测试不该在工作区留下任何含简历原文的文件（G10）。这里只往**库里**写一行 ``raw_text``，
  足以驱动诊断链路。

**事件只追加，测试也不删事件**：用例结束时只软删案件（与既有 coach 用例一致），
事件行留在表里 —— 测试自身遵守「只追加」这条约定。
"""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.event_model import CoachCaseEventModel
from app.plugin.module_coach.case.event_service import CaseEventService, CoachCaseEventCRUD
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.diagnosis.schema import Finding, FindingList
from app.plugin.module_coach.resume.model import CoachResumeModel
from app.plugin.module_coach.resume.schema import ResumeStructure
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    not (os.getenv("RUN_INTEGRATION") == "1" and os.getenv("TEST_DB_TYPE", "sqlite").lower() == "postgres"),
    reason=(
        "需要真实 PostgreSQL：RUN_INTEGRATION=1 **且** TEST_DB_TYPE=postgres；"
        "且须先重建干净库（角色 fixture 建固定 code，脏库会撞 duplicate key）："
        'docker exec hrp-postgres psql -U hrp -d postgres -c "DROP DATABASE IF EXISTS hrp_test WITH (FORCE);" && '
        'docker exec hrp-postgres psql -U hrp -d postgres -c "CREATE DATABASE hrp_test;" && '
        "RUN_INTEGRATION=1 TEST_DB_TYPE=postgres TEST_DB_USER=hrp TEST_DB_PASSWORD=hrp_dev_pass "
        "TEST_DB_NAME=hrp_test uv run pytest -q tests/test_coach_case_events.py"
    ),
)

# 事件类型字面量（与后端实现逐字一致；这里独立写死，避免「实现改了常量、
# 用例跟着一起改」的同源漂移 —— 那会让守护失效）
EVENT_STAGE_CHANGED = "case.stage_changed"
EVENT_DIAGNOSIS_COMPLETED = "diagnosis.completed"


# ============================================================
# 辅助
# ============================================================


def _api_path(test_client, path: str) -> str:
    """断言路由已注册并返回该路径。

    底座动态路由发现（``app/core/discover.py``）只扫文件名恰为 ``controller.py``
    的文件；``event_controller.py`` 自己不会被扫到 → 必须由 ``case/controller.py``
    import 进来。漏了这一步端点就是 404，而 404 在「只看状态码」的断言里很容易
    被误当成「业务拒绝」→ 这里直接在 openapi 上把「路由不存在」变成硬失败。

    参数:
    - test_client: 应用 TestClient。
    - path (str): 期望存在的路由路径。

    返回:
    - str: 原样返回该路径。
    """
    paths = test_client.get("/openapi.json").json()["paths"]
    assert path in paths, f"路由未注册：{path}（已注册的 coach 路由：{sorted(p for p in paths if '/coach' in p)}）"
    return path


def _create_case(test_client, auth_headers, name: str) -> int:
    """建案并返回案件 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - name (str): 候选人姓名（用唯一值，避免用例之间互相干扰）。

    返回:
    - int: 案件 ID。
    """
    created = test_client.post("/coach/case/create", json={"name": name}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _delete_case(test_client, auth_headers, case_id: int) -> None:
    """软删案件（与既有 coach 用例一致；事件行按「只追加」约定保留）。"""
    test_client.request("DELETE", "/coach/case/delete", json=[case_id], headers=auth_headers)


def _with_db(fn):
    """在独立事件循环里跑一段数据库操作。

    同步用例里要读写数据库时用这个：自开引擎 → 自带连接 → 与应用请求的
    事务边界互不干扰（应用侧请求已自行提交）。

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


async def _admin_auth(db: AsyncSession) -> AuthSchema:
    """构造超管的认证上下文（超管不受 data_scope 限制）。

    参数:
    - db (AsyncSession): 数据库会话。

    返回:
    - AuthSchema: 认证上下文。
    """
    admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
    return AuthSchema(user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True))


async def _insert_resume(db: AsyncSession, case_id: int) -> int:
    """直插一行「已解析出文本」的简历（只入库，不落任何文件 —— 见模块说明 G10）。

    参数:
    - db (AsyncSession): 数据库会话。
    - case_id (int): 所属案件 ID。

    返回:
    - int: 简历 ID。
    """
    resume = CoachResumeModel(
        case_id=case_id,
        file_name="it-resume.txt",
        storage_path=f"resumes/it-{uuid.uuid4().hex[:8]}.txt",
        file_size=32,
        mime_type="text/plain",
        status=1,
        raw_text="张三 后端工程师 负责支付系统开发 日均百万笔交易",
    )
    db.add(resume)
    await db.flush()
    await db.commit()
    return int(resume.id)


def _publish_resume_rubric(test_client, auth_headers) -> None:
    """发布 resume 场景的方法论（诊断的前置：没有生效方法论就没有诊断）。"""
    resp = test_client.post(
        "/coach/rubric/publish",
        json={"scene": "resume", "file_path": "resume/v1.yaml"},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text


async def _fake_chat_json(self, system: str, user: str, schema: type, model_tier: str = "default"):
    """假 LLM：按 schema 分派（抽取 → ResumeStructure；诊断 → FindingList）。

    打在 ``diagnosis.service.LLMClient.chat_json`` 上 = 打在**类对象**上 →
    ``resume/structure.py`` 里新建的 ``LLMClient()`` 实例同样被替换 ——
    所以 fake **必须**按 schema 分派，否则第一次抽取会拿到 FindingList。

    参数:
    - self: LLMClient 实例。
    - system (str): 系统提示词。
    - user (str): 用户提示词。
    - schema (type): 期望的 Pydantic 模型。
    - model_tier (str): 模型档位。

    返回:
    - 与 schema 对应的实例。
    """
    if schema is ResumeStructure:
        return ResumeStructure(name="张三", summary="后端工程师", skills=["Python"])
    return FindingList(
        findings=[
            Finding(
                dimension_key="impact_quantification",
                severity=2,
                evidence="负责支付系统开发",
                suggestion="补充系统规模与性能指标",
                before_text="负责支付系统开发",
                after_text="负责支付系统开发，支撑日均 100 万笔交易",
                source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
            )
        ]
    )


# ============================================================
# 事件流
# ============================================================


def test_diagnosis_completion_writes_a_case_event(test_client, auth_headers, monkeypatch) -> None:
    """诊断完成后，案件时间轴必须有一条 ``diagnosis.completed`` 事件。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 的 monkeypatch（用来替换 LLM 调用）。
    """
    _api_path(test_client, "/coach/diagnosis/run")
    _api_path(test_client, "/coach/case/timeline/{case_id}")

    case_id = _create_case(test_client, auth_headers, f"事件-诊断-{uuid.uuid4().hex[:8]}")
    try:
        resume_id = _with_db(lambda db: _insert_resume(db, case_id))
        _publish_resume_rubric(test_client, auth_headers)
        monkeypatch.setattr("app.plugin.module_coach.diagnosis.service.LLMClient.chat_json", _fake_chat_json)

        diagnosed = test_client.post(
            "/coach/diagnosis/run",
            json={"case_id": case_id, "resume_id": resume_id},
            headers=auth_headers,
        )
        assert diagnosed.status_code == 200, diagnosed.text

        timeline = test_client.get(f"/coach/case/timeline/{case_id}", headers=auth_headers)
        assert timeline.status_code == 200, timeline.text
        events = timeline.json()["data"]
        assert events, "诊断完成后案件时间轴不能为空"
        assert EVENT_DIAGNOSIS_COMPLETED in [e["event_type"] for e in events], f"时间轴缺少 {EVENT_DIAGNOSIS_COMPLETED}：{[e['event_type'] for e in events]}"
        completed = next(e for e in events if e["event_type"] == EVENT_DIAGNOSIS_COMPLETED)
        assert completed["case_id"] == case_id
        assert completed["payload"]["rubric_version"] >= 1, "事件载荷必须记下当时生效的方法论版本"
    finally:
        _delete_case(test_client, auth_headers, case_id)


def test_illegal_stage_transition_is_rejected(test_client, auth_headers) -> None:
    """把「已成交」(4) 直接改成「待筛」(0) 必须 4xx，且原阶段不变。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    _api_path(test_client, "/coach/case/stage/{id}")
    case_id = _create_case(test_client, auth_headers, f"事件-非法流转-{uuid.uuid4().hex[:8]}")
    try:
        # 沿合法路径推进到「已成交」(4)：0→1→2→3→4
        for stage in (1, 2, 3, 4):
            moved = test_client.patch(f"/coach/case/stage/{case_id}", json={"stage": stage}, headers=auth_headers)
            assert moved.status_code == 200, moved.text
            assert moved.json()["data"]["stage"] == stage

        rejected = test_client.patch(f"/coach/case/stage/{case_id}", json={"stage": 0}, headers=auth_headers)
        assert 400 <= rejected.status_code < 500, f"非法流转必须 4xx，实际 {rejected.status_code}：{rejected.text}"

        detail = test_client.get(f"/coach/case/detail/{case_id}", headers=auth_headers)
        assert detail.status_code == 200, detail.text
        assert detail.json()["data"]["stage"] == 4, "非法流转后原阶段必须保持不变"
    finally:
        _delete_case(test_client, auth_headers, case_id)


def test_legal_stage_transition_is_allowed_and_recorded(test_client, auth_headers) -> None:
    """合法流转（0→1）成功，且时间轴多一条 ``case.stage_changed`` 事件。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    _api_path(test_client, "/coach/case/timeline/{case_id}")
    case_id = _create_case(test_client, auth_headers, f"事件-合法流转-{uuid.uuid4().hex[:8]}")
    try:
        # 流转前：待筛案件的合法去向 = [待沟通, 已流失]
        # （响应里必须带「允许的下一阶段」—— 前端据此**只展示后端给的合法去向**；
        #   修复轮 1 · D-3：前端早先的 `(stage + 1) % 6` 会在「已流失」这种终态上
        #   发出必然被拒的请求。后端若漏了这个字段 → 前端的流转控件**整个消失**，
        #   且没有任何报错 → 必须在后端侧钉住这条契约。）
        before = test_client.get(f"/coach/case/detail/{case_id}", headers=auth_headers)
        assert before.status_code == 200, before.text
        assert before.json()["data"]["allowed_next_stages"] == [1, 5], "待筛案件的合法去向应为 [待沟通, 已流失]"

        moved = test_client.patch(f"/coach/case/stage/{case_id}", json={"stage": 1}, headers=auth_headers)
        assert moved.status_code == 200, moved.text
        assert moved.json()["data"]["stage"] == 1

        timeline = test_client.get(f"/coach/case/timeline/{case_id}", headers=auth_headers)
        assert timeline.status_code == 200, timeline.text
        events = timeline.json()["data"]
        changed = [e for e in events if e["event_type"] == EVENT_STAGE_CHANGED]
        assert changed, f"合法流转必须留痕：{[e['event_type'] for e in events]}"
        assert changed[-1]["payload"] == {"from": 0, "to": 1}

        # 流转后：合法去向随阶段一起变（待沟通 → [辅导中, 已流失]）
        assert moved.json()["data"]["allowed_next_stages"] == [2, 5], "流转到待沟通后，合法去向应为 [辅导中, 已流失]"
    finally:
        _delete_case(test_client, auth_headers, case_id)


def test_event_table_rejects_update_and_delete(test_client, auth_headers) -> None:
    """事件表只追加：对已写入事件做 update/delete 必须**抛错**。

    不是静默忽略（那样调用方会以为改成功了），也不是静默生效（那样时间轴就不可信）。

    HTTP 上根本没有改/删事件的接口 → 这条必须在 **CRUD 层**验证：
    自开引擎直连数据库，用 ``CoachCaseEventCRUD`` 去改/删。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    case_id = _create_case(test_client, auth_headers, f"事件-只追加-{uuid.uuid4().hex[:8]}")

    async def _scenario(db: AsyncSession) -> tuple[int, str]:
        """写入一条事件，然后尝试 update / delete。

        参数:
        - db (AsyncSession): 数据库会话。

        返回:
        - tuple[int, str]: 事件 ID 与「改后仍应是原值」的 event_type。
        """
        auth = await _admin_auth(db)
        event = await CaseEventService(auth, db).record(
            case_id=case_id,
            event_type="test.appended",
            # Task 2 起，事件载荷的键必须**事先登记**（EVENT_PAYLOAD_ALLOWED_KEYS），
            # 未登记的事件类型不再允许携带载荷 —— 「payload 只装系统派生事实」
            # 从口头约定变成代码强制。故这条测试事件**不带载荷**；
            # 本用例断言的是「事件只追加」这条不变量，与载荷无关（断言未变）。
            payload=None,
        )
        await db.commit()

        crud = CoachCaseEventCRUD(auth, db)

        # update 必须抛错
        with pytest.raises(CustomException):
            await crud.update(id=event.id, data={"event_type": "test.tampered"})

        # delete 必须抛错
        with pytest.raises(CustomException):
            await crud.delete(ids=[event.id])

        # clear 必须抛错（清空整表同样是「改写历史」）
        with pytest.raises(CustomException):
            await crud.clear()

        await db.refresh(event)
        await db.commit()
        return int(event.id), str(event.event_type)

    try:
        event_id, event_type = _with_db(_scenario)
        assert event_type == "test.appended", "被拒的 update 不得改掉原事件内容"

        # 事件仍在时间轴里（没被删掉）
        timeline = test_client.get(f"/coach/case/timeline/{case_id}", headers=auth_headers)
        assert timeline.status_code == 200, timeline.text
        ids = [e["id"] for e in timeline.json()["data"]]
        assert event_id in ids, "被拒的 delete 不得让事件从时间轴消失"
    finally:
        _delete_case(test_client, auth_headers, case_id)


def test_event_table_has_no_soft_delete_columns(test_client) -> None:
    """事件表**没有** ``is_deleted`` / ``status`` / ``updated_time`` 列。

    「只追加」的结构性保证：表里根本没有「软删除」这根柱字 ——
    底座 ``ModelMixin`` 会强制带 ``is_deleted`` + ``status``（并建
    ``ix_<table>_status_deleted`` 索引），事件表因此**不继承** ``ModelMixin``。

    参数:
    - test_client: 应用 TestClient。
    """
    columns = {c.name for c in CoachCaseEventModel.__table__.columns}
    assert "is_deleted" not in columns, "事件表不得有软删除列（只追加）"
    assert "status" not in columns, "事件表不得有状态列（只追加）"
    assert "updated_time" not in columns, "事件表不得有更新时间列（只追加）"
    assert "created_id" in columns, "事件表必须有 created_id —— 否则底座 data_scope 判定会整条失效（越权可见）"


def test_event_timeline_is_scoped_to_visible_cases(test_client) -> None:
    """顾问 A 读不到顾问 B 的案件时间轴（G8 + F1）。

    这条守的是**数据泄露**：事件表的可见性随案件走，若事件模型没有 ``created_id``，
    底座 ``_filter_by_data_scope`` 会判定「不受限」→ 案件可见性条件整条失效 →
    顾问 A 能读到顾问 B 的案件时间轴。

    两层都断言：
    ① **服务层**：顾问 A 读别人的案件 → 抛 ``CustomException``；
    ② **CRUD 层**：注入可见性条件后的查询 → 别人的案件事件一条都不返回
       （这一层正是「没有 created_id 就会整条失效」的地方）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        """构造两个顾问、两个案件、两条事件，并断言彼此不可见。

        参数:
        - db (AsyncSession): 数据库会话。
        """
        role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
        assert role.data_scope == 1, "测试前提：USER 角色应为「仅本人」数据范围"

        users = []
        for idx in range(2):
            user = UserModel(
                username=f"it_event_{tag}_{idx}",
                password=PwdUtil.hash_password("event123456"),
                name=f"事件顾问{idx}",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()
            users.append(user)

        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        case_a = CoachCaseModel(name=f"事件-scope-A-{tag}", stage=0, created_id=admin_id, owner_id=users[0].id)
        case_b = CoachCaseModel(name=f"事件-scope-B-{tag}", stage=0, created_id=admin_id, owner_id=users[1].id)
        db.add_all([case_a, case_b])
        await db.flush()

        admin_auth = AuthSchema(user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True))
        await CaseEventService(admin_auth, db).record(case_id=case_a.id, event_type="test.scope.a")
        await CaseEventService(admin_auth, db).record(case_id=case_b.id, event_type="test.scope.b")
        await db.commit()

        try:
            consultant_a = AuthSchema(
                user=CoreUserSchema(
                    id=users[0].id,
                    username=users[0].username,
                    name=users[0].name,
                    dept_id=1,
                    is_superuser=False,
                )
            )
            service = CaseEventService(consultant_a, db)

            # ① 服务层：读自己的案件 → 看得到；读别人的案件 → 抛错
            own = await service.timeline(case_id=case_a.id)
            assert [e.event_type for e in own] == ["test.scope.a"]
            with pytest.raises(CustomException):
                await service.timeline(case_id=case_b.id)

            # ② CRUD 层：注入可见性条件后的查询，别人的案件事件一条都不返回
            leaked = await (await service.scoped_crud()).get_list(search={"case_id": case_b.id})
            assert leaked == [], "可见性条件失效：顾问读到了别人的案件事件"
        finally:
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name.in_([f"事件-scope-A-{tag}", f"事件-scope-B-{tag}"])))
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id.in_([u.id for u in users])))
            await db.execute(delete(UserModel).where(UserModel.id.in_([u.id for u in users])))
            await db.commit()

    _with_db(_scenario)


def test_event_crud_fallback_uses_case_dimension_not_event_creator(test_client) -> None:
    """直接构造 CRUD（**未注入**可见性条件）也不会读到已转交案件的事件（修复轮 1 · D-4）。

    **反例场景**（审查者推演的那条）：顾问 U 在案件还归自己时写过事件 →
    案件转交给顾问 W → U 按**案件**口径看不见该案件；
    但若 CRUD 兜底走「事件创建人维度」（``created_id == U``）→ U 仍看得见那些事件。

    这条守护的就是「兜底口径 = 案件维度」这个实现选择：
    兜底改成事件创建人维度 → 下面第③条断言立刻红（事件会返回）。
    「事件创建人维度」对 ``data_scope=1`` 恰好也是严的 → 所以必须构造
    「**事件是 U 写的，但案件已转交**」这个场景才能区分两种口径。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        """构造「U 写过事件 → 案件转交给 W → U 直接调 CRUD」的越权场景。

        参数:
        - db (AsyncSession): 数据库会话。
        """
        role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
        assert role.data_scope == 1, "测试前提：USER 角色应为「仅本人」数据范围"

        users = []
        for idx in range(2):
            user = UserModel(
                username=f"it_fallback_{tag}_{idx}",
                password=PwdUtil.hash_password("event123456"),
                name=f"兜底顾问{idx}",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()
            users.append(user)

        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        # 案件归 U（U 可见）→ U 在上面写事件（事件的 created_id = U）
        case_c = CoachCaseModel(name=f"事件-转交-{tag}", stage=0, created_id=admin_id, owner_id=users[0].id)
        db.add(case_c)
        await db.flush()

        user_u = AuthSchema(
            user=CoreUserSchema(
                id=users[0].id,
                username=users[0].username,
                name=users[0].name,
                dept_id=1,
                is_superuser=False,
            )
        )
        await CaseEventService(user_u, db).record(case_id=case_c.id, event_type="test.fallback.written_by_u")
        await db.commit()

        try:
            # 案件转交给 W → U 按案件口径看不见该案件
            case_c.owner_id = users[1].id
            await db.commit()

            # ① 服务层：U 读不到该案件的时间轴
            with pytest.raises(CustomException):
                await CaseEventService(user_u, db).timeline(case_id=case_c.id)

            # ② CRUD 层（注入条件）：同样读不到
            scoped = await CaseEventService(user_u, db).scoped_crud()
            assert await scoped.get_list(search={"case_id": case_c.id}) == []

            # ③ CRUD 层（**未注入**条件 → 走兜底）：兜底必须是案件维度 → 仍然读不到
            direct = CoachCaseEventCRUD(user_u, db)
            leaked = await direct.get_list(search={"case_id": case_c.id})
            assert leaked == [], "兜底口径用错了维度：U 读到了已转交案件上的事件"
        finally:
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name == f"事件-转交-{tag}"))
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id.in_([u.id for u in users])))
            await db.execute(delete(UserModel).where(UserModel.id.in_([u.id for u in users])))
            await db.commit()

    _with_db(_scenario)
