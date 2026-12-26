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

import yaml
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserRolesModel

from ..setting import coach_settings
from .crud import CoachRubricVersionCRUD
from .loader import RubricLoader, ensure_supported_scene
from .manifest import build_manifest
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
from .skill import skill_file_names
from .skill_schema import SkillCompileResult, SkillManifest

# 平台管理员角色码：与 initialize.py 的授权矩阵保持一致
# （module_coach:rubric:publish 授给 ADMIN + SUPER_ADMIN 两个角色）
ADMIN_ROLE_CODES: frozenset[str] = frozenset({"ADMIN", "SUPER_ADMIN"})

# YAML 序列化时的行宽：取一个大值 → **不折行**。
# PyYAML 默认在 80 列处按空格折行（折行处会被还原成一个空格，语义不变但文本变了）；
# 草案要「逐字回读」且要给人看，折行只会让 diff 变脏。
_YAML_WIDTH: int = 4096


def serialize_rubric_yaml(snapshot: RubricSnapshot, header: str | None = None) -> str:
    """把方法论快照**序列化成 YAML 文本**（``loader.py`` 只有解析，没有序列化）。

    为什么落在服务层：解析（``loader.parse_rubric_yaml``）是**读**方法论，
    序列化只服务于「产出**草案**」这一条路径 —— 草案产出是**版本治理**动作，
    与发布/审批同属一层，故不放进 loader（loader 保持「只读文件系统」的单一面孔）。

    产出的文本必须能被 ``parse_rubric_yaml`` **原样**重新解析
    （维度与档位齐全、权重和仍为 1.0）—— 生成一份加载不了的草案等于白干。

    ``evidence_hint`` 为空的档位**不落该键**（与仓库里的方法论资产同款写法）。

    参数:
    - snapshot (RubricSnapshot): 方法论快照。
    - header (str | None): 文本**头部注释**（逐行以 ``#`` 开头）；None 表示不加。

    返回:
    - str: YAML 文本（以换行结尾）。
    """
    data: dict[str, Any] = {
        "scene": snapshot.scene,
        "version": snapshot.version,
        "dimensions": [
            {
                "key": dim.key,
                "name": dim.name,
                "weight": dim.weight,
                "source_ref": dim.source_ref,
                "criteria": [
                    {key: value for key, value in (("level", item.level), ("desc", item.desc), ("evidence_hint", item.evidence_hint)) if value is not None}
                    for item in dim.criteria
                ],
            }
            for dim in snapshot.dimensions
        ],
    }
    body = yaml.safe_dump(
        data,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=_YAML_WIDTH,
    )
    return f"{header}{body}" if header else body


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

    async def ensure_admin(self, msg: str = "仅平台管理员可发布方法论版本") -> None:
        """G9：发布方法论是**平台管理员专属**动作。

        AI 只能提候选，方法论的生效版本必须由人显式发布 ——
        否则「AI 改了自己的评判依据」，方法论资产就不可信了。

        放行口径：**持 ADMIN / SUPER_ADMIN 角色** 或 **是超管**。
        与 ``initialize.py`` 的授权矩阵一致（publish 权限串授给这两个角色）——
        权限串与实际能力不能给出两个互相矛盾的答案
        （否则给非超管挂 ADMIN 角色后，底座放行而服务层 403）。

        **判据只有这一份**：其他模块需要管理员闸门时**复用**本方法并传自己的
        文案（``case/service.py`` 的「标记验收数据」闸门即如此）——
        在别的模块另写一份角色判据，前后端口径漂移是本项目最贵的 bug。

        参数:
        - msg (str): 拒绝时返回给调用方的文案（默认是发布闸门的原话）。

        异常:
        - CustomException: 当前用户既非管理员角色、也非超管时抛出（403）。
        """
        user = self.auth.user
        if not user or not user.id:
            raise CustomException(msg=msg, code=RET.FORBIDDEN.code)
        if user.is_superuser:
            return
        if await self.has_admin_role(user.id):
            return
        raise CustomException(msg=msg, code=RET.FORBIDDEN.code)

    async def has_admin_role(self, user_id: int) -> bool:
        """判断用户是否持有**启用中**的管理员角色。

        参数:
        - user_id (int): 用户 ID。

        返回:
        - bool: 持有 ADMIN / SUPER_ADMIN 角色返回 True；否则 False。
        """
        codes = (
            await self.db.execute(
                select(RoleModel.code)
                .join(UserRolesModel, UserRolesModel.role_id == RoleModel.id)
                .where(UserRolesModel.user_id == user_id, RoleModel.status == 0)
            )
        ).scalars().all()
        return bool(ADMIN_ROLE_CODES.intersection(codes))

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

        异常:
        - ValueError: 路径不在方法论根目录内 —— **fail loud**。
          越界本就不该发生（``publish`` 的路径来自 ``resolve_rubric_file``，必在根目录内）；
          静默退化成裸文件名会写进一条**不指向任何真实相对路径**的发布记录，
          读回时解析不到文件 —— 那是「静默降级」地雷，不留兜底。
        """
        try:
            return str(Path(path).resolve().relative_to(self.loader.root.resolve()))
        except ValueError as exc:
            raise ValueError(f"方法论文件路径必须位于方法论目录内：{path}") from exc

    async def publish(self, scene: str, file_path: str, published_by: int | None = None) -> RubricOutSchema:
        """发布方法论新版本（并把旧版本置为历史）。

        流程：
        ① 管理员专属校验（G9）；
        ② 解析路径（必须落在方法论根目录内）+ 加载校验文件（YAML 规则、场景一致性）；
        ③ 同一场景同一版本的**幂等**处理：内容指纹相同且已生效 → 直接返回，不新增行、
           不改动发布时间；
        ④ 事务内「先置 0 再置 1」：旧生效版本置为历史，新版本置为生效；
        ⑤ flush 落库（置 0 与置 1 在**同一事务**内完成，要么都成、要么都回滚）。

        关于「同一场景 status=1 唯一」的实现取舍（裁决 H）：
        **没有**使用 PostgreSQL 部分唯一索引（``WHERE status=1``）—— 那会绑定方言，
        底座是 MySQL/PG 双支持。改用「事务内先置 0 再置 1」的软约束。
        **生效版本唯一性只由这一步保证**：置 0 循环把该场景下所有 ``status=1`` 的行
        （目标行除外）改成历史，目标行随后置 1 —— 落库后 ``status=1`` 必然恰好一行。
        此处**不再**做第二次行数校验：在置 0 之后那个计数恒为 1，是不可达的死代码，
        留着只会让后人误以为这里还有第二道防线。
        代价是极端并发下（同一场景首次发布、且两个事务完全同时）仍可能短暂双生效，
        故额外用 ``SELECT ... FOR UPDATE`` 把同一场景的并发发布串行化。

        **同版本号重发布（内容指纹与已发布记录不同）**：会**原地覆盖**原发布记录
        （``checksum`` / ``file_path`` / ``published_at`` 被改写）——
        库里只存 checksum + 相对路径、**不存内容快照**，原始内容不保留。
        此时打一条 **warning** 日志提醒「改方法论请使用新版本号」
        （只告警、**不拒绝**：拒绝属设计变更，超出本轮范围）。

        参数:
        - scene (str): 场景（resume / call）。
        - file_path (str): 方法论文件路径（相对方法论根目录）。
        - published_by (int | None): 发布人 ID；None 时取当前登录人。

        返回:
        - RubricOutSchema: 发布结果（版本记录 + 该版本的方法论维度）。

        异常:
        - CustomException: 非管理员、路径越界、文件不存在/非法、场景不一致、文件名版本号与内容版本号不一致。
        """
        ensure_supported_scene(scene)
        await self.ensure_admin()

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
        if target is not None and target.checksum != checksum:
            # 同一 scene + 同一 version，但内容指纹不同 → 重发布会**原地覆盖**原发布记录
            # （库里只存 checksum + 相对路径，**不存内容快照** → 原始内容不保留）。
            # 这里只告警、**不拒绝**：拒绝属设计变更，超出本轮范围。
            logger.warning(
                f"方法论 {scene}/v{snapshot.version} 同一版本号重发布且内容指纹已变"
                f"（原 {target.checksum} → 新 {checksum}）：将覆盖原发布记录，原始内容不保留。"
                f"改方法论请使用新版本号。"
            )
        if target is not None and target.checksum == checksum and target.status == RUBRIC_STATUS_ACTIVE:
            # 幂等：同一份内容重复发布 → 不新增行、不改动生效状态与发布时间
            if target.manifest is None:
                # 存量行（Task 5 之前发布过的）没有清单 → **回填**它。
                # 不回填的话，这条早退路径会让存量版本**永远**拿不到清单，
                # 而清单接口给的补救建议「重新发布后再读取」恰好走的就是这条早退路径 ——
                # **空操作**（用户照做多少次都读不到）。
                # 回填内容与正常发布落库的一致（同一段文本、同一套计数），且**幂等**：
                # 同一份快照算出来的清单逐字相同，重复发布不会产生不同内容。
                target.manifest = build_manifest(snapshot).model_dump()
                target.updated_id = user_id
                await self.db.flush()
            return self._to_out_schema(target, snapshot)

        # 技能包清单（含每维度**真实 token 数**）—— 装载预算按它算，故随发布记录落库。
        # 只算清单、**不落盘**：发布是版本治理动作，不该顺手改写仓库里的编译产物（G6）。
        manifest = build_manifest(snapshot)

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
                manifest=manifest.model_dump(),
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
            target.manifest = manifest.model_dump()
            target.published_at = now
            target.published_by = publisher
            target.updated_id = user_id
        await self.db.flush()

        # 生效版本唯一性到此为止：上面的置 0 循环 + 置 1 在同一事务内完成，
        # 落库后该场景的 status=1 必然恰好一行 —— 此处不再做第二次行数校验
        # （那个计数在置 0 之后恒为 1，是不可达的死代码）。

        return self._to_out_schema(target, snapshot)

    # ============================================================
    # 编译（人侧：YAML → 技能包）
    # ============================================================

    async def compile(self, scene: str, file_path: str) -> SkillCompileResult:
        """把方法论编译成 Agent 技能包（agentskills.io 规范）。

        流程：
        ① 场景白名单；
        ② 路径限定在方法论根目录内（防目录穿越，与发布同一套约束）；
        ③ 加载校验方法论文件；
        ④ 落到 ``SKILLS_DIR/<scene>/v<version>/``（编译目录是**配置项**，G3）；
        ⑤ 返回技能包清单 + 产物文件清单。

        **编译是离线动作**：产物是**仓库资产**（入 Git），不走存储适配器（G6）。
        编译产物等同可发布资产，故 HTTP 层复用发布权限串。

        参数:
        - scene (str): 场景（resume / call）。
        - file_path (str): 方法论文件路径（相对方法论根目录）。

        返回:
        - SkillCompileResult: 技能包目录、产物文件清单与技能包清单。

        异常:
        - CustomException: 场景不支持、路径越界、文件不存在/非法、场景不一致、
          frontmatter 不合规，或产物落盘失败。
        """
        ensure_supported_scene(scene)
        path = self.resolve_rubric_file(file_path)
        snapshot = self.loader.load_path(path)
        if snapshot.scene != scene:
            raise CustomException(msg=f"方法论文件场景与编译场景不一致：文件为 {snapshot.scene}，编译为 {scene}")
        file_version = self.loader.version_of(path)
        if file_version is not None and file_version != snapshot.version:
            # 文件名版本号与内容版本号对不上 → 产物目录名会与资产对不上（与发布同一把尺）
            raise CustomException(msg=f"方法论文件版本号不一致：{self.loader.source_name(path)} 内容为 {snapshot.version}，文件名应为 v{snapshot.version}.yaml")

        try:
            manifest = build_manifest(snapshot, coach_settings.SKILLS_DIR / scene)
        except CustomException:
            # 业务异常原样上抛（底座 AST 护栏要求：宽泛 except 转换异常前必须先放行业务异常）
            raise
        except OSError as exc:
            raise CustomException(msg=f"方法论技能包编译失败（{scene}/v{snapshot.version}）：{exc}") from exc

        # 路径一律相对技能包根目录 —— 不外泄宿主机绝对路径（G1）
        skill_dir = f"{scene}/v{manifest.version}"
        files = [f"{skill_dir}/{name}" for name in skill_file_names(snapshot)]
        return SkillCompileResult(skill_dir=skill_dir, files=files, manifest=manifest)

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

    async def next_version(self, scene: str) -> int:
        """算出该场景的**下一个**方法论版本号（= 现有最大版本 + 1）。

        「现有最大版本」取**已发布**版本与**磁盘资产**两者的最大值：
        只看已发布版本，会与管理员手写但尚未发布的资产（``rubric/<scene>/v<n>.yaml``）撞号 ——
        而版本号在场景内必须唯一（同一场景两个版本同号 = 资产与发布记录错位）。

        参数:
        - scene (str): 场景（resume / call）。

        返回:
        - int: 下一个版本号（该场景尚无任何版本时为 1）。
        """
        ensure_supported_scene(scene)
        published = await self.db.execute(
            select(func.max(CoachRubricVersionModel.version)).where(
                CoachRubricVersionModel.scene == scene,
                CoachRubricVersionModel.is_deleted.is_(False),
            )
        )
        published_max = int(published.scalar() or 0)
        disk_max = max((version for version, _ in self.loader.list_versions(scene)), default=0)
        return max(published_max, disk_max) + 1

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

    async def dimension_names(self, scene: str, version: int | None = None) -> dict[str, str]:
        """取该场景某一版方法论的「维度 key → 维度名」映射。

        **用途**：顾问要看的是方法论里的**中文维度名**（「价值证据」），
        而不是内部标识（``value_evidence``）—— 后端补名、前端展示。

        **解析不到就返回空映射（不抛错）**：维度名是**展示字段** ——
        方法论文件缺失 / 内容漂移 / 版本未发布时，不该让整个页面 500；
        调用方拿 key 回落即可（页面照样可读）。

        **版本口径**：``version=None`` 取**当前生效版**；
        给定版本号则取**那一版**（历史报告要显示它当时的维度名，
        不能拿当前版的名字回填 —— 那是篡改历史）。

        参数:
        - scene (str): 场景（resume / call）。
        - version (int | None): 方法论版本号；None 表示当前生效版。

        返回:
        - dict[str, str]: 维度 key → 维度名；解析不到时为空字典。
        """
        try:
            snapshot = (
                await self.current(scene=scene)
                if version is None
                else await self.load_published(scene=scene, version=version)
            )
        except CustomException as exc:
            logger.warning(f"取方法论维度名失败（scene={scene} version={version}）：{exc.msg}")
            return {}
        return {dimension.key: dimension.name for dimension in snapshot.dimensions}

    async def load_published(self, scene: str, version: int) -> RubricSnapshot:
        """加载「**已发布**」版本的快照，并校验磁盘文件未被发布后偷改。

        版本对比是**审计视图**：它必须展示「发布过的内容」。
        若只读盘不比对发布记录，发布后被直接改动的文件会把**从未发布/审批**的内容
        原样带进对比结果 —— 管理员据此评审会误判「这次改了什么」。

        参数:
        - scene (str): 场景（resume / call）。
        - version (int): 版本号。

        返回:
        - RubricSnapshot: 该版本发布时的方法论快照。

        异常:
        - CustomException: 版本未发布过、文件缺失/非法、或文件内容与发布记录不一致（漂移）。
        """
        row = await self.crud().get(scene=scene, version=version)
        if row is None:
            raise CustomException(msg=f"方法论版本 {version} 未发布过，无法参与版本对比")
        path = self.resolve_rubric_file(row.file_path)
        snapshot = self.loader.load_path(path)
        if snapshot.checksum != row.checksum:
            raise CustomException(msg=f"方法论文件内容已变更（{row.file_path}），该版本在发布后被改动过，请重新发布后再对比")
        return snapshot

    async def manifest(self, scene: str, version: int) -> SkillManifest:
        """读取某个已发布版本的**技能包清单**（含每维度真实 token 数）。

        清单随发布记录落库（``coach_rubric_version.manifest``）——
        装载预算按它算，故「当时按多少 token 的方法论判的」事后可查。

        参数:
        - scene (str): 场景（resume / call）。
        - version (int): 版本号。

        返回:
        - SkillManifest: 技能包清单。

        异常:
        - CustomException: 场景不支持、版本未发布过，或该版本没有清单
          （清单功能之前发布的版本）。
        """
        ensure_supported_scene(scene)
        row = await self.crud().get(scene=scene, version=version)
        if row is None:
            raise CustomException(msg=f"方法论版本 {version} 未发布过，无法读取技能包清单")
        if not row.manifest:
            raise CustomException(msg=f"方法论版本 {version} 没有技能包清单，请重新发布后再读取")
        return SkillManifest.model_validate(row.manifest)

    async def diff(self, scene: str, from_version: int, to_version: int) -> RubricDiffSchema:
        """对比两个方法论版本。

        两个版本都按**发布记录**加载（``load_published``）：磁盘文件在发布后被改动过
        一律报错，避免把未审批的内容带进审计视图。

        参数:
        - scene (str): 场景（resume / call）。
        - from_version (int): 基准版本。
        - to_version (int): 目标版本。

        返回:
        - RubricDiffSchema: 差异（新增 / 删除 / 变化 / 未变化的维度）。

        异常:
        - CustomException: 场景不支持、版本未发布过，或任一版本文件缺失/非法/已漂移。
        """
        ensure_supported_scene(scene)
        before = await self.load_published(scene, from_version)
        after = await self.load_published(scene, to_version)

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
