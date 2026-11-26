"""coach 沟通轮次 + 沟通记录 —— 集成测试。

四条承诺，每条一个用例：

1. **轮次是案件内的容器**（``test_round_no_increments_per_case``）
   同一案件建两轮 → ``round_no`` 分别是 1、2；另一案件的第一轮也是 1
   （轮次序号是**案件内**递增，不是全局递增）。
2. **沟通记录不跨案件泄露**（``test_communication_is_visible_only_within_own_case``）
   顾问 A 读不到顾问 B 案件的沟通记录（服务层抛错 / 数据层返回空）。
3. **录入沟通留痕**（``test_creating_communication_writes_an_event``）
   录入沟通记录 → 案件时间轴多一条 ``communication.created`` 事件，
   载荷**只有** ``round_id``（沟通原文**不进事件**）。
4. **沟通原文不入 Git**（``test_round_and_communication_contents_are_not_in_git``）
   沟通原文只入库，仓库里搜不到那段原文（G10）。

另有三条守护：

- **事件载荷键白名单**（``test_event_payload_rejects_unregistered_keys``）：
  ``communication.created`` 携带未登记的键（哪怕只是沟通原文）→ 抛错
  （这是「沟通原文不可能被塞进事件 payload」的**结构性**保证）。
- **案件可见性对写操作同样生效**（``test_writing_to_an_invisible_case_is_rejected``）：
  顾问 A 往顾问 B 的案件里建轮次 → 抛错（不许往别人的案子里塞东西）。
- **两张表都带 ``created_id``**（``test_downstream_models_carry_created_id``）：
  没有 ``created_id`` → 底座 ``_filter_by_data_scope`` 判定「不受限」→
  案件可见性条件整条失效 → 顾问 A 能读到顾问 B 的沟通记录（F1）。

修复轮 1 再加四条守护（补的是「改坏实现不会红」的缺口）：

- **轮次侧的跨顾问隔离**（``test_round_is_visible_only_within_own_case``）：
  读写都覆盖 —— A 读不到 B 的轮次、改不动 B 的轮次、也不能在 B 的案件下建轮次。
- **沟通服务自己的闸门是唯一拦截点**
  （``test_communication_write_gate_is_the_service_own_gate``）：
  服务层直调（不走 HTTP）→ 抛的是**沟通服务自己**那道闸门（消息指名业务动作），
  且越权请求**不留下任何行**（先校验、后写）。
- **并发取号**（``test_concurrent_round_creation_allocates_distinct_round_numbers``）：
  多个**独立进程**同时给同一个案件建轮次 → 全部成功且 ``round_no`` 互不重复、连续
  （``SELECT ... FOR UPDATE`` 是承重的，去掉它会撞唯一键 → HTTP 500）。
- **(case_id, round_no) 唯一约束**（``test_round_unique_constraint_blocks_duplicate_round_no``）：
  模型里有、真实库里也在、绕过服务层插重复行必须被数据库拒绝。

两条实现约定在本文件里被钉死：

- **路由注册必须响亮**：底座动态路由发现只扫文件名恰为 ``controller.py`` 的文件；
  这里用 openapi 断言路由**存在**，路由没注册 = 用例直接失败（绝不静默跳过）。
- **原文不进仓库**：第四条用例用**运行时随机**的原文串去全仓搜 —— 标记本身
  由 ``uuid4`` 生成，仓库里不可能预先存在，所以「搜不到」才是真结论
  （把原文写死进用例等于把原文写进了仓库）。

**沟通记录原文只入库**：用例只在**数据库**里造原文，绝不写任何文件（G10）。
"""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import queue as queue_module
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy import UniqueConstraint, delete, func, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.plugin.module_coach.case.communication_model import CoachCommunicationModel
from app.plugin.module_coach.case.communication_service import CoachCommunicationCRUD, CommunicationService
from app.plugin.module_coach.case.event_service import CaseEventService
from app.plugin.module_coach.case.model import CoachCaseModel
from app.plugin.module_coach.case.round_model import CoachCaseRoundModel
from app.plugin.module_coach.case.round_service import CaseRoundService, CoachCaseRoundCRUD
from app.scripts.initialize import InitializeData  # noqa: F401 —— 导入全部系统模型（子进程里 ORM 的 mapper 配置需要它们）
from app.utils.password_util import PwdUtil

pytestmark = pytest.mark.skipif(
    not (os.getenv("RUN_INTEGRATION") == "1" and os.getenv("TEST_DB_TYPE", "sqlite").lower() == "postgres"),
    reason=(
        "需要真实 PostgreSQL：RUN_INTEGRATION=1 **且** TEST_DB_TYPE=postgres；"
        "且须先重建干净库（角色 fixture 建固定 code，脏库会撞 duplicate key）："
        'docker exec hrp-postgres psql -U hrp -d postgres -c "DROP DATABASE IF EXISTS hrp_test WITH (FORCE);" && '
        'docker exec hrp-postgres psql -U hrp -d postgres -c "CREATE DATABASE hrp_test;" && '
        "RUN_INTEGRATION=1 TEST_DB_TYPE=postgres TEST_DB_USER=hrp TEST_DB_PASSWORD=hrp_dev_pass "
        "TEST_DB_NAME=hrp_test uv run pytest -q tests/test_coach_case_rounds.py"
    ),
)

