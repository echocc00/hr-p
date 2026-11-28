"""候选审批与发布草案的集成测试（Task 7：把方法论回路闭上）。

守护十条：

1. **审批只产草案、不发布**（G9）：approve 返回草案 YAML，但生效方法论版本**不变**
   （版本号、内容指纹、版本行数三者都不动）；
2. **草案落库且逐字一致**：``GET /candidate/{id}/draft`` 返回的与审批当时产出的
   **逐字相同**，且库里存的就是那一份（只在内存里生成会让两者漂移）；
3. **草案能被重新加载**：草案文本能被 ``parse_rubric_yaml`` 重新解析
   （权重和仍为 1.0、维度齐全）—— 生成一份加载不了的草案 = 白干；
4. **草案标注来源**：草案里能看到候选 id 与该维度的「修订候选」标记；
5. **非管理员审批被拒**：普通用户即便拿到 ``module_coach:rubric:publish`` 权限串，
   仍被服务层的管理员闸门拦下（403）—— 判据复用 ``RubricService.ensure_admin``；
6. **驳回必须填理由**：不填理由的驳回被拒（400），且候选**保持待审**；
7. **驳回不产草案**：驳回后 status → 2（已驳回），草案为空、读草案接口明确提示；
8. **候选离开待审池**：采纳后 status → 1；重复审批被拒；
9. **动作与候选合法性**：未知动作 / 不存在的候选 / 维度已不在方法论里 → 4xx；
10. **驳回理由落库**：理由**逐字**存下（填了就没了 = 这条要求只剩形式）；
    驳回未成立不落任何理由；采纳不写理由。
11. **非管理员读不到草案**：草案是**未发布**的方法论资产，普通用户即便拿到
    ``module_coach:rubric:publish`` 权限串，仍被服务层管理员闸门拦下（403）。
12. **候选清单的状态过滤**（A1 余项）：默认清单**不含已驳回**的候选（清单要能消解），
    但已驳回**查得到**（``status=rejected``）—— 过滤不吞信息；非法过滤值被拒（422）。

需要真实 PostgreSQL：``RUN_INTEGRATION=1 TEST_DB_TYPE=postgres``。
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.plugin.module_coach.feedback.model import CoachFeedbackModel, CoachRubricCandidateModel
from app.plugin.module_coach.feedback.schema import (
    CANDIDATE_STATUS_PENDING,
    DECISION_REJECTED,
    FEEDBACK_TARGET_DIAGNOSIS,
)
from app.plugin.module_coach.rubric.loader import parse_rubric_yaml
from app.plugin.module_coach.rubric.model import CoachRubricVersionModel
from app.plugin.module_coach.setting import coach_settings

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)

# 审批与发布同级别：复用发布权限串（该串已存在，不新增）
PUBLISH_PERMISSION: str = "module_coach:rubric:publish"

# 候选归因的维度：必须存在于仓库根的真实方法论 rubric/resume/v1.yaml 里
DIMENSION_KEY: str = "impact_quantification"

# 不存在于任何方法论版本里的维度 key（用于「维度已不在方法论里」这条守护）
UNKNOWN_DIMENSION_KEY: str = "dimension_not_in_rubric"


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
        pytest.fail("rubric 模块未注册路由")
    for p in candidates:
        if p.endswith("/list"):
            return p[: -len("/list")]
    return candidates[0].rsplit("/", 1)[0]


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


async def _grant_publish_to_role(role_code: str) -> list[tuple[int, int]]:
    """给指定角色授予发布权限串（用于造「有权限串但不是管理员」的用户）。

    参数:
    - role_code (str): 角色编码。

    返回:
    - list[tuple[int, int]]: 新增的 (role_id, menu_id)。
    """
    async with _db() as db:
        menu = await db.scalar(select(MenuModel).where(MenuModel.permission == PUBLISH_PERMISSION))
        assert menu is not None, f"权限串未注入：{PUBLISH_PERMISSION}（initialize.py 与 controller 必须逐字一致）"
        role = await db.scalar(select(RoleModel).where(RoleModel.code == role_code))
        assert role is not None, f"角色 {role_code} 不存在"
        added: list[tuple[int, int]] = []
        owned = await db.scalar(
            select(RoleMenusModel).where(RoleMenusModel.role_id == role.id, RoleMenusModel.menu_id == menu.id)
        )
        if owned is None:
            db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
            added.append((role.id, menu.id))
        await db.commit()
        return added


async def _revoke(role_menus: list[tuple[int, int]]) -> None:
    """撤销上面授予的权限（保持测试库干净）。

    参数:
    - role_menus (list[tuple[int, int]]): (role_id, menu_id) 列表。
    """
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


async def _insert_candidate(
    scene: str = "resume",
    dimension_key: str = DIMENSION_KEY,
    *,
    evidence_count: int = 3,
) -> int:
    """插入一条**待审**候选，返回它的 ID。

    直接写库（不走反馈链路）：本 Task 守护的是「审批」这一段，
    候选的**产生**归 Task 3 的反馈闭环守护。

    参数:
    - scene (str): 场景。
    - dimension_key (str): 方法论维度 key。
    - evidence_count (int): 证据计数。

    返回:
    - int: 新建候选的 ID。
    """
    async with _db() as db:
        candidate = CoachRubricCandidateModel(
            scene=scene,
            dimension_key=dimension_key,
            source_ref="占位：待补方法论出处（猎头本人的方法论手册章节）",
            suggestion=f"方法论维度「成果量化」（{dimension_key}）的判断被否 {evidence_count} 次，需复核该维度的判定标准",
            evidence_count=evidence_count,
            status=CANDIDATE_STATUS_PENDING,
        )
        db.add(candidate)
        await db.commit()
        return int(candidate.id)


async def _delete_candidates(candidate_ids: list[int]) -> None:
    """删除本文件造出来的候选行（保持共享测试库干净）。

    参数:
    - candidate_ids (list[int]): 待删除的候选 ID 列表。
    """
    if not candidate_ids:
        return
    async with _db() as db:
        await db.execute(delete(CoachRubricCandidateModel).where(CoachRubricCandidateModel.id.in_(candidate_ids)))
        await db.commit()


async def _candidate_row(candidate_id: int) -> tuple[int, str | None]:
    """读候选的 ``(status, draft_yaml)``（走原生 SQL，绕开 ORM 的列缓存）。

    参数:
    - candidate_id (int): 候选 ID。

    返回:
    - tuple[int, str | None]: (状态, 草案文本；未审批过时为 None)。
    """
    async with _db() as db:
        row = (
            await db.execute(
                text("select status, draft_yaml from coach_rubric_candidate where id = :cid"),
                {"cid": candidate_id},
            )
        ).first()
        assert row is not None, f"候选不存在：{candidate_id}"
        return int(row[0]), (None if row[1] is None else str(row[1]))


async def _candidate_reject_note(candidate_id: int) -> str | None:
    """读候选的**驳回理由**（未驳回过时为 None）。

    单独一个读取口（不并进 ``_candidate_row``）：驳回理由是**后加**的载体，
    独立读取让「这一列还不存在」的失败只砸在**关心它的那条用例**上，
    不会把其它用例一起拖下水。

    参数:
    - candidate_id (int): 候选 ID。

    返回:
    - str | None: 驳回理由原文；未落库时为 None。
    """
    async with _db() as db:
        row = (
            await db.execute(
                text("select reject_note from coach_rubric_candidate where id = :cid"),
                {"cid": candidate_id},
            )
        ).first()
        assert row is not None, f"候选不存在：{candidate_id}"
        return None if row[0] is None else str(row[0])


async def _published_versions(scene: str) -> list[int]:
    """读该场景已发布过的版本号列表。

    参数:
    - scene (str): 场景。

    返回:
    - list[int]: 版本号列表。
    """
    async with _db() as db:
        rows = (
            await db.execute(select(CoachRubricVersionModel.version).where(CoachRubricVersionModel.scene == scene))
        ).scalars().all()
        return [int(row) for row in rows]


def _disk_rubric_versions(scene: str) -> list[int]:
    """读**磁盘上**该场景的方法论资产版本号（写了文件，但未必已发布）。

    与 ``_published_versions`` 的区别：这里看的是资产目录 —— 管理员手写了 ``v<n>.yaml``
    但还没发布时，它同样占着版本号（``service.next_version`` 的口径）。

    参数:
    - scene (str): 场景。

    返回:
    - list[int]: 版本号列表（升序）。
    """
    scene_dir = Path(coach_settings.RUBRIC_DIR) / scene
    versions: list[int] = []
    for path in scene_dir.glob("v*.yaml"):
        stem = path.stem
        if stem.startswith("v") and stem[1:].isdigit():
            versions.append(int(stem[1:]))
    return sorted(versions)


def _ensure_rubric_published(test_client, auth_headers) -> tuple[int, str]:
    """确保 resume 场景有生效方法论（真实仓库资产），返回 ``(version, checksum)``。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 管理员认证头。

    返回:
    - tuple[int, str]: 方法论版本号与内容指纹。
    """
    base = _base(test_client)
    published = test_client.post(
        f"{base}/publish",
        json={"scene": "resume", "file_path": "resume/v1.yaml"},
        headers=auth_headers,
    )
    assert published.status_code == 200, f"发布方法论失败: {published.text}"
    current = test_client.get(f"{base}/current/resume", headers=auth_headers)
    assert current.status_code == 200, current.text
    data = current.json()["data"]
    return int(data["version"]), str(data["checksum"])


@pytest.fixture
def make_candidate():
    """造一条**待审**候选；用例结束后把它删掉。

    **为什么必须清理**：集成库被所有用例共享，而别的用例
    （``test_coach_feedback_api.py``）断言「候选表里的 ``status`` 恒为 0」——
    那是 G9 对 **AI 链路**的守护。本文件的审批是**管理员**动作
    （``status`` 合法地变成 1/2），痕迹漏给别的用例会让它们假失败。

    用法:
    - candidate_id = make_candidate()
    - candidate_id = make_candidate(dimension_key=UNKNOWN_DIMENSION_KEY)

    返回:
    - Callable[..., int]: 造候选的函数，返回候选 ID。
    """
    created: list[int] = []

    def _make(scene: str = "resume", dimension_key: str = DIMENSION_KEY, *, evidence_count: int = 3) -> int:
        candidate_id = asyncio_run(_insert_candidate(scene, dimension_key, evidence_count=evidence_count))
        created.append(candidate_id)
        return candidate_id

    yield _make

    asyncio_run(_delete_candidates(created))


def _approve(test_client, auth_headers, candidate_id: int, payload: dict[str, Any]) -> Any:
    """调用候选审批接口。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - candidate_id (int): 候选 ID。
    - payload (dict[str, Any]): 请求体。

    返回:
    - Any: 响应对象。
    """
    base = _base(test_client)
    return test_client.post(f"{base}/candidate/{candidate_id}/approve", json=payload, headers=auth_headers)


# ============================================================
# ① 审批只产草案、不发布（G9）
# ============================================================


def test_candidate_approval_generates_rubric_draft_not_publish(test_client, auth_headers, make_candidate) -> None:
    """审批通过 → 返回草案 YAML，但方法论**没有**被发布（当前版本号不变）。"""
    base = _base(test_client)
    version_before, checksum_before = _ensure_rubric_published(test_client, auth_headers)
    versions_before = asyncio_run(_published_versions("resume"))
    candidate_id = make_candidate()

    resp = _approve(test_client, auth_headers, candidate_id, {"action": "accept"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["draft_yaml"], "审批通过必须返回草案 YAML 文本"
    assert data["candidate_status"] == 1, "采纳后候选状态必须是 1（已采纳）"

    # G9：方法论**没有被发布** —— 版本号、内容指纹、版本行数三者都不动
    current = test_client.get(f"{base}/current/resume", headers=auth_headers)
    assert current.status_code == 200, current.text
    after = current.json()["data"]
    assert after["version"] == version_before, "审批不得改动生效方法论版本号"
    assert after["checksum"] == checksum_before, "审批不得改动生效方法论内容"
    assert asyncio_run(_published_versions("resume")) == versions_before, "审批不得新增方法论版本记录"


# ============================================================
# ②③④ 草案落库、逐字一致、能被重新加载
# ============================================================


def test_approved_draft_is_persisted_and_reloadable(test_client, auth_headers, make_candidate) -> None:
    """草案必须落库、能被重新解析（权重和仍为 1.0），且事后取回的与审批时的逐字一致。"""
    base = _base(test_client)
    _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate()

    resp = _approve(test_client, auth_headers, candidate_id, {"action": "accept"})
    assert resp.status_code == 200, resp.text
    draft_yaml = resp.json()["data"]["draft_yaml"]
    next_version = int(resp.json()["data"]["next_version"])

    # 草案必须落库（库里存的就是审批当时那一份）
    status, stored = asyncio_run(_candidate_row(candidate_id))
    assert status == 1
    assert stored == draft_yaml, "落库的草案必须与审批结果逐字一致"

    # 事后取回的草案与审批结果逐字一致
    fetched = test_client.get(f"{base}/candidate/{candidate_id}/draft", headers=auth_headers)
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["data"]["draft_yaml"] == draft_yaml, "取回的草案必须与审批结果逐字一致"

    # 草案必须能被重新加载（加载不了的草案 = 白干）
    snapshot = parse_rubric_yaml(draft_yaml, "candidate-draft")
    assert snapshot.scene == "resume"
    assert snapshot.version == next_version
    assert abs(sum(dim.weight for dim in snapshot.dimensions) - 1.0) < 0.01, "草案的维度权重之和必须仍为 1.0"

    # 草案必须标注来源（来自哪条候选）+ 该维度的修订标记
    assert f"候选 #{candidate_id}" in draft_yaml, "草案必须标注来源候选 id"
    dimension = next(dim for dim in snapshot.dimensions if dim.key == DIMENSION_KEY)
    assert any(f"候选 #{candidate_id}" in criterion.desc for criterion in dimension.criteria), (
        "被修订维度的档位里必须留下一条「修订候选」说明"
    )

    # 版本号在场景内唯一：草案的版本号必须大于该场景已发布过的所有版本号
    published_versions = asyncio_run(_published_versions("resume"))
    assert next_version > max(published_versions), (
        "草案版本号必须大于该场景已发布过的所有版本号"
    )
    # 且必须避开**磁盘上尚未发布**的资产版本号 ——
    # service.next_version 的口径是 max(已发布版本, 磁盘资产版本) + 1：
    # 只看已发布版本，会与管理员手写但还没发布的 v<n>.yaml 撞号（版本号在场景内必须唯一）。
    disk_versions = _disk_rubric_versions("resume")
    assert next_version == max([*published_versions, *disk_versions]) + 1, (
        f"下一版本号必须避开已发布 {published_versions} 与磁盘资产 {disk_versions}"
    )


# ============================================================
# ⑤ 非管理员审批被拒
# ============================================================


def test_candidate_approval_requires_admin_permission(test_client, auth_headers, make_candidate) -> None:
    """非管理员审批 → 4xx（管理员判据复用 RubricService.ensure_admin）。"""
    _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate()
    granted = asyncio_run(_grant_publish_to_role("USER"))
    try:
        user_headers = _login(test_client, "user", "123456")
        resp = _approve(test_client, user_headers, candidate_id, {"action": "accept"})
        assert resp.status_code == 403, resp.text
        assert "仅平台管理员" in resp.json()["msg"], f"拒绝理由必须是「非平台管理员」: {resp.text}"
        # 被拒的审批不得留下任何痕迹
        status, stored = asyncio_run(_candidate_row(candidate_id))
        assert status == CANDIDATE_STATUS_PENDING, "被拒的审批不得改变候选状态"
        assert stored is None, "被拒的审批不得生成草案"
    finally:
        asyncio_run(_revoke(granted))


# ============================================================
# ⑥⑦ 驳回：必须填理由、不产草案
# ============================================================


def test_rejecting_candidate_requires_note(test_client, auth_headers, make_candidate) -> None:
    """驳回必须填理由，否则 4xx。"""
    _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate()

    for payload in ({"action": "reject"}, {"action": "reject", "note": ""}, {"action": "reject", "note": "   "}):
        resp = _approve(test_client, auth_headers, candidate_id, payload)
        assert resp.status_code == 400, f"{payload} 应被拒: {resp.text}"
        assert "理由" in resp.json()["msg"], f"拒绝理由必须点名「理由」: {resp.text}"
        status, stored = asyncio_run(_candidate_row(candidate_id))
        assert status == CANDIDATE_STATUS_PENDING, "驳回未成立时候选必须保持待审"
        assert stored is None, "驳回未成立时不得生成草案"


def test_rejecting_candidate_marks_rejected_without_draft(test_client, auth_headers, make_candidate) -> None:
    """驳回（填了理由）→ 候选状态 2（已驳回），且不产草案。"""
    base = _base(test_client)
    version_before, _ = _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate()

    resp = _approve(test_client, auth_headers, candidate_id, {"action": "reject", "note": "证据不足，暂不修订"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["candidate_status"] == 2, "驳回后候选状态必须是 2（已驳回）"
    assert data["draft_yaml"] == "", "驳回不得产出草案"

    status, stored = asyncio_run(_candidate_row(candidate_id))
    assert status == 2
    assert stored is None

    # 读草案接口要明确说「尚未审批通过」，而不是给一份空白草案
    fetched = test_client.get(f"{base}/candidate/{candidate_id}/draft", headers=auth_headers)
    assert fetched.status_code == 400, fetched.text
    assert "尚未" in fetched.json()["msg"], fetched.text

    # 驳回同样不得发布方法论
    current = test_client.get(f"{base}/current/resume", headers=auth_headers)
    assert current.json()["data"]["version"] == version_before


# ============================================================
# ⑧ 候选离开待审池
# ============================================================


def test_approved_candidate_leaves_pending_pool(test_client, auth_headers, make_candidate) -> None:
    """审批后候选 status 变 1，不再出现在待审清单。"""
    _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate()

    resp = _approve(test_client, auth_headers, candidate_id, {"action": "accept"})
    assert resp.status_code == 200, resp.text

    status, _ = asyncio_run(_candidate_row(candidate_id))
    assert status == 1, "采纳后候选状态必须是 1（已采纳）"

    listing = test_client.get("/coach/feedback/candidates", params={"scene": "resume"}, headers=auth_headers)
    assert listing.status_code == 200, listing.text
    items = listing.json()["data"]
    mine = [item for item in items if item["id"] == candidate_id]
    assert mine, "候选清单里应当看得到这条候选（可追溯）"
    assert mine[0]["status"] == 1, "候选清单里的状态必须是 1"
    assert not [item for item in items if item["id"] == candidate_id and item["status"] == CANDIDATE_STATUS_PENDING], (
        "已采纳的候选不得留在待审池里"
    )


def test_reject_reason_is_persisted(test_client, auth_headers, make_candidate) -> None:
    """驳回理由必须**落库**：填了就没了 = 「驳回必须填理由」这条要求只剩形式。

    理由是**治理记录**（管理员写的「为什么不采纳这条候选」）——
    不落库的话，方法论团队永远学不到「这条建议为什么被否」。
    """
    _ensure_rubric_published(test_client, auth_headers)

    # ① 驳回填了理由 → 理由逐字落库
    candidate_id = make_candidate()
    note = "该维度的判断标准仍适用：本批反馈集中在个别简历，不足以修订方法论"
    resp = _approve(test_client, auth_headers, candidate_id, {"action": "reject", "note": note})
    assert resp.status_code == 200, resp.text
    assert asyncio_run(_candidate_reject_note(candidate_id)) == note, "驳回理由必须逐字落库"

    # ② 驳回不填理由 → 4xx，且**不落任何理由**
    other_id = make_candidate()
    resp = _approve(test_client, auth_headers, other_id, {"action": "reject"})
    assert resp.status_code == 400, resp.text
    assert asyncio_run(_candidate_reject_note(other_id)) is None, "驳回未成立时不得落库任何理由"

    # ③ 采纳 → 驳回理由列保持 NULL（那是「驳回理由」，与草案无关）
    accepted_id = make_candidate()
    resp = _approve(test_client, auth_headers, accepted_id, {"action": "accept"})
    assert resp.status_code == 200, resp.text
    assert asyncio_run(_candidate_reject_note(accepted_id)) is None, "采纳不得写驳回理由"


def test_candidate_cannot_be_approved_twice(test_client, auth_headers, make_candidate) -> None:
    """同一条候选不得审批两次（第二次必须被拒，且不得覆盖已产出的草案）。"""
    _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate()

    first = _approve(test_client, auth_headers, candidate_id, {"action": "accept"})
    assert first.status_code == 200, first.text
    draft_yaml = first.json()["data"]["draft_yaml"]

    second = _approve(test_client, auth_headers, candidate_id, {"action": "accept"})
    assert second.status_code == 400, second.text
    status, stored = asyncio_run(_candidate_row(candidate_id))
    assert status == 1
    assert stored == draft_yaml, "重复审批不得覆盖已产出的草案"


# ============================================================
# ⑨ 动作与候选合法性
# ============================================================


def test_candidate_approval_rejects_unknown_action(test_client, auth_headers, make_candidate) -> None:
    """动作既不是 accept 也不是 reject → 4xx，且候选保持待审。"""
    _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate()

    resp = _approve(test_client, auth_headers, candidate_id, {"action": "publish"})
    assert resp.status_code == 400, resp.text
    status, stored = asyncio_run(_candidate_row(candidate_id))
    assert status == CANDIDATE_STATUS_PENDING
    assert stored is None


def test_candidate_approval_rejects_unknown_candidate(test_client, auth_headers, make_candidate) -> None:
    """审批不存在的候选 → 4xx。"""
    _ensure_rubric_published(test_client, auth_headers)

    resp = _approve(test_client, auth_headers, 987654321, {"action": "accept"})
    assert resp.status_code == 400, resp.text


def test_candidate_approval_rejects_dimension_missing_from_rubric(test_client, auth_headers, make_candidate) -> None:
    """候选的维度已不在当前方法论里 → 4xx（不得凭空造出一份草案）。"""
    _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate(dimension_key=UNKNOWN_DIMENSION_KEY)

    resp = _approve(test_client, auth_headers, candidate_id, {"action": "accept"})
    assert resp.status_code == 400, resp.text
    status, stored = asyncio_run(_candidate_row(candidate_id))
    assert status == CANDIDATE_STATUS_PENDING
    assert stored is None


# ============================================================
# ⑪ 非管理员读不到草案（草案是**未发布**的方法论资产）
# ============================================================


def test_candidate_draft_read_requires_admin_permission(test_client, auth_headers, make_candidate) -> None:
    """非管理员读草案 → 403（草案与审批共用同一把管理员闸门）。

    **这条守护盯的是哪一行**：``GET /coach/rubric/candidate/{id}/draft`` 这个端点
    本身只挂 ``module_coach:rubric:publish`` 权限串 ——
    真正拦住「有权限串但不是平台管理员」的角色的是服务层
    ``FeedbackService.candidate_draft`` 里那一行 ``ensure_admin()``。
    那一行一旦被重构掉（挪进 ``if``、改成 ``is_superuser``、或另抄一份角色判据），
    **草案会静默泄给非管理员**：草案是**未发布**的方法论资产，
    含尚未定稿的判定标准 —— 泄出去等于让未定稿的标准提前生效。

    端点级权限串挡不住这一类角色，所以必须由这条用例把服务层闸门钉死。
    """
    base = _base(test_client)
    _ensure_rubric_published(test_client, auth_headers)
    candidate_id = make_candidate()

    # 先由管理员 accept 出一条草案：没有草案可读时，403 会被「尚无草案」掩盖，
    # 那样这条用例就成了一根空断言。
    accepted = _approve(test_client, auth_headers, candidate_id, {"action": "accept"})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["data"]["draft_yaml"], "管理员审批必须产出草案"

    granted = asyncio_run(_grant_publish_to_role("USER"))
    try:
        user_headers = _login(test_client, "user", "123456")
        resp = test_client.get(f"{base}/candidate/{candidate_id}/draft", headers=user_headers)
        assert resp.status_code == 403, resp.text
        assert "仅平台管理员" in resp.json()["msg"], f"拒绝理由必须是「非平台管理员」: {resp.text}"
        assert "方法论修订草案" not in resp.text, "被拒响应不得回吐草案内容"
    finally:
        asyncio_run(_revoke(granted))


# ============================================================
# ⑫ 候选清单的状态过滤（A1 余项：已驳回的不占默认清单）
# ============================================================


def test_candidate_list_excludes_rejected_by_default(test_client, auth_headers, make_candidate) -> None:
    """HTTP 层的默认清单**不含已驳回**的候选；显式查又能查回来（过滤**不吞信息**）。

    A1 关了一半的那一半：审批端点落地后候选会流转到「已采纳 / 已驳回」，
    但清单仍把它们全列出来 → 待审候选被处理过的旧行淹没，**清单永远不消解**。

    「不占清单」**不是「查不到」**：``status=rejected`` 仍能查回那条已驳回的候选 ——
    驳回是**治理记录**（管理员写了理由、留了痕），不许被过滤成「查无此项」。
    """
    pending_id = make_candidate()
    rejected_id = make_candidate()

    rejected = _approve(test_client, auth_headers, rejected_id, {"action": "reject", "note": "样本不足，暂不修订"})
    assert rejected.status_code == 200, rejected.text

    listing = test_client.get("/coach/feedback/candidates", params={"scene": "resume"}, headers=auth_headers)
    assert listing.status_code == 200, listing.text
    ids = {item["id"] for item in listing.json()["data"]}
    assert pending_id in ids, "待审候选必须在默认清单里（清单是管理员的待办）"
    assert rejected_id not in ids, "已驳回的候选不得再占默认清单（A1：清单要能消解）"

    listed = test_client.get(
        "/coach/feedback/candidates",
        params={"scene": "resume", "status": "rejected"},
        headers=auth_headers,
    )
    assert listed.status_code == 200, listed.text
    rejected_ids = {item["id"] for item in listed.json()["data"]}
    assert rejected_id in rejected_ids, "已驳回的候选必须能显式查回来（过滤不吞信息）"


def test_candidate_list_rejects_unknown_status_filter(test_client, auth_headers) -> None:
    """非法过滤值必须被拒（**不静默当成「全部」**）。"""
    resp = test_client.get(
        "/coach/feedback/candidates",
        params={"scene": "resume", "status": "bogus"},
        headers=auth_headers,
    )
    assert resp.status_code == 422, resp.text


# ============================================================
# ⑬ 候选的猎头原话（A2：管理员判断「这条候选该不该进方法论」需要证据）
# ============================================================


async def _insert_feedback_row(*, dimension_key: str, target_id: int, reason: str, case_id: int | None = None) -> int:
    """插入一条审核反馈（**猎头原话**的载体），返回它的 ID。

    原话只落在 ``coach_feedback.reason``（案件维度、受 scope）——
    候选表不套 data_scope，**绝不**载用户自由文本（裁决 P）。

    参数:
    - dimension_key (str): 归因的方法论维度 key。
    - target_id (int): 被审的漏洞 ID。
    - reason (str): 猎头原话。
    - case_id (int | None): 所属案件。

    返回:
    - int: 新建反馈的 ID。
    """
    async with _db() as db:
        row = CoachFeedbackModel(
            case_id=case_id,
            target_type=FEEDBACK_TARGET_DIAGNOSIS,
            target_id=target_id,
            decision=DECISION_REJECTED,
            reason=reason,
            rubric_dim=dimension_key,
        )
        db.add(row)
        await db.commit()
        return int(row.id)


async def _delete_feedback_rows(feedback_ids: list[int]) -> None:
    """删除本文件造出来的反馈行（保持共享测试库干净）。

    参数:
    - feedback_ids (list[int]): 待删除的反馈 ID 列表。
    """
    if not feedback_ids:
        return
    async with _db() as db:
        await db.execute(delete(CoachFeedbackModel).where(CoachFeedbackModel.id.in_(feedback_ids)))
        await db.commit()


def test_candidate_evidence_endpoint_returns_consultant_reason(test_client, auth_headers, make_candidate) -> None:
    """管理员读候选原话 → 200 + 猎头原话（A2 的正面用例）。

    **为什么要有这个口子**：候选表不套 data_scope → 候选表里不能载用户自由文本
    （裁决 P）；但原话只留在 ``coach_feedback.reason``（案件维度）→
    不给管理员一个**按需、只读**的读出口，原话就等于被彻底埋掉 ——
    管理员判断「这条候选该不该进方法论」时手里没有证据。
    """
    candidate_id = make_candidate()
    feedback_id = asyncio_run(_insert_feedback_row(
        dimension_key=DIMENSION_KEY,
        target_id=9601,
        reason="原话：这条标准跟我的实际判断不一致",
    ))
    try:
        resp = test_client.get(f"/coach/rubric/candidate/{candidate_id}/evidence", headers=auth_headers)
        assert resp.status_code == 200, resp.text
        items = resp.json()["data"]
        reasons = {item["reason"] for item in items}
        assert "原话：这条标准跟我的实际判断不一致" in reasons, (
            f"管理员必须看得到猎头原话（A2），实际返回: {items}"
        )
    finally:
        asyncio_run(_delete_feedback_rows([feedback_id]))


def test_candidate_evidence_endpoint_forbids_non_admin(test_client, auth_headers, make_candidate) -> None:
    """**有权限串但不是平台管理员**的角色读不到原话 → 403。

    端点级只挂 ``module_coach:rubric:publish`` 权限串 —— 它挡不住「拿着这条
    权限串的普通顾问」，真正拦住的是服务层 ``ensure_admin()``。
    原话是**用户自由文本**，一旦泄给非管理员就是跨用户泄露（与裁决 P 同一条底线）。
    """
    candidate_id = make_candidate()
    granted = asyncio_run(_grant_publish_to_role("USER"))
    try:
        user_headers = _login(test_client, "user", "123456")
        resp = test_client.get(f"/coach/rubric/candidate/{candidate_id}/evidence", headers=user_headers)
        assert resp.status_code == 403, resp.text
        assert "仅平台管理员" in resp.json()["msg"], f"拒绝理由必须是「非平台管理员」: {resp.text}"
    finally:
        asyncio_run(_revoke(granted))
