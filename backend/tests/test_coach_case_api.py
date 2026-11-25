"""coach 案件 HTTP 接口集成测试。"""

from __future__ import annotations

import os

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


def test_case_detail_not_found(test_client, auth_headers) -> None:
    base = _base(test_client)
    assert test_client.get(f"{base}/detail/99999999", headers=auth_headers).status_code in (400, 404)
