"""方法论引擎（rubric）HTTP 接口集成测试。

守护十件事：

1. **发布 → 读取闭环**：发布后 ``/current/{scene}`` 能拿到快照、``/list`` 能看到版本；
2. **生效版本唯一**：发布新版本后旧版本自动置为历史，同一场景下 ``status=1`` 恰好一条；
3. **幂等**：同一份内容重复发布不产生新行、不改动发布时间；
4. **G9 边界**：``POST /publish`` 管理员专属 —— 即使普通用户拿到了 ``module_coach:rubric:publish``
   权限串，也必须被管理员校验拦下（AI 不得自动发布方法论）；
5. **路径根目录约束**：越界发布必须被拒（根外合法 YAML / ``..`` 逃逸 / 符号链接 / 同前缀兄弟目录），
   且拒绝理由必须是「路径越界」而不是「YAML 不合法」；
6. **checksum 漂移**：已发布版本的文件被绕过发布直接改动后，``/current`` 与 ``/diff`` 必须报错 ——
   「已发布版本不可悄悄漂移」这条承诺要有牙齿；
7. **入库路径是相对路径**（G1）：``/list`` 返回的 ``file_path`` 不带宿主机绝对路径；
8. **闸门与权限串口径一致**：持 ``ADMIN`` 角色的非超管用户能发布（与 ``initialize.py`` 的授权矩阵一致）；
9. **启用中角色过滤**：管理员角色被停用后，其**存量会话**的发布权必须被收回（403）——
   服务层 ``has_admin_role`` 的 ``status = 0`` 谓词是唯一的收回点；
10. **未发布过版本拒绝参与对比**：磁盘上存在但从未发布的版本不得进 ``/diff``（400）；
11. **同版本号重发布留痕**：内容指纹变了却复用同一版本号 → 必须打显式 warning
    （覆盖原发布记录，原始内容不保留）。

需要真实 PostgreSQL：``RUN_INTEGRATION=1 TEST_DB_TYPE=postgres``。
"""

from __future__ import annotations

import asyncio
import os
import textwrap
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.setting import coach_settings
from app.utils.password_util import PwdUtil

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


TMP_CALL_V1 = textwrap.dedent("""
    scene: call
    version: 1
    dimensions:
      - key: call_competency
        name: 提问深度
        weight: 1.0
        source_ref: "临时资产：提问深度"
        criteria:
          - level: 3
            desc: 问题直击能力边界
          - level: 1
            desc: 只问职责范围
""")

