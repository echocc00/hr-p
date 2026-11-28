"""coach 案件 HTTP 接口集成测试。"""

from __future__ import annotations

import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)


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
