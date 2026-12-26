"""方法论 YAML 的加载与校验。

方法论是**业务资产**，不是代码：它放在**仓库根**的 ``rubric/`` 目录，
通过只读卷挂载进容器（``/app/rubric``），改方法论不需要重新构建镜像。
目录与命名约定（见 ``rubric/README.md``）：

    <RUBRIC_DIR>/<scene>/v<version>.yaml

loader 只认这一条路径：**目录名 = 场景，文件名 = 版本号**。

本模块**只读文件系统、不碰数据库**；对外入口是 ``RubricService``
（派发要点：接口双入口 —— 对外走 Service，loader 只作内部实现）。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml

from app.plugin.module_coach.common.core_adapter import CustomException

from ..setting import coach_settings
from .schema import RUBRIC_SCENES, RubricSnapshot

# 版本文件名前后缀：v<version>.yaml
_VERSION_PREFIX = "v"
_VERSION_SUFFIX = ".yaml"

# 权重之和的允许误差（浮点求和）
_WEIGHT_TOLERANCE = 0.01


def ensure_supported_scene(scene: str) -> str:
    """校验场景取值。

    参数:
    - scene (str): 场景名。

    返回:
    - str: 原样返回的场景名。

    异常:
    - CustomException: 场景不在支持列表时抛出（消息带出场景名，便于定位）。
    """
    if scene not in RUBRIC_SCENES:
        raise CustomException(msg=f"不支持的方法论场景：{scene}（支持：{'、'.join(RUBRIC_SCENES)}）")
    return scene


def parse_rubric_yaml(raw: str, source_name: str) -> RubricSnapshot:
    """解析并校验方法论 YAML 文本。

    校验规则：
    ① YAML 语法正确，且顶层是对象；
    ② 顶层必须含 ``scene`` / ``version`` / ``dimensions``；
    ③ 场景必须是支持的场景；
    ④ 至少有一个评判维度；
    ⑤ 维度权重之和为 1.0（允许 ±0.01 的浮点误差）—— 否则各维度评分不可比；
    ⑥ 每个维度必须有 ``source_ref``（方法论出处）与非空 ``criteria``（档位标准）。

    参数:
    - raw (str): YAML 文本内容。
    - source_name (str): 来源标识（一般是相对路径），用于错误信息。

    返回:
    - RubricSnapshot: 校验通过的方法论快照（``checksum`` 为空串，由 loader 加载文件时补上）。

    异常:
    - CustomException: 语法错误、缺字段、权重未归一、出处/档位缺失等。
    """
    try:
        data: Any = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise CustomException(msg=f"方法论文件解析失败（{source_name}）：{exc}") from exc

    if not isinstance(data, dict):
        raise CustomException(msg=f"方法论文件格式错误（{source_name}）：顶层必须是对象")

    for key in ("scene", "version", "dimensions"):
        if key not in data:
            raise CustomException(msg=f"方法论文件缺少必填字段 {key}（{source_name}）")

    ensure_supported_scene(str(data["scene"]))

    dimensions = data["dimensions"]
    if not isinstance(dimensions, list) or not dimensions:
        raise CustomException(msg=f"方法论文件没有任何评判维度（{source_name}）")

    total_weight = 0.0
    for dim in dimensions:
        if not isinstance(dim, dict):
            raise CustomException(msg=f"方法论维度格式错误（{source_name}）：维度必须是对象")
        try:
            total_weight += float(dim.get("weight", 0))
        except (TypeError, ValueError) as exc:
            raise CustomException(msg=f"方法论维度 {dim.get('key')} 的 weight 不是数字（{source_name}）") from exc
        if not dim.get("source_ref"):
            # 第二道防线：schema 的 ``Field(..., min_length=1)`` 已兜底空值，
            # 这条显式校验是为**报错文案**而设（指名哪个维度缺出处）—— 别当成可删的重复逻辑。
            raise CustomException(msg=f"方法论维度 {dim.get('key')} 缺少 source_ref（{source_name}）")
        if not dim.get("criteria"):
            raise CustomException(msg=f"方法论维度 {dim.get('key')} 缺少评判标准 criteria（{source_name}）")

    if abs(total_weight - 1.0) > _WEIGHT_TOLERANCE:
        raise CustomException(msg=f"方法论维度权重之和必须为 1.0，当前为 {total_weight:.3f}（{source_name}）")

    try:
        return RubricSnapshot.model_validate(data)
    except CustomException:
        # 业务异常原样上抛（底座 AST 护栏要求：宽泛 except 转换异常前必须先放行业务异常）
        raise
    except Exception as exc:
        raise CustomException(msg=f"方法论文件字段校验失败（{source_name}）：{exc}") from exc


class RubricLoader:
    """方法论文件加载器。

    只读文件系统，不碰数据库：把「方法论文件」这一层与「版本记录」那一层分开，
    让文件校验（纯函数）与版本治理（事务）各自可测。
    """

    def __init__(self, root: Path | None = None) -> None:
        """初始化加载器。

        参数:
        - root (Path | None): 方法论根目录；None 表示用配置里的 ``RUBRIC_DIR``
          （**调用时**读取，便于测试替换目录）。
        """
        self._root = root

    @property
    def root(self) -> Path:
        """方法论根目录。

        返回:
        - Path: 根目录绝对路径。
        """
        if self._root is not None:
            return self._root
        return coach_settings.RUBRIC_DIR

    def scene_dir(self, scene: str) -> Path:
        """场景目录。

        参数:
        - scene (str): 场景名。

        返回:
        - Path: ``<根目录>/<scene>``。
        """
        ensure_supported_scene(scene)
        return self.root / scene

    def version_file(self, scene: str, version: int) -> Path:
        """版本文件路径。

        参数:
        - scene (str): 场景名。
        - version (int): 版本号。

        返回:
        - Path: ``<根目录>/<scene>/v<version>.yaml``。
        """
        return self.scene_dir(scene) / f"{_VERSION_PREFIX}{version}{_VERSION_SUFFIX}"

    def list_versions(self, scene: str) -> list[tuple[int, Path]]:
        """枚举磁盘上已有的版本。

        参数:
        - scene (str): 场景名。

        返回:
        - list[tuple[int, Path]]: ``(版本号, 文件路径)``，按版本号升序。
        """
        directory = self.scene_dir(scene)
        if not directory.is_dir():
            return []
        found: list[tuple[int, Path]] = []
        for path in directory.glob(f"{_VERSION_PREFIX}*{_VERSION_SUFFIX}"):
            stem = path.stem
            if not stem.startswith(_VERSION_PREFIX):
                continue
            raw_version = stem[len(_VERSION_PREFIX) :]
            if not raw_version.isdigit():
                continue
            found.append((int(raw_version), path))
        return sorted(found, key=lambda item: item[0])

    def load(self, scene: str, version: int | None = None) -> RubricSnapshot:
        """加载某场景的方法论快照。

        参数:
        - scene (str): 场景名。
        - version (int | None): 版本号；None 表示取磁盘上的最大版本。

        返回:
        - RubricSnapshot: 方法论快照（含内容指纹）。

        异常:
        - CustomException: 场景不支持、文件不存在、文件校验不通过，或文件里的版本号
          与文件名对不上。
        """
        if version is None:
            versions = self.list_versions(scene)
            if not versions:
                raise CustomException(msg=f"未找到场景 {scene} 的方法论文件（目录 {self.scene_dir(scene)}）")
            version = versions[-1][0]
        path = self.version_file(scene, version)
        if not path.is_file():
            raise CustomException(msg=f"方法论文件不存在：{self.source_name(path)}")
        snapshot = self.load_path(path)
        if snapshot.version != version:
            # 文件名与内容对不上 → 方法论资产的版本会串，发布记录也会跟着错位
            raise CustomException(msg=f"方法论文件版本号不一致：{self.source_name(path)} 内容为 {snapshot.version}，应为 {version}")
        return snapshot

    def load_path(self, path: Path) -> RubricSnapshot:
        """按文件路径加载并校验方法论快照。

        参数:
        - path (Path): 方法论文件路径。

        返回:
        - RubricSnapshot: 方法论快照（含内容指纹）。

        异常:
        - CustomException: 文件读不出或校验不通过。
        """
        try:
            raw = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            raise CustomException(msg=f"方法论文件读取失败（{self.source_name(path)}）：{exc}") from exc
        except UnicodeDecodeError as exc:
            raise CustomException(msg=f"方法论文件编码非法（{self.source_name(path)}）：{exc}") from exc
        snapshot = parse_rubric_yaml(raw, self.source_name(path))
        return snapshot.model_copy(update={"checksum": self.checksum_of(path)})

    def source_name(self, path: Path) -> str:
        """给错误信息用的来源标识（相对方法论根目录，不外泄宿主机绝对路径）。

        参数:
        - path (Path): 文件路径。

        返回:
        - str: 相对路径（如 ``resume/v1.yaml``）；不在根目录下时退化为文件名。
        """
        try:
            return str(Path(path).relative_to(self.root))
        except ValueError:
            return Path(path).name

    @staticmethod
    def version_of(path: Path) -> int | None:
        """从文件名解析版本号。

        参数:
        - path (Path): 文件路径（``v<version>.yaml`` → 版本号；其它命名返回 None）。

        返回:
        - int | None: 版本号；文件名不带版本号时返回 None。
        """
        stem = Path(path).stem
        if not stem.startswith(_VERSION_PREFIX):
            return None
        raw_version = stem[len(_VERSION_PREFIX) :]
        return int(raw_version) if raw_version.isdigit() else None

    @staticmethod
    def checksum_of(path: Path) -> str:
        """计算文件内容指纹。

        参数:
        - path (Path): 文件路径。

        返回:
        - str: sha256 十六进制摘要的**前 16 位**。
        """
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]