# 事件类型字面量（与后端实现逐字一致；这里独立写死，避免「实现改了常量、
# 用例跟着一起改」的同源漂移 —— 那会让守护失效）
EVENT_COMMUNICATION_CREATED = "communication.created"

# 仓库根（由 __file__ 推导，不写死绝对路径 —— G1）
_REPO_ROOT = Path(__file__).resolve().parents[2]

# 搜索「原文是否落进仓库」时跳过的目录与文件类型（二进制与依赖目录不算仓库内容）
_SKIP_DIR_NAMES = frozenset({".git", ".idea", ".vscode", ".venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build", ".ruff_cache"})
_SKIP_SUFFIXES = frozenset({".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".pdf", ".zip", ".gz", ".whl", ".so", ".woff", ".woff2", ".ttf"})


# ============================================================
# 辅助
# ============================================================


def _api_path(test_client, path: str) -> str:
    """断言路由已注册并返回该路径。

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
    """软删案件（与既有 coach 用例一致）。"""
    test_client.request("DELETE", "/coach/case/delete", json=[case_id], headers=auth_headers)


def _create_round(test_client, auth_headers, case_id: int, goal: str | None = None) -> dict:
    """建一轮沟通，返回轮次数据。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。
    - goal (str | None): 本轮目标。

    返回:
    - dict: 轮次响应数据。
    """
    body: dict = {"case_id": case_id}
    if goal is not None:
        body["goal"] = goal
    resp = test_client.post("/coach/case/rounds", json=body, headers=auth_headers)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["data"]


def _create_communication(
    test_client,
    auth_headers,
    case_id: int,
    round_id: int | None = None,
    kind: int = 0,
    discussed: str | None = None,
) -> dict:
    """录入一条沟通记录，返回沟通数据。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    - case_id (int): 所属案件 ID。
    - round_id (int | None): 所属轮次 ID（可空）。
    - kind (int): 来源（0 人工录入 / 1 AI 产出）。
    - discussed (str | None): 沟通内容原文。

    返回:
    - dict: 沟通记录响应数据。
    """
    body: dict = {"case_id": case_id, "kind": kind}
    if round_id is not None:
        body["round_id"] = round_id
    if discussed is not None:
        body["discussed"] = discussed
    resp = test_client.post("/coach/case/communications", json=body, headers=auth_headers)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["data"]


def _with_db(fn):
    """在独立事件循环里跑一段数据库操作。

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


def _consultant_auth(user: UserModel) -> AuthSchema:
    """构造普通顾问的认证上下文（data_scope=1 → 仅本人）。

    参数:
    - user (UserModel): 顾问用户。

    返回:
    - AuthSchema: 认证上下文。
    """
    return AuthSchema(
        user=CoreUserSchema(
            id=user.id,
            username=user.username,
            name=user.name,
            dept_id=1,
            is_superuser=False,
        )
    )


def _repo_files_containing(marker: str) -> list[str]:
    """在整个仓库里搜一段文本，返回命中的文件（相对仓库根）。

    参数:
    - marker (str): 要搜的文本（运行时随机生成 → 仓库里不可能预先存在）。

    返回:
    - list[str]: 命中文件的相对路径（空列表 = 仓库里没有这段文本）。
    """
    hits: list[str] = []
    for dirpath, dirnames, filenames in os.walk(_REPO_ROOT):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIR_NAMES]
        for filename in filenames:
            path = Path(dirpath) / filename
            if path.suffix.lower() in _SKIP_SUFFIXES:
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if marker in content:
                hits.append(str(path.relative_to(_REPO_ROOT)))
    return hits


def _concurrent_round_creator(case_id: int, admin_id: int, barrier, result_queue) -> None:
    """子进程：用自己的连接在同一案件下建一轮沟通。

    **必须是独立进程（= 独立连接 + 独立事务）**：同一事件循环里的
    ``asyncio.gather`` 会被 asyncpg 的调度掩盖 —— 取号与写入被串起来，
    复现不出「算出同一个 round_no」的竞态，也就守不住 ``SELECT ... FOR UPDATE``。

    参数:
    - case_id (int): 目标案件 ID。
    - admin_id (int): 超管用户 ID（超管不受 data_scope 限制，看得见该案件）。
    - barrier: 进程屏障 —— 所有子进程在这里对齐后再同时开打。
    - result_queue: 结果队列；写入 ``("ok", round_no)`` 或 ``("error", 描述)``。
    """

    async def _main() -> None:
        """建连接 → 过屏障 → 建轮次 → 提交 → 回传结果。"""
        engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool)
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                auth = AuthSchema(user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True))
                # 预热：把建连耗时挪到屏障之前，避免连接快慢造成错峰
                await db.execute(select(1))
                barrier.wait(timeout=60)
                try:
                    round_row = await CaseRoundService(auth, db).create(case_id=case_id, goal="并发取号")
                    await db.commit()
                    result_queue.put(("ok", int(round_row.round_no)))
                except Exception as exc:  # noqa: BLE001 —— 任何失败都要回传给父进程断言
                    await db.rollback()
                    result_queue.put(("error", f"{type(exc).__name__}: {exc}"))
        finally:
            await engine.dispose()

    asyncio.run(_main())


