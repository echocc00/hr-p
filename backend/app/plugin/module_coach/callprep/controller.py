"""沟通前准备的 HTTP 路由（前缀 ``/case``）。

底座动态路由发现（``app/core/discover.py``）只扫文件名恰为 ``controller.py`` 的文件
→ 本模块**能被扫到**（与 ``diagnosis/controller.py`` 同深度），挂载后完整路径是
``/coach/case/call-prep``。

⚠️ 底座会把 controller 模块里**顶层定义的所有 APIRouter 实例**都注册进去，
所以本模块**只定义一个** router 变量（``CoachCaseRouter``），不要另起无关的 router。

**权限串**：复用既有的 ``module_coach:case:create``（与「建轮次」「录沟通」同一档）——
提纲是「准备一次沟通」，与建轮次同属一次沟通动作，不新增权限按钮
（避免改动底座种子数据）。

**事件登记是硬前置**：``callprep.generated`` 的载荷键必须在
``case/event_service.py::EVENT_PAYLOAD_ALLOWED_KEYS`` 里登记过，否则事件写不进去
（未登记的事件类型不允许携带任何载荷）。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import CallPrepGenerateSchema, CallPrepOutSchema
from .service import CallPrepService

CoachCaseRouter = APIRouter(route_class=OperationLogRoute, prefix="/case", tags=["辅导案件"])


@CoachCaseRouter.post("/call-prep", summary="生成沟通提纲", response_model=ResponseSchema[CallPrepOutSchema])
async def generate_call_prep_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[CallPrepGenerateSchema, Body(description="生成参数")],
) -> JSONResponse:
    result_dict: CallPrepOutSchema = CallPrepOutSchema.model_validate(
        await CallPrepService(auth, db).generate(case_id=data.case_id, round_id=data.round_id)
    )
    return SuccessResponse(data=result_dict, msg="生成沟通提纲成功")
