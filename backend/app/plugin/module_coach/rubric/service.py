"""方法论引擎的业务层 —— 对外唯一入口。

派发要点的「接口双入口」：**对外一律走 ``RubricService``**，
``RubricLoader`` 只作内部实现（加载与校验是纯文件操作，不该被业务代码直接调用）。

三层职责：
- ``RubricLoader``：方法论 **文件** 的定位与校验（纯文件操作）；
- ``coach_rubric_version`` 表：方法论 **版本** 的发布记录（谁、何时、哪份文件）；
- 本层：把两者接起来 —— 发布（写版本 + 切生效）、读取当前生效版本、版本 diff。

**关于数据权限（G8）**：方法论是**全局方法论资产**，不按人隔离 ——
理由写在 ``rubric/crud.py`` 的模块说明里（AI 的判断必须贴着猎头本人的方法论跑，
按人隔离会让同一岗位的判断依据因人而异）。本层因此不做行级过滤，
可见性边界由功能权限（``module_coach:rubric:*``）承担；
发布动作另加**平台管理员专属**校验（G9：AI 不得自动发布方法论）。
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException

from .crud import CoachRubricVersionCRUD
from .loader import RubricLoader, ensure_supported_scene
from .model import CoachRubricVersionModel
from .schema import (
    RUBRIC_STATUS_ACTIVE,
    RUBRIC_STATUS_HISTORY,
    RubricDiffSchema,
    RubricDimensionDiff,
    RubricOutSchema,
    RubricSnapshot,
    RubricVersionOutSchema,
)


class RubricService:
    """方法论版本服务层。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化服务层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话（事务边界在 HTTP 层，CRUD 只 flush 不 commit）。
        """
        self.auth = auth
        self.db = db

    @property
    def loader(self) -> RubricLoader:
        """方法论文件加载器。

        返回:
        - RubricLoader: 加载器实例（根目录在**调用时**从配置读取）。
        """
        return RubricLoader()

    def crud(self) -> CoachRubricVersionCRUD:
        """构造方法论版本 CRUD。

        返回:
        - CoachRubricVersionCRUD: 数据层实例。
        """
        return CoachRubricVersionCRUD(self.auth, self.db)

    # ============================================================
    # 发布
    # ============================================================

    def ensure_admin(self) -> None:
        """G9：发布方法论是**平台管理员专属**动作。

        AI 只能提候选，方法论的生效版本必须由人显式发布 ——
        否则「AI 改了自己的评判依据」，方法论资产就不可信了。

        异常:
        - CustomException: 当前用户不是平台管理员时抛出（403）。
        """
        user = self.auth.user
        if not user or not user.is_superuser:
            raise CustomException(msg="仅平台管理员可发布方法论版本", code=RET.FORBIDDEN.code)

    def resolve_rubric_file(self, file_path: str) -> Path:
        """把请求里的文件路径解析成方法论根目录内的真实文件。

        参数:
        - file_path (str): 相对方法论根目录的路径（如 ``resume/v1.yaml``），也接受绝对路径。

        返回:
        - Path: 解析后的真实文件路径。

        异常:
        - CustomException: 路径越出方法论根目录、或文件不存在时抛出。
        """
        loader = self.loader
        root = loader.root.resolve()
        candidate = Path(file_path)
        resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise CustomException(msg=f"方法论文件路径必须位于方法论目录内：{file_path}") from exc
        if not resolved.is_file():
            raise CustomException(msg=f"方法论文件不存在：{file_path}")
        return resolved

    def relative_path(self, path: Path) -> str:
        """把真实文件路径转成相对方法论根目录的路径（入库用，避免存宿主机绝对路径）。

        参数:
        - path (Path): 文件路径。

        返回:
        - str: 相对路径（如 ``resume/v1.yaml``）。
        """
        try:
            return str(Path(path).resolve().relative_to(self.loader.root.resolve()))
        except ValueError:
            return Path(path).name

    async def publish(self, scene: str, file_path: str, published_by: int | None = None) -> RubricOutSchema:
        """发布方法论新版本（并把旧版本置为历史）。

        流程：
        ① 管理员专属校验（G9）；
        ② 解析路径（必须落在方法论根目录内）+ 加载校验文件（YAML 规则、场景一致性）；
        ③ 同一场景同一版本的**幂等**处理：内容指纹相同且已生效 → 直接返回，不新增行、
           不改动发布时间；
        ④ 事务内「先置 0 再置 1」：旧生效版本置为历史，新版本置为生效；
        ⑤ flush 后校验该场景下 ``status=1`` 的行数 == 1（软约束，见下方说明）。

        关于「同一场景 status=1 唯一」的实现取舍（裁决 H）：
        **没有**使用 PostgreSQL 部分唯一索引（``WHERE status=1``）—— 那会绑定方言，
        底座是 MySQL/PG 双支持。改用「事务内先置 0 再置 1 + 行数校验」的软约束：
        两次写都在同一事务里，要么都成、要么都回滚；行数校验兜住异常路径。
        代价是极端并发下（同一场景首次发布、且两个事务完全同时）仍可能短暂双生效，
        故额外用 ``SELECT ... FOR UPDATE`` 把同一场景的并发发布串行化。

        参数:
        - scene (str): 场景（resume / call）。
        - file_path (str): 方法论文件路径（相对方法论根目录）。
        - published_by (int | None): 发布人 ID；None 时取当前登录人。

        返回:
        - RubricOutSchema: 发布结果（版本记录 + 该版本的方法论维度）。

        异常:
        - CustomException: 非管理员、路径越界、文件不存在/非法、场景不一致、生效版本数异常。
        """
        ensure_supported_scene(scene)
        self.ensure_admin()

        path = self.resolve_rubric_file(file_path)
        snapshot = self.loader.load_path(path)
        if snapshot.scene != scene:
            raise CustomException(msg=f"方法论文件场景与发布场景不一致：文件为 {snapshot.scene}，发布为 {scene}")
        file_version = self.loader.version_of(path)
        if file_version is not None and file_version != snapshot.version:
            # 文件名版本号与内容版本号对不上 → 发布会把版本记错（发布记录与资产脱节）
            raise CustomException(msg=f"方法论文件版本号不一致：{self.loader.source_name(path)} 内容为 {snapshot.version}，文件名应为 v{snapshot.version}.yaml")

        relative = self.relative_path(path)
        checksum = snapshot.checksum
        user_id = self.auth.user.id if self.auth.user else None
        publisher = published_by if published_by is not None else user_id

        # 同一场景的行加锁（FOR UPDATE）：把并发发布串行化，PG 下生效，SQLite 下自动忽略
        rows = (
            await self.db.execute(
                select(CoachRubricVersionModel)
                .where(CoachRubricVersionModel.scene == scene, CoachRubricVersionModel.is_deleted.is_(False))
                .with_for_update()
            )
        ).scalars().all()

        target = next((row for row in rows if row.version == snapshot.version), None)
        if target is not None and target.checksum == checksum and target.status == RUBRIC_STATUS_ACTIVE:
            # 幂等：同一份内容重复发布 → 不新增行、不改动生效状态与发布时间
            return self._to_out_schema(target, snapshot)

        now = datetime.now(UTC)
        # ① 先把旧的生效版本置 0（历史）
        for row in rows:
            if target is not None and row.id == target.id:
                continue
            if row.status == RUBRIC_STATUS_ACTIVE:
                row.status = RUBRIC_STATUS_HISTORY
                row.updated_id = user_id
        # ② 再把目标版本置 1（生效）
        if target is None:
            target = CoachRubricVersionModel(
                scene=scene,
                version=snapshot.version,
                status=RUBRIC_STATUS_ACTIVE,
                file_path=relative,
                checksum=checksum,
                published_at=now,
                published_by=publisher,
                created_id=user_id,
                updated_id=user_id,
            )
            self.db.add(target)
        else:
            target.status = RUBRIC_STATUS_ACTIVE
            target.file_path = relative
            target.checksum = checksum
            target.published_at = now
            target.published_by = publisher
            target.updated_id = user_id
        await self.db.flush()

        # ③ 软约束校验：同一场景下生效版本必须恰好一条（不满足 → 抛错回滚事务）
        active_count = await self.crud().count(scene=scene, status=RUBRIC_STATUS_ACTIVE)
        if active_count != 1:
            raise CustomException(msg=f"发布失败：场景 {scene} 的生效版本数为 {active_count}，应为 1")

        return self._to_out_schema(target, snapshot)

    # ============================================================
    # 读取
    # ============================================================

    async def current(self, scene: str) -> RubricSnapshot:
        """获取当前生效的方法论快照。

        参数:
        - scene (str): 场景（resume / call）。

        返回:
        - RubricSnapshot: 生效版本的方法论快照。

        异常:
        - CustomException: 场景不支持、尚无生效版本、文件缺失或文件内容与发布记录不一致。
        """
        ensure_supported_scene(scene)
        row = await self.crud().get(scene=scene, status=RUBRIC_STATUS_ACTIVE)
        if row is None:
            raise CustomException(msg=f"场景 {scene} 尚无生效的方法论版本")
        path = self.resolve_rubric_file(row.file_path)
        snapshot = self.loader.load_path(path)
        if snapshot.checksum != row.checksum:
            raise CustomException(msg=f"方法论文件内容已变更（{row.file_path}），请重新发布后再使用")
        return snapshot

    async def list_versions(
        self,
        scene: str | None = None,
        page_no: int = 1,
        page_size: int = 10,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[RubricVersionOutSchema]:
        """分页查询方法论版本记录。

        参数:
        - scene (str | None): 场景过滤；None 表示不限场景。
        - page_no (int): 页码。
        - page_size (int): 每页条数。
        - order_by (list[dict[str, str]] | None): 排序规则。

        返回:
        - PageResultSchema[RubricVersionOutSchema]: 分页结果。
        """
        search: dict[str, Any] = {}
        if scene is not None:
            ensure_supported_scene(scene)
            search["scene"] = scene
        offset = (page_no - 1) * page_size
        return await self.crud().page(
            offset=offset,
            limit=page_size,
            order_by=order_by or [{"version": "desc"}],
            search=search,
            out_schema=RubricVersionOutSchema,
        )

    async def diff(self, scene: str, from_version: int, to_version: int) -> RubricDiffSchema:
        """对比两个方法论版本。

        参数:
        - scene (str): 场景（resume / call）。
        - from_version (int): 基准版本。
        - to_version (int): 目标版本。

        返回:
        - RubricDiffSchema: 差异（新增 / 删除 / 变化 / 未变化的维度）。

        异常:
        - CustomException: 场景不支持或任一版本文件缺失/非法。
        """
        ensure_supported_scene(scene)
        before = self.loader.load(scene, from_version)
        after = self.loader.load(scene, to_version)

        before_map = {dim.key: dim for dim in before.dimensions}
        after_map = {dim.key: dim for dim in after.dimensions}

        added = [key for key in after_map if key not in before_map]
        removed = [key for key in before_map if key not in after_map]
        changed: list[RubricDimensionDiff] = []
        unchanged: list[str] = []
        for key, dim in after_map.items():
            old = before_map.get(key)
            if old is None:
                continue
            if (
                old.name != dim.name
                or abs(old.weight - dim.weight) > 1e-9
                or old.source_ref != dim.source_ref
                or old.criteria != dim.criteria
            ):
                changed.append(
                    RubricDimensionDiff(
                        key=key,
                        name=dim.name,
                        weight_before=old.weight,
                        weight_after=dim.weight,
                        source_ref_before=old.source_ref,
                        source_ref_after=dim.source_ref,
                        criteria_before=old.criteria,
                        criteria_after=dim.criteria,
                    )
                )
            else:
                unchanged.append(key)

        return RubricDiffSchema(
            scene=scene,
            from_version=from_version,
            to_version=to_version,
            added=added,
            removed=removed,
            changed=changed,
            unchanged=unchanged,
        )

    @staticmethod
    def _to_out_schema(row: CoachRubricVersionModel, snapshot: RubricSnapshot) -> RubricOutSchema:
        """把版本记录 + 快照合成发布结果。

        参数:
        - row (CoachRubricVersionModel): 版本记录。
        - snapshot (RubricSnapshot): 该版本的方法论快照。

        返回:
        - RubricOutSchema: 发布结果模型。
        """
        data = RubricVersionOutSchema.model_validate(row)
        return RubricOutSchema(**data.model_dump(), dimensions=snapshot.dimensions)
