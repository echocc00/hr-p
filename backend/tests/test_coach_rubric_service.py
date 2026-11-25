"""方法论引擎（rubric）**服务层**单元测试。

守护三条**服务层**不变式（接口层用例见 ``test_coach_rubric_api.py``）：

1. **路径根目录约束**（G1 精神）：``resolve_rubric_file`` 必须把待发布文件限定在
   方法论根目录内 —— 越界路径一律抛 ``CustomException``，消息含「方法论目录内」。
   覆盖四类越界形态：根外**合法**文件、``..`` 相对逃逸、指向根外的符号链接、
   **同前缀兄弟目录**（``<root>_evil``，锁死「按路径分量判定」而非字符串前缀）。
2. **发布闸门口径**（G9）：持 ``ADMIN`` / ``SUPER_ADMIN`` 角色**或**是超管才可发布 ——
   与 ``initialize.py`` 把 ``module_coach:rubric:publish`` 授给这两个角色的口径一致
   （权限串与实际能力不能互相矛盾）。
3. **「启用中角色」过滤**：角色查询必须带 ``sys_role.status = 0`` 谓词 ——
   底座 ``AuthPermission`` 只按**登录时**算好的权限串放行（会话内冻结），
   不复验角色状态，也没有「角色变更 → 会话失效」的逻辑；
   服务层这条谓词是**唯一**能在「管理员停用某角色」后收回其发布权的位置。
4. **入库路径必须是真实相对路径**：``relative_path`` 遇到越界路径必须**显式失败**，
   不得静默退化成裸文件名（那样会写进一条不指向任何真实相对路径的发布记录）。

本文件是**单元测试**：不依赖数据库、不依赖真实方法论资产（角色查询用最小替身回放）。
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import pytest

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.plugin.module_coach.rubric.service import RubricService
from app.plugin.module_coach.setting import coach_settings

# 一份**完全合法**的方法论 YAML（权重和 1.0、维度带 source_ref 与 criteria）：
# 越界拒绝必须来自「路径约束」，不能靠「YAML 不合法」蒙混过关。
VALID_RUBRIC = textwrap.dedent("""
    scene: resume
    version: 1
    dimensions:
      - key: impact_quantification
        name: 成果量化
        weight: 1.0
        source_ref: "方法论手册 §2.3"
        criteria:
          - level: 3
            desc: 每段经历含可验证的数字
""")


class _FakeResult:
    """``db.execute()`` 的最小替身：只提供 ``scalars().all()``。"""

    def __init__(self, rows: list[str]) -> None:
        self._rows = rows

    def scalars(self) -> _FakeResult:
        """返回自身（模拟 ``ScalarResult`` 的链式调用）。

        返回:
        - _FakeResult: 自身。
        """
        return self

    def all(self) -> list[str]:
        """返回全部角色码。

        返回:
        - list[str]: 角色码列表。
        """
        return list(self._rows)


class _FakeDb:
    """``AsyncSession`` 的最小替身：记录语句并回放角色码。"""

    def __init__(self, role_codes: list[str]) -> None:
        """初始化替身。

        参数:
        - role_codes (list[str]): 角色查询要回放的角色码。
        """
        self.role_codes = role_codes
        self.statements: list[Any] = []

    async def execute(self, statement: Any) -> _FakeResult:
        """执行语句（不落库），回放预设角色码。

        参数:
        - statement (Any): SQLAlchemy 语句。

        返回:
        - _FakeResult: 携带角色码的结果。
        """
        self.statements.append(statement)
        return _FakeResult(self.role_codes)


def _service(user: CoreUserSchema | None = None, role_codes: list[str] | None = None) -> RubricService:
    """构造被测服务层。

    参数:
    - user (CoreUserSchema | None): 当前登录人；None 表示普通测试用户。
    - role_codes (list[str] | None): 该用户持有的角色码。

    返回:
    - RubricService: 服务层实例（数据库用最小替身，路径解析与角色闸门都不落库）。
    """
    auth = AuthSchema(user=user if user is not None else CoreUserSchema(id=1, username="tester"))
    return RubricService(auth, _FakeDb(role_codes if role_codes is not None else []))


def _write(root: Path, name: str, raw: str = VALID_RUBRIC) -> Path:
    """写一个方法论文件。

    参数:
    - root (Path): 所在目录。
    - name (str): 文件名。
    - raw (str): YAML 文本。

    返回:
    - Path: 文件路径。
    """
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")
    return path


# ============================================================
# 1. 路径根目录约束
# ============================================================


def test_resolve_rubric_file_accepts_path_inside_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """根目录内的文件必须能解析（正向对照：守卫不是「一律拒绝」）。"""
    root = tmp_path / "rubric"
    target = _write(root / "resume", "v1.yaml")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", root)

    resolved = _service().resolve_rubric_file("resume/v1.yaml")

    assert resolved == target.resolve()


def test_resolve_rubric_file_rejects_valid_file_outside_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """根目录外的**合法**方法论文件也必须被拒 —— 拒绝理由必须是「路径越界」。"""
    root = tmp_path / "rubric"
    outside = _write(tmp_path / "outside", "v1.yaml")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", root)

    with pytest.raises(CustomException) as exc:
        _service().resolve_rubric_file(str(outside))

    assert "方法论目录内" in exc.value.msg


def test_resolve_rubric_file_rejects_relative_escape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``..`` 相对逃逸必须被拒。"""
    root = tmp_path / "rubric"
    _write(tmp_path / "outside", "v1.yaml")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", root)

    with pytest.raises(CustomException) as exc:
        _service().resolve_rubric_file("../outside/v1.yaml")

    assert "方法论目录内" in exc.value.msg


