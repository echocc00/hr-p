"""依赖漂移守护测试（A9）：``pyproject.toml`` 与容器安装源必须同步。

事实依据:

1. 容器**唯一**依赖安装源 = ``docker/backend.Dockerfile`` 里 ``pip install -r`` 列出的文件
   （当前：``requirements/base.txt`` + ``requirements/db/${DB}.txt`` + ``requirements/storage.txt``）；
2. 开发环境用 ``backend/pyproject.toml``（uv sync 装 core + 可选 extra + dev 组）；
3. 两边漂移时**没有任何测试会报错** —— 开发环境照跑，容器启动才 ImportError 崩掉。

本守护从 **Dockerfile 反推**容器安装源（不写死文件清单，加了新 requirements 文件自动纳入），
然后四个方向比对:

1. pyproject 核心依赖必须都能在容器里装到（否则「开发能跑、容器崩」）；
2. pyproject 可选依赖（数据库驱动等）必须都在容器安装源里；
3. 容器会装的包必须在 pyproject 里**被声明**（core 或 extra）——
   只写在 requirements 里、pyproject 没声明 → 开发环境不保证装得到；
4. 同一个包在两边的版本约束必须一致（否则开发验证的版本 ≠ 容器跑的版本）。

外加一条反向约束：dev 组（pytest/ruff 等）**不允许**进容器安装源（生产不装测试工具）。
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PYPROJECT_FILE = BACKEND_DIR / "pyproject.toml"
DOCKERFILE = REPO_ROOT / "docker" / "backend.Dockerfile"
REQUIREMENTS_DIR = BACKEND_DIR / "requirements"

# 一行依赖：名称 + 可选 extras + 版本约束（注释已在解析前剥掉）
_REQ_RE = re.compile(r"^([A-Za-z0-9._-]+)\s*(\[[^\]]*\])?\s*(.*)$")
# Dockerfile 里的 ``-r /app/requirements/<相对路径>``
_DOCKER_REQ_RE = re.compile(r"-r\s+/app/requirements/([^\s\\]+)")


def _parse_requirement(raw: str) -> tuple[str, str] | None:
    """把一行依赖解析成 (规范化键, 规范化版本约束)。

    规范化规则：名称小写且 ``_``/``.`` 折成 ``-``；extras 小写去空格；版本约束去空格并小写。

    参数:
    - raw (str): 依赖声明原文（一行）。

    返回:
    - tuple[str, str] | None: (键, 版本约束)；空行/注释行返回 None。
    """
    text = raw.split("#", 1)[0].strip()
    if not text or text.startswith("-"):
        return None
    matched = _REQ_RE.match(text)
    if not matched:
        return None
    name = matched.group(1).lower().replace("_", "-").replace(".", "-")
    extras = (matched.group(2) or "").lower().replace(" ", "")
    spec = re.sub(r"\s+", "", matched.group(3) or "").lower()
    return f"{name}{extras}", spec


def _read_requirement_file(path: Path) -> dict[str, str]:
    """读一个 requirements 文件 → {键: 版本约束}。

    参数:
    - path (Path): requirements 文件路径。

    返回:
    - dict[str, str]: 依赖映射。
    """
    parsed: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        item = _parse_requirement(line)
        if item:
            parsed[item[0]] = item[1]
    return parsed


def _container_requirement_files() -> list[Path]:
    """从 Dockerfile 反推容器实际安装的 requirements 文件。

    ``db/${DB}.txt`` 展开成 ``requirements/db/`` 下的全部变体（数据库驱动随 DATABASE_TYPE 变化）。

    返回:
    - list[Path]: requirements 文件路径列表。
    """
    text = DOCKERFILE.read_text(encoding="utf-8")
    files: list[Path] = []
    for relative in _DOCKER_REQ_RE.findall(text):
        if "${" in relative:
            files.extend(sorted((REQUIREMENTS_DIR / Path(relative).parent).glob("*.txt")))
        else:
            files.append(REQUIREMENTS_DIR / relative)
    return files


def _container_dependencies() -> dict[str, str]:
    """容器会装上的全部依赖 → {键: 版本约束}。

    返回:
    - dict[str, str]: 依赖映射。
    """
    merged: dict[str, str] = {}
    for path in _container_requirement_files():
        merged.update(_read_requirement_file(path))
    return merged


def _pyproject_data() -> dict:
    """解析 pyproject.toml。

    返回:
    - dict: TOML 顶层数据。
    """
    return tomllib.loads(PYPROJECT_FILE.read_text(encoding="utf-8"))


def _dependency_map(items: list[str]) -> dict[str, str]:
    """依赖声明列表 → {键: 版本约束}。

    参数:
    - items (list[str]): 依赖声明。

    返回:
    - dict[str, str]: 依赖映射。
    """
    parsed: dict[str, str] = {}
    for item in items:
        value = _parse_requirement(item)
        assert value is not None, f"无法解析依赖声明: {item}"
        parsed[value[0]] = value[1]
    return parsed


def _core_dependencies() -> dict[str, str]:
    """pyproject 核心依赖。

    返回:
    - dict[str, str]: 依赖映射。
    """
    return _dependency_map(_pyproject_data()["project"]["dependencies"])


def _optional_dependencies() -> dict[str, str]:
    """pyproject 全部可选依赖（各 extra 合并）。

    返回:
    - dict[str, str]: 依赖映射。
    """
    merged: dict[str, str] = {}
    for items in _pyproject_data()["project"]["optional-dependencies"].values():
        merged.update(_dependency_map(items))
    return merged


def _dev_dependencies() -> dict[str, str]:
    """pyproject dev 组依赖（开发/测试工具，容器不装）。

    返回:
    - dict[str, str]: 依赖映射。
    """
    return _dependency_map(_pyproject_data()["dependency-groups"]["dev"])


def test_container_install_sources_are_discovered_from_dockerfile() -> None:
    """守护自身不能空跑：先确认真的从 Dockerfile 解析出了安装源。"""
    files = _container_requirement_files()
    relative = {path.relative_to(BACKEND_DIR).as_posix() for path in files}
    assert "requirements/base.txt" in relative, f"没解析到核心安装源: {relative}"
    assert "requirements/storage.txt" in relative, f"没解析到存储协议安装源: {relative}"
    assert any(item.startswith("requirements/db/") for item in relative), f"没解析到数据库驱动安装源: {relative}"
    assert _container_dependencies(), "容器安装源解析为空 —— 后续断言会空跑"


def test_core_dependencies_are_installed_in_container() -> None:
    """核心依赖必须在容器安装源里（否则开发能跑、容器启动崩）。"""
    core = _core_dependencies()
    container = _container_dependencies()
    missing = sorted(key for key in core if key not in container)
    assert not missing, f"以下核心依赖只在 pyproject 声明、容器装不到: {missing}"


def test_optional_dependencies_are_installed_in_container() -> None:
    """可选依赖（数据库驱动等）也必须在容器安装源里。"""
    extras = _optional_dependencies()
    container = _container_dependencies()
    missing = sorted(key for key in extras if key not in container)
    assert not missing, f"以下可选依赖不在容器安装源里: {missing}"


def test_container_dependencies_are_declared_in_pyproject() -> None:
    """容器会装的包必须在 pyproject 里被声明（core 或 extra）——否则开发环境不保证装得到。"""
    container = _container_dependencies()
    declared = set(_core_dependencies()) | set(_optional_dependencies())
    undeclared = sorted(key for key in container if key not in declared)
    assert not undeclared, f"以下包会被容器装上、但 pyproject 未声明: {undeclared}"


def test_dependency_versions_are_consistent() -> None:
    """同一个包在 pyproject 与容器安装源里的版本约束必须一致。"""
    container = _container_dependencies()
    mismatched: list[str] = []
    for declared in (_core_dependencies(), _optional_dependencies()):
        for key, spec in declared.items():
            if key in container and container[key] != spec:
                mismatched.append(f"{key}: pyproject={spec} / 容器={container[key]}")
    assert not mismatched, f"版本约束不一致: {mismatched}"


def test_dev_group_is_not_installed_in_container() -> None:
    """dev 组（pytest/ruff 等）不进生产镜像（与 pyproject 注释里的设计一致）。"""
    dev = _dev_dependencies()
    container = _container_dependencies()
    leaked = sorted(key for key in dev if key in container)
    assert not leaked, f"开发/测试工具不应进容器安装源: {leaked}"