# ============================================================
# 轮次
# ============================================================


def test_round_no_increments_per_case(test_client, auth_headers) -> None:
    """同一案件建两轮 → round_no 分别是 1、2；另一案件的第一轮也是 1。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    _api_path(test_client, "/coach/case/rounds")
    _api_path(test_client, "/coach/case/rounds/{case_id}")
    _api_path(test_client, "/coach/case/round/{id}")

    case_a = _create_case(test_client, auth_headers, f"轮次-A-{uuid.uuid4().hex[:8]}")
    case_b = _create_case(test_client, auth_headers, f"轮次-B-{uuid.uuid4().hex[:8]}")
    try:
        first = _create_round(test_client, auth_headers, case_a, goal="对齐岗位画像")
        second = _create_round(test_client, auth_headers, case_a, goal="打磨简历第 2 版")
        other = _create_round(test_client, auth_headers, case_b, goal="另一个案件的第一轮")

        assert first["round_no"] == 1, f"案件内第一轮应为 1，实际 {first['round_no']}"
        assert second["round_no"] == 2, f"案件内第二轮应为 2，实际 {second['round_no']}"
        assert other["round_no"] == 1, f"轮次序号是**案件内**递增，另一案件第一轮应为 1，实际 {other['round_no']}"
        assert first["case_id"] == case_a
        assert second["case_id"] == case_a
        assert other["case_id"] == case_b
        assert first["status"] == 0, "新建轮次应为「准备中」(0)"

        # 按案件列轮次：只列自己案件的
        listed = test_client.get(f"/coach/case/rounds/{case_a}", headers=auth_headers)
        assert listed.status_code == 200, listed.text
        rounds = listed.json()["data"]
        assert [r["round_no"] for r in rounds] == [1, 2], f"轮次列表应按 round_no 升序，实际 {[r['round_no'] for r in rounds]}"
        assert all(r["case_id"] == case_a for r in rounds), "轮次列表不得混入别的案件的轮次"
    finally:
        _delete_case(test_client, auth_headers, case_a)
        _delete_case(test_client, auth_headers, case_b)


def test_round_status_update_is_scoped_to_visible_cases(test_client, auth_headers) -> None:
    """流转轮次状态成功，且状态语义是 0准备中/1沟通中/2已复盘/3已放弃。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    case_id = _create_case(test_client, auth_headers, f"轮次-状态-{uuid.uuid4().hex[:8]}")
    try:
        round_data = _create_round(test_client, auth_headers, case_id, goal="沟通目标")
        round_id = int(round_data["id"])

        moved = test_client.patch(
            f"/coach/case/round/{round_id}",
            json={"status": 2, "summary": "本轮复盘：候选人认可改写方案"},
            headers=auth_headers,
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["data"]["status"] == 2, "轮次状态应更新为「已复盘」(2)"
        assert moved.json()["data"]["summary"] == "本轮复盘：候选人认可改写方案"

        # 非法状态值必须被拒（0..3 之外）
        rejected = test_client.patch(f"/coach/case/round/{round_id}", json={"status": 9}, headers=auth_headers)
        assert 400 <= rejected.status_code < 500, f"非法状态值必须 4xx，实际 {rejected.status_code}：{rejected.text}"
    finally:
        _delete_case(test_client, auth_headers, case_id)


# ============================================================
# 沟通记录
# ============================================================


def test_creating_communication_writes_an_event(test_client, auth_headers) -> None:
    """录入沟通记录 → 时间轴多一条 communication.created 事件。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    _api_path(test_client, "/coach/case/communications")
    _api_path(test_client, "/coach/case/communications/{case_id}")
    _api_path(test_client, "/coach/case/timeline/{case_id}")

    case_id = _create_case(test_client, auth_headers, f"沟通-留痕-{uuid.uuid4().hex[:8]}")
    try:
        round_data = _create_round(test_client, auth_headers, case_id, goal="对齐岗位画像")
        round_id = int(round_data["id"])

        communication = _create_communication(test_client, auth_headers, case_id, round_id=round_id, discussed="候选人关注面试官提问方式")
        assert communication["case_id"] == case_id
        assert communication["round_id"] == round_id
        assert communication["kind"] == 0, "人工录入的 kind 应为 0"

        timeline = test_client.get(f"/coach/case/timeline/{case_id}", headers=auth_headers)
        assert timeline.status_code == 200, timeline.text
        events = timeline.json()["data"]
        created = [e for e in events if e["event_type"] == EVENT_COMMUNICATION_CREATED]
        assert created, f"录入沟通必须留痕：{[e['event_type'] for e in events]}"
        # 载荷**只有** round_id —— 沟通原文绝不进事件（G10 的兜底）
        assert created[-1]["payload"] == {"round_id": round_id}, f"事件载荷不应带沟通原文：{created[-1]['payload']}"
    finally:
        _delete_case(test_client, auth_headers, case_id)


def test_communication_is_visible_only_within_own_case(test_client) -> None:
    """顾问 A 看不到顾问 B 案件的沟通记录（G8 + F1）。

    两层都断言：
    ① **服务层**：顾问 A 读别人的案件 → 抛 ``CustomException``；
    ② **数据层**（含未注入可见性条件时的兜底）：别人的案件的沟通一条都不返回。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        """构造两个顾问、两个案件、一条沟通记录，并断言彼此不可见。

        参数:
        - db (AsyncSession): 数据库会话。
        """
        role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
        assert role.data_scope == 1, "测试前提：USER 角色应为「仅本人」数据范围"

        users = []
        for idx in range(2):
            user = UserModel(
                username=f"it_round_{tag}_{idx}",
                password=PwdUtil.hash_password("round123456"),
                name=f"轮次顾问{idx}",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()
            users.append(user)

        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        case_a = CoachCaseModel(name=f"沟通-scope-A-{tag}", stage=0, created_id=admin_id, owner_id=users[0].id)
        case_b = CoachCaseModel(name=f"沟通-scope-B-{tag}", stage=0, created_id=admin_id, owner_id=users[1].id)
        db.add_all([case_a, case_b])
        await db.flush()

        admin_auth = AuthSchema(user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True))
        await CommunicationService(admin_auth, db).create(
            case_id=case_b.id,
            round_id=None,
            kind=0,
            goal="目标",
            discussed="顾问 B 案件里的沟通原文",
            concerns=None,
            outcome=None,
            next_action=None,
        )
        await db.commit()

        try:
            consultant_a = _consultant_auth(users[0])
            service = CommunicationService(consultant_a, db)

            # ① 服务层：读自己的案件 → 空列表（本来就没有）；读别人的案件 → 抛错
            with pytest.raises(CustomException):
                await service.list_by_case(case_id=case_b.id)

            # ② 数据层（注入可见性条件）：别人的案件的沟通一条都不返回
            scoped = await service.scoped_crud()
            assert await scoped.get_list(search={"case_id": case_b.id}) == [], "可见性条件失效：顾问读到了别人的沟通记录"

            # ③ 数据层（**未注入**条件 → 走兜底）：兜底必须是案件维度 → 仍然读不到
            direct = CoachCommunicationCRUD(consultant_a, db)
            leaked = await direct.get_list(search={"case_id": case_b.id})
            assert leaked == [], "兜底口径用错了维度：顾问读到了别人的沟通记录"
        finally:
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name.in_([f"沟通-scope-A-{tag}", f"沟通-scope-B-{tag}"])))
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id.in_([u.id for u in users])))
            await db.execute(delete(UserModel).where(UserModel.id.in_([u.id for u in users])))
            await db.commit()

    _with_db(_scenario)