# 一份**从未发布过**的磁盘文件（只在磁盘写，不发布）：用于钉住
# 「未发布过的版本不得参与版本对比」这条语义。
TMP_CALL_V3 = textwrap.dedent("""
    scene: call
    version: 3
    dimensions:
      - key: call_competency
        name: 提问深度
        weight: 1.0
        source_ref: "临时资产：从未发布过的版本"
        criteria:
          - level: 3
            desc: 问题直击能力边界
          - level: 1
            desc: 只问职责范围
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
        # 路由没注册 = 接口不存在 = 硬失败，不能静默跳过
        # （「跳过」会让「路由注册失效」伪装成「测试通过」，掩盖真实故障）。
        pytest.fail("rubric 模块未注册路由")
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


async def _create_admin_role_user(username: str, role_code: str = "ADMIN") -> int:
    """建一个「非超管但挂管理员角色」的用户。

    用途：验证服务层闸门与 ``initialize.py`` 的授权矩阵口径一致 ——
    ``module_coach:rubric:publish`` 授给了 ADMIN + SUPER_ADMIN 两个角色，
    服务层若只认 ``is_superuser``，就会出现「有权限串却被 403」的矛盾。

    参数:
    - username (str): 用户名（登录用）。
    - role_code (str): 挂的角色编码。

    返回:
    - int: 新建用户 ID。
    """
    async with _db() as db:
        role = await db.scalar(select(RoleModel).where(RoleModel.code == role_code))
        assert role is not None, f"角色 {role_code} 不存在"
        user = UserModel(
            username=username,
            password=await PwdUtil.ahash_password("123456"),
            name="非超管管理员",
            is_superuser=False,
            status=0,
        )
        db.add(user)
        await db.flush()
        db.add(UserRolesModel(user_id=user.id, role_id=role.id))
        await db.commit()
        return user.id


async def _delete_user(user_id: int) -> None:
    """删除测试用户及其角色关联（保持测试库干净）。

    参数:
    - user_id (int): 用户 ID。
    """
    async with _db() as db:
        await db.execute(UserRolesModel.__table__.delete().where(UserRolesModel.user_id == user_id))
        await db.execute(UserModel.__table__.delete().where(UserModel.id == user_id))
        await db.commit()


async def _set_role_status(role_code: str, status: int) -> None:
    """把指定角色的启用状态置为给定值（0=启用，1=停用）。

    ⚠️ 角色状态是**全局**的 —— 调用方必须在 ``finally`` 里复原成 0，
    否则会污染同库后续用例（角色一停用，所有依赖该角色的用户都会被收回权限）。

    参数:
    - role_code (str): 角色编码。
    - status (int): 目标状态（0=启用，1=停用）。
    """
    async with _db() as db:
        await db.execute(update(RoleModel).where(RoleModel.code == role_code).values(status=status))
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


class _WarningSink:
    """临时 loguru sink：收集 WARN 及以上日志文本。"""

    def __init__(self) -> None:
        self.records: list[str] = []

    def __call__(self, message: Any) -> None:
        self.records.append(message.record["message"] if hasattr(message, "record") else str(message))

    def text(self) -> str:
        return "\n".join(self.records)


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
    items = listing.json()["data"]["items"]
    assert listing.json()["data"]["total"] >= 1
    # G1：入库路径必须是相对路径 —— 容器（/app/rubric）与本地（仓库根 rubric/）绝对路径不同
    for item in items:
        assert not item["file_path"].startswith("/"), f"入库路径必须是相对路径，实际 {item['file_path']}"


def test_rubric_unknown_scene_returns_error(test_client, auth_headers) -> None:
    """未知场景必须报错并带出场景名。"""
    base = _base(test_client)
    resp = test_client.get(f"{base}/current/nonexistent", headers=auth_headers)
    assert resp.status_code == 400, resp.text
    assert "nonexistent" in resp.json()["msg"]


def test_rubric_publish_rejects_path_outside_rubric_dir(test_client, auth_headers) -> None:
    """发布路径必须限定在方法论根目录内（不允许借发布接口读任意文件）。

    断言错误文案含「方法论目录内」：只断言 400 无法区分「被路径约束拒绝」与
    「被 YAML 合法性校验拒绝」——``../../etc/passwd`` 在**没有**路径约束时同样是 400。
    """
    base = _base(test_client)
    resp = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "../../etc/passwd"}, headers=auth_headers)
    assert resp.status_code == 400, resp.text
    assert "方法论目录内" in resp.json()["msg"]


def test_rubric_publish_rejects_valid_rubric_outside_root(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """根目录外的**合法**方法论文件也必须被拒（排除「因为 YAML 不合法才被拒」的伪通过）。

    这是路径根目录约束最关键的一条守护：根外文件若能被发布，根外 YAML 就会被
    登记成「生效方法论」（HTTP 200），接口即被证实可被利用。
    """
    base = _base(test_client)
    root = tmp_path / "rubric_root"
    outside_file = _write(tmp_path / "outside_root", "call", 1, TMP_CALL_V1)
    with monkeypatch.context() as mp:
        mp.setattr(coach_settings, "RUBRIC_DIR", root)
        # ① 绝对路径指向根外；② 用 .. 从根内相对逃逸 —— 两种形态都必须被拒
        for file_path in (str(outside_file), "../outside_root/call/v1.yaml"):
            resp = test_client.post(f"{base}/publish", json={"scene": "call", "file_path": file_path}, headers=auth_headers)
            assert resp.status_code == 400, f"{file_path} 应被路径约束拒绝: {resp.text}"
            assert "方法论目录内" in resp.json()["msg"], f"{file_path} 的拒绝理由必须是路径越界: {resp.text}"


def test_rubric_publish_rejects_symlink_pointing_outside_root(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """根内指向根外的符号链接必须被拒（路径约束要按解析后的真实路径判定）。"""
    base = _base(test_client)
    root = tmp_path / "rubric_root"
    outside_file = _write(tmp_path / "outside_root", "call", 1, TMP_CALL_V1)
    link = root / "call" / "v1.yaml"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside_file)
    with monkeypatch.context() as mp:
        mp.setattr(coach_settings, "RUBRIC_DIR", root)
        resp = test_client.post(f"{base}/publish", json={"scene": "call", "file_path": "call/v1.yaml"}, headers=auth_headers)
    assert resp.status_code == 400, resp.text
    assert "方法论目录内" in resp.json()["msg"]


def test_rubric_publish_rejects_sibling_dir_with_same_prefix(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """同前缀兄弟目录（``<root>_evil``）必须被拒 —— 按**路径分量**判定，不是字符串前缀。

    若实现写成 ``str(path).startswith(str(root))``，``<root>_evil/...`` 会被误放行。
    """
    base = _base(test_client)
    root = tmp_path / "rubric"
    sibling_file = _write(tmp_path / "rubric_evil", "call", 1, TMP_CALL_V1)
    with monkeypatch.context() as mp:
        mp.setattr(coach_settings, "RUBRIC_DIR", root)
        resp = test_client.post(f"{base}/publish", json={"scene": "call", "file_path": str(sibling_file)}, headers=auth_headers)
    assert resp.status_code == 400, resp.text
    assert "方法论目录内" in resp.json()["msg"]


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
# 已发布版本不可悄悄漂移（checksum 守护）
# ============================================================


def test_rubric_current_detects_published_file_drift(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """发布后绕过发布接口直接改磁盘文件 → ``/current`` 必须报错。

    「已发布版本不可悄悄漂移」是 ``rubric/README.md`` 对外承诺的防线，
    没有这条用例，删掉 checksum 校验也不会有任何测试报警。
    """
    base = _base(test_client)
    _write(tmp_path, "resume", 1, TMP_V1)
    try:
        with monkeypatch.context() as mp:
            mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
            published = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers)
            assert published.status_code == 200, published.text

            # 绕过发布接口，直接改磁盘上的 YAML
            (tmp_path / "resume" / "v1.yaml").write_text(
                TMP_V1.replace("临时资产：成果量化", "偷改过的出处"),
                encoding="utf-8",
            )

            current = test_client.get(f"{base}/current/resume", headers=auth_headers)
            assert current.status_code == 400, current.text
            assert "已变更" in current.json()["msg"]
    finally:
        _restore_real_resume(test_client, auth_headers)


def test_rubric_diff_detects_published_file_drift(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """版本对比不得展示「发布后被改动过」的磁盘内容（未审批内容不进审计视图）。

    ``/diff`` 若只读盘不比对发布记录，篡改后、**从未被发布/审批**的内容会原样出现在
    对比结果里，管理员据此评审会误判「这次改了什么」。
    """
    base = _base(test_client)
    _write(tmp_path, "resume", 1, TMP_V1)
    _write(tmp_path, "resume", 2, TMP_V2)
    try:
        with monkeypatch.context() as mp:
            mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
            assert test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers).status_code == 200
            assert test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v2.yaml"}, headers=auth_headers).status_code == 200

            # 绕过发布接口，篡改已发布的 v1
            (tmp_path / "resume" / "v1.yaml").write_text(
                TMP_V1.replace("临时资产：成果量化", "篡改后从未发布"),
                encoding="utf-8",
            )

            diff = test_client.get(f"{base}/diff/resume", params={"from_version": 1, "to_version": 2}, headers=auth_headers)
            assert diff.status_code == 400, diff.text
            assert "已变更" in diff.json()["msg"]
            assert "篡改后从未发布" not in diff.text, "漂移内容不得出现在对比结果里"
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


def test_rubric_publish_allows_non_superuser_with_admin_role(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """持 ADMIN 角色的非超管用户应能发布 —— 闸门口径必须与权限串授予范围一致。

    ``initialize.py`` 把 ``module_coach:rubric:publish`` 授给 ADMIN + SUPER_ADMIN；
    服务层若只认 ``is_superuser``，将来给非超管挂 ADMIN 角色就会出现
    「底座放行、服务层 403」两个互相矛盾的答案。
    """
    base = _base(test_client)
    _write(tmp_path, "resume", 1, TMP_V1)
    user_id = asyncio_run(_create_admin_role_user("rubric_admin_role_user"))
    try:
        user_headers = _login(test_client, "rubric_admin_role_user", "123456")
        with monkeypatch.context() as mp:
            mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
            resp = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=user_headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["status"] == 1
        assert resp.json()["data"]["published_by"] == user_id
    finally:
        asyncio_run(_delete_user(user_id))
        _restore_real_resume(test_client, auth_headers)


def test_rubric_publish_warns_when_same_version_content_changed(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """同一版本号重发布且内容指纹不同 → 必须打一条**显式 warning**。

    库里只存 checksum + 相对路径、**不存内容快照** → 同版本号重发布会
    **原地覆盖**原发布记录，原始内容不保留。这条「静默覆盖」必须留痕，
    否则使用者会以为历史内容还在库里。

    注：这里只断言「有告警」，不改成拒绝 —— 拒绝属设计变更，超出本轮范围。
    """
    base = _base(test_client)
    _write(tmp_path, "resume", 1, TMP_V1)
    sink = _WarningSink()
    sink_id = logger.add(sink, level="WARNING")
    try:
        with monkeypatch.context() as mp:
            mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
            first = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers)
            assert first.status_code == 200, first.text
            # 同一版本号、内容改了 → 覆盖原发布记录
            (tmp_path / "resume" / "v1.yaml").write_text(
                TMP_V1.replace("临时资产：成果量化", "同版本号改了内容"),
                encoding="utf-8",
            )
            second = test_client.post(f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=auth_headers)
            assert second.status_code == 200, second.text
        assert "覆盖原发布记录" in sink.text(), f"同版本号重发布必须打 warning 日志，实际日志：{sink.text()}"
        assert "resume/v1" in sink.text(), f"告警必须点名场景与版本，实际日志：{sink.text()}"
    finally:
        logger.remove(sink_id)
        _restore_real_resume(test_client, auth_headers)


def test_rubric_publish_rejects_disabled_admin_role(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """管理员角色被**停用**后，其**存量会话**的发布权必须被收回（403）。

    底座 ``AuthPermission`` 只按**登录时**算好的权限串放行（会话内冻结），
    底座**不复验角色状态**、也没有「角色变更 → 会话失效」的逻辑 ——
    服务层 ``has_admin_role`` 的「启用中」过滤是**唯一**的收回点。

    关键细节：角色停用发生在**登录之后**，请求用的是**停用前**拿到的同一个 token ——
    只有这样才能证明「会话内不重新核验权限」时，服务层仍能收回发布权。
    """
    base = _base(test_client)
    _write(tmp_path, "resume", 1, TMP_V1)
    user_id = asyncio_run(_create_admin_role_user("rubric_disabled_role_user"))
    try:
        user_headers = _login(test_client, "rubric_disabled_role_user", "123456")
        # 停用 ADMIN 角色 —— 状态是全局的，finally 里必须复原
        asyncio_run(_set_role_status("ADMIN", 1))
        with monkeypatch.context() as mp:
            mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
            resp = test_client.post(
                f"{base}/publish", json={"scene": "resume", "file_path": "resume/v1.yaml"}, headers=user_headers
            )
        assert resp.status_code == 403, resp.text
        assert "仅平台管理员" in resp.json()["msg"], f"拒绝理由必须是「非平台管理员」: {resp.text}"
    finally:
        # 角色状态是全局的：必须复原成 0，否则污染同库后续用例
        asyncio_run(_set_role_status("ADMIN", 0))
        asyncio_run(_delete_user(user_id))
        _restore_real_resume(test_client, auth_headers)


def test_rubric_diff_rejects_unpublished_version(test_client, auth_headers, tmp_path, monkeypatch) -> None:
    """**从未发布过**的版本不得参与版本对比（400）。

    版本对比是**审计视图**：它必须展示「发布过的内容」。
    若回退成直接读盘，磁盘上从未发布/审批的内容会原样进入对比结果，
    管理员据此评审会误判「这次改了什么」。
    """
    base = _base(test_client)
    # 只在磁盘写一份**从未发布过**的 YAML —— 不发布
    _write(tmp_path, "call", 3, TMP_CALL_V3)
    with monkeypatch.context() as mp:
        mp.setattr(coach_settings, "RUBRIC_DIR", tmp_path)
        diff = test_client.get(f"{base}/diff/call", params={"from_version": 3, "to_version": 3}, headers=auth_headers)
    assert diff.status_code == 400, diff.text
    assert "未发布过" in diff.json()["msg"], f"拒绝理由必须是「未发布过」: {diff.text}"


def test_rubric_endpoints_require_permission(test_client) -> None:
    """没有 rubric 权限串的用户访问任何 rubric 接口都被拒。"""
    base = _base(test_client)
    user_headers = _login(test_client, "user", "123456")
    assert test_client.get(f"{base}/current/resume", headers=user_headers).status_code == 403
    assert test_client.get(f"{base}/list", params={"scene": "resume"}, headers=user_headers).status_code == 403
