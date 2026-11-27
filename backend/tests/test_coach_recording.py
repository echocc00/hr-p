"""coach 语音聊天记录链路测试（Task 5 · Stage 2）。

**链路**：上传录音 → ASR 转写 → AI 抽取成沟通记录**草稿** → 顾问确认 → 落沟通记录。

**为什么不直接落沟通记录**：AI 抽错了会污染沟通事实（与档案同理 ——
用户决策②的同一原则）。草稿先给顾问看，确认后才落库。

本文件覆盖：

1. 上传录音 → 转写文本落库 + 返回抽取草稿（**ASR 用假适配器注入**，不真调云端）；
2. **抽取失败不丢录音**：录音仍在库里，记失败原因，可重试；
3. 确认 → 落沟通记录（``kind=1`` AI 产出）+ 写 ``communication.created`` 事件；
4. **可见性**：越权案件 → 4xx（录音可见性随案件）；
5. **格式与大小**：非音频格式 / 超限文件 → 4xx。

不覆盖：真实云端 ASR 的连通性（需要真端点与密钥，属部署验收）。
"""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.event_model import CoachCaseEventModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.recording.model import CoachRecordingModel
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

MIME_WAV = "audio/wav"

# 录音状态：0 待处理 1 已转写 2 已抽取 3 失败
STATUS_PENDING = 0
STATUS_TRANSCRIBED = 1
STATUS_EXTRACTED = 2
STATUS_FAILED = 3


def _wav_bytes() -> bytes:
    """造一个带 RIFF/WAVE 文件头的最小音频字节流。

    返回:
    - bytes: WAV 字节。
    """
    return b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + b"\x00" * 32


class _FakeAsrResult:
    """假的 ASR 结果（替代真实适配器）。"""

    def __init__(self, text: str = "喂，你好，我最近在看新机会。", duration: int = 42) -> None:
        self.text = text
        self.duration_seconds = duration
        self.speakers: list[dict[str, object]] = []


async def _fake_asr(path) -> _FakeAsrResult:
    """假的 ASR 适配器（成功）。

    参数:
    - path: 音频文件路径（忽略）。

    返回:
    - _FakeAsrResult: 转写结果。
    """
    return _FakeAsrResult()


def _fake_extract(text: str) -> dict:
    """假的沟通草稿抽取内容。

    参数:
    - text (str): 转写文本。

    返回:
    - dict: 草稿字段。
    """
    return {
        "goal": "对齐岗位画像",
        "discussed": text,
        "concerns": "担心项目深度不够",
        "outcome": "约下周复盘",
        "next_action": "改写项目描述",
    }


async def _fake_extract_ok(text: str) -> dict:
    """假的沟通草稿抽取（成功）。

    **必须是协程**：真实的 ``extract_communication_draft`` 是 async
    （它要 await LLM 网关），替换成同步函数会让 Service 拿到一个 dict 而不是
    协程 —— 桩的形状必须与被替换对象一致，否则测的是「桩」不是「实现」。

    参数:
    - text (str): 转写文本。

    返回:
    - dict: 草稿字段。
    """
    return _fake_extract(text)


async def _fake_extract_fail(text: str) -> dict:
    """假的沟通草稿抽取（失败）。

    参数:
    - text (str): 转写文本（忽略）。

    返回:
    - dict: 永远不会返回（抛异常）。

    异常:
    - RuntimeError: 模拟模型网关不可达。
    """
    msg = "模型网关不可达"
    raise RuntimeError(msg)