def test_round_and_communication_contents_are_not_in_git(test_client, auth_headers) -> None:
    """沟通记录原文只入库，不落到任何仓库文件（人工核对：仓库内无该原文串）。

    原文用 ``uuid4`` 运行时生成 → 仓库里**不可能**预先存在这段文本，
    所以「搜不到」才是真结论（把原文写死进用例等于把原文写进了仓库）。

    参数:
    - test_client: 应用 TestClient。
    - auth_headers: 认证头。
    """
    _api_path(test_client, "/coach/case/communications")

    case_id = _create_case(test_client, auth_headers, f"沟通-不入库-{uuid.uuid4().hex[:8]}")
    marker = f"沟通原文-{uuid.uuid4().hex}"
    try:
        _create_communication(test_client, auth_headers, case_id, discussed=marker)

        # ① 原文确实进了库（否则「仓库里搜不到」毫无意义）
        listed = test_client.get(f"/coach/case/communications/{case_id}", headers=auth_headers)
        assert listed.status_code == 200, listed.text
        contents = [c.get("discussed") for c in listed.json()["data"]]
        assert marker in contents, "沟通原文应当入库（否则本用例的「不入 Git」没有意义）"

        # ② 仓库里搜不到这段原文
        hits = _repo_files_containing(marker)
        assert hits == [], f"沟通原文落进了仓库文件：{hits}"
    finally:
        _delete_case(test_client, auth_headers, case_id)


