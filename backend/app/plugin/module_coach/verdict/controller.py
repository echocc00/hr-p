"""面试结果判定的 HTTP 路由（前缀 ``/verdict``）。

底座动态路由发现（``app/core/discover.py``）会把本模块的 router 挂到 ``/coach/verdict``。

⚠️ 底座会把 controller 模块里**顶层定义的所有 APIRouter 实例**都注册进去，
所以本模块**只定义一个** router 变量（``CoachVerdictRouter``），不要另起无关的 router。

两个端点是一条流程的两半，**权限分开**：

- ``POST /verdict/judge``    —— AI 判定（**只给建议，不落库**）
  权限串复用 ``module_coach:diagnosis:run``（它读方法论、读沟通记录，与诊断同族）；
- ``POST /verdict/confirm``  —— 顾问确认（**落库 + 流转阶段**）
  权限串复用 ``module_coach:case:patch``（它改的是案件状态）。

**不新增权限按钮**：这两个动作都落在既有能力边界内（诊断 / 案件状态变更），
新增权限串只会让「谁有资格判定面试结果」这件事更难解释。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    VerdictConfirmOutSchema,
    VerdictConfirmSchema,
    VerdictJudgeSchema,
    VerdictOutSchema,
)
from .service import VerdictService

CoachVerdictRouter = APIRouter(route_class=OperationLogRoute, prefix="/verdict", tags=["面试结果判定"])


@CoachVerdictRouter.post("/judge", summary="AI 判定面试结果（只给建议，不落库）", response_model=ResponseSchema[VerdictOutSchema])
async def judge_verdict_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:diagnosis:run"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[VerdictJudgeSchema, Body(description="判定参数")],
) -> JSONResponse:
    result_dict: VerdictOutSchema = await VerdictService(auth, db).judge(
        case_id=data.case_id,
        round_id=data.round_id,
    )
    return SuccessResponse(data=result_dict, msg="面试结果判定完成（结论需顾问确认后才落库）")


@CoachVerdictRouter.post("/confirm", summary="顾问确认面试结果（落库并流转）", response_model=ResponseSchema[VerdictConfirmOutSchema])
async def confirm_verdict_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:patch"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[VerdictConfirmSchema, Body(description="确认参数")],
) -> JSONResponse:
    result_dict: VerdictConfirmOutSchema = await VerdictService(auth, db).confirm(
        case_id=data.case_id,
        verdict=data.verdict,
        reason=data.reason,
        round_id=data.round_id,
    )
    return SuccessResponse(data=result_dict, msg="面试结果已确认")
