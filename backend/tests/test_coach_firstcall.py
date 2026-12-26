"""首轮深度沟通（firstcall）—— 服务层集成测试（SQLite 测试库，不登录、不起 HTTP）。

守护九件事：

1. **材料 CRUD**：添加 → 列出 → 删除；非法类型 / 可信度 / 空正文可读 4xx；超长正文被 schema 拒；
2. **缺料拒绝**：既无已解析简历也无材料 → 4xx 可读提示，**不调模型、不落行**；
3. **生成与版本**：一次生成落 version 1 快照，含 10 动力 + 10 阻力 + 4 收尾 + 事实；
   同案件再生成 version 2，旧版不变；事件 ``firstcall.generated`` 载荷只含 brief_id/version；
4. **简历单来源**：仅简历无材料也能生成；提示词含「S1 简历」与「暂无网搜材料」；
5. **判定回填与确认**：PATCH 更新 verdict/strength/evidence 后重读一致；confirm 置 status=1
   并写 ``firstcall.confirmed``（只写一次）；非法 key/verdict/strength/重复 key/空更新 4xx；
6. **防编造（服务端）**：未知来源 fact 被丢弃、引用它的要点标「待核实」、来源字段覆盖、判定重置；
7. **模板强制对齐**：缺/多/重复 key → 502 且不落行；
8. **案件可见性隔离**：data_scope=1 的顾问 B 对顾问 A 的案件调用列表/生成/详情/PATCH/删除一律 4xx
   且不产生写入；
9. **路由与事件白名单**：``/coach/first-call/*`` 路由已注册（openapi 可见）；
   两个新事件类型已登记且允许载荷键恰为 ``brief_id`` / ``version``。

测试风格与 ``test_coach_case_scope.py`` 一致：直连 conftest 已初始化的 SQLite 测试库、
手构 ``AuthSchema``（真实登录在 SQLite 上会触发 ``sys_operation_log`` 写锁约 30s）。
"""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.event_service import (
    EVENT_FIRSTCALL_CONFIRMED,
    EVENT_FIRSTCALL_GENERATED,
    EVENT_PAYLOAD_ALLOWED_KEYS,
    CaseEventService,
)
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.firstcall import constants as C
from app.plugin.module_coach.firstcall.model import CoachFirstCallBriefModel, CoachFirstCallMaterialModel
from app.plugin.module_coach.firstcall.schema import (
    BriefUpdateSchema,
    FirstCallBriefOut,
    FirstCallClosingOut,
    FirstCallEntryPointOut,
    FirstCallFactOut,
    FirstCallPointOut,
    FirstCallScriptOut,
    MaterialCreateSchema,
    PointUpdateSchema,
)
from app.plugin.module_coach.firstcall.service import FirstCallService
from app.plugin.module_coach.llm.client import LLMClient
from app.plugin.module_coach.resume.model import CoachResumeModel
from app.utils.password_util import PwdUtil

CONSULTANT_PASSWORD = "Firstcall123456"


def _admin_auth(admin_id: int) -> AuthSchema:
    """构造超管认证上下文。"""
    return AuthSchema(user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True))


def _consultant_auth(user: UserModel) -> AuthSchema:
    """构造 data_scope=1 的非超管顾问认证上下文。"""
    return AuthSchema(
        user=CoreUserSchema(
            id=user.id,
            username=user.username,
            name=user.name,
            dept_id=1,
            is_superuser=False,
        )
    )


async def _make_consultant(db, tag: str, name: str) -> UserModel:
    """建一个 USER 角色（data_scope=1）的非超管顾问。"""
    role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
    assert role.data_scope == 1, "测试前提：USER 角色应为「仅本人」数据范围"
    user = UserModel(
        username=f"fc_{tag}_{uuid.uuid4().hex[:8]}",
        password=PwdUtil.hash_password(CONSULTANT_PASSWORD),
        name=name,
        is_superuser=False,
    )
    db.add(user)
    await db.flush()
    db.add(UserRolesModel(user_id=user.id, role_id=role.id))
    await db.flush()
    return user