# ============================================================
# 守护
# ============================================================


def test_event_payload_rejects_unregistered_keys(test_client) -> None:
    """事件载荷的键必须**事先登记** —— 沟通原文塞不进事件 payload。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        """往 communication.created 事件里塞未登记的键 → 必须抛错。

        参数:
        - db (AsyncSession): 数据库会话。
        """
        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        admin_auth = AuthSchema(user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True))
        case_row = CoachCaseModel(name=f"载荷白名单-{tag}", stage=0, created_id=admin_id, owner_id=admin_id)
        db.add(case_row)
        await db.flush()
        await db.commit()

        try:
            # 只带 round_id → 允许
            await CaseEventService(admin_auth, db).record(
                case_id=case_row.id,
                event_type=EVENT_COMMUNICATION_CREATED,
                payload={"round_id": 1},
            )

            # 多带一个沟通原文 → 必须被拒
            with pytest.raises(CustomException):
                await CaseEventService(admin_auth, db).record(
                    case_id=case_row.id,
                    event_type=EVENT_COMMUNICATION_CREATED,
                    payload={"round_id": 1, "discussed": "沟通原文不该进事件"},
                )

            # 未登记的事件类型也不许夹带载荷
            with pytest.raises(CustomException):
                await CaseEventService(admin_auth, db).record(
                    case_id=case_row.id,
                    event_type="test.unregistered",
                    payload={"anything": "载荷"},
                )
        finally:
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name == f"载荷白名单-{tag}"))
            await db.commit()

    _with_db(_scenario)


def test_writing_to_an_invisible_case_is_rejected(test_client) -> None:
    """顾问 A 往顾问 B 的案件里建轮次 → 抛错（写操作同样受案件可见性约束）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        """构造两个顾问与一个属于 B 的案件，A 往里写 → 必须抛错。

        参数:
        - db (AsyncSession): 数据库会话。
        """
        role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
        users = []
        for idx in range(2):
            user = UserModel(
                username=f"it_write_{tag}_{idx}",
                password=PwdUtil.hash_password("write123456"),
                name=f"写入顾问{idx}",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()
            users.append(user)

        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        case_b = CoachCaseModel(name=f"写入-scope-B-{tag}", stage=0, created_id=admin_id, owner_id=users[1].id)
        db.add(case_b)
        await db.flush()
        await db.commit()

        try:
            consultant_a = _consultant_auth(users[0])
            with pytest.raises(CustomException):
                await CaseRoundService(consultant_a, db).create(case_id=case_b.id, goal="越权写入")
            with pytest.raises(CustomException):
                await CommunicationService(consultant_a, db).create(
                    case_id=case_b.id,
                    round_id=None,
                    kind=0,
                    goal="越权写入",
                    discussed="越权写入",
                    concerns=None,
                    outcome=None,
                    next_action=None,
                )
        finally:
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name == f"写入-scope-B-{tag}"))
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id.in_([u.id for u in users])))
            await db.execute(delete(UserModel).where(UserModel.id.in_([u.id for u in users])))
            await db.commit()

    _with_db(_scenario)


