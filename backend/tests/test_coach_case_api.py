"""coach 案件 HTTP 接口集成测试。"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.user.model import UserModel
from app.plugin.module_coach.case.communication_model import CoachCommunicationModel
from app.plugin.module_coach.case.round_model import CoachCaseRoundModel

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)


# ── 直连测试库（造「历史未归轮次」记录用）────────────────────────────────
# 历史记录**必须绕开 API** 造：现在的 API 走兜底，会自动归到最新一轮 —— 造不出
# 「round_id 为空」的历史行。


def _run(coro: Any) -> Any:
    """在同步测试里跑协程（与 pytest-asyncio 的事件循环隔离，避免跨循环复用连接池）。"""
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


async def _admin_id() -> int:
    """取库里 admin 的用户 ID（写历史记录时当写者）。"""
    async with _db() as db:
        return int((await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one())


async def _insert_loose_communication(case_id: int, discussed: str) -> int:
    """直接写库造一条「未归轮次」的**历史**沟通记录（``round_id`` 为空）。

    参数:
    - case_id (int): 所属案件 ID。
    - discussed (str): 沟通内容原文（用来断言「内容一字未改」）。

    返回:
    - int: 新造的那条沟通记录 ID。
    """
    admin_id = await _admin_id()
    async with _db() as db:
        comm = CoachCommunicationModel(
            case_id=case_id,
            round_id=None,
            kind=0,
            discussed=discussed,
            created_id=admin_id,
        )
        db.add(comm)
        await db.commit()
        return int(comm.id)


async def _cleanup_case_rows(case_id: int) -> None:
    """清掉本用例造出来的沟通记录与轮次（案件本身走删除接口）。"""
    async with _db() as db:
        await db.execute(delete(CoachCommunicationModel).where(CoachCommunicationModel.case_id == case_id))
        await db.execute(delete(CoachCaseRoundModel).where(CoachCaseRoundModel.case_id == case_id))
        await db.commit()


def _base(test_client) -> str:
    paths = test_client.get("/openapi.json").json()["paths"]
    candidates = sorted(p for p in paths if "/coach/case" in p)
    if not candidates:
        # 路由没注册 = 接口不存在 = 硬失败，不能静默跳过
        # （「跳过」会让「路由注册失效」伪装成「测试通过」，掩盖真实故障）。
        pytest.fail("coach 模块未注册路由")
    for p in candidates:
        if p.endswith("/list"):
            return p[: -len("/list")]
    return candidates[0].rsplit("/", 1)[0]


def test_case_crud_api(test_client, auth_headers) -> None:
    base = _base(test_client)
    payload = {"name": "张三", "job_title": "后端工程师", "job_company": "某公司", "jd_text": "要求 5 年 Python"}
    created = test_client.post(f"{base}/create", json=payload, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    data = created.json()["data"]
    oid = data["id"]
    try:
        assert data["stage"] == 0
        detail = test_client.get(f"{base}/detail/{oid}", headers=auth_headers)
        assert detail.status_code == 200
        assert detail.json()["data"]["name"] == "张三"
        listing = test_client.get(f"{base}/list", params={"page_no": 1, "page_size": 10}, headers=auth_headers)
        assert listing.status_code == 200 and listing.json()["data"]["total"] >= 1
        staged = test_client.patch(f"{base}/stage/{oid}", json={"stage": 1}, headers=auth_headers)
        assert staged.status_code == 200 and staged.json()["data"]["stage"] == 1
    finally:
        assert test_client.request("DELETE", f"{base}/delete", json=[oid], headers=auth_headers).status_code == 200


def test_case_list_can_filter_by_ids(test_client, auth_headers) -> None:
    """案件列表支持按**id 集合**过滤（待办卡下钻用）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    base = _base(test_client)
    tag = uuid.uuid4().hex[:8]
    ids: list[int] = []
    for index in range(2):
        created = test_client.post(f"{base}/create", json={"name": f"下钻客户-{tag}-{index}"}, headers=auth_headers)
        assert created.status_code in (200, 201), created.text
        ids.append(int(created.json()["data"]["id"]))
    try:
        hit = test_client.get(f"{base}/list", params=[("ids", str(ids[0])), ("ids", str(ids[1]))], headers=auth_headers)
        assert hit.status_code == 200, hit.text
        hit_ids = {item["id"] for item in hit.json()["data"]["items"]}
        assert ids[0] in hit_ids and ids[1] in hit_ids, "按 id 集合查应命中这两个案件"

        single = test_client.get(f"{base}/list", params=[("ids", str(ids[0]))], headers=auth_headers)
        assert single.status_code == 200, single.text
        single_ids = {item["id"] for item in single.json()["data"]["items"]}
        assert single_ids == {ids[0]}, f"按单个 id 查只应命中一个案件，实际 {single_ids}"
    finally:
        test_client.request("DELETE", f"{base}/delete", json=ids, headers=auth_headers)