def test_resolve_rubric_file_rejects_symlink_pointing_outside_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """根内指向根外的符号链接必须被拒（不能靠「先 resolve 再判断」之外的巧合）。"""
    root = tmp_path / "rubric"
    outside = _write(tmp_path / "outside", "v1.yaml")
    link = root / "resume" / "v1.yaml"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside)
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", root)

    with pytest.raises(CustomException) as exc:
        _service().resolve_rubric_file("resume/v1.yaml")

    assert "方法论目录内" in exc.value.msg


def test_resolve_rubric_file_rejects_sibling_dir_with_same_prefix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """同前缀兄弟目录（``<root>_evil``）必须被拒 —— 按**路径分量**判定，不是字符串前缀。"""
    root = tmp_path / "rubric"
    sibling = _write(tmp_path / "rubric_evil", "v1.yaml")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", root)

    with pytest.raises(CustomException) as exc:
        _service().resolve_rubric_file(str(sibling))

    assert "方法论目录内" in exc.value.msg


# ============================================================
# 2. 发布闸门：角色码 ∈ {ADMIN, SUPER_ADMIN} 或超管
# ============================================================


async def test_ensure_admin_allows_superuser() -> None:
    """超管放行（不查角色）。"""
    user = CoreUserSchema(id=1, username="root", is_superuser=True)
    await _service(user=user).ensure_admin()


async def test_ensure_admin_allows_admin_role_holder() -> None:
    """持 ADMIN 角色的非超管放行 —— 与权限串的授予范围一致。"""
    user = CoreUserSchema(id=2, username="admin_role", is_superuser=False)
    await _service(user=user, role_codes=["ADMIN"]).ensure_admin()


async def test_ensure_admin_allows_super_admin_role_holder() -> None:
    """持 SUPER_ADMIN 角色的非超管放行。"""
    user = CoreUserSchema(id=3, username="super_admin_role", is_superuser=False)
    await _service(user=user, role_codes=["USER", "SUPER_ADMIN"]).ensure_admin()


async def test_ensure_admin_rejects_plain_user() -> None:
    """普通角色（非管理员）必须被拦下（403）。"""
    user = CoreUserSchema(id=4, username="user", is_superuser=False)
    with pytest.raises(CustomException) as exc:
        await _service(user=user, role_codes=["USER"]).ensure_admin()

    assert exc.value.status_code == 403
    assert "仅平台管理员" in exc.value.msg


async def test_ensure_admin_queries_roles_of_current_user() -> None:
    """角色判定必须查**当前登录人**的角色关联表（不能查成别人的）。"""
    user = CoreUserSchema(id=5, username="admin_role", is_superuser=False)
    service = _service(user=user, role_codes=["ADMIN"])

    await service.ensure_admin()

    statements = getattr(service.db, "statements", [])
    assert statements, "闸门必须查询角色关联表，而不是只看权限串"
    assert "sys_user_roles" in str(statements[0])
    params = statements[0].compile().params
    assert 5 in list(params.values()), "必须按当前登录人的 user_id 查角色"


async def test_ensure_admin_filters_only_enabled_roles_in_sql() -> None:
    """角色查询必须带「**启用中**」过滤（``sys_role.status = 0``）。

    为什么这条谓词是关键：底座 ``AuthPermission`` 只按**登录时**算好的权限串放行
    （会话内冻结），底座**不复验角色状态**、也没有「角色变更 → 会话失效」的逻辑 ——
    服务层这条谓词是「管理员停用某角色」后**唯一**能收回其发布权的位置。

    为什么单测能守住：``_FakeDb`` 只**回放预设角色码、完全不看 SQL 谓词**，
    结构上观测不到 ``status == 0``；所以这条断言必须**直接读编译后的 SQL**。
    """
    user = CoreUserSchema(id=6, username="disabled_role", is_superuser=False)
    service = _service(user=user, role_codes=["ADMIN"])

    await service.ensure_admin()

    statements = getattr(service.db, "statements", [])
    assert statements, "闸门必须查询角色关联表"
    sql = str(statements[0])
    assert "sys_role.status" in sql, f"角色查询必须过滤「启用中」状态，实际 SQL：{sql}"
    params = statements[0].compile().params
    assert params.get("status_1") == 0, f"启用中的角色状态值必须是 0，实际参数：{params}"


# ============================================================
# 3. 入库路径：越界必须显式失败（不得静默退化）
# ============================================================


def test_relative_path_returns_relative_path_inside_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """根目录内的文件必须转成相对路径（正向对照：守卫不是「一律拒绝」）。"""
    root = tmp_path / "rubric"
    target = _write(root / "resume", "v1.yaml")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", root)

    assert _service().relative_path(target) == "resume/v1.yaml"


def test_relative_path_raises_when_path_outside_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """路径越界必须**显式失败**，不能静默退化成裸文件名。

    静默退化成 ``Path(path).name`` 会写进一条**不指向任何真实相对路径**的发布记录
    （读回时解析不到文件），是一枚「静默降级」地雷。
    路径越界本就不该发生（``publish`` 的路径来自 ``resolve_rubric_file``）—— fail loud。
    """
    root = tmp_path / "rubric"
    root.mkdir()
    outside = tmp_path / "outside.yaml"
    outside.write_text("x", encoding="utf-8")
    monkeypatch.setattr(coach_settings, "RUBRIC_DIR", root)

    with pytest.raises(ValueError):
        _service().relative_path(outside)