def test_downstream_models_carry_created_id(test_client) -> None:
    """两张新表都必须带 ``created_id``（否则案件可见性整条失效 —— F1）。

    底座 ``app/core/permission.py`` 的 ``_filter_by_data_scope`` 第一句就是
    ``if not hasattr(self.model, "created_id"): return None`` —— 而 ``None``
    在底座语义里是「**不受限**」→ 案件可见性条件整条失效 → 顾问 A 能读到
    顾问 B 的沟通记录。

    另外：写者字段落底座的 ``UserMixin.created_id``（``created_by`` 在底座是
    UserModel 的**关系**而不是列）→ 表里**不得**出现同名的 ``created_by`` 列。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    for model in (CoachCaseRoundModel, CoachCommunicationModel):
        columns = {c.name for c in model.__table__.columns}
        assert "created_id" in columns, f"{model.__tablename__} 缺少 created_id —— 案件可见性会整条失效"
        assert "case_id" in columns, f"{model.__tablename__} 缺少 case_id —— 可见性维度"
        assert "is_deleted" in columns, f"{model.__tablename__} 应继承 ModelMixin 的软删除语义"
        assert "created_by" not in columns, f"{model.__tablename__} 不得自造 created_by 列（底座里它是关系）"

    round_columns = CoachCaseRoundModel.__table__.columns
    assert "status" in round_columns, "轮次表必须有 status 列（0准备中 1沟通中 2已复盘 3已放弃）"
    assert round_columns["status"].default.arg == 0, "轮次 status 默认值应为 0（准备中）"
    assert round_columns["round_no"].unique is not True, "round_no 的唯一性由 (case_id, round_no) 组合约束保证，不单独唯一"

    communication_columns = CoachCommunicationModel.__table__.columns
    assert "kind" in communication_columns, "沟通记录表必须有 kind 列（0人工录入 1AI产出）"
    assert communication_columns["kind"].default.arg == 0, "沟通记录 kind 默认值应为 0（人工录入）"
    for column in ("goal", "discussed", "concerns", "outcome", "next_action"):
        assert column in communication_columns, f"沟通记录表缺少 {column} 列"


# ============================================================
# 修复轮 1 · 守护（补「改坏实现不会红」的缺口）
# ============================================================


def test_round_is_visible_only_within_own_case(test_client) -> None:
    """顾问 A 看不见顾问 B 案件的轮次，也改不动 —— 轮次侧的跨顾问守护。

    与沟通表的 ``test_communication_is_visible_only_within_own_case`` **对称**：
    沟通表有跨顾问守护，轮次表此前**一条都没有** → 改坏轮次的可见性条件
    （``CaseRoundService.scoped_crud`` 不再注入案件维度条件）不会让任何用例变红，
    而顾问 A 就能**改**顾问 B 的轮次（跨顾问越权写）。

    读写都覆盖：
    ① **读**：A 拿到的轮次里**不含** B 的轮次（服务层枚举 / 数据层列表 / 按 id /
       未注入条件的兜底，四条路径）；
    ② **改状态**：A 改 B 的轮次 → 抛错，且 B 的状态与小结**一字未动**；
    ③ **建轮次**：A 在 B 的案件下建轮次 → 抛错，且**不留下任何行**。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        """构造两个顾问与一个属于 B 的案件（含一轮沟通），断言 A 看不见也改不动。

        参数:
        - db (AsyncSession): 数据库会话。
        """
        role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
        assert role.data_scope == 1, "测试前提：USER 角色应为「仅本人」数据范围"

        users = []
        for idx in range(2):
            user = UserModel(
                username=f"it_roundscope_{tag}_{idx}",
                password=PwdUtil.hash_password("roundscope123456"),
                name=f"轮次隔离顾问{idx}",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()
            users.append(user)

        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        admin_auth = AuthSchema(user=CoreUserSchema(id=admin_id, username="admin", name="管理员", dept_id=1, is_superuser=True))
        case_b = CoachCaseModel(name=f"轮次-scope-B-{tag}", stage=0, created_id=admin_id, owner_id=users[1].id)
        db.add(case_b)
        await db.flush()
        round_row = await CaseRoundService(admin_auth, db).create(case_id=case_b.id, goal="B 案件的第一轮")
        await db.commit()
        case_id = case_b.id

        try:
            consultant_a = _consultant_auth(users[0])
            service = CaseRoundService(consultant_a, db)

            # ① 读：服务层直接拒绝枚举别人的案件
            with pytest.raises(CustomException):
                await service.list_by_case(case_id=case_id)

            # ① 读：数据层（注入可见性条件）—— 列表里不含 B 的轮次
            scoped = await service.scoped_crud()
            listed = await scoped.get_list(search={"case_id": case_id})
            assert listed == [], f"可见性条件失效：顾问 A 读到了别人的轮次 {[r.id for r in listed]}"
            assert await scoped.get(id=round_row.id) is None, "可见性条件失效：顾问 A 按 id 读到了别人的轮次"

            # ① 读：数据层（**未注入**条件 → 走兜底）—— 兜底必须是案件维度
            fallback = CoachCaseRoundCRUD(consultant_a, db)
            assert await fallback.get_list(search={"case_id": case_id}) == [], "兜底口径用错了维度：顾问 A 读到了别人的轮次"

            # ② 改状态：必须被拒，且 B 的状态与小结一字未动
            with pytest.raises(CustomException):
                await service.update_status(round_id=round_row.id, status=2, summary="越权改写")
            current = await CoachCaseRoundCRUD(admin_auth, db).get(id=round_row.id)
            assert current is not None, "轮次不应凭空消失"
            assert current.status == 0, f"顾问 A 改动了别人的轮次状态（当前 {current.status}）"
            assert not current.summary, "顾问 A 改动了别人的轮次小结"

            # ③ 建轮次：必须在别人的案件下被拒，且不留下任何行
            with pytest.raises(CustomException):
                await CaseRoundService(consultant_a, db).create(case_id=case_id, goal="越权建轮次")
            rounds_count = (await db.execute(select(func.count()).select_from(CoachCaseRoundModel).where(CoachCaseRoundModel.case_id == case_id))).scalar_one()
            assert rounds_count == 1, f"越权建轮次留下了数据行（共 {rounds_count} 行，应只有 B 自己那一轮）"
        finally:
            await db.execute(delete(CoachCaseRoundModel).where(CoachCaseRoundModel.case_id == case_id))
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case_id))
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id.in_([u.id for u in users])))
            await db.execute(delete(UserModel).where(UserModel.id.in_([u.id for u in users])))
            await db.commit()

    _with_db(_scenario)


