"""首轮深度沟通的 HTTP 路由（前缀 ``/first-call``）。

底座动态路由发现（``app/core/discover.py``）只扫文件名恰为 ``controller.py`` 的文件
→ 本模块**能被扫到**（与 ``callprep/controller.py`` 同深度），挂载后完整路径是
``/coach/first-call``。

⚠️ 底座会把 controller 模块里**顶层定义的所有 APIRouter 实例**都注册进去，
所以本模块**只定义一个** router 变量（``CoachFirstCallRouter``），不要另起无关的 router。

**权限串（不新增权限按钮）**：复用既有 ``module_coach:case:*``：

- 读列表 / 详情：``module_coach:case:query`` / ``module_coach:case:detail``；
- 写（录材料 / 生成 / 删除材料 / 回填判定）：``module_coach:case:create`` / ``module_coach:case:update``。

**事件登记是硬前置**：``firstcall.generated`` / ``firstcall.confirmed`` 的载荷键必须在
``case/event_service.py::EVENT_PAYLOAD_ALLOWED_KEYS`` 里登记过，否则事件写不进去。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    BriefGenerateSchema,
    BriefOutSchema,
    BriefUpdateSchema,
    MaterialCreateSchema,
    MaterialOutSchema,
)
from .service import FirstCallService

CoachFirstCallRouter = APIRouter(route_class=OperationLogRoute, prefix="/first-call", tags=["首轮深度沟通"])


@CoachFirstCallRouter.post("/materials", summary="添加首轮深度沟通材料", response_model=ResponseSchema[MaterialOutSchema])
async def add_firstcall_material_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[MaterialCreateSchema, Body(description="材料参数")],
) -> JSONResponse:
    row = await FirstCallService(auth, db).add_material(data)
    result_dict: MaterialOutSchema = MaterialOutSchema.model_validate(row)
    return SuccessResponse(data=result_dict, msg="添加材料成功")


@CoachFirstCallRouter.get(
    "/materials",
    summary="列出案件的首轮深度沟通材料",
    response_model=ResponseSchema[list[MaterialOutSchema]],
)
async def list_firstcall_materials_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int, Query(description="案件ID", ge=1)],
) -> JSONResponse:
    rows = await FirstCallService(auth, db).list_materials(case_id=case_id)
    result_list: list[MaterialOutSchema] = [MaterialOutSchema.model_validate(row) for row in rows]
    return SuccessResponse(data=result_list, msg="查询首轮沟通材料成功")


@CoachFirstCallRouter.delete("/materials/{material_id}", summary="删除首轮深度沟通材料")
async def delete_firstcall_material_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:update"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    material_id: Annotated[int, Path(description="材料ID", ge=1)],
) -> JSONResponse:
    await FirstCallService(auth, db).delete_material(material_id=material_id)
    return SuccessResponse(msg="删除材料成功")


@CoachFirstCallRouter.post("/generate", summary="生成首轮深度沟通要点", response_model=ResponseSchema[BriefOutSchema])
async def generate_firstcall_brief_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[BriefGenerateSchema, Body(description="生成参数")],
) -> JSONResponse:
    result_dict: BriefOutSchema = await FirstCallService(auth, db).generate(case_id=data.case_id)
    return SuccessResponse(data=result_dict, msg="生成首轮深度沟通要点成功")


@CoachFirstCallRouter.get(
    "/briefs",
    summary="列出案件的首轮深度沟通要点",
    response_model=ResponseSchema[list[BriefOutSchema]],
)
async def list_firstcall_briefs_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int, Query(description="案件ID", ge=1)],
) -> JSONResponse:
    result_list: list[BriefOutSchema] = await FirstCallService(auth, db).list_briefs(case_id=case_id)
    return SuccessResponse(data=result_list, msg="查询首轮深度沟通要点成功")


@CoachFirstCallRouter.get(
    "/briefs/{brief_id}",
    summary="读取一份首轮深度沟通要点",
    response_model=ResponseSchema[BriefOutSchema],
)
async def get_firstcall_brief_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    brief_id: Annotated[int, Path(description="要点ID", ge=1)],
) -> JSONResponse:
    result_dict: BriefOutSchema = await FirstCallService(auth, db).get_brief(brief_id=brief_id)
    return SuccessResponse(data=result_dict, msg="查询首轮深度沟通要点成功")


@CoachFirstCallRouter.patch(
    "/briefs/{brief_id}",
    summary="回填首轮要点判定 / 确认定稿",
    response_model=ResponseSchema[BriefOutSchema],
)
async def update_firstcall_brief_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:update"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    brief_id: Annotated[int, Path(description="要点ID", ge=1)],
    data: Annotated[BriefUpdateSchema, Body(description="判定更新与确认参数")],
) -> JSONResponse:
    result_dict: BriefOutSchema = await FirstCallService(auth, db).update_brief(brief_id=brief_id, data=data)
    return SuccessResponse(data=result_dict, msg="更新首轮要点成功")
