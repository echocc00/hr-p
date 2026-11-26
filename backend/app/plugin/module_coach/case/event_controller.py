"""案件事件流的 HTTP 路由（前缀 ``/case``）。

⚠️ **路由注册**：底座动态路由发现（``app/core/discover.py``）**只扫文件名恰为
``controller.py`` 的文件**（``module_*/**/controller.py``），并用 ``dir(module)``
收集模块顶层的 ``APIRouter`` 实例 → 本文件（``event_controller.py``）**自己不会被扫到**。
因此必须由本目录**已被发现的** ``case/controller.py`` 把 ``CoachCaseEventRouter``
import 进来（见该文件里的同名 import 与原因注释），否则端点必然 404。

权限串：复用既有的 ``module_coach:case:detail`` —— 时间轴是案件详情的一部分，
不新增权限按钮（避免改动底座种子数据与既有菜单断言）。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .event_schema import CaseEventOutSchema
from .event_service import CaseEventService

CoachCaseEventRouter = APIRouter(route_class=OperationLogRoute, prefix="/case", tags=["辅导案件"])


@CoachCaseEventRouter.get(
    "/timeline/{case_id}",
    summary="获取案件事件时间轴",
    response_model=ResponseSchema[list[CaseEventOutSchema]],
)
async def get_case_timeline_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int, Path(description="案件ID", ge=1)],
) -> JSONResponse:
    result_list: list[CaseEventOutSchema] = [CaseEventOutSchema.model_validate(event) for event in await CaseEventService(auth, db).timeline(case_id=case_id)]
    return SuccessResponse(data=result_list, msg="获取案件时间轴成功")