async def _admin_id(db) -> int:
    """取库里 admin 用户 ID。"""
    return int((await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one())


# ============================================================
# 共享测试数据构造
# ============================================================


def _points(template: tuple[tuple[str, str], ...], basis=("F1",)) -> list[FirstCallPointOut]:
    """按模板构造合规点（乱序由调用方决定）。"""
    return [
        FirstCallPointOut(
            key=key,
            name=f"模型名-{key}",
            prediction=f"预判-{key}",
            basis_fact_ids=list(basis),
            light_question=f"轻问-{key}",
            deep_question=f"深问-{key}",
            hit_signal=f"信号-{key}",
            leverage=f"抓手-{key}",
            elimination=f"消除-{key}",
        )
        for key, _ in template
    ]


def _closings() -> list[FirstCallClosingOut]:
    """按模板构造 4 项收尾确认项。"""
    return [FirstCallClosingOut(key=k, name=f"模型名-{k}", question=f"问-{k}", answer_hint=f"记-{k}") for k, _ in C.CLOSING_CHECKS]


def make_brief(
    *,
    facts: list[FirstCallFactOut] | None = None,
    entry_points: list[FirstCallEntryPointOut] | None = None,
    motivations: list[FirstCallPointOut] | None = None,
    resistances: list[FirstCallPointOut] | None = None,
    closing_checks: list[FirstCallClosingOut] | None = None,
    career_problem_type: str = "正常看机会",
    call_goal: str = "先建深度链接",
) -> FirstCallBriefOut:
    """构造一份合规模板的 FirstCallBriefOut。"""
    return FirstCallBriefOut(
        candidate_snapshot="候选人速览",
        career_problem_type=career_problem_type,
        career_problem_reason="理由",
        call_goal=call_goal,
        goal_reason="目标理由",
        facts=facts
        if facts is not None
        else [
            FirstCallFactOut(
                id="F1",
                source_id="S1",
                source_type="模型伪造类型",
                source_ref="模型伪造出处",
                content="来自 S1 的事实",
                value="对沟通的作用",
                credibility="低",
            )
        ],
        entry_points=entry_points
        if entry_points is not None
        else [FirstCallEntryPointOut(priority=1, type="市场动态", basis_fact_ids=["F1"], script="切入脚本")],
        motivations=motivations if motivations is not None else _points(C.MOTIVATION_POINTS),
        resistances=resistances if resistances is not None else _points(C.RESISTANCE_POINTS),
        closing_checks=closing_checks if closing_checks is not None else _closings(),
        notice_points=["注意点一"],
        script=FirstCallScriptOut(
            opening_30s="开场不卖职位",
            entry="切入",
            transition="过渡",
            motivation_probes=["动力试探"],
            resistance_reframes=["阻力消除"],
            objection_handling=[],
            closing_next_step="收尾",
            structured_pitch="结构化话术",
        ),
    )


def install_fake_llm(monkeypatch, payload) -> list[dict[str, str]]:
    """把 ``LLMClient.chat_json`` 换成替身，返回记录到的调用参数列表。"""
    calls: list[dict[str, str]] = []

    async def fake_chat_json(self, system, user, schema, model_tier="default"):  # noqa: ANN001, ANN202
        calls.append({"system": system, "user": user, "model_tier": model_tier})
        result = payload(user) if callable(payload) else payload
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(LLMClient, "chat_json", fake_chat_json)
    return calls


def _material_payload(case_id: int, **overrides) -> MaterialCreateSchema:
    """构造一条合法的网搜材料入参。"""
    data = {
        "case_id": case_id,
        "source_type": "web_person",
        "title": "研究员访谈",
        "url": "https://example.com/a",
        "content": "网搜材料正文甲",
        "credibility": "高",
    }
    data.update(overrides)
    return MaterialCreateSchema(**data)


# ============================================================
# 1) 材料 CRUD 与校验
# ============================================================


async def test_materials_crud_roundtrip(test_client) -> None:
    """添加 → 列出 → 删除闭环，字段回显一致。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(name=f"fc-material-{uuid.uuid4().hex[:8]}", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(case)
            await db.commit()
            try:
                auth = _admin_auth(admin_id)
                service = FirstCallService(auth, db)

                created = await service.add_material(_material_payload(int(case.id)))
                assert created.case_id == case.id
                assert created.credibility == "高"
                assert created.title == "研究员访谈"

                listed = await service.list_materials(int(case.id))
                assert [row.id for row in listed] == [created.id]

                await service.delete_material(int(created.id))
                assert await service.list_materials(int(case.id)) == []
            finally:
                await db.execute(delete(CoachFirstCallMaterialModel).where(CoachFirstCallMaterialModel.case_id == case.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


async def test_material_validation_rejects_bad_type_credibility_and_length(test_client) -> None:
    """非法类型 / 可信度 / 空白正文 → 4xx 可读中文；超长正文被 schema 拒。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(name=f"fc-material-bad-{uuid.uuid4().hex[:8]}", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(case)
            await db.commit()
            try:
                service = FirstCallService(_admin_auth(admin_id), db)

                with pytest.raises(CustomException) as exc_type:
                    await service.add_material(_material_payload(int(case.id), source_type="blog"))
                assert "材料类型不合法" in exc_type.value.msg

                with pytest.raises(CustomException) as exc_cred:
                    await service.add_material(_material_payload(int(case.id), credibility="极高"))
                assert "可信度" in exc_cred.value.msg

                with pytest.raises(CustomException) as exc_blank:
                    await service.add_material(_material_payload(int(case.id), content="   "))
                assert "不能为空" in exc_blank.value.msg

                with pytest.raises(ValidationError):
                    _material_payload(int(case.id), content="超" * (C.MATERIAL_CONTENT_MAX_CHARS + 1))
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


# ============================================================
# 2) 缺料拒绝（4xx，不调模型、不落行）
# ============================================================


async def test_generate_requires_resume_or_material(test_client, monkeypatch) -> None:
    """既无已解析简历也无材料（即使有 JD）→ 4xx，不调模型、不落任何要点行。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(
                name=f"fc-empty-{uuid.uuid4().hex[:8]}",
                stage=0,
                jd_text="岗位 JD 正文",
                created_id=admin_id,
                owner_id=admin_id,
            )
            db.add(case)
            await db.commit()
            try:
                calls = install_fake_llm(monkeypatch, make_brief())
                service = FirstCallService(_admin_auth(admin_id), db)
                with pytest.raises(CustomException) as exc:
                    await service.generate(int(case.id))
                assert "请先上传简历或录入至少一条网搜材料" in exc.value.msg
                assert calls == [], "缺料时不得调用模型"
                assert await service.list_briefs(int(case.id)) == []
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


# ============================================================
# 3) 生成、版本递增、事件载荷
# ============================================================


async def test_generate_persists_brief_with_events_and_version_increment(test_client, monkeypatch) -> None:
    """生成 v1 → 事件载荷只含 brief_id/version → 再生成 v2、旧版不变。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(name=f"fc-gen-{uuid.uuid4().hex[:8]}", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(case)
            await db.commit()
            try:
                install_fake_llm(monkeypatch, make_brief())
                auth = _admin_auth(admin_id)
                service = FirstCallService(auth, db)
                await service.add_material(_material_payload(int(case.id)))

                first = await service.generate(int(case.id))
                assert first.version == 1 and first.status == 0
                assert [p.key for p in first.brief.motivations] == [k for k, _ in C.MOTIVATION_POINTS]
                assert [p.key for p in first.brief.resistances] == [k for k, _ in C.RESISTANCE_POINTS]
                assert [c.key for c in first.brief.closing_checks] == [k for k, _ in C.CLOSING_CHECKS]
                assert len(first.brief.facts) == 1
                for point in first.brief.motivations + first.brief.resistances:
                    assert point.verdict == C.DEFAULT_VERDICT
                    assert point.strength == ""
                    assert point.evidence == ""

                events = await CaseEventService(auth, db).timeline(case_id=int(case.id))
                generated = [e for e in events if e.event_type == EVENT_FIRSTCALL_GENERATED]
                assert len(generated) == 1
                assert generated[0].payload == {"brief_id": first.id, "version": 1}

                second = await service.generate(int(case.id))
                assert second.version == 2
                listed = await service.list_briefs(int(case.id))
                assert [b.version for b in listed] == [2, 1]
                again = await service.get_brief(first.id)
                assert again.brief.candidate_snapshot == "候选人速览"
            finally:
                await db.execute(delete(CoachFirstCallBriefModel).where(CoachFirstCallBriefModel.case_id == case.id))
                await db.execute(delete(CoachFirstCallMaterialModel).where(CoachFirstCallMaterialModel.case_id == case.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


# ============================================================
# 4) 仅简历也能生成（来源 S1=简历 + 缺料文案）
# ============================================================


async def test_generate_with_resume_only_uses_s1_and_missing_material_text(test_client, monkeypatch) -> None:
    """仅简历无材料：可生成；提示词含「S1 简历」与「暂无网搜材料」；fact 来源被覆盖为简历。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(name=f"fc-resume-{uuid.uuid4().hex[:8]}", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(case)
            await db.commit()
            try:
                resume = CoachResumeModel(
                    case_id=int(case.id),
                    file_name="resume.pdf",
                    storage_path="resumes/x.pdf",
                    file_size=1,
                    mime_type="application/pdf",
                    status=1,
                    raw_text="简历正文：五年期货研究经验",
                    created_id=admin_id,
                )
                db.add(resume)
                await db.commit()

                calls = install_fake_llm(monkeypatch, make_brief())
                brief = await FirstCallService(_admin_auth(admin_id), db).generate(int(case.id))
                assert calls, "应调用模型"
                assert "[S1] 简历" in calls[0]["user"]
                assert C.NO_MATERIALS_TEXT in calls[0]["user"]
                fact = brief.brief.facts[0]
                assert fact.source_type == "简历"
                assert fact.source_ref == "S1 简历"
                assert fact.credibility == "高"
            finally:
                await db.execute(delete(CoachResumeModel).where(CoachResumeModel.case_id == case.id))
                await db.execute(delete(CoachFirstCallBriefModel).where(CoachFirstCallBriefModel.case_id == case.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


# ============================================================
# 5) 判定回填与确认
# ============================================================


async def test_patch_updates_verdict_and_confirms_once(test_client, monkeypatch) -> None:
    """PATCH 回填判定重读一致；confirm 只写一次事件；非法输入 4xx。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(name=f"fc-patch-{uuid.uuid4().hex[:8]}", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(case)
            await db.commit()
            try:
                install_fake_llm(monkeypatch, make_brief())
                auth = _admin_auth(admin_id)
                service = FirstCallService(auth, db)
                await service.add_material(_material_payload(int(case.id)))
                brief = await service.generate(int(case.id))

                updated = await service.update_brief(
                    brief.id,
                    BriefUpdateSchema(
                        point_updates=[PointUpdateSchema(key="M1", verdict="命中", strength="强", evidence="候选人说：到顶了")],
                        confirm=False,
                    ),
                )
                m1 = next(p for p in updated.brief.motivations if p.key == "M1")
                assert (m1.verdict, m1.strength, m1.evidence) == ("命中", "强", "候选人说：到顶了")
                assert updated.status == 0

                events = await CaseEventService(auth, db).timeline(case_id=int(case.id))
                assert not [e for e in events if e.event_type == EVENT_FIRSTCALL_CONFIRMED]

                confirmed = await service.update_brief(brief.id, BriefUpdateSchema(confirm=True))
                assert confirmed.status == 1
                events = await CaseEventService(auth, db).timeline(case_id=int(case.id))
                confirmed_events = [e for e in events if e.event_type == EVENT_FIRSTCALL_CONFIRMED]
                assert len(confirmed_events) == 1
                assert confirmed_events[0].payload == {"brief_id": brief.id, "version": 1}

                # 重复 confirm 幂等：不新增事件
                await service.update_brief(brief.id, BriefUpdateSchema(confirm=True))
                events = await CaseEventService(auth, db).timeline(case_id=int(case.id))
                assert len([e for e in events if e.event_type == EVENT_FIRSTCALL_CONFIRMED]) == 1

                # 阻力点也能改
                r2 = await service.update_brief(
                    brief.id,
                    BriefUpdateSchema(point_updates=[PointUpdateSchema(key="R2", verdict="排除", strength="", evidence="明确说职级不是问题")]),
                )
                row = next(p for p in r2.brief.resistances if p.key == "R2")
                assert (row.verdict, row.strength) == ("排除", "")

                # 非法输入全部 4xx 可读中文
                bad_cases = [
                    BriefUpdateSchema(),
                    BriefUpdateSchema(point_updates=[PointUpdateSchema(key="M99", verdict="命中")]),
                    BriefUpdateSchema(point_updates=[PointUpdateSchema(key="M1", verdict="命中"), PointUpdateSchema(key="M1", verdict="排除")]),
                    BriefUpdateSchema(point_updates=[PointUpdateSchema(key="M1", verdict="也许")]),
                    BriefUpdateSchema(point_updates=[PointUpdateSchema(key="M1", verdict="命中", strength="极强")]),
                ]
                for bad in bad_cases:
                    with pytest.raises(CustomException):
                        await service.update_brief(brief.id, bad)
            finally:
                await db.execute(delete(CoachFirstCallBriefModel).where(CoachFirstCallBriefModel.case_id == case.id))
                await db.execute(delete(CoachFirstCallMaterialModel).where(CoachFirstCallMaterialModel.case_id == case.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


# ============================================================
# 6) 防编造（服务端清洗）
# ============================================================


async def test_generate_rejects_unknown_source_and_cleans_basis(test_client, monkeypatch) -> None:
    """未知来源 fact 被丢弃；引用它的点标待核实；来源字段覆盖；模型判定被重置。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(name=f"fc-align-{uuid.uuid4().hex[:8]}", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(case)
            await db.commit()
            try:
                materials = _points(C.MOTIVATION_POINTS)
                materials[0] = materials[0].model_copy(
                    update={"basis_fact_ids": ["F1", "F2"], "verdict": "命中", "strength": "强", "evidence": "模型自填"}
                )
                materials[1] = materials[1].model_copy(update={"basis_fact_ids": ["F2"]})
                payload = make_brief(
                    facts=[
                        FirstCallFactOut(
                            id="F1",
                            source_id="S1",
                            source_type="伪造类型",
                            source_ref="伪造出处",
                            content="来自 S1 的真实事实",
                            value="作用",
                            credibility="低",
                        ),
                        FirstCallFactOut(id="F2", source_id="S9", content="幻觉事实"),
                    ],
                    motivations=materials,
                )
                install_fake_llm(monkeypatch, payload)
                service = FirstCallService(_admin_auth(admin_id), db)
                await service.add_material(_material_payload(int(case.id)))
                brief = await service.generate(int(case.id))

                assert [f.id for f in brief.brief.facts] == ["F1"]
                fact = brief.brief.facts[0]
                assert fact.source_type == "网搜·个人"
                assert fact.source_ref.startswith("S1 网搜·个人：研究员访谈")
                assert fact.credibility == "高"

                m1 = next(p for p in brief.brief.motivations if p.key == "M1")
                m2 = next(p for p in brief.brief.motivations if p.key == "M2")
                assert m1.basis_fact_ids == ["F1"] and m1.basis_status == C.BASIS_VERIFIED_TEXT
                assert (m1.verdict, m1.strength, m1.evidence) == ("待确认", "", "")
                assert m2.basis_fact_ids == [] and m2.basis_status == C.BASIS_PENDING_TEXT
            finally:
                await db.execute(delete(CoachFirstCallBriefModel).where(CoachFirstCallBriefModel.case_id == case.id))
                await db.execute(delete(CoachFirstCallMaterialModel).where(CoachFirstCallMaterialModel.case_id == case.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


# ============================================================
# 7) 模板强制对齐（502 且不落行）
# ============================================================


async def test_generate_rejects_template_mismatch_with_502(test_client, monkeypatch) -> None:
    """缺 M3 / 多 M99 / 重复 M1 → 502 且不落任何行。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(name=f"fc-502-{uuid.uuid4().hex[:8]}", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(case)
            await db.commit()
            try:
                service = FirstCallService(_admin_auth(admin_id), db)
                await service.add_material(_material_payload(int(case.id)))

                valid_m = _points(C.MOTIVATION_POINTS)
                bad_payloads = [
                    make_brief(motivations=[p for p in valid_m if p.key != "M3"]),
                    make_brief(motivations=valid_m[:-1] + [valid_m[-1].model_copy(update={"key": "M99"})]),
                    make_brief(motivations=[valid_m[0]] + [valid_m[0].model_copy(update={"key": "M1"})] + valid_m[2:]),
                ]
                for bad in bad_payloads:
                    install_fake_llm(monkeypatch, bad)
                    with pytest.raises(CustomException) as exc:
                        await service.generate(int(case.id))
                    assert exc.value.code == RET.BAD_GATEWAY.code
                    assert "不符合首轮沟通模板" in exc.value.msg
                assert await service.list_briefs(int(case.id)) == []
            finally:
                await db.execute(delete(CoachFirstCallMaterialModel).where(CoachFirstCallMaterialModel.case_id == case.id))
                await db.execute(delete(CoachFirstCallBriefModel).where(CoachFirstCallBriefModel.case_id == case.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()


# ============================================================
# 8) 案件可见性隔离
# ============================================================


async def test_visibility_isolation_across_consultants(test_client, monkeypatch) -> None:
    """顾问 B（data_scope=1）对顾问 A 的案件：列表/生成/详情/PATCH/删除全部 4xx，且不写行。"""
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            user_a = await _make_consultant(db, "a", "顾问A")
            user_b = await _make_consultant(db, "b", "顾问B")
            case = CoachCaseModel(
                name=f"fc-vis-{uuid.uuid4().hex[:8]}",
                stage=0,
                created_id=admin_id,
                owner_id=int(user_a.id),
            )
            db.add(case)
            await db.commit()
            try:
                install_fake_llm(monkeypatch, make_brief())
                auth_a = _consultant_auth(user_a)
                service_a = FirstCallService(auth_a, db)
                material = await service_a.add_material(_material_payload(int(case.id)))
                brief = await service_a.generate(int(case.id))

                service_b = FirstCallService(_consultant_auth(user_b), db)
                with pytest.raises(CustomException) as exc_list:
                    await service_b.list_materials(int(case.id))
                assert "无权查看" in exc_list.value.msg

                with pytest.raises(CustomException) as exc_gen:
                    await service_b.generate(int(case.id))
                assert "无权查看" in exc_gen.value.msg

                with pytest.raises(CustomException):
                    await service_b.list_briefs(int(case.id))
                with pytest.raises(CustomException) as exc_get:
                    await service_b.get_brief(brief.id)
                assert "不存在或无权查看" in exc_get.value.msg
                with pytest.raises(CustomException):
                    await service_b.update_brief(
                        brief.id,
                        BriefUpdateSchema(point_updates=[PointUpdateSchema(key="M1", verdict="命中")]),
                    )
                with pytest.raises(CustomException):
                    await service_b.delete_material(int(material.id))
                with pytest.raises(CustomException):
                    await service_b.add_material(_material_payload(int(case.id)))

                # B 的操作没有产生任何写入：A 仍能看到 1 条材料 + 1 份要点，且判定未被改写
                assert len(await service_a.list_materials(int(case.id))) == 1
                briefs = await service_a.list_briefs(int(case.id))
                assert len(briefs) == 1
                assert all(p.verdict == C.DEFAULT_VERDICT for p in briefs[0].brief.motivations)
            finally:
                await db.execute(delete(CoachFirstCallBriefModel).where(CoachFirstCallBriefModel.case_id == case.id))
                await db.execute(delete(CoachFirstCallMaterialModel).where(CoachFirstCallMaterialModel.case_id == case.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                for user in (user_a, user_b):
                    await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                    await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()


# ============================================================
# 9) 路由与事件白名单
# ============================================================


def test_routes_registered(test_client) -> None:
    """首轮沟通的 7 个端点必须已注册（路由漏挂 → 失败，不静默跳过）。"""
    from app import create_app

    paths = create_app().openapi()["paths"]
    expected = {
        "/coach/first-call/materials": {"post", "get"},
        "/coach/first-call/materials/{material_id}": {"delete"},
        "/coach/first-call/generate": {"post"},
        "/coach/first-call/briefs": {"get"},
        "/coach/first-call/briefs/{brief_id}": {"get", "patch"},
    }
    for path, methods in expected.items():
        assert path in paths, f"路由未注册：{path}"
        for method in methods:
            assert method in paths[path], f"路由方法未注册：{method.upper()} {path}"


async def test_event_payload_whitelist_blocks_extra_keys(test_client) -> None:
    """两个首轮事件在载荷白名单里恰允许 brief_id / version；额外键被拒。"""
    assert EVENT_PAYLOAD_ALLOWED_KEYS[EVENT_FIRSTCALL_GENERATED] == frozenset({"brief_id", "version"})
    assert EVENT_PAYLOAD_ALLOWED_KEYS[EVENT_FIRSTCALL_CONFIRMED] == frozenset({"brief_id", "version"})

    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            admin_id = await _admin_id(db)
            case = CoachCaseModel(name=f"fc-event-{uuid.uuid4().hex[:8]}", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(case)
            await db.commit()
            try:
                with pytest.raises(CustomException):
                    await CaseEventService(_admin_auth(admin_id), db).record(
                        case_id=int(case.id),
                        event_type=EVENT_FIRSTCALL_GENERATED,
                        payload={"brief_id": 1, "version": 1, "brief_text": "要点正文不该进事件"},
                    )
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case.id))
                await db.commit()
    finally:
        await engine.dispose()
