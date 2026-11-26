from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

# 底座动态路由发现只扫文件名恰为 `controller.py` 的文件 → `event_controller.py` 自己
# 不会被扫到，必须在这里 import 进来，发现机制才会把它的 router 一并注册。
from .event_controller import CoachCaseEventRouter  # noqa: F401
from .schema import CaseCreateSchema, CaseOutSchema, CaseQueryParam, CaseStageUpdateSchema, CaseUpdateSchema
from .service import CaseService

CoachCaseRouter = APIRouter(route_class=OperationLogRoute, prefix="/case", tags=["辅导案件"])


@CoachCaseRouter.get("/detail/{id}", summary="获取案件详情", response_model=ResponseSchema[CaseOutSchema])
async def get_case_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="案件ID", ge=1)],
) -> JSONResponse:
    result_dict: CaseOutSchema = await CaseService(auth, db).detail(id=id)
    return SuccessResponse(data=result_dict, msg="获取案件详情成功")


@CoachCaseRouter.get("/list", summary="分页查询案件", response_model=ResponseSchema[PageResultSchema[CaseOutSchema]])
async def get_case_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[CaseQueryParam, Query()],
) -> JSONResponse:
    result_dict: PageResultSchema[CaseOutSchema] = await CaseService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
        order_by=page.order_by,
    )
    return SuccessResponse(data=result_dict, msg="查询案件列表成功")


@CoachCaseRouter.post("/create", status_code=status.HTTP_201_CREATED, summary="创建案件", response_model=ResponseSchema[CaseOutSchema])
async def create_case_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[CaseCreateSchema, Body(description="创建参数")],
) -> JSONResponse:
    result_dict: CaseOutSchema = await CaseService(auth, db).create(data=data)
    return SuccessResponse(data=result_dict, msg="创建案件成功")


@CoachCaseRouter.put("/update/{id}", summary="更新案件", response_model=ResponseSchema[CaseOutSchema])
async def update_case_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:update"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="案件ID", ge=1)],
    data: Annotated[CaseUpdateSchema, Body(description="更新参数")],
) -> JSONResponse:
    result_dict: CaseOutSchema = await CaseService(auth, db).update(id=id, data=data)
    return SuccessResponse(data=result_dict, msg="更新案件成功")


@CoachCaseRouter.patch("/stage/{id}", summary="流转案件阶段", response_model=ResponseSchema[CaseOutSchema])
async def update_case_stage_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:patch"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="案件ID", ge=1)],
    data: Annotated[CaseStageUpdateSchema, Body(description="目标阶段")],
) -> JSONResponse:
    result_dict: CaseOutSchema = await CaseService(auth, db).update_stage(id=id, stage=data.stage)
    return SuccessResponse(data=result_dict, msg="更新案件阶段成功")


@CoachCaseRouter.delete("/delete", summary="删除案件", response_model=ResponseSchema[None])
async def delete_case_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:delete"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    ids: Annotated[list[int], Body(description="ID列表")],
) -> JSONResponse:
    await CaseService(auth, db).delete(ids=ids)
    return SuccessResponse(msg="删除案件成功")