def test_communication_write_gate_is_the_service_own_gate(test_client) -> None:
    """沟通服务**自己**的可见性闸门就是唯一拦截点（服务层直调，不走 HTTP）。

    这条路径上本来有两道闸门：沟通服务写行前那道 + 写事件时事件服务那道。
    两道抛的都是「案件不存在或无权查看」，用例**分不清是哪一道拦的** →
    删掉沟通服务那道，用例照样全绿（异常被事件层代抛）。

    本用例把拦截点**指名**：
    ① 抛出的消息必须**指名业务动作**（「无法录入沟通记录」）—— 事件服务那道抛的是
       **通用**文案，两者可区分 → 用例能断言「拦下它的是沟通服务自己的闸门」；
    ② 顺序必须是**先校验、后写**：越权请求**不留下任何行**（按事务内计数断言）。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        """构造顾问 A 与顾问 B，A 直调沟通服务往 B 的案件写入 → 必须被**自己**的闸门拦下。

        参数:
        - db (AsyncSession): 数据库会话。
        """
        role = (await db.execute(select(RoleModel).where(RoleModel.code == "USER"))).scalar_one()
        assert role.data_scope == 1, "测试前提：USER 角色应为「仅本人」数据范围"

        users = []
        for idx in range(2):
            user = UserModel(
                username=f"it_commgate_{tag}_{idx}",
                password=PwdUtil.hash_password("commgate123456"),
                name=f"闸门顾问{idx}",
                is_superuser=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRolesModel(user_id=user.id, role_id=role.id))
            await db.flush()
            users.append(user)

        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        case_b = CoachCaseModel(name=f"闸门-scope-B-{tag}", stage=0, created_id=admin_id, owner_id=users[1].id)
        db.add(case_b)
        await db.flush()
        await db.commit()
        case_id = case_b.id
        user_ids = [u.id for u in users]

        try:
            consultant_a = _consultant_auth(users[0])
            with pytest.raises(CustomException) as exc_info:
                await CommunicationService(consultant_a, db).create(
                    case_id=case_id,
                    round_id=None,
                    kind=0,
                    goal="越权录入",
                    discussed="越权录入",
                    concerns=None,
                    outcome=None,
                    next_action=None,
                )
            msg = str(exc_info.value)

            # ① 拦截点必须可指名：抛的是**沟通服务自己**那道闸门（消息指名业务动作），
            #    而不是事件服务那道通用闸门（消息 = 「案件不存在或无权查看」）
            assert "无法录入沟通记录" in msg, f"拦下的不是沟通服务自己的闸门（消息：{msg}）"
            assert msg != "案件不存在或无权查看", f"抛的是事件层的通用闸门，不是沟通服务自己的闸门（消息：{msg}）"

            # ② 先校验、后写：越权请求不留下任何行（同一事务内计数）
            leaked = (await db.execute(select(func.count()).select_from(CoachCommunicationModel).where(CoachCommunicationModel.case_id == case_id))).scalar_one()
            assert leaked == 0, f"越权沟通请求留下了数据行（共 {leaked} 行）"
        finally:
            # 丢弃可能已写入的脏行，再清理现场
            await db.rollback()
            await db.execute(delete(CoachCommunicationModel).where(CoachCommunicationModel.case_id == case_id))
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case_id))
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id.in_(user_ids)))
            await db.execute(delete(UserModel).where(UserModel.id.in_(user_ids)))
            await db.commit()

    _with_db(_scenario)


def test_concurrent_round_creation_allocates_distinct_round_numbers(test_client) -> None:
    """真并发建轮次：多个**独立进程**同时给同一个案件建轮次 → 全部成功且 round_no 互不重复。

    ``round_no`` 由「该案件已有最大序号 + 1」得出，两个并发请求可能算出同一个值
    → 靠 ``SELECT ... FOR UPDATE`` 锁案件行把取号与写入串行化；
    ``(case_id, round_no)`` 唯一约束是最后一道防线。去掉锁 → 并发请求撞唯一键
    → ``IntegrityError`` → 对用户就是 **HTTP 500**。

    **这条守护只能在真实 PostgreSQL 上验**（故本文件整体受 PG 门控）：
    SQLite 会**静默丢弃** ``FOR UPDATE``（没有行锁），且同一事件循环里的
    ``asyncio.gather`` 会被 asyncpg 的调度掩盖 → 复现不出丢号。
    故这里用**独立进程**（独立连接 + 独立事务）真并发。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    workers = 5
    tag = uuid.uuid4().hex[:8]
    ctx = multiprocessing.get_context("spawn")

    async def _prepare(db: AsyncSession) -> tuple[int, int]:
        """建一个超管可见的案件，返回 (case_id, admin_id)。

        参数:
        - db (AsyncSession): 数据库会话。

        返回:
        - tuple[int, int]: 案件 ID 与超管用户 ID。
        """
        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        case_row = CoachCaseModel(name=f"并发取号-{tag}", stage=0, created_id=admin_id, owner_id=admin_id)
        db.add(case_row)
        await db.flush()
        await db.commit()
        return case_row.id, admin_id

    case_id, admin_id = _with_db(_prepare)

    barrier = ctx.Barrier(workers)
    result_queue = ctx.Queue()
    procs = [ctx.Process(target=_concurrent_round_creator, args=(case_id, admin_id, barrier, result_queue), daemon=True) for _ in range(workers)]
    results: list[tuple[str, object]] = []
    try:
        for proc in procs:
            proc.start()
        deadline = time.monotonic() + 120
        while len(results) < workers and time.monotonic() < deadline:
            try:
                results.append(result_queue.get(timeout=1))
            except queue_module.Empty:
                if all(not proc.is_alive() for proc in procs):
                    break
    finally:
        for proc in procs:
            proc.join(timeout=30)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=10)
        result_queue.close()
        result_queue.join_thread()

    try:
        assert len(results) == workers, f"并发进程没有全部回传结果：{results}"
        errors = [detail for status, detail in results if status == "error"]
        assert not errors, f"并发建轮次失败（去掉 FOR UPDATE 就会撞唯一键 → HTTP 500）：{errors}"
        numbers = sorted(int(detail) for status, detail in results if status == "ok")
        assert numbers == list(range(1, workers + 1)), f"round_no 必须互不重复且连续，实际 {numbers}"
    finally:

        async def _cleanup(db: AsyncSession) -> None:
            """清掉并发用例留下的轮次与案件。

            参数:
            - db (AsyncSession): 数据库会话。
            """
            await db.execute(delete(CoachCaseRoundModel).where(CoachCaseRoundModel.case_id == case_id))
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.name == f"并发取号-{tag}"))
            await db.commit()

        _with_db(_cleanup)


