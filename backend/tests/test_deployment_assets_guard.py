"""部署资产守护测试（A8 + A9 同族）：容器必须挂到仓库根的 ``rubric/`` 与 ``skills/``，且环境变量指向同一处。

事实依据（全部来自仓库现状，不是推测）:

1. 后端镜像构建上下文 = ``backend/``（``docker/backend.Dockerfile`` 的 ``COPY . /app/``），
   **不含仓库根的 ``rubric/`` 与 ``skills/``** → 两套方法论资产都不会进镜像；
2. 容器内 ``BASE_DIR=/app`` → ``REPO_ROOT = BASE_DIR.parent = "/"``，
   ``RUBRIC_DIR`` / ``SKILLS_DIR`` 未配置时兜底解析成 ``/rubric`` 与 ``/skills``（都不存在）；
3. 两段式装载器在技能包缺失时**直接抛错**（不降级），方法论加载器同样按目录定位资产。

本守护把「挂载」与「环境变量」绑在一起断言 ——
只挂载不配环境变量（或两者指向不一致）→ 容器内读不到资产，
所以「挂载目标 == 环境变量值」才是真正的不变量。

⚠️ 为什么要落在 compose 的 ``environment:`` 而不是 env 文件：
compose 里 ``environment:`` 的优先级高于 ``env_file:``，且 compose 文件**被 Git 跟踪**；
而 ``docker/.env.development`` 是**真实文件（含密钥、不进 Git）** ——
只写在那里的路径，换机器重建就会丢（曾经就丢了 ``RUBRIC_DIR``）。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKER_DIR = REPO_ROOT / "docker"
COMPOSE_FILE = DOCKER_DIR / "docker-compose.dev.yaml"


@dataclass(frozen=True)
class Asset:
    """一类「仓库根资产」：方法论源文件（rubric）或技能包编译产物（skills）。

    属性:
    - host_subdir: 仓库根下的目录名。
    - container_path: 容器内挂载点（POSIX 绝对路径）。
    - env_key: 指向该目录的环境变量名。
    - has_content: 判据 —— 宿主目录里「确有内容」的谓词。
    """

    host_subdir: str
    container_path: str
    env_key: str
    has_content: Callable[[Path], bool]


def _has_rubric_files(root: Path) -> bool:
    """方法论源文件：``<场景>/v<n>.yaml``。"""
    return any(root.glob("*/v*.yaml"))


def _has_skill_packages(root: Path) -> bool:
    """技能包编译产物：``<场景>/v<n>/SKILL.md``。"""
    return any(path.is_dir() and (path / "SKILL.md").is_file() for path in root.glob("*/v*"))


ASSETS: tuple[Asset, ...] = (
    Asset("rubric", "/app/rubric", "RUBRIC_DIR", _has_rubric_files),
    Asset("skills", "/app/skills", "SKILLS_DIR", _has_skill_packages),
)


def _backend_service() -> dict:
    """读 compose 文件里的后端服务定义。

    返回:
    - dict: ``services.backend`` 原始定义。
    """
    data = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
    return data["services"]["backend"]


def _volumes() -> list[str]:
    """后端服务的卷声明（短语法字符串列表）。

    返回:
    - list[str]: 原始卷声明。
    """
    entries = _backend_service().get("volumes") or []
    assert all(isinstance(entry, str) for entry in entries), f"卷声明应为短语法字符串: {entries}"
    return list(entries)


def _split_volume(entry: str) -> tuple[str, str, str]:
    """把 ``../skills:/app/skills:ro`` 拆成 (源, 目标, 模式)。

    参数:
    - entry (str): 卷声明字符串。

    返回:
    - tuple[str, str, str]: (源路径, 容器内目标路径, 挂载模式)。
    """
    parts = entry.split(":")
    assert len(parts) >= 2, f"卷声明格式异常: {entry}"
    mode = parts[2] if len(parts) > 2 else ""
    return parts[0], parts[1], mode


def _find_volume(container_path: str) -> tuple[str, str, str] | None:
    """找挂到指定容器路径的卷声明。

    参数:
    - container_path (str): 容器内目标路径。

    返回:
    - tuple[str, str, str] | None: (源, 目标, 模式)；没找到返回 None。
    """
    for entry in _volumes():
        source, target, mode = _split_volume(entry)
        if target == container_path:
            return source, target, mode
    return None


def _env_value(env_key: str) -> str | None:
    """后端服务 ``environment`` 里的指定变量（未设置返回 None）。

    参数:
    - env_key (str): 环境变量名。

    返回:
    - str | None: 配置值。
    """
    env = _backend_service().get("environment") or {}
    assert isinstance(env, dict), f"environment 应为字典: {env}"
    value = env.get(env_key)
    return None if value is None else str(value)


@pytest.mark.parametrize("asset", ASSETS, ids=lambda asset: asset.host_subdir)
def test_backend_service_mounts_repo_asset_into_container(asset: Asset) -> None:
    """后端服务必须把仓库根的资产目录挂进容器（镜像里没有它）。"""
    found = _find_volume(asset.container_path)
    assert found is not None, (
        f"后端服务未挂载 {asset.host_subdir}/ → 容器内 {asset.container_path} 不存在，"
        f"方法论资产读取会直接失败。当前 volumes: {_volumes()}"
    )
    source = found[0]
    resolved = (DOCKER_DIR / source).resolve()
    assert resolved == (REPO_ROOT / asset.host_subdir).resolve(), f"挂载源不是仓库根的 {asset.host_subdir}/: {source}"
    assert resolved.is_dir(), f"挂载源目录不存在: {resolved}"


@pytest.mark.parametrize("asset", ASSETS, ids=lambda asset: asset.host_subdir)
def test_backend_service_asset_mount_is_read_only(asset: Asset) -> None:
    """资产目录只读挂载 —— 容器不得写坏仓库里的方法论资产。"""
    found = _find_volume(asset.container_path)
    assert found is not None, f"后端服务未挂载 {asset.container_path}（见上一条断言的说明）"
    mode = found[2]
    assert mode == "ro", f"{asset.host_subdir}/ 必须只读挂载，当前模式: {mode or '（未声明）'}"


@pytest.mark.parametrize("asset", ASSETS, ids=lambda asset: asset.host_subdir)
def test_backend_service_sets_asset_dir_to_mount_target(asset: Asset) -> None:
    """资产目录的环境变量必须存在，且与挂载目标一致（否则兜底解析到 /<目录>，仍会失败）。"""
    value = _env_value(asset.env_key)
    assert value is not None, (
        f"后端服务未设置 {asset.env_key} → 容器内按仓库根兜底解析成 /{asset.host_subdir}（不存在）。"
        f"⚠️ 只写在 docker/.env.development（真实文件、不进 Git）里**不算数** —— 换机器重建就会丢。"
    )
    found = _find_volume(asset.container_path)
    assert found is not None, f"后端服务未挂载 {asset.container_path}，{asset.env_key} 无处可指"
    assert value == found[1], f"{asset.env_key}({value}) 与挂载目标({found[1]}) 不一致"


@pytest.mark.parametrize("asset", ASSETS, ids=lambda asset: asset.host_subdir)
def test_configured_asset_dir_is_posix_absolute_path(asset: Asset) -> None:
    """容器内路径是 POSIX 绝对路径，且不写死宿主机路径（G1/G2）。"""
    value = _env_value(asset.env_key)
    assert value is not None, f"后端服务未设置 {asset.env_key}"
    assert value.startswith("/"), f"容器内路径应为 POSIX 绝对路径: {value}"
    assert "Users/" not in value, f"容器内路径不得写死宿主机路径（G1）: {value}"


@pytest.mark.parametrize("asset", ASSETS, ids=lambda asset: asset.host_subdir)
def test_repo_asset_dir_contains_content(asset: Asset) -> None:
    """挂载源里必须真有内容，否则挂上去也是空目录。"""
    asset_root = REPO_ROOT / asset.host_subdir
    assert asset_root.is_dir(), f"仓库根缺少 {asset.host_subdir}/ 目录: {asset_root}"
    assert asset.has_content(asset_root), f"{asset.host_subdir}/ 下没有可用的资产内容: {asset_root}"
