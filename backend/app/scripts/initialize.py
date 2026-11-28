import asyncio
import json
from typing import Any

from sqlalchemy import delete, func, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common.enums import EnvironmentEnum
from app.config.path_conf import ALEMBIC_VERSION_DIR, BASE_DIR, SCRIPT_DIR, STATIC_DIR
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import async_db_session, async_engine, create_tables
from app.core.logger import logger
from app.modules.system.dept.model import DeptModel
from app.modules.system.dict.model import DictDataModel, DictTypeModel
from app.modules.system.menu.model import MenuModel
from app.modules.system.params.model import ParamsModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.modules.system.versions.model import VersionModel
from app.modules.task.cronjob.node.model import NodeModel
from app.modules.task.storage.node.model import StorageNodeModel
from app.utils.import_util import ImportUtil

# 导入全部模型：与 alembic env.py 保持一致，确保全局 MapperRegistry 的 FK 引用可完整解析
ImportUtil.find_models(MappedBase)


class InitializeData:
    """初始化数据库和基础数据"""

    # 按依赖关系排序：先基础表，再关联表
    prepare_init_models: list[type] = [
        MenuModel,
        DeptModel,
        ParamsModel,
        RoleModel,
        DictTypeModel,
        DictDataModel,
        UserModel,
        UserRolesModel,
        VersionModel,
        NodeModel,
        StorageNodeModel,
    ]

    # 树形模型：JSON 含嵌套 children，需递归创建对象
    _RECURSIVE_TABLES: set[str] = {"sys_menu", "sys_dept"}

    # coach 业务模块（app/plugin/module_coach）的权限串。
    # 以「按钮权限（type=3）」形式注册：按钮节点不生成前端路由，
    # 不会在 Web 端出现指向尚未交付页面的空菜单；权限串随角色菜单下发给前端。
    _COACH_MENU_CATALOG: dict[str, Any] = {
        "name": "辅导工作台",
        "route_name": "Coach",
        "route_path": "/coach",
        # 目录（type=1）必须填 redirect —— 底座校验器 app/core/validator.py 对 type=1
        # 硬校验「目录类型必须填写重定向地址」，缺失会让 MenuService.tree() 抛异常、
        # 底座菜单树接口 500（修复轮 1 · C-1）。
        # redirect 指向**第一个子页面**（Task 6 · 裁决 K）：目录节点 component_path=None，
        # 前端 MenuProcessor.mapMenuNode 不给它挂组件 → /coach 自身不是可渲染页面，
        # 指向自己会白屏。只改 redirect，不动 route_path（仍是 /coach）。
        # Task 3：「我的工作台」order=0 → 成为第一个子页面 → redirect 随之指向它。
        # （员工往往只被授予「我的工作台」这一页 → redirect 若还指着 /coach/case，
        #   点目录就会跳到**没注册**的路由 = 空白页。）
        "redirect": "/coach/workbench",
        # 前端页面已在 Task 6 交付（4 个 type=2 子页面），目录不再隐藏。
        # 仍保持隐藏只会让整个子树在侧边栏不可见；hidden 只影响前端渲染，
        # 后端 _load_menus 不过滤 hidden，type=3 的权限串照常下发给前端（修复轮 1 · I-3）。
        "hidden": False,
        "title": "辅导工作台",
        "description": "猎头 AI 辅导工作台（业务模块自带权限）",
    }
    # coach 业务模块的**页面菜单**（type=2）。
    #
    # 前端路由是「后端菜单驱动」的：MenuProcessor.mapMenuNode 把 sys_menu 的 type=2 行
    # 转成 Vue 路由，route-loader 再用 component_path 匹配 /src/views/{component_path}.vue
    # → component_path 必须与视图文件路径严格对应。
    #
    # 判重键是 route_name（全局唯一），**不是 permission**：页面行的 permission 沿用
    # 对应的查询权限串（如 module_coach:case:query），与已有的 type=3 按钮同名 ——
    # 底座种子自己就有 17 组 type=2/type=3 同名 permission，这是底座的正常范式；
    # 若沿用「按 permission 判重」的按钮注入路径，页面行会被判为「已存在」而永远不出现。
    _COACH_MENU_PAGES: list[dict[str, Any]] = [
        {
            # Task 3：「我的工作台」—— 员工（普通顾问）的落地页。
            # order=0 → 排在「案件列表」前 → 它是 coach 目录的第一个子页面。
            # 权限串沿用既有的 module_coach:case:query（**不新增**权限串）：
            # type=2 页面行携带的 permission 同样计入用户的权限集合
            # （app/modules/system/auth/service.py::_get_user_permissions），
            # 故把它分给某个角色，该角色就能调用工作台接口。
            "name": "我的工作台",
            "route_name": "CoachWorkbench",
            "route_path": "workbench",
            "component_path": "module_coach/workbench/index",
            "permission": "module_coach:case:query",
            "icon": "ri:home-smile-line",
            "title": "我的工作台",
            "order": 0,
        },
        {
            "name": "案件列表",
            "route_name": "CoachCase",
            "route_path": "case",
            "component_path": "module_coach/case/index",
            "permission": "module_coach:case:query",
            "icon": "ri:folder-line",
            "title": "案件列表",
            "order": 1,
        },
        {
            "name": "诊断工作台",
            "route_name": "CoachDiagnosis",
            "route_path": "diagnosis",
            "component_path": "module_coach/diagnosis/index",
            "permission": "module_coach:diagnosis:detail",
            "icon": "ri:search-line",
            "title": "诊断工作台",
            "order": 2,
        },
        {
            "name": "方法论候选",
            "route_name": "CoachCandidate",
            "route_path": "candidate",
            "component_path": "module_coach/candidate/index",
            "permission": "module_coach:feedback:query",
            "icon": "ri:lightbulb-line",
            "title": "方法论候选",
            "order": 3,
        },
        {
            "name": "方法论查看",
            "route_name": "CoachRubric",
            "route_path": "rubric",
            "component_path": "module_coach/rubric/index",
            "permission": "module_coach:rubric:query",
            "icon": "ri:book-2-line",
            "title": "方法论查看",
            "order": 4,
        },
        # 案件详情（Task 1 · 修复轮 1 · D-2）：动态路由**完全由后端菜单驱动** ——
        # 前端 route-loader 用 component_path 找 src/views/{component_path}.vue，
        # 没有这条菜单 → 视图文件存在也挂不上路由 → 页面在真实应用里打不开。
        # hidden=True：详情页不该占侧边栏的位置，靠案件列表页的「详情」入口进入
        # （hidden 只影响前端渲染，不影响路由注册，也不影响后端权限下发）。
        {
            "name": "案件详情",
            "route_name": "CoachCaseDetail",
            "route_path": "detail",
            "component_path": "module_coach/case/detail",
            "permission": "module_coach:case:detail",
            "icon": "ri:file-list-3-line",
            "title": "案件详情",
            "order": 5,
            "hidden": True,
        },
    ]
    _COACH_PERMISSION_BUTTONS: list[dict[str, Any]] = [
        {"name": "案件查询", "permission": "module_coach:case:query", "order": 1},
        {"name": "案件详情", "permission": "module_coach:case:detail", "order": 2},
        {"name": "案件新增", "permission": "module_coach:case:create", "order": 3},
        {"name": "案件编辑", "permission": "module_coach:case:update", "order": 4},
        {"name": "案件删除", "permission": "module_coach:case:delete", "order": 5},
        {"name": "案件阶段变更", "permission": "module_coach:case:patch", "order": 6},
        {"name": "简历查询", "permission": "module_coach:resume:query", "order": 7},
        {"name": "简历详情", "permission": "module_coach:resume:detail", "order": 8},
        {"name": "简历上传", "permission": "module_coach:resume:create", "order": 9},
        # 方法论引擎：发布权限另叠加「平台管理员专属」校验（G9：AI 不得自动发布方法论）
        {"name": "方法论查询", "permission": "module_coach:rubric:query", "order": 10},
        {"name": "方法论详情", "permission": "module_coach:rubric:detail", "order": 11},
        {"name": "方法论发布", "permission": "module_coach:rubric:publish", "order": 12},
        {"name": "方法论版本对比", "permission": "module_coach:rubric:diff", "order": 13},
        # 诊断闭环：诊断执行/详情/逐条审核 + 反馈记录/候选查询
        # （权限串必须与 diagnosis、feedback controller 的声明逐字一致，否则全员 403）
        {"name": "诊断执行", "permission": "module_coach:diagnosis:run", "order": 14},
        {"name": "诊断详情", "permission": "module_coach:diagnosis:detail", "order": 15},
        {"name": "诊断审核", "permission": "module_coach:diagnosis:patch", "order": 16},
        {"name": "反馈记录", "permission": "module_coach:feedback:create", "order": 17},
        {"name": "反馈候选查询", "permission": "module_coach:feedback:query", "order": 18},
        # 语音链路（Stage 2）：上传/确认聊天记录材料 + 查材料清单
        # （顾问必须能上传通话录音 —— 不然「顾问的工作台」名不副实）
        {"name": "聊天记录材料查询", "permission": "module_coach:recording:query", "order": 19},
        {"name": "聊天记录材料上传", "permission": "module_coach:recording:create", "order": 20},
        # 案件维度的反馈列表：**顾问自己的案件**，含他写下的原话（裁决 P）
        # —— 必须与上面的「反馈候选查询」分开：
        #    后者是**平台级方法论资产**（管理员专属，顾问不给），
        #    两者共用一个串时，收回 rubric 读会把顾问「看自己原话」的能力一起收走（A18）
        {"name": "案件维度反馈查询", "permission": "module_coach:feedback:case:query", "order": 21},
    ]
    # 自动获得 coach 权限的管理员角色
    _COACH_ADMIN_ROLE_CODES: tuple[str, ...] = ("SUPER_ADMIN", "ADMIN")

    # ── 顾问角色（普通用户）──────────────────────────────────────────
    # **实测踩过的坑**：只授**按钮**权限串时，员工登录后能打开「我的工作台」，
    # 但建案件 / 传简历 / 跑诊断 / 记反馈全部 403（code=10403）；
    # 只授**页面**菜单时，员工侧边栏只有「我的工作台」一个页面 ——
    # **能看不能干**。两者必须都授，才是一个能开工的顾问。
    _COACH_CONSULTANT_ROLE_CODES: tuple[str, ...] = ("USER",)

    # 管理员专属的权限串 —— 顾问**不给**（与 G9「AI 不能自动改 rubric」一致）：
    # 删除案件、方法论发布、方法论版本对比、反馈候选查询（全局方法论资产的读）。
    #
    # **方法论（rubric）的读也归管理员**（2026-11-27 修）：方法论是**平台级资产**，
    # 顾问是「用方法论的人」不是「管方法论的人」—— 一线顾问读得到完整 rubric 原文，
    # 既没必要（诊断是服务端按 rubric 跑的，不需要人读）也会把平台资产摊开给每个人。
    _COACH_ADMIN_ONLY_PERMISSIONS: frozenset[str] = frozenset(
        {
            "module_coach:case:delete",
            "module_coach:rubric:query",
            "module_coach:rubric:detail",
            "module_coach:rubric:publish",
            "module_coach:rubric:diff",
            "module_coach:feedback:query",
        }
    )

    async def init_db(self) -> list[int]:
        """应用数据库迁移并导入种子数据（迁移成功即证明连接正常，失败时异常上抛）

        返回:
        - list[int]: 权限被改动的角色 ID 列表（种子改了授权 → 在线会话要失效，A14）。
        """
        await self.__apply_migrations()

        async with async_db_session() as session, session.begin():
            await self.__init_data(session)
            changed_role_ids = await self.__init_coach_menus(session)

        # 内置本地存储源的根目录（种子节点 host 指向 static/upload），保证开箱可浏览
        (STATIC_DIR / "upload").mkdir(parents=True, exist_ok=True)

        return changed_role_ids

    @staticmethod
    async def __apply_migrations() -> None:
        """将数据库 schema 带到模型定义的最新的版本（开源项目要求任意方言开箱即用）。"""
        from alembic import command
        from alembic.config import Config

        alembic_cfg = Config(str(BASE_DIR / "alembic.ini"))

        # 以 sys_menu 作为空库哨兵（按依赖排序最先建表），它不存在即视为全新空库
        async with async_engine.connect() as conn:
            has_sentinel = await conn.run_sync(lambda sync_conn: inspect(sync_conn).has_table(MenuModel.__tablename__))
        empty_db = not has_sentinel

        if empty_db:
            await create_tables()
            if any(p.name != "__init__.py" for p in ALEMBIC_VERSION_DIR.glob("*.py")):
                # 仓库已有迁移历史：标记为 head，保证后续增量迁移能对自举库正确应用
                await asyncio.to_thread(command.stamp, alembic_cfg, "head")
                logger.info("✅ 空库：已按模型创建全表结构，并标记迁移历史为 head")
            else:
                logger.info("✅ 空库：已按模型创建全表结构（仓库暂无迁移历史，跳过 stamp）")
        else:
            # 先把数据库带到最新版本，否则 autogenerate 会因
            # "Target database is not up to date" 无法对比模型与库结构
            await InitializeData.__clear_unresolvable_alembic_version(alembic_cfg)
            await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
            logger.info("✅ 数据库迁移已应用（alembic upgrade head）")

        # dev 环境：模型有变更时自动生成迁移文件（无变更时 env.py 的 process_revision_directives 会拦截，不产出文件）
        if settings.ENVIRONMENT == EnvironmentEnum.DEV:
            autogen = await asyncio.to_thread(InitializeData.__autogen_migration, alembic_cfg)
            if autogen:
                # 生成了新的迁移文件，应用之
                await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
                logger.info("✅ dev 自动生成的迁移已应用（检测到模型变更）")
            elif autogen is False:
                # 仅"无模型变更"才打此日志；失败/拦截（None）已由 warning/error 说明，不再输出易误导的 info
                logger.info("✅ dev 环境自动迁移检查完成（模型无变更）")

    @staticmethod
    async def __clear_unresolvable_alembic_version(alembic_cfg) -> None:
        """清掉数据库里无法被仓库迁移脚本解析的版本号（僵尸 revision）。

        本仓库不提交迁移历史（versions/ 仅保留 __init__.py），库里却可能残留早前
        dev 自动生成、随后被当作未跟踪文件清理掉的迁移版本号。此时 upgrade 会抛
        "Can't locate revision identified by 'xxx'"，让整个后端启动失败。
        这里只删除解析不了的版本号，保留可解析的，交由后续自动迁移按当前模型重新对齐。
        """
        from alembic.script import ScriptDirectory
        from sqlalchemy import text

        known = {script.revision for script in ScriptDirectory.from_config(alembic_cfg).walk_revisions()}
        async with async_engine.begin() as conn:
            has_version_table = await conn.run_sync(lambda sync_conn: inspect(sync_conn).has_table("alembic_version"))
            if not has_version_table:
                return
            current = {row[0] for row in await conn.execute(text("select version_num from alembic_version"))}
            stale = current - known
            if not stale:
                return
            for rev in stale:
                await conn.execute(text("delete from alembic_version where version_num = :rev"), {"rev": rev})
            hint = "；仓库存在迁移历史时请手动核对是否需要 alembic stamp" if known else ""
            logger.warning(f"⚠️ 已清理无法解析的迁移版本记录 {sorted(stale)}（对应脚本已不存在）{hint}")

    @staticmethod
    def __autogen_migration(alembic_cfg) -> bool | None:
        """dev 环境自动生成迁移文件。

        返回:
        - True: 生成了新的迁移文件（需再次 upgrade 应用）
        - False: 模型无变更（env.py 拦截空迁移，未产出文件）
        - None: 生成失败，或含破坏性 DROP 被拦截删除（warning/error 已说明原因）
        """
        import re
        from datetime import datetime

        from alembic import command

        before = set(ALEMBIC_VERSION_DIR.glob("*.py"))
        try:
            command.revision(alembic_cfg, autogenerate=True, message=f"自动迁移-{datetime.now():%m%d%H%M}")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"⚠️ 自动生成迁移失败（{e}），跳过自动生成，仅应用已有迁移")
            return None

        new_files = set(ALEMBIC_VERSION_DIR.glob("*.py")) - before
        if not new_files:
            return False

        # drop_* 覆盖 drop_table/drop_column/drop_index/drop_constraint 等；op.execute 拦手写 DROP 语句
        dangerous = re.compile(r"""^\s*op\.drop_\w+\(|op\.execute\(["'].*\bDROP\b""", re.MULTILINE)
        for path in new_files:
            content = path.read_text(encoding="utf-8")
            # 仅检查 upgrade 段（downgrade 中的 DROP 是正常回滚逻辑）
            upgrade_part = content.split("def upgrade", 1)[-1].split("def downgrade", 1)[0]
            if dangerous.search(upgrade_part):
                path.unlink()
                logger.error(f"🚫 自动迁移 {path.name} 含破坏性 DROP 操作，已删除并中止自动应用")
                logger.error("请手动执行 python main.py revision --env=dev 生成迁移，审查确认后 python main.py upgrade --env=dev")
                return None
        return True

    async def __init_data(self, db: AsyncSession) -> None:
        """按依赖顺序初始化各表种子数据（表已有数据则整体跳过，实现幂等）"""
        skipped: list[str] = []
        for model in self.prepare_init_models:
            table_name = model.__tablename__

            data = self.__load_json(table_name)
            if not data:
                logger.info(f"⏭️  跳过 {table_name} 表，无初始化数据")
                continue

            # 已有数据则跳过（汇总到循环结束后一次输出，避免每次启动刷 9 行）
            count = await db.execute(select(func.count()).select_from(model))
            if count.scalar():
                skipped.append(table_name)
                continue

            try:
                if table_name in self._RECURSIVE_TABLES:
                    objs = self.__create_objects_with_children(data, model)
                elif table_name == "sys_dict_data":
                    objs = await self.__create_dict_data_objs(db, data)
                else:
                    objs = [model(**item) for item in data]

                if objs:
                    db.add_all(objs)
                    await db.flush()
                    logger.info(f"✅️ 已向 {table_name} 写入初始化数据")
                else:
                    logger.info(f"⏭️  跳过 {table_name} 表数据初始化（无有效数据）")

            except Exception:
                logger.error(f"❌️ 初始化 {table_name} 表数据失败")
                raise

        if skipped:
            logger.info(f"⏭️  {len(skipped)} 张表已有数据，跳过初始化：{', '.join(skipped)}")

    async def __init_coach_menus(self, db: AsyncSession) -> None:
        """注入 coach 业务模块的菜单与权限串（幂等，每次启动执行）。

        业务插件的权限串不在底座 ``sql/sys_menu.json`` 种子数据里，故在此以代码方式注册：
        ① 目录节点「辅导工作台」（type=1，仅作分组）；
        ② 按钮权限节点（type=3，携带 ``module_coach:*`` 权限串）；
        ③ 页面菜单节点（type=2，携带 ``component_path``，前端据此挂载路由与组件）；
        ④ 把这些节点授权给管理员角色（SUPER_ADMIN / ADMIN）。

        幂等策略：目录按 ``route_name`` 判重；**页面按 ``route_name`` 判重**（不能用
        ``permission`` —— 页面行沿用与按钮同名的查询权限串，按 permission 判重会把
        页面行误判为「已存在」而永远不出现）；按钮按 ``permission`` 判重。
        角色授权按 (role_id, menu_id) 判重，只补不删。

        参数:
        - db (AsyncSession): 数据库会话（调用方已开启事务）。

        返回:
        - list[int]: **权限被改动**的角色 ID 列表（没改动就是空列表）。
          这些角色的在线会话需要失效（A14）—— 种子改了授权，在线会话里那份
          旧快照就是过期事实。
        """
        changed_role_ids: list[int] = []
        # ① 目录节点
        catalog = await db.scalar(select(MenuModel).where(MenuModel.route_name == self._COACH_MENU_CATALOG["route_name"]))
        if catalog is None:
            catalog = MenuModel(
                name=self._COACH_MENU_CATALOG["name"],
                type=1,
                order=10,
                permission=None,
                route_name=self._COACH_MENU_CATALOG["route_name"],
                route_path=self._COACH_MENU_CATALOG["route_path"],
                component_path=None,
                redirect=self._COACH_MENU_CATALOG["redirect"],
                hidden=self._COACH_MENU_CATALOG["hidden"],
                title=self._COACH_MENU_CATALOG["title"],
                description=self._COACH_MENU_CATALOG["description"],
            )
            db.add(catalog)
            await db.flush()
        else:
            # 自愈：历史版本注入的节点缺 redirect（会破坏底座菜单树接口）或未隐藏，
            # 这里补齐而不是跳过 —— 否则已经跑过旧注入的库永远修不好。
            repaired = False
            if not (catalog.redirect and str(catalog.redirect).strip()):
                catalog.redirect = self._COACH_MENU_CATALOG["redirect"]
                repaired = True
            elif str(catalog.redirect).strip() != str(self._COACH_MENU_CATALOG["redirect"]):
                # redirect 必须指向第一个子页面（Task 6 · 裁决 K）：目录自身不是可渲染页面
                catalog.redirect = self._COACH_MENU_CATALOG["redirect"]
                repaired = True
            if bool(catalog.hidden) is not bool(self._COACH_MENU_CATALOG["hidden"]):
                catalog.hidden = self._COACH_MENU_CATALOG["hidden"]
                repaired = True
            if repaired:
                await db.flush()
                logger.info("✅️ 已修复 coach 目录节点的 redirect / hidden 配置")

        # ② 按钮权限节点（type=3）
        #    注意：必须**先于**页面行注入 —— 页面行沿用与按钮同名的查询权限串，
        #    若页面先落库，按 permission 判重的按钮注入会命中页面行而跳过，
        #    type=3 按钮节点就再也建不出来（底座范式：type=2 与 type=3 可以同名）。
        coach_menus: list[MenuModel] = [catalog]
        created = 0
        for item in self._COACH_PERMISSION_BUTTONS:
            exists = await db.scalar(select(MenuModel).where(MenuModel.permission == item["permission"]))
            if exists is not None:
                coach_menus.append(exists)
                continue
            menu = MenuModel(
                name=item["name"],
                type=3,
                order=item["order"],
                permission=item["permission"],
                parent_id=catalog.id,
                title=item["name"],
                description="coach 模块权限",
            )
            db.add(menu)
            coach_menus.append(menu)
            created += 1
        if created:
            await db.flush()
            logger.info(f"✅️ 已向 sys_menu 写入 coach 模块权限 {created} 条")

        # ③ 页面菜单节点（type=2）—— 判重键是 route_name，不是 permission
        pages_created = 0
        for item in self._COACH_MENU_PAGES:
            exists = await db.scalar(select(MenuModel).where(MenuModel.route_name == item["route_name"]))
            if exists is not None:
                coach_menus.append(exists)
                continue
            menu = MenuModel(
                name=item["name"],
                type=2,
                order=item["order"],
                permission=item["permission"],
                route_name=item["route_name"],
                route_path=item["route_path"],
                component_path=item["component_path"],
                redirect=None,
                # hidden 由页面自己声明（详情页 hidden=True：不该占侧边栏的位置，
                # 但路由照常注册 → 靠列表页跳转进入）。未声明时沿用可见。
                hidden=bool(item.get("hidden", False)),
                keep_alive=True,
                icon=item["icon"],
                title=item["title"],
                description="coach 模块页面菜单",
                parent_id=catalog.id,
            )
            db.add(menu)
            coach_menus.append(menu)
            pages_created += 1
        if pages_created:
            await db.flush()
            logger.info(f"✅️ 已向 sys_menu 写入 coach 模块页面菜单 {pages_created} 条")

        # ④ 授权给管理员角色（页面行也要授权，否则非超管顾问看不到页面）
        roles = (
            await db.execute(select(RoleModel).where(RoleModel.code.in_(self._COACH_ADMIN_ROLE_CODES)))
        ).scalars().all()
        granted = 0
        for role in roles:
            owned = set(
                (
                    await db.execute(
                        select(RoleMenusModel.menu_id).where(RoleMenusModel.role_id == role.id)
                    )
                ).scalars().all()
            )
            for menu in coach_menus:
                if menu.id in owned:
                    continue
                db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
                granted += 1
        if granted:
            await db.flush()
            logger.info(f"✅️ 已向 {len(roles)} 个管理员角色授予 coach 模块权限 {granted} 条")
            changed_role_ids.extend(role.id for role in roles)

        # ⑤ 授权给顾问角色（普通用户）：**页面菜单 + 非管理员按钮权限**
        #    只授按钮 → 侧边栏只有「我的工作台」，顾问进不去案件列表（能看不能干）；
        #    只授页面 → 写操作全 403。本步两者都给，管理员专属的仍不给。
        consultant_roles = (
            await db.execute(select(RoleModel).where(RoleModel.code.in_(self._COACH_CONSULTANT_ROLE_CODES)))
        ).scalars().all()
        consultant_granted = 0
        for role in consultant_roles:
            owned = set(
                (
                    await db.execute(
                        select(RoleMenusModel.menu_id).where(RoleMenusModel.role_id == role.id)
                    )
                ).scalars().all()
            )
            for menu in coach_menus:
                if menu.id in owned:
                    continue
                # 管理员专属的权限串（按钮与页面都排除）
                if menu.permission in self._COACH_ADMIN_ONLY_PERMISSIONS:
                    continue
                db.add(RoleMenusModel(role_id=role.id, menu_id=menu.id))
                consultant_granted += 1
        if consultant_granted:
            await db.flush()
            logger.info(f"✅️ 已向 {len(consultant_roles)} 个顾问角色授予 coach 工作权限 {consultant_granted} 条")
            changed_role_ids.extend(role.id for role in consultant_roles)

        # ⑤-1 **收回**管理员专属权限（幂等）
        #     上面那步是「只补不删」—— 老库里若已授过管理员专属权限串（早期 seed 的口径），
        #     光补不删会让顾问一直攥着不该有的权限（实测：方法论读权限授给了顾问，
        #     顾问因此能打开平台方法论资产）。这里显式收回，让口径**收敛**到当前定义。
        admin_only_menu_ids = set(
            (
                await db.execute(
                    select(MenuModel.id).where(MenuModel.permission.in_(self._COACH_ADMIN_ONLY_PERMISSIONS))
                )
            ).scalars().all()
        )
        if admin_only_menu_ids:
            revoked = 0
            for role in consultant_roles:
                result = await db.execute(
                    delete(RoleMenusModel).where(
                        RoleMenusModel.role_id == role.id,
                        RoleMenusModel.menu_id.in_(admin_only_menu_ids),
                    )
                )
                revoked += result.rowcount or 0
            if revoked:
                await db.flush()
                logger.info(f"✅️ 已从顾问角色收回 {revoked} 条管理员专属权限（方法论读 / 删案件 / 候选查询）")
                changed_role_ids.extend(role.id for role in consultant_roles)

        return changed_role_ids

    @staticmethod
    async def invalidate_role_sessions(redis: Any, role_ids: list[int], *, reason: str = "种子调整了角色权限") -> int:
        """种子改了角色权限 → 该角色下用户的在线会话失效（A14）。

        种子每次启动都跑，但**只在真的改了授权时**才需要失效会话
        （幂等：没改动就没人被踢）。

        参数:
        - redis: Redis 客户端。
        - role_ids: 权限被改动的角色 ID 列表。
        - reason: 失效原因（进日志）。

        返回:
        - int: 被失效的会话数。
        """
        from app.core.session import SessionManager

        if not role_ids:
            return 0
        async with async_db_session() as session:
            roles = (
                (
                    await session.execute(
                        select(RoleModel)
                        .where(RoleModel.id.in_(role_ids))
                        .options(selectinload(RoleModel.users))
                    )
                )
                .scalars()
                .all()
            )
        user_ids = [user.id for role in roles for user in (role.users or []) if not user.is_superuser]
        return await SessionManager.invalidate_user_sessions(redis, user_ids, reason=reason)

    @staticmethod
    async def __create_dict_data_objs(db: AsyncSession, data: list[dict]) -> list[DictDataModel]:
        """字典数据种子：dict_type_id 通过查询库内字典类型解析。"""
        type_names = {item.get("dict_type") for item in data if item.get("dict_type")}
        result = await db.execute(
            select(DictTypeModel.dict_type, DictTypeModel.id).where(
                DictTypeModel.dict_type.in_(type_names)
            )
        )
        # Row[Tuple[str, int]] 静态类型上不是双元素 (key, value) 元组，dict(rows) 会被类型检查器拒绝；
        # 用下标显式拆出 (dict_type, id) 再构造，运行行为不变且类型清晰
        id_map: dict[str, int] = {row[0]: row[1] for row in result.all()}

        objs: list[DictDataModel] = []
        for item in data:
            dict_type = item.get("dict_type")
            if not isinstance(dict_type, str):  # 与 type_names 的 truthy 过滤一致，同时收窄类型
                continue
            dict_type_id = id_map.get(dict_type)
            if dict_type_id is None:
                logger.warning(f"⚠️  未找到字典类型 {dict_type}，跳过")
                continue
            item["dict_type_id"] = dict_type_id
            objs.append(DictDataModel(**item))
        return objs

    @staticmethod
    def __create_objects_with_children(data: list[dict], model_class: type) -> list:
        """递归创建树形模型实例，处理嵌套 children 并注入 parent_id"""

        def _create(obj_data: dict) -> Any:
            children_data = obj_data.pop("children", [])
            obj = model_class(**obj_data)

            # 子节点通过 relationship 自动设置 parent_id
            if children_data:
                obj.children = [_create(child) for child in children_data]

            return obj

        return [_create(item) for item in data]

    @staticmethod
    def __load_json(filename: str) -> list[dict]:
        """读取并解析种子数据 JSON 文件（不存在则返回空列表）"""
        json_path = SCRIPT_DIR / f"{filename}.json"
        if not json_path.exists():
            return []

        try:
            with open(json_path, encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            logger.error(f"❌️ 解析 {json_path} 失败: {e!s}")
            raise
        except Exception as e:
            logger.error(f"❌️ 读取 {json_path} 失败: {e!s}")
            raise