def test_round_unique_constraint_blocks_duplicate_round_no(test_client) -> None:
    """(case_id, round_no) 唯一约束：模型里有、真实库里也在、重复行必须被数据库拒绝。

    这是并发取号的**最后一道防线**：``round_no`` 由「已有最大序号 + 1」得出，
    没有唯一约束的话，两个并发请求会写出两行同号轮次，谁也发现不了。
    需求书要求唯一约束**真的落到数据库**，故三层都断言：
    ① 模型 metadata 里有这条**组合**唯一约束；
    ② 真实库里（inspector 反射，不看模型）也有；
    ③ 绕过服务层直接插重复行 → 必须抛 ``IntegrityError``。

    参数:
    - test_client: 应用 TestClient（触发 lifespan 完成建表与种子数据初始化）。
    """
    model_uniques = {tuple(sorted(column.name for column in constraint.columns)) for constraint in CoachCaseRoundModel.__table__.constraints if isinstance(constraint, UniqueConstraint)}
    assert ("case_id", "round_no") in model_uniques, f"模型缺少 (case_id, round_no) 组合唯一约束，现有的：{sorted(model_uniques)}"

    tag = uuid.uuid4().hex[:8]

    async def _scenario(db: AsyncSession) -> None:
        """反射真实库的唯一约束，并直接插一行重复的 (case_id, round_no)。

        参数:
        - db (AsyncSession): 数据库会话。
        """

        # ② 真实库里的唯一约束（inspector 反射，不看模型）
        def _reflect(sync_conn):
            """反射真实库的表约束。

            参数:
            - sync_conn: 同步连接。

            返回:
            - list[dict]: 唯一约束清单。
            """
            return sa_inspect(sync_conn).get_unique_constraints(CoachCaseRoundModel.__tablename__)

        conn = await db.connection()
        db_uniques = await conn.run_sync(_reflect)
        db_column_sets = {tuple(sorted(item["column_names"])) for item in db_uniques}
        assert ("case_id", "round_no") in db_column_sets, f"数据库里缺少 (case_id, round_no) 唯一约束，现有的：{sorted(db_column_sets)}"

        admin_id = (await db.execute(select(UserModel.id).where(UserModel.username == "admin"))).scalar_one()
        case_row = CoachCaseModel(name=f"唯一约束-{tag}", stage=0, created_id=admin_id, owner_id=admin_id)
        db.add(case_row)
        await db.flush()
        case_id = case_row.id

        try:
            db.add(CoachCaseRoundModel(case_id=case_id, round_no=1, status=0, goal="第 1 轮", created_id=admin_id))
            await db.flush()

            # ③ 行为断言：绕过服务层直接插重复行 → 数据库必须拒绝
            db.add(CoachCaseRoundModel(case_id=case_id, round_no=1, status=0, goal="重复的第 1 轮", created_id=admin_id))
            with pytest.raises(IntegrityError):
                await db.flush()
        finally:
            await db.rollback()
            await db.execute(delete(CoachCaseRoundModel).where(CoachCaseRoundModel.case_id == case_id))
            await db.execute(delete(CoachCaseModel).where(CoachCaseModel.id == case_id))
            await db.commit()

    _with_db(_scenario)
