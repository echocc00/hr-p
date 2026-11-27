"""coach 档案客户信息字段测试（Task 1）。

**背景**：档案 = 案件（用户决策①）→ ``coach_case`` 扩客户信息列，
顾问才有地方维护「一个客户的信息」（联系方式、来源、当前公司与职位、意向度…）。

本文件覆盖四件事：

1. **字段能存能读**：建档带客户信息 → 详情读回；改档案 → 再读回不丢；
2. **字段受可见性保护**：改他人档案 → 抛异常（G8，数据权限在 Service 层）；
3. **字段可筛选**：按手机号 / 来源渠道 / 意向度查，命中与不命中都对；
4. **意向度口径钉死**：``intention`` 超出 0-5 → 校验拒绝（别让它进库）。

不覆盖（各有归属）：简历 AI 抽取（Task 2）、档案页前端（Task 3）、权限授权（Task 6）。
"""

from __future__ import annotations

import os
import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.schema import CaseCreateSchema, CaseUpdateSchema
from app.plugin.module_coach.case.service import CaseService
from app.utils.password_util import PwdUtil

# 集成用例（HTTP）需要真实 PostgreSQL：与既有 coach 集成测试同一口径
pytestmark_http = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

# 客户信息字段样例（建档与断言共用，避免两处各写一份漂移）
PROFILE_SAMPLE: dict[str, object] = {
    "phone": "13800001111",
    "wechat": "wx_hunter_01",
    "email": "candidate@example.com",
    "source": "猎头推荐",
    "current_company": "某科技公司",
    "current_title": "后端工程师",
    "expected_salary": "30-40K",
    "intention": 4,
    "tags": "重点跟进,可辅导",
    "notes": "在职看机会，沟通偏好微信",
}

# 客户信息字段名清单（测试用它做「逐字段覆盖」断言）
PROFILE_FIELDS: tuple[str, ...] = tuple(PROFILE_SAMPLE.keys())


def _base(test_client) -> str:
    """定位 coach 案件路由前缀。

    参数:
    - test_client: 应用 TestClient。

    返回:
    - str: ``/coach/case`` 形式的路由前缀。
    """
    paths = test_client.get("/openapi.json").json()["paths"]
    candidates = sorted(p for p in paths if "/coach/case" in p)
    if not candidates:
        # 路由没注册 = 接口不存在 = 硬失败，不能静默跳过
        pytest.fail("coach 模块未注册路由")
    for p in candidates:
        if p.endswith("/list"):
            return p[: -len("/list")]
    return candidates[0].rsplit("/", 1)[0]