def test_case_list_carries_round_count(test_client, auth_headers) -> None:
    """案件列表要带出「已沟通轮次数」（猎头要一眼看出这个人聊了几轮）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    base = _base(test_client)
    tag = uuid.uuid4().hex[:8]
    created = test_client.post(f"{base}/create", json={"name": f"轮次计数-{tag}"}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    oid = int(created.json()["data"]["id"])

    def _row() -> dict:
        listing = test_client.get(f"{base}/list", params=[("ids", str(oid))], headers=auth_headers)
        assert listing.status_code == 200, listing.text
        items = listing.json()["data"]["items"]
        assert len(items) == 1, items
        return items[0]

    try:
        assert int(_row()["round_count"]) == 0, "还没聊过的案件轮次数应为 0"
        for _ in range(2):
            created_round = test_client.post(f"{base}/rounds", json={"case_id": oid}, headers=auth_headers)
            assert created_round.status_code in (200, 201), created_round.text
        assert int(_row()["round_count"]) == 2, "两轮沟通后轮次数应为 2"
    finally:
        test_client.request("DELETE", f"{base}/delete", json=[oid], headers=auth_headers)


def test_case_detail_not_found(test_client, auth_headers) -> None:
    base = _base(test_client)
    assert test_client.get(f"{base}/detail/99999999", headers=auth_headers).status_code in (400, 404)


def test_case_list_defaults_to_newest_first(test_client, auth_headers) -> None:
    """案件列表默认「**最新创建在前**」；客户端显式传 ``order_by`` 时照它的来。

    这是**实测过的真实缺陷**：底座 ``PaginationQueryParam.order_by`` 的校验器把
    ``None`` 规整成 ``[{"id": "asc"}]``（``app/core/base_schema.py:151-152``），
    coach 案件 controller 原样下传 → **覆盖掉** ``CaseService.page`` 自己的默认
    ``{"id": "desc"}`` → 列表永远按 id 升序 → **新建的案件沉到最后一页**
    （工作台那条「最近更新在前」是 T7 修过的，列表这条当时漏了）。
    """
    base = _base(test_client)
    tag = uuid.uuid4().hex[:8]
    first = test_client.post(f"{base}/create", json={"name": f"排序甲-{tag}"}, headers=auth_headers)
    second = test_client.post(f"{base}/create", json={"name": f"排序乙-{tag}"}, headers=auth_headers)
    assert first.status_code in (200, 201), first.text
    assert second.status_code in (200, 201), second.text
    first_id = int(first.json()["data"]["id"])
    second_id = int(second.json()["data"]["id"])
    try:
        # ① 默认：刚建的那个（最新）必须排第一
        listing = test_client.get(f"{base}/list", params={"page_no": 1, "page_size": 10}, headers=auth_headers)
        assert listing.status_code == 200, listing.text
        items = listing.json()["data"]["items"]
        assert items, "案件列表不得为空（刚建了两个案件）"
        assert int(items[0]["id"]) == second_id, (
            f"默认必须最新创建在前（新建的案件要一眼看得见），实际第一条是 {items[0]['id']}"
        )

        # ② 客户端**显式**指定 id 升序 → 照它的来（返回按 id 升序，且最新案件不在第一条）
        asc = test_client.get(
            f"{base}/list",
            params={"page_no": 1, "page_size": 10, "order_by": '[{"id":"asc"}]'},
            headers=auth_headers,
        )
        assert asc.status_code == 200, asc.text
        asc_ids = [int(item["id"]) for item in asc.json()["data"]["items"]]
        assert asc_ids == sorted(asc_ids), f"客户端显式指定 id 升序时必须照它的来，实际顺序 {asc_ids}"
        assert asc_ids[0] != second_id, "默认不得覆盖客户端显式指定的排序（最新案件不该排在升序第一条）"
    finally:
        assert test_client.request(
            "DELETE", f"{base}/delete", json=[first_id, second_id], headers=auth_headers
        ).status_code == 200


def test_communication_without_round_falls_back_to_latest_round(test_client, auth_headers) -> None:
    """录入沟通记录**不带** ``round_id`` → 落到该案件的**最新一轮**。

    这是**实测过的真实缺陷**：UI 的「录入沟通记录 / 上传材料 / 确认草稿」三条链路
    都不传轮次 → 沟通记录全落成「未归轮次」→ 候选人档案页**每一轮下面都是空的**，
    所有对话堆在页面最底部的「未归轮次的沟通」区，还分不清哪条属于第几轮。

    修法：前端可选轮次（默认最新一轮）+ 后端兜底归最新轮（本用例守后半段）。
    """
    base = _base(test_client)
    tag = uuid.uuid4().hex[:8]
    created = test_client.post(f"{base}/create", json={"name": f"归轮次-{tag}"}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    case_id = int(created.json()["data"]["id"])
    try:
        # 建两轮（第 2 轮 = 最新一轮）
        round_ids: list[int] = []
        for index in range(2):
            round_resp = test_client.post(
                f"{base}/rounds",
                json={"case_id": case_id, "goal": f"第{index + 1}轮目标"},
                headers=auth_headers,
            )
            assert round_resp.status_code in (200, 201), round_resp.text
            round_ids.append(int(round_resp.json()["data"]["id"]))

        # ① 不带 round_id → 落到最新一轮（第 2 轮）
        comm = test_client.post(
            f"{base}/communications",
            json={"case_id": case_id, "kind": 0, "discussed": "归轮次守护内容"},
            headers=auth_headers,
        )
        assert comm.status_code in (200, 201), comm.text
        assert comm.json()["data"]["round_id"] == round_ids[1], (
            "不带轮次时必须兜底到**最新一轮** —— 否则这条沟通在档案页按轮次看不到"
        )

        # ② 显式带 round_id（第 1 轮）→ 照它的来（兜底不得覆盖显式意图）
        explicit = test_client.post(
            f"{base}/communications",
            json={"case_id": case_id, "round_id": round_ids[0], "kind": 0, "discussed": "第 1 轮补录"},
            headers=auth_headers,
        )
        assert explicit.status_code in (200, 201), explicit.text
        assert explicit.json()["data"]["round_id"] == round_ids[0], "显式指定第 1 轮必须被尊重"
    finally:
        assert test_client.request("DELETE", f"{base}/delete", json=[case_id], headers=auth_headers).status_code == 200


def test_new_communication_fallback_keeps_historical_loose_records(test_client, auth_headers) -> None:
    """新沟通走兜底后，历史「未归轮次」记录**仍存在，且内容不变**。

    用户 2026-11-29 明确：「历史『未归轮次』记录直接删掉 —— 这个是**现在的动作**，
    不是机制，后续上线后**不要删数据**」。

    服务层那条守护（``test_coach_communication_round_binding.py::
    test_fallback_does_not_touch_existing_loose_communications``）守的是服务层口径；
    本条守**HTTP 口径**：兜底归轮只发生在**写入那一刻**，绝不能顺手把历史记录
    **删掉 / 改掉 / 补归到某一轮**（那是改历史数据）。

    历史记录**绕开 API 直写库**造 —— 现在的 API 会兜底归轮，造不出「轮次为空」的行。
    """
    base = _base(test_client)
    tag = uuid.uuid4().hex[:8]
    created = test_client.post(f"{base}/create", json={"name": f"历史留存-{tag}"}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    case_id = int(created.json()["data"]["id"])
    round_resp = test_client.post(
        f"{base}/rounds",
        json={"case_id": case_id, "goal": "第1轮目标"},
        headers=auth_headers,
    )
    assert round_resp.status_code in (200, 201), round_resp.text
    round_id = int(round_resp.json()["data"]["id"])

    historical_text = "历史未归轮次的沟通内容"
    historical_id = _run(_insert_loose_communication(case_id, historical_text))
    try:
        # ① 新沟通走兜底 → 落到最新一轮
        new_comm = test_client.post(
            f"{base}/communications",
            json={"case_id": case_id, "kind": 0, "discussed": "新沟通内容"},
            headers=auth_headers,
        )
        assert new_comm.status_code in (200, 201), new_comm.text
        assert new_comm.json()["data"]["round_id"] == round_id, "新沟通应兜底到最新一轮"

        # ② 历史那条：还在、轮次仍为空、内容一字未改
        listing = test_client.get(f"{base}/communications/{case_id}", headers=auth_headers)
        assert listing.status_code == 200, listing.text
        items = {int(item["id"]): item for item in listing.json()["data"]}
        assert historical_id in items, "历史『未归轮次』记录不得被删掉"
        assert items[historical_id]["round_id"] is None, (
            "历史记录不得被兜底补归到某一轮 —— 那是**改历史数据**，上线后一律不做"
        )
        assert items[historical_id]["discussed"] == historical_text, "历史记录的内容一字未改"
    finally:
        _run(_cleanup_case_rows(case_id))
        assert test_client.request("DELETE", f"{base}/delete", json=[case_id], headers=auth_headers).status_code == 200
