"""方法论引擎（rubric）HTTP 接口集成测试。

守护四件事：

1. **发布 → 读取闭环**：发布后 ``/current/{scene}`` 能拿到快照、``/list`` 能看到版本；
2. **生效版本唯一**：发布新版本后旧版本自动置为历史，同一场景下 ``status=1`` 恰好一条；
3. **幂等**：同一份内容重复发布不产生新行、不改动发布时间；
4. **G9 边界**：``POST /publish`` 管理员专属 —— 即使普通用户拿到了 ``module_coach:rubric:publish``
   权限串，也必须被管理员校验拦下（AI 不得自动发布方法论）。

需要真实 PostgreSQL：``RUN_INTEGRATION=1 TEST_DB_TYPE=postgres``。
"""

from __future__ import annotations

import asyncio
import os
import textwrap
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.plugin.module_coach.setting import coach_settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

RUBRIC_PERMISSIONS: tuple[str, ...] = (
    "module_coach:rubric:query",
    "module_coach:rubric:detail",
    "module_coach:rubric:publish",
    "module_coach:rubric:diff",
)

# 临时方法论资产：内容与仓库根的真实占位文件**不同**（checksum 必须不同），
# 否则「临时目录 → 真实目录」切换时幂等分支会误判成同一份内容。
TMP_V1 = textwrap.dedent("""
    scene: resume
    version: 1
    dimensions:
      - key: impact_quantification
        name: 成果量化
        weight: 0.6
        source_ref: "临时资产：成果量化"
        criteria:
          - level: 3
            desc: 每段经历含可验证的数字
          - level: 1
            desc: 全部为职责描述
      - key: narrative_consistency
        name: 叙事一致性
        weight: 0.4
        source_ref: "临时资产：叙事一致性"
        criteria:
          - level: 3
            desc: 时间线连续
          - level: 1
            desc: 时间线存在空档
""")

TMP_V2 = textwrap.dedent("""
    scene: resume
    version: 2
    dimensions:
      - key: impact_quantification
        name: 成果量化
        weight: 0.5
        source_ref: "临时资产：成果量化（改权重）"
        criteria:
          - level: 3
            desc: 每段经历含可验证的数字
          - level: 1
            desc: 全部为职责描述
      - key: narrative_consistency
        name: 叙事一致性
        weight: 0.4
        source_ref: "临时资产：叙事一致性"
        criteria:
          - level: 3
            desc: 时间线连续
          - level: 1
            desc: 时间线存在空档
      - key: job_alignment
        name: 岗位对齐
        weight: 0.1
        source_ref: "临时资产：岗位对齐"
        criteria:
          - level: 3
            desc: 卖点与 JD 一一对应
          - level: 1
            desc: 与 JD 无交集
""")


def _base(test_client) -> str:
    """从 OpenAPI 里定位 rubric 路由前缀。

    参数:
    - test_client: 应用 TestClient。

    返回:
    - str: 形如 ``/coach/rubric`` 的前缀。
    """
    paths = test_client.get("/openapi.json").json()["paths"]
    candidates = sorted(p for p in paths if "/coach/rubric" in p)
    if not candidates:
        pytest.skip("rubric 模块未注册路由")
    for p in candidates:
        if p.endswith("/list"):
            return p[: -len("/list")]
    return candidates[0].rsplit("/", 1)[0]


def asyncio_run(coro):
    """在同步测试里跑协程（与 pytest-asyncio 的事件循环隔离，避免跨循环复用连接池）。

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
    - password (str): 密码。

    返回:
    - dict[str, str]: Authorization 头。
    """
    resp = test_client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, f"{username} 登录失败: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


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


async def _grant_rubric_to_role(role_code: str) -> list[tuple[int, int]]:
    """给指定角色授予全部 rubric 权限串。

    参数:
    - role_code (str): 角色编码。

    返回:
    - list[tuple[int, int]]: 新增的 (role_id, menu_id)。
    """
    async with _db() as db:
        menus = (
            await db.execute(select(MenuModel).where(MenuModel.permission.in_(list(RUBRIC_PERMISSIONS))))
        ).scalars().all()
        role = await db.scalar(select(RoleModel).where(RoleModel.code == role_code))
        assert role is not None, f"角色 {role_code} 不存在"
        added: list[tuple[int, int]] = []
        for menu in menus:
            owned = await db.scalar(
                select(RoleMenusModel).where(RoleMenusModel.role_id == role.id, RoleMenusModel.menu_id == menu.id)
            )
            if owned is None:
                db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
                added.append((role.id, menu.id))
        await db.commit()
        return added