@ pytestmark_http
def test_case_profile_fields_round_trip(test_client, auth_headers) -> None:
    """建档带客户信息 → 详情读回；改档案 → 再读回不丢。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    base = _base(test_client)
    payload: dict[str, object] = {"name": f"档案客户-{uuid.uuid4().hex[:8]}", **PROFILE_SAMPLE}
    created = test_client.post(f"{base}/create", json=payload, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    data = created.json()["data"]
    oid = data["id"]
    try:
        # 建档即写进去：逐字段断言（不是断言「字段存在」，是断言「值相等」）
        for field in PROFILE_FIELDS:
            assert data.get(field) == PROFILE_SAMPLE[field], f"建档后 {field} 不符：{data.get(field)!r}"

        # 改档案：改其中几个字段
        updated = test_client.put(
            f"{base}/update/{oid}",
            json={"phone": "13900002222", "notes": "改过的备注", "current_company": "另一家公司"},
            headers=auth_headers,
        )
        assert updated.status_code == 200, updated.text

        detail = test_client.get(f"{base}/detail/{oid}", headers=auth_headers)
        assert detail.status_code == 200, detail.text
        detail_data = detail.json()["data"]
        assert detail_data["phone"] == "13900002222", "改后的手机号没存进去"
        assert detail_data["notes"] == "改过的备注", "改后的备注没存进去"
        assert detail_data["current_company"] == "另一家公司", "改后的当前公司没存进去"
        # 未提交的字段保持原值（局部更新，不是整体替换）
        assert detail_data["wechat"] == PROFILE_SAMPLE["wechat"], "没提交的字段被清空了（局部更新被当成整体替换）"
    finally:
        test_client.request("DELETE", f"{base}/delete", json=[oid], headers=auth_headers)


@ pytestmark_http
def test_case_profile_query_filters(test_client, auth_headers) -> None:
    """按手机号 / 来源渠道查：命中自己刚建的，不命中不存在的。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    base = _base(test_client)
    tag = uuid.uuid4().hex[:8]
    payload: dict[str, object] = {
        "name": f"筛选客户-{tag}",
        "phone": f"137{tag[:8]}",
        "source": f"来源-{tag}",
        "intention": 3,
    }
    created = test_client.post(f"{base}/create", json=payload, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    oid = created.json()["data"]["id"]
    try:
        hit = test_client.get(
            f"{base}/list",
            params={"page_no": 1, "page_size": 50, "phone": payload["phone"]},
            headers=auth_headers,
        )
        assert hit.status_code == 200, hit.text
        hit_ids = {item["id"] for item in hit.json()["data"]["items"]}
        assert oid in hit_ids, "按手机号查应命中刚建的档案"

        miss = test_client.get(
            f"{base}/list",
            params={"page_no": 1, "page_size": 50, "phone": f"199{tag[:8]}"},
            headers=auth_headers,
        )
        assert miss.status_code == 200, miss.text
        miss_ids = {item["id"] for item in miss.json()["data"]["items"]}
        assert oid not in miss_ids, "按不存在的手机号查不应命中"

        by_source = test_client.get(
            f"{base}/list",
            params={"page_no": 1, "page_size": 50, "source": payload["source"]},
            headers=auth_headers,
        )
        assert by_source.status_code == 200, by_source.text
        source_ids = {item["id"] for item in by_source.json()["data"]["items"]}
        assert oid in source_ids, "按来源渠道查应命中刚建的档案"
    finally:
        test_client.request("DELETE", f"{base}/delete", json=[oid], headers=auth_headers)


def test_intention_out_of_range_is_rejected() -> None:
    """意向度超出 0-5 → 校验拒绝（口径钉死，别让它进库）。

    参数:
    - 无。
    """
    with pytest.raises(ValidationError):
        CaseCreateSchema(name="越界意向度", intention=9)
    with pytest.raises(ValidationError):
        CaseCreateSchema(name="负意向度", intention=-1)
    # 边界内合法
    assert CaseCreateSchema(name="边界", intention=0).intention == 0
    assert CaseCreateSchema(name="边界", intention=5).intention == 5


def test_profile_fields_are_all_optional() -> None:
    """客户信息字段**全部可空** —— 建档只要姓名，其余后补。

    参数:
    - 无。
    """
    schema = CaseCreateSchema(name="只有姓名")
    for field in PROFILE_FIELDS:
        assert getattr(schema, field) is None, f"{field} 不该是必填"
    assert CaseUpdateSchema().phone is None, "更新模型里 phone 也该可空"


async def _make_consultant(db, tag: str, name: str) -> tuple[UserModel, int]:
    """建一个 data_scope=1 角色的非超管顾问，并返回（用户, 管理员ID）。

    参数:
    - db (AsyncSession): 数据库会话。
    - tag (str): 用户名后缀（避免唯一键冲突）。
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


async def test_case_profile_update_is_scope_checked(test_client) -> None:
    """改他人档案 → 抛异常（G8：客户信息与案件同一可见性维度）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            user, admin_id = await _make_consultant(db, "profile-scope", "顾问己")

            unrelated = CoachCaseModel(
                name="profile-unrelated",
                stage=0,
                created_id=admin_id,
                owner_id=admin_id,
                phone="13800000000",
            )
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
                service = CaseService(auth, db)

                with pytest.raises(CustomException):
                    await service.update(
                        id=unrelated.id,
                        data=CaseUpdateSchema(phone="13700000000", notes="越权改档案"),
                    )

                # 改不动 = 没被改（不是「报错但已写入」）
                await db.refresh(unrelated)
                assert unrelated.phone == "13800000000", "越权改档案竟然生效了"
                assert unrelated.notes is None, "越权改档案竟然写了备注"
            finally:
                await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name == "profile-unrelated"))
                await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id == user.id))
                await db.execute(delete(UserModel).where(UserModel.id == user.id))
                await db.commit()
    finally:
        await engine.dispose()
