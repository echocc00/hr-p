"""部署资产守护测试（A8）：容器必须能看见仓库根的 ``skills/``，且 ``SKILLS_DIR`` 指向同一处。

事实依据（全部来自仓库现状，不是推测）:

1. 后端镜像构建上下文 = ``backend/``（``docker/backend.Dockerfile`` 的 ``COPY . /app/``），
   **不含仓库根的 ``skills/``** → 技能包编译产物不会进镜像；
2. 容器内 ``BASE_DIR=/app`` → ``REPO_ROOT = BASE_DIR.parent = "/"``，
   未配置 ``SKILLS_DIR`` 时兜底解析到 ``/skills``（不存在）；
3. 两段式装载器在技能包缺失时**直接抛错**（不降级），所以容器内必须读得到 ``/app/skills``。

本守护把「挂载」与「环境变量」绑在一起断言 ——
只挂载不配 ``SKILLS_DIR``（或两者指向不一致）→ 两段式一开就崩，
所以「挂载目标 == ``SKILLS_DIR``」才是真正的不变量。
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKER_DIR = REPO_ROOT / "docker"
COMPOSE_FILE = DOCKER_DIR / "docker-compose.dev.yaml"

# 仓库根的方法论技能包目录（与 rubric/ 同级）
SKILLS_HOST_SUBDIR = "skills"
# 容器内的挂载点：与 rubric 的挂载范式一致（/app/rubric → /app/skills）
SKILLS_CONTAINER_PATH = "/app/skills"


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


def _find_skills_volume() -> tuple[str, str, str] | None:
    """找挂到 ``/app/skills`` 的卷声明。

    返回:
    - tuple[str, str, str] | None: (源, 目标, 模式)；没找到返回 None。
    """
    for entry in _volumes():
        source, target, mode = _split_volume(entry)
        if target == SKILLS_CONTAINER_PATH:
            return source, target, mode
    return None


def _skills_env_value() -> str | None:
    """后端服务 ``environment`` 里的 ``SKILLS_DIR``（未设置返回 None）。

    返回:
    - str | None: 配置值。
    """
    env = _backend_service().get("environment") or {}
    assert isinstance(env, dict), f"environment 应为字典: {env}"
    value = env.get("SKILLS_DIR")
    return None if value is None else str(value)


def test_backend_service_mounts_repo_skills_into_container() -> None:
    """后端服务必须把仓库根的 skills/ 挂进容器（镜像里没有它）。"""
    found = _find_skills_volume()
    assert found is not None, (
        "后端服务未挂载 skills/ → 容器内 /app/skills 不存在，"
        "两段式装载器会直接抛「方法论技能包未编译」。"
        f"当前 volumes: {_volumes()}"
    )
    source = found[0]
    resolved = (DOCKER_DIR / source).resolve()
    assert resolved == (REPO_ROOT / SKILLS_HOST_SUBDIR).resolve(), f"挂载源不是仓库根的 skills/: {source}"
    assert resolved.is_dir(), f"挂载源目录不存在: {resolved}"


def test_backend_service_skills_mount_is_read_only() -> None:
    """技能包目录只读挂载 —— 容器不得写坏仓库里的方法论产物。"""
    found = _find_skills_volume()
    assert found is not None, f"后端服务未挂载 {SKILLS_CONTAINER_PATH}（见上一条断言的说明）"
    mode = found[2]
    assert mode == "ro", f"skills/ 必须只读挂载，当前模式: {mode or '（未声明）'}"


def test_backend_service_sets_skills_dir_to_mount_target() -> None:
    """``SKILLS_DIR`` 必须存在，且与挂载目标一致（否则兜底解析到 /skills，仍会崩）。"""
    value = _skills_env_value()
    assert value is not None, (
        "后端服务未设置 SKILLS_DIR → 容器内按仓库根兜底解析成 /skills（不存在），"
        "两段式装载器仍会抛「方法论技能包未编译」。"
    )
    found = _find_skills_volume()
    assert found is not None, "后端服务未挂载 skills/，SKILLS_DIR 无处可指"
    assert value == found[1], f"SKILLS_DIR({value}) 与挂载目标({found[1]}) 不一致"


def test_configured_skills_dir_is_posix_absolute_path() -> None:
    """容器内路径是 POSIX 绝对路径，且不写死宿主机路径（G1/G2）。"""
    value = _skills_env_value()
    assert value is not None, "后端服务未设置 SKILLS_DIR"
    assert value.startswith("/"), f"容器内路径应为 POSIX 绝对路径: {value}"
    assert "Users/" not in value, f"容器内路径不得写死宿主机路径（G1）: {value}"


def test_repo_skills_dir_contains_compiled_packages() -> None:
    """挂载源里必须真有编译产物，否则挂上去也是空目录。"""
    skills_root = REPO_ROOT / SKILLS_HOST_SUBDIR
    assert skills_root.is_dir(), f"仓库根缺少 skills/ 目录: {skills_root}"
    packages = sorted(path for path in skills_root.glob("*/v*") if path.is_dir())
    assert packages, f"skills/ 下没有任何 <场景>/v<n> 编译产物: {skills_root}"
    assert any((package / "SKILL.md").is_file() for package in packages), f"编译产物缺少 SKILL.md: {packages}"
