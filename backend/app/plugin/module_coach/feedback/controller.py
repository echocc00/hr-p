"""诊断反馈的 HTTP 路由（前缀 ``/feedback``）。

底座动态路由发现（``app/core/discover.py``）会把本模块的 router 挂到 ``/coach/feedback``。

⚠️ 底座会把 controller 模块里**顶层定义的所有 APIRouter 实例**都注册进去，
所以本模块**只定义一个** router 变量（``CoachFeedbackRouter``），不要另起无关的 router。

权限串（与 ``module_coach:case:detail`` 同一格式）：
- ``module_coach:feedback:create`` —— 记录反馈（归因到方法论维度）
- ``module_coach:feedback:query``  —— 查询方法论修订候选（**只提候选，等人审**）
  **与查询案件维度的反馈列表**（同一权限串：它本来就是「查询反馈类信息」的门控）
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import FeedbackOutSchema, FeedbackRecordSchema, RubricCandidateOutSchema
from .service import FeedbackService

CoachFeedbackRouter = APIRouter(route_class=OperationLogRoute, prefix="/feedback", tags=["诊断反馈"])


@CoachFeedbackRouter.post("", summary="记录诊断反馈", response_model=ResponseSchema[FeedbackOutSchema])
async def create_feedback_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:feedback:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[FeedbackRecordSchema, Body(description="反馈参数")],
) -> JSONResponse:
    result_dict: FeedbackOutSchema = await FeedbackService(auth, db).record(
        target_type=data.target_type,
        target_id=data.target_id,
        decision=data.decision,
        reason=data.reason,
        rubric_dim=data.rubric_dim,
    )
    return SuccessResponse(data=result_dict, msg="记录反馈成功")


@CoachFeedbackRouter.get(
    "/candidates",
    summary="查询方法论修订候选",
    response_model=ResponseSchema[list[RubricCandidateOutSchema]],
)
async def get_rubric_candidates_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:feedback:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    scene: Annotated[str, Query(description="场景(resume|call)")],
) -> JSONResponse:
    result_dict: list[RubricCandidateOutSchema] = await FeedbackService(auth, db).rubric_candidates(scene=scene)
    return SuccessResponse(data=result_dict, msg="查询方法论修订候选成功")


@CoachFeedbackRouter.get(
    "/list",
    summary="查询案件维度的审核反馈（含猎头原话）",
    response_model=ResponseSchema[list[FeedbackOutSchema]],
)
async def list_feedback_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:feedback:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int | None, Query(description="案件ID（可空：不填则返回全部可见案件）", ge=1)] = None,
) -> JSONResponse:
    result_dict: list[FeedbackOutSchema] = await FeedbackService(auth, db).list_feedbacks(case_id=case_id)
    return SuccessResponse(data=result_dict, msg="查询审核反馈成功")
