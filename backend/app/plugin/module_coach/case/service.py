from collections.abc import Sequence
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.utils.common_util import search_to_dict

from .crud import CoachCaseCRUD
from .model import CoachCaseModel
from .schema import (
    CaseCreateSchema,
    CaseOutSchema,
    CaseQueryParam,
    CaseStageUpdateSchema,
    CaseUpdateSchema,
)
from .scope import build_case_scope_condition


class CaseService:
    """辅导案件服务层。

    数据权限（data_scope）在本层显式处理（G8）：所有查询方法都经 ``scoped_crud()``
    拿到带可见性条件的 CRUD，案件转交后新归属顾问仍能看到自己的案子。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def scoped_crud(self) -> CoachCaseCRUD:
        """构造带数据权限条件的案件 CRUD。

        规则见 ``case/scope.py``：底座 data_scope 条件（仅本人 / 本部门及以下）OR 归属人是本人；
        超管与 data_scope=全部 不受限。

        返回:
        - CoachCaseCRUD: 已带可见性条件的 CRUD。
        """
        condition = await build_case_scope_condition(CoachCaseModel, self.auth, self.db)
        return CoachCaseCRUD(self.auth, self.db, scope_condition=condition)

    async def detail(self, id: int) -> CaseOutSchema:
        """获取案件详情。

        参数:
        - id (int): 案件 ID。

        返回:
        - CaseOutSchema: 案件响应模型。

        异常:
        - CustomException: 案件不存在或当前用户无权查看时抛出。
        """
        obj = await (await self.scoped_crud()).get(id=id)
        if not obj:
            raise CustomException(msg="该案件不存在或无权查看")
        return CaseOutSchema.model_validate(obj)

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: CaseQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[CaseOutSchema]:
        """分页查询案件。

        参数:
        - page_no (int): 当前页码。
        - page_size (int): 每页条数。
        - search (CaseQueryParam | None): 查询参数。
        - order_by (list[dict[str, str]] | None): 排序规则。

        返回:
        - PageResultSchema[CaseOutSchema]: 分页结果。
        """
        offset = (page_no - 1) * page_size
        return await (await self.scoped_crud()).page(
            offset=offset,
            limit=page_size,
            order_by=order_by or [{"id": "desc"}],
            search=search_to_dict(search, {}),
            out_schema=CaseOutSchema,
        )

    async def create(self, data: CaseCreateSchema) -> CaseOutSchema:
        """创建案件（归属人 = 当前登录人）。

        参数:
        - data (CaseCreateSchema): 案件创建模型。

        返回:
        - CaseOutSchema: 案件响应模型。
        """
        create_data: dict[str, Any] = data.model_dump(exclude_none=True)
        create_data["owner_id"] = self.auth.user.id if self.auth.user else None
        obj = await CoachCaseCRUD(self.auth, self.db).create(data=create_data)
        return CaseOutSchema.model_validate(obj)

    async def update(self, id: int, data: CaseUpdateSchema) -> CaseOutSchema:
        """更新案件基础信息。

        参数:
        - id (int): 案件 ID。
        - data (CaseUpdateSchema): 更新模型。

        返回:
        - CaseOutSchema: 案件响应模型。

        异常:
        - CustomException: 案件不存在或当前用户无权操作时抛出。
        """
        crud = await self.scoped_crud()
        obj = await crud.get(id=id)
        if not obj:
            raise CustomException(msg="更新失败，该案件不存在或无权操作")
        obj = await crud.update(id=id, data=data)
        return CaseOutSchema.model_validate(obj)

    async def update_stage(self, id: int, stage: int) -> CaseOutSchema:
        """流转案件阶段。

        参数:
        - id (int): 案件 ID。
        - stage (int): 目标阶段（0待筛 1待沟通 2辅导中 3已面试 4已成交 5已流失）。

        返回:
        - CaseOutSchema: 案件响应模型。

        异常:
        - CustomException: 案件不存在或当前用户无权操作时抛出。
        """
        crud = await self.scoped_crud()
        obj = await crud.get(id=id)
        if not obj:
            raise CustomException(msg="更新失败，该案件不存在或无权操作")
        obj = await crud.update(id=id, data=CaseStageUpdateSchema(stage=stage))
        return CaseOutSchema.model_validate(obj)

    async def delete(self, ids: list[int]) -> None:
        """批量删除案件。

        参数:
        - ids (list[int]): 案件 ID 列表。

        异常:
        - CustomException: 删除对象为空，或存在无权操作的案件时抛出。
        """
        if not ids:
            raise CustomException(msg="删除失败，删除对象不能为空")
        crud = await self.scoped_crud()
        objs: Sequence[CoachCaseModel] = await crud.get_list(search={"id": ("in", ids)})
        obj_map: dict[int, CoachCaseModel] = {o.id: o for o in objs}
        for id_ in ids:
            if id_ not in obj_map:
                raise CustomException(msg="删除失败，该案件不存在或无权操作")
        await crud.delete(ids=ids)
