from typing import Any

from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema, BatchSetAvailable
from app.core.exceptions import CustomException
from app.core.session import SessionManager
from app.utils.common_util import (
    get_child_id_map,
    get_child_recursion,
    get_parent_id_map,
    get_parent_recursion,
    search_to_dict,
    traversal_to_tree,
)

from .crud import MenuCRUD
from .schema import (
    MenuCreateSchema,
    MenuOutSchema,
    MenuQueryParam,
    MenuUpdateSchema,
)


class MenuService:
    """菜单管理服务（查询操作租户可见，写操作仅超级管理员可操作）"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def _validate_parent_child_type(self, parent_id: int | None, child_type: int | None) -> None:
        if parent_id is None:
            if child_type is None:
                return
            if child_type not in (1, 2, 4):
                raise CustomException(msg="顶级菜单仅允许目录、菜单或外链类型")
            return
        parent = await MenuCRUD(self.auth, self.db).get(id=parent_id)
        if not parent:
            raise CustomException(msg="父级菜单不存在")
        pt = parent.type
        if pt == 1:
            if child_type not in (1, 2, 4):
                raise CustomException(msg="目录下仅允许新增目录、菜单或外链")
        elif pt == 2:
            if child_type != 3:
                raise CustomException(msg="菜单下仅允许新增按钮")
        else:
            raise CustomException(msg="菜单或链接类型下不允许新增子菜单")

    async def _validate_parent_child_scope(self, parent_id: int | None, scope: str | None) -> None:
        if parent_id is None or scope is None:
            return
        parent = await MenuCRUD(self.auth, self.db).get(id=parent_id)
        if not parent:
            return
        p_scope = getattr(parent, "scope", None) or "web"
        if p_scope != scope:
            raise CustomException(msg="子菜单可见范围须与父菜单一致")

    async def detail(self, id: int) -> MenuOutSchema:
        menu = await MenuCRUD(self.auth, self.db).get(id=id, preload=["roles"])
        if not menu:
            raise CustomException(msg="菜单不存在")
        menu_out = MenuOutSchema.model_validate(menu)
        if menu.parent_id:
            parent = await MenuCRUD(self.auth, self.db).get(id=menu.parent_id)
            if parent:
                menu_out.parent_name = parent.name
        return menu_out

    async def tree(
        self,
        search: MenuQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> list[dict]:
        menu_list = await MenuCRUD(self.auth, self.db).get_list(search=search_to_dict(search), order_by=order_by)
        menu_dict_list = [MenuOutSchema.model_validate(menu).model_dump() for menu in menu_list]
        return traversal_to_tree(menu_dict_list)

    async def create(self, data: MenuCreateSchema) -> MenuOutSchema:
        search: dict[str, Any] = {}
        if data.title is not None:
            search["title"] = data.title
            if data.parent_id is not None:
                search["parent_id"] = data.parent_id
            menu = await MenuCRUD(self.auth, self.db).get(**search)
            if menu:
                raise CustomException(msg="创建失败，该菜单已存在")

        await self._validate_parent_child_type(data.parent_id, data.type)
        await self._validate_parent_child_scope(data.parent_id, data.scope)

        new_menu = await MenuCRUD(self.auth, self.db).create(data=data)
        return MenuOutSchema.model_validate(new_menu)

    async def update(self, id: int, data: MenuUpdateSchema, *, redis: Redis) -> MenuOutSchema:
        """更新菜单

        参数:
        - id (int): 菜单ID
        - data (MenuUpdateSchema): 更新菜单模型
        - redis (Redis): Redis 客户端（权限串变了 → 持有该菜单的用户会话必须失效）

        返回:
        - MenuOutSchema: 更新后的菜单响应模型
        """
        current = await MenuCRUD(self.auth, self.db).get_or_404(id=id, msg="更新失败，该菜单不存在")
        # 旧权限串必须**先取出来存住**：CRUD.update 在同一个 session 里改的是
        # identity map 里的同一个实例（current 就是 new_menu），事后再比较
        # 「旧值 vs 新值」时旧值已经没了 → 失效分支永远不触发（实测踩过）。
        old_permission = getattr(current, "permission", None)
        await self._validate_parent_child_type(data.parent_id, data.type)
        await self._validate_parent_child_scope(data.parent_id, data.scope)
        if data.title is not None:
            search: dict[str, Any] = {"title": data.title}
            if data.parent_id is not None:
                search["parent_id"] = data.parent_id
            exist_menu = await MenuCRUD(self.auth, self.db).get(**search)
            if exist_menu and exist_menu.id != id:
                raise CustomException(msg="更新失败，菜单标题重复")

        if data.parent_id:
            parent_menu = await MenuCRUD(self.auth, self.db).get(id=data.parent_id)
            if not parent_menu:
                raise CustomException(msg="更新失败，父级菜单不存在")

        new_menu = await MenuCRUD(self.auth, self.db).update(id=id, data=data)

        if data.status is not None:
            await self.set_available(data=BatchSetAvailable(ids=[id], status=data.status), redis=redis)

        # 权限串改了 → 快照里还留着旧串，持有该菜单的用户会话必须失效（A14）
        if data.permission is not None and old_permission != data.permission:
            await self._invalidate_menu_users(redis, menu_ids=[id], reason="菜单权限串变更")

        menu_out = MenuOutSchema.model_validate(new_menu)
        if menu_out.parent_id:
            parent = await MenuCRUD(self.auth, self.db).get(id=menu_out.parent_id)
            if parent:
                menu_out.parent_name = parent.name
        return menu_out

    async def delete(self, ids: list[int], *, redis: Redis) -> None:
        """删除菜单

        参数:
        - ids (list[int]): 菜单ID列表
        - redis (Redis): Redis 客户端（菜单没了 → 持有它的用户会话必须失效）

        返回:
        - None
        """
        if not ids:
            raise CustomException(msg="删除失败，删除对象不能为空")

        all_menus = await MenuCRUD(self.auth, self.db).get_list()
        child_id_map = get_child_id_map(model_list=all_menus)

        delete_ids_set = set()
        for mid in ids:
            all_descendants = get_child_recursion(id=mid, id_map=child_id_map)
            delete_ids_set.update(all_descendants)

        delete_ids = list(delete_ids_set)
        await self._invalidate_menu_users(redis, menu_ids=delete_ids, reason="菜单被删除")
        await MenuCRUD(self.auth, self.db).delete(ids=delete_ids)

    async def set_available(self, data: BatchSetAvailable, *, redis: Redis) -> None:
        """批量启用/停用菜单

        参数:
        - data (BatchSetAvailable): 批量设置可用状态模型
        - redis (Redis): Redis 客户端（菜单停用 → 权限串不再生效，用户会话必须失效）

        返回:
        - None
        """
        menu_list = await MenuCRUD(self.auth, self.db).get_list()
        total_ids = []

        if data.status == 0:
            id_map = get_parent_id_map(model_list=menu_list)
            for menu_id in data.ids:
                enable_ids = get_parent_recursion(id=menu_id, id_map=id_map)
                total_ids.extend(enable_ids)
        else:
            id_map = get_child_id_map(model_list=menu_list)
            for menu_id in data.ids:
                disable_ids = get_child_recursion(id=menu_id, id_map=id_map)
                total_ids.extend(disable_ids)

        await MenuCRUD(self.auth, self.db).set(ids=total_ids, status=data.status)
        await self._invalidate_menu_users(redis, menu_ids=total_ids, reason="菜单启用/停用")

    async def _invalidate_menu_users(self, redis: Redis, *, menu_ids: list[int], reason: str) -> None:
        """菜单变了 → 持有该菜单的角色下的用户会话失效（A14）。

        超管不在失效范围内：超管的权限来自 ``is_superuser`` 标记而不是菜单权限串。
        """
        if not menu_ids:
            return
        menus = await MenuCRUD(self.auth, self.db).get_list(search={"id": ("in", list(menu_ids))}, preload=["roles.users"])
        user_ids: list[int] = []
        for menu in menus:
            for role in getattr(menu, "roles", None) or []:
                for user in getattr(role, "users", None) or []:
                    if not getattr(user, "is_superuser", False):
                        user_ids.append(int(user.id))
        await SessionManager.invalidate_user_sessions(redis, user_ids, reason=reason)