async def _revoke(role_menus: list[tuple[int, int]]) -> None:
    """撤销上面授予的权限（保持测试库干净）。"""
    if not role_menus:
        return
    async with _db() as db:
        for role_id, menu_id in role_menus:
            await db.execute(
                RoleMenusModel.__table__.delete().where(
                    RoleMenusModel.role_id == role_id, RoleMenusModel.menu_id == menu_id
                )
            )
        await db.commit()


def _write(root: Path, scene: str, version: int, raw: str) -> Path:
    """在临时方法论根目录下写版本文件。

    参数:
    - root (Path): 方法论根目录。
    - scene (str): 场景目录名。
    - version (int): 版本号。
    - raw (str): YAML 文本。

    返回:
    - Path: 文件路径。
    """
    path = root / scene / f"v{version}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")
    return path


def _restore_real_resume(test_client, auth_headers: dict[str, str]) -> None:
    """把 resume 场景重新发布为仓库根的真实资产，避免临时目录污染后续用例。"""
    base = _base(test_client)
    resp = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers)
    assert resp.status_code == 200, f"恢复真实 rubric 资产失败: {resp.text}"


# ============================================================
# 基础闭环
# ============================================================


def test_rubric_publish_current_and_list(test_client, auth_headers) -> None:
    """发布 → 读取闭环：current 返回快照，list 返回版本清单。"""
    base = _base(test_client)
    published = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers)
    assert published.status_code == 200, published.text
    data = published.json()["data"]
    assert data["scene"] == "resume"
    assert data["version"] == 1
    assert len(data["dimensions"]) == 3
    assert all(d["source_ref"] for d in data["dimensions"])
    assert data["checksum"]

    current = test_client.get(f"{base}/current/resume", headers=auth_headers)
    assert current.status_code == 200, current.text
    snap = current.json()["data"]
    assert snap["scene"] == "resume"
    assert len(snap["dimensions"]) == 3
    assert all(d["source_ref"] for d in snap["dimensions"])

    listing = test_client.get(f"{base}/list", params={"scene": "resume"}, headers=auth_headers)
    assert listing.status_code == 200, listing.text
    assert listing.json()["data"]["total"] >= 1


def test_rubric_unknown_scene_returns_error(test_client, auth_headers) -> None:
    """未知场景必须报错并带出场景名。"""
    base = _base(test_client)
    resp = test_client.get(f"{base}/current/nonexistent", headers=auth_headers)
    assert resp.status_code == 400, resp.text
    assert "nonexistent" in resp.json()["msg"]


def test_rubric_publish_rejects_path_outside_rubric_dir(test_client, auth_headers) -> None:
    """发布路径必须限定在方法论根目录内（不允许借发布接口读任意文件）。"""
    base = _base(test_client)
    resp = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "../../etc/passwd"}, headers=auth_headers)
    assert resp.status_code == 400, resp.text


def test_rubric_publish_rejects_scene_mismatch(test_client, auth_headers) -> None:
    """文件里的 scene 与发布场景不一致必须报错。"""
    base = _base(test_client)
    resp = test_client.post(f"{base}/publish", json={"scene": "call", "file_path": "resume/v1.yaml"}, headers=auth_headers)
    assert resp.status_code == 400, resp.text
    assert "resume" in resp.json()["msg"]