def _create_case(test_client, auth_headers, name: str) -> int:
    """建一个案件，返回其 ID。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - name (str): 案件名。

    返回:
    - int: 案件 ID。
    """
    created = test_client.post("/coach/case/create", json={"name": name}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def _upload(test_client, auth_headers, case_id: int, *, name: str = "call.wav") -> dict:
    """上传一段录音，返回响应体。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。
    - name (str): 文件名。

    返回:
    - dict: 响应 JSON。
    """
    resp = test_client.post(
        "/coach/recording/upload",
        files={"file": (name, _wav_bytes(), MIME_WAV)},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    return {"status": resp.status_code, "body": resp.json()}


def test_recording_upload_transcribes_and_extracts(test_client, auth_headers, monkeypatch) -> None:
    """上传录音 → 转写文本落库 → 返回抽取草稿（**不直接落沟通记录**）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    monkeypatch.setattr(
        "app.plugin.module_coach.recording.service.extract_communication_draft",
        _fake_extract_ok,
    )
    case_id = _create_case(test_client, auth_headers, f"录音客户-{uuid.uuid4().hex[:8]}")
    result = _upload(test_client, auth_headers, case_id)
    assert result["status"] in (200, 201), result["body"]
    data = result["body"]["data"]
    assert data["status"] == STATUS_EXTRACTED, f"录音状态不对：{data['status']}"
    assert data["transcript"], "转写文本应落库"
    # 草稿给顾问看（不自动落沟通记录）
    draft = data["draft"]
    assert draft["goal"] == "对齐岗位画像"
    assert draft["concerns"] == "担心项目深度不够"


def test_recording_extraction_failure_keeps_the_file(test_client, auth_headers, monkeypatch) -> None:
    """抽取失败 → 录音**仍在库里**，记失败原因（不能因为 AI 挂了把录音弄丢）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    monkeypatch.setattr(
        "app.plugin.module_coach.recording.service.extract_communication_draft",
        _fake_extract_fail,
    )
    case_id = _create_case(test_client, auth_headers, f"抽取失败客户-{uuid.uuid4().hex[:8]}")
    result = _upload(test_client, auth_headers, case_id)
    assert result["status"] in (200, 201), result["body"]
    data = result["body"]["data"]
    assert data["status"] == STATUS_FAILED, f"失败状态不对：{data['status']}"
    assert data["error"], "失败要有可读原因"
    assert data["transcript"], "转写文本应已落库（抽取失败不影响转写）"


def test_recording_asr_failure_keeps_the_file(test_client, auth_headers, monkeypatch) -> None:
    """转写失败 → 录音**仍在库里**（可重试），状态记失败。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FailingAdapter())
    case_id = _create_case(test_client, auth_headers, f"转写失败客户-{uuid.uuid4().hex[:8]}")
    result = _upload(test_client, auth_headers, case_id)
    assert result["status"] in (200, 201), result["body"]
    data = result["body"]["data"]
    assert data["status"] == STATUS_FAILED, f"失败状态不对：{data['status']}"
    assert data["error"], "失败要有可读原因"
    assert not data["transcript"], "转写失败不该有转写文本"
    # 材料本身还在（列表里能查到这条）
    listed = test_client.get("/coach/recording/list", params={"case_id": case_id}, headers=auth_headers)
    assert listed.status_code == 200, listed.text
    assert any(item["id"] == data["id"] for item in listed.json()["data"]), "转写失败不该把录音弄丢"


def test_recording_text_material_skips_asr(test_client, auth_headers, monkeypatch) -> None:
    """文字材料 → 不走 ASR，原文直接当转写，再抽草稿。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """

    def _boom() -> None:
        """文字材料不该碰 ASR —— 一碰就说明分支走错了。

        返回:
        - None。

        异常:
        - AssertionError: 文字材料竟然调了 ASR。
        """
        msg = "文字材料不该调 ASR"
        raise AssertionError(msg)

    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", _boom)
    monkeypatch.setattr(
        "app.plugin.module_coach.recording.service.extract_communication_draft",
        _fake_extract_ok,
    )
    case_id = _create_case(test_client, auth_headers, f"文字客户-{uuid.uuid4().hex[:8]}")
    resp = test_client.post(
        "/coach/recording/upload",
        data={"case_id": str(case_id), "text": "候选人问到了团队规模。"},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()["data"]
    assert data["kind"] == 0, "文字材料的 kind 应为 0"
    assert data["transcript"] == "候选人问到了团队规模。"
    assert data["status"] == STATUS_EXTRACTED
    assert data["draft"]["goal"] == "对齐岗位画像"


def test_recording_confirm_is_idempotent(test_client, auth_headers, monkeypatch) -> None:
    """重复确认 → **只落一条**沟通记录（顾问手滑点两次是常态）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    monkeypatch.setattr(
        "app.plugin.module_coach.recording.service.extract_communication_draft",
        _fake_extract_ok,
    )
    case_id = _create_case(test_client, auth_headers, f"重复确认客户-{uuid.uuid4().hex[:8]}")
    upload = _upload(test_client, auth_headers, case_id)
    recording_id = upload["body"]["data"]["id"]

    first = test_client.post(f"/coach/recording/{recording_id}/confirm", json={"case_id": case_id}, headers=auth_headers)
    second = test_client.post(f"/coach/recording/{recording_id}/confirm", json={"case_id": case_id}, headers=auth_headers)
    assert first.status_code in (200, 201), first.text
    assert second.status_code in (200, 201), second.text
    assert first.json()["data"]["id"] == second.json()["data"]["id"], "重复确认应返回同一条沟通记录"

    communications = test_client.get(f"/coach/case/communications/{case_id}", headers=auth_headers)
    assert communications.status_code == 200, communications.text
    ai_records = [item for item in communications.json()["data"] if item["kind"] == 1]
    assert len(ai_records) == 1, f"重复确认落了两条沟通记录：{ai_records}"


def test_recording_upload_rejects_oversized_file(test_client, auth_headers, monkeypatch) -> None:
    """超限文件 → 400（读进内存之前就拦住）。

    **必须把上限调小再传一个「内容合法但超限」的文件** ——
    否则撞上的是文件头校验，测的就不是大小这道闸门了。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    from app.plugin.module_coach.setting import coach_settings

    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    monkeypatch.setattr(coach_settings, "RECORDING_MAX_SIZE", 16)
    case_id = _create_case(test_client, auth_headers, f"超大客户-{uuid.uuid4().hex[:8]}")
    resp = test_client.post(
        "/coach/recording/upload",
        files={"file": ("big.wav", _wav_bytes(), MIME_WAV)},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    assert "超过" in resp.json()["msg"], f"拒绝理由必须是超限：{resp.text}"


def test_recording_upload_rejects_non_audio(test_client, auth_headers, monkeypatch) -> None:
    """非音频文件 → 400（文件头与声明类型也要对得上）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    case_id = _create_case(test_client, auth_headers, f"假音频客户-{uuid.uuid4().hex[:8]}")
    resp = test_client.post(
        "/coach/recording/upload",
        files={"file": ("x.pdf", b"%PDF-1.4\nnot audio", "application/pdf")},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text


def test_recording_confirm_writes_communication(test_client, auth_headers, monkeypatch) -> None:
    """确认草稿 → 落沟通记录（``kind=1`` AI 产出）+ 写 communication.created 事件。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    monkeypatch.setattr(
        "app.plugin.module_coach.recording.service.extract_communication_draft",
        _fake_extract_ok,
    )
    case_id = _create_case(test_client, auth_headers, f"确认客户-{uuid.uuid4().hex[:8]}")
    upload = _upload(test_client, auth_headers, case_id)
    recording_id = upload["body"]["data"]["id"]

    confirmed = test_client.post(
        f"/coach/recording/{recording_id}/confirm",
        json={"case_id": case_id},
        headers=auth_headers,
    )
    assert confirmed.status_code in (200, 201), confirmed.text
    comm = confirmed.json()["data"]
    assert comm["case_id"] == case_id
    assert comm["kind"] == 1, "AI 产出的沟通记录应标记 kind=1"
    assert comm["goal"] == "对齐岗位画像"
    assert comm["next_action"] == "改写项目描述"

    # 事件流里有 communication.created
    timeline = test_client.get(f"/coach/case/timeline/{case_id}", headers=auth_headers)
    assert timeline.status_code == 200, timeline.text
    types = [item["event_type"] for item in timeline.json()["data"]]
    assert "communication.created" in types, f"时间轴里应有 communication.created，实际 {types}"


async def _make_consultant(db, tag: str, name: str) -> tuple[UserModel, int]:
    """建一个 data_scope=1 角色的非超管顾问，并返回（用户, 管理员ID）。

    参数:
    - db (AsyncSession): 数据库会话。
    - tag (str): 用户名后缀。
    - name (str): 顾问昵称。

    返回:
    - tuple[UserModel, int]: 顾问用户与管理员用户 ID。
    """
    role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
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


async def test_recording_is_scope_checked(test_client) -> None:
    """越权案件 → 4xx（录音可见性随案件，G8）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    from app.plugin.module_coach.recording.service import RecordingService

    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user, admin_id = await _make_consultant(db, "rec-scope", "顾问辛")
            unrelated = CoachCaseModel(name="rec-unrelated", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(unrelated)
            await db.commit()
            try:
                auth = AuthSchema(
                    user=CoreUserSchema(
                        id=user.id,
                        username=user.username,
                        name=user.name,
                        dept_id=1,
                        is_superuser=False,
                    )
                )
                service = RecordingService(auth, db)
                with pytest.raises(CustomException):
                    await service.upload(case_id=unrelated.id, round_id=None, file=_FakeUpload())
            finally:
                await db.execute(delete(CoachRecordingModel).where(CoachRecordingModel.case_id == unrelated.id))
                await db.execute(delete(CoachCaseEventModel).where(CoachCaseEventModel.case_id == unrelated.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name == "rec-unrelated"))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()


async def test_recording_confirm_is_idempotent_under_concurrency(test_client, auth_headers, monkeypatch) -> None:
    """**两个并发确认** → 只落一条沟通记录（行锁真的挡住了竞态）。

    **为什么要有这条**：确认是「读已确认标记 → 落沟通记录 → 写标记」三步。
    若不串行化，两个并发确认（两个标签页 / 超时重试）都可能读到「未确认」→
    各落一条 —— 破的正是本设计要守的「事实数据不被重复写入」。
    做法：先读后锁 = 锁形虚设 → 必须**拿锁后在锁内重读**。

    **为什么在 service 层测**（而不是并发两个 HTTP 请求）：
    每个 HTTP 请求要占**两条**连接（鉴权一条 + 路由一条，
    见 ``app/core/dependencies.py:85``），而测试库连接池是
    ``POOL_SIZE=1 + MAX_OVERFLOW=1`` → 两个并发 HTTP 请求会**互相饿死**
    （池耗尽 → 30s 超时），那样测的是连接池、不是幂等。
    service 层两个协程各用自己的连接（``NullPool``），正好打到那三步上。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    import asyncio

    from app.plugin.module_coach.recording.service import RecordingService

    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    monkeypatch.setattr(
        "app.plugin.module_coach.recording.service.extract_communication_draft",
        _fake_extract_ok,
    )
    case_id = _create_case(test_client, auth_headers, f"并发确认客户-{uuid.uuid4().hex[:8]}")
    upload = _upload(test_client, auth_headers, case_id)
    recording_id = upload["body"]["data"]["id"]

    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            admin = (await db.execute(select(UserModel).where(UserModel.username == "admin"))).scalar_one()
            auth = AuthSchema(
                user=CoreUserSchema(
                    id=admin.id,
                    username=admin.username,
                    name=admin.name,
                    dept_id=1,
                    is_superuser=True,
                )
            )

        async def _confirm() -> int | None:
            """并发发起一次确认（自己的连接、自己的事务）。"""
            async with session_factory() as db:
                communication = await RecordingService(auth, db).confirm(
                    recording_id=recording_id,
                    case_id=case_id,
                )
                await db.commit()
                return communication.id

        results = await asyncio.gather(_confirm(), _confirm(), return_exceptions=True)
        assert all(not isinstance(item, Exception) for item in results), f"两次确认都该成功：{results}"
        comm_ids = [item for item in results if isinstance(item, int)]
        assert len(set(comm_ids)) == 1, f"并发确认落了两条沟通记录：{comm_ids}"

        communications = test_client.get(f"/coach/case/communications/{case_id}", headers=auth_headers)
        assert communications.status_code == 200, communications.text
        ai_records = [item for item in communications.json()["data"] if item["kind"] == 1]
        assert len(ai_records) == 1, f"并发确认落了两条沟通记录：{ai_records}"
    finally:
        await engine.dispose()


def test_recording_upload_rejects_forged_audio_header(test_client, auth_headers, monkeypatch) -> None:
    """**声明是音频、内容不是音频** → 400（文件头校验那道闸）。

    **为什么单独一条**：``content_type`` 是客户端可伪造的 —— 声明 ``audio/wav``
    却传 PDF 字节，只有靠**文件头**才拦得住。少了这道闸，「任意文件改个名就能
    存进存储适配器并送去转写」。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    case_id = _create_case(test_client, auth_headers, f"伪造音频客户-{uuid.uuid4().hex[:8]}")
    resp = test_client.post(
        "/coach/recording/upload",
        files={"file": ("fake.wav", b"%PDF-1.4\nnot audio at all", MIME_WAV)},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code == 400, resp.text
    assert "不符" in resp.json()["msg"], f"拒绝理由必须是「内容与类型不符」：{resp.text}"


def test_recording_confirm_rejects_wrong_case(test_client, auth_headers, monkeypatch) -> None:
    """确认时案件对不上 → 4xx（防串味：材料与案件必须一致）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - monkeypatch: pytest 夹具。
    """
    monkeypatch.setattr("app.plugin.module_coach.recording.service.build_asr_adapter", lambda: _FakeAdapter())
    monkeypatch.setattr(
        "app.plugin.module_coach.recording.service.extract_communication_draft",
        _fake_extract_ok,
    )
    case_id = _create_case(test_client, auth_headers, f"串味客户-{uuid.uuid4().hex[:8]}")
    other_case_id = _create_case(test_client, auth_headers, f"另一个客户-{uuid.uuid4().hex[:8]}")
    upload = _upload(test_client, auth_headers, case_id)
    recording_id = upload["body"]["data"]["id"]

    confirmed = test_client.post(
        f"/coach/recording/{recording_id}/confirm",
        json={"case_id": other_case_id},
        headers=auth_headers,
    )
    assert confirmed.status_code == 400, confirmed.text


async def test_recording_confirm_is_scope_checked(test_client) -> None:
    """越权确认 → 拒绝，且**不留下任何沟通行**（事实数据不被越权写入）。

    与 upload 的越权用例同款思路，但 confirm 是**写**端点 ——
    越权请求若落了沟通行，就等于往别人的案子里塞了一条「沟通事实」。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    from app.plugin.module_coach.case.communication_model import CoachCommunicationModel
    from app.plugin.module_coach.recording.service import RecordingService

    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user, admin_id = await _make_consultant(db, "rec-confirm", "顾问壬")
            unrelated = CoachCaseModel(name="rec-confirm-unrelated", stage=0, created_id=admin_id, owner_id=admin_id)
            db.add(unrelated)
            await db.flush()
            recording = CoachRecordingModel(
                case_id=unrelated.id,
                kind=1,
                file_name="call.wav",
                storage_path="recordings/x/call.wav",
                file_size=10,
                status=STATUS_EXTRACTED,
                extracted_json='{"goal": "越权目标", "discussed": "越权内容"}',
            )
            db.add(recording)
            await db.commit()
            try:
                auth = AuthSchema(
                    user=CoreUserSchema(
                        id=user.id,
                        username=user.username,
                        name=user.name,
                        dept_id=1,
                        is_superuser=False,
                    )
                )
                service = RecordingService(auth, db)
                with pytest.raises(CustomException):
                    await service.confirm(recording_id=recording.id, case_id=unrelated.id)
                # 闸门在任何 INSERT 之前触发 → 沟通行数为 0
                comm_count = (
                    await db.execute(
                        select(func.count())
                        .select_from(CoachCommunicationModel)
                        .where(CoachCommunicationModel.case_id == unrelated.id)
                    )
                ).scalar_one()
                assert comm_count == 0, f"越权确认竟然落了 {comm_count} 条沟通记录"
            finally:
                await db.execute(delete(CoachRecordingModel).where(CoachRecordingModel.case_id == unrelated.id))
                await db.execute(delete(CoachCaseEventModel).where(CoachCaseEventModel.case_id == unrelated.id))
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name == "rec-confirm-unrelated"))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()


class _FakeUpload:
    """假的 UploadFile（够 Service 读内容与文件名即可）。"""

    def __init__(self) -> None:
        self.filename = "call.wav"
        self.content_type = MIME_WAV
        self._content = _wav_bytes()

    async def read(self) -> bytes:
        """读内容。

        返回:
        - bytes: 文件字节。
        """
        return self._content

    async def close(self) -> None:
        """关闭（无操作）。"""
        return None


class _FakeAdapter:
    """假的 ASR 适配器（实现 ``transcribe``）。"""

    async def transcribe(self, path) -> _FakeAsrResult:
        """转写（返回固定文本）。

        参数:
        - path: 音频路径（忽略）。

        返回:
        - _FakeAsrResult: 转写结果。
        """
        return _FakeAsrResult()


class _FailingAdapter:
    """假的 ASR 适配器（转写失败）。"""

    async def transcribe(self, path) -> _FakeAsrResult:
        """转写（永远失败）。

        参数:
        - path: 音频路径（忽略）。

        返回:
        - _FakeAsrResult: 永远不会返回（抛异常）。

        异常:
        - RuntimeError: 模拟 ASR 端点不可达。
        """
        msg = "ASR 端点不可达"
        raise RuntimeError(msg)