def test_rubric_publish_rejects_file_name_version_mismatch(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """文件名版本号与内容版本号对不上必须拒绝发布（否则发布记录的版本与资产脱节）。"""
    base = _base(test_client)
    _write(tmp_path, "resume", 5, TMP_V1)  # 文件名 v5.yaml，内容里写的是 version: 1
    with monkeypatch.context() as mp:
        mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
        resp = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v5.yaml"}, headers=auth_headers)
        assert resp.status_code == 400, resp.text
        assert "版本号不一致" in resp.json()["msg"]


# ============================================================
# 版本治理：生效唯一 / 幂等 / diff
# ============================================================


def test_rubric_publish_keeps_single_active_version(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """发布新版本后旧版本自动置为历史，同一场景下生效版本恰好一条。"""
    base = _base(test_client)
    _write(tmp_path, "resume", 1, TMP_V1)
    _write(tmp_path, "resume", 2, TMP_V2)
    try:
        with monkeypatch.context() as mp:
            mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
            first = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers)
            assert first.status_code == 200, first.text
            assert first.json()["data"]["status"] == 1

            second = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v2.yaml"}, headers=auth_headers)
            assert second.status_code == 200, second.text
            assert second.json()["data"]["version"] == 2
            assert second.json()["data"]["status"] == 1

            listing = test_client.get(f"{base}/list", params={"scene": "resume", "page_size": 100}, headers=auth_headers)
            assert listing.status_code == 200, listing.text
            items = listing.json()["data"]["items"]
            by_version = {item["version"]: item for item in items}
            assert by_version[1]["status"] == 0, "旧版本应自动置为历史"
            assert by_version[2]["status"] == 1
            assert sum(1 for item in items if item["status"] == 1) == 1, "同一场景下生效版本必须唯一"

            current = test_client.get(f"{base}/current/resume", headers=auth_headers)
            assert current.status_code == 200, current.text
            assert current.json()["data"]["version"] == 2
    finally:
        # 无论断言是否通过，都把 resume 场景恢复成仓库根的真实资产，避免污染后续用例
        _restore_real_resume(test_client, auth_headers)


def test_rubric_publish_is_idempotent(test_client, auth_headers) -> None:
    """同一份内容重复发布：不新增行、不改动发布时间。"""
    base = _base(test_client)
    first = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers)
    assert first.status_code == 200, first.text
    second = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers)
    assert second.status_code == 200, second.text
    assert first.json()["data"]["id"] == second.json()["data"]["id"], "重复发布不应新增版本行"
    assert first.json()["data"]["published_at"] == second.json()["data"]["published_at"], "幂等发布不应改动发布时间"


def test_rubric_diff_between_versions(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """版本 diff：能看出新增维度与权重变更。"""
    base = _base(test_client)
    _write(tmp_path, "resume", 1, TMP_V1)
    _write(tmp_path, "resume", 2, TMP_V2)
    try:
        with monkeypatch.context() as mp:
            mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
            assert test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers).status_code == 200
            assert test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v2.yaml"}, headers=auth_headers).status_code == 200

            diff = test_client.get(f"{base}/diff/resume", params={"from_version": 1, "to_version": 2}, headers=auth_headers)
            assert diff.status_code == 200, diff.text
            data = diff.json()["data"]
            assert data["scene"] == "resume"
            assert data["from_version"] == 1 and data["to_version"] == 2
            assert "job_alignment" in data["added"]
            assert [c["key"] for c in data["changed"]] == ["impact_quantification"]
            assert data["changed"][0]["weight_before"] == 0.6
            assert data["changed"][0]["weight_after"] == 0.5
            assert "narrative_consistency" in data["unchanged"]
    finally:
        _restore_real_resume(test_client, auth_headers)


# ============================================================
# G9：发布是管理员专属动作
# ============================================================


def test_rubric_publish_is_admin_only(test_client, auth_headers) -> None:
    """普通用户即便拿到发布权限串，也必须被管理员专属校验拦下（G9）。"""
    base = _base(test_client)
    granted = asyncio_run(_grant_rubric_to_role("USER"))
    try:
        user_headers = _login(test_client, "user", "123456")
        # 有权限串 → 查询类接口可用
        assert test_client.get(f"{base}/current/resume", headers=user_headers).status_code == 200
        # 但发布是管理员专属
        resp = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=user_headers)
        assert resp.status_code == 403, resp.text
        assert "仅平台管理员" in resp.json()["msg"]
    finally:
        asyncio_run(_revoke(granted))


def test_rubric_endpoints_require_permission(test_client) -> None:
    """没有 rubric 权限串的用户访问任何 rubric 接口都被拒。"""
    base = _base(test_client)
    user_headers = _login(test_client, "user", "123456")
    assert test_client.get(f"{base}/current/resume", headers=user_headers).status_code == 403
    assert test_client.get(f"{base}/list", params={"scene": "resume"}, headers=user_headers).status_code == 403
