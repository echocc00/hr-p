"""效果度量（采纳率）的 HTTP 路由（前缀 ``/metrics``）。

底座动态路由发现（``app/core/discover.py``）会把本模块的 router 挂到 ``/coach/metrics``，
完整路径 ``GET /coach/metrics/adoption``。

⚠️ 底座会把 controller 模块里**顶层定义的所有 APIRouter 实例**都注册进去，
所以本模块**只定义一个** router 变量（``CoachMetricsRouter``），不要另起无关的 router。

权限串（与 ``module_coach:feedback:query`` 同一串，**不新增权限串**）：
- ``module_coach:feedback:query`` —— 查询反馈类信息（候选清单 / 反馈列表）的门控；
  采纳率是「反馈的聚合视图」，复用同一串，避免为只读统计再造一个权限。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import AdoptionMetrics
from .service import MetricsService

CoachMetricsRouter = APIRouter(route_class=OperationLogRoute, prefix="/metrics", tags=["效果度量"])


@CoachMetricsRouter.get(
    "/adoption",
    summary="查询采纳率指标",
    response_model=ResponseSchema[AdoptionMetrics],
)
async def get_adoption_metrics_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:feedback:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    scene: Annotated[str | None, Query(description="方法论场景(resume|call)；不填=不限场景")] = None,
    since_version: Annotated[int | None, Query(description="只统计方法论版本号大于等于该值的行", ge=1)] = None,
    scope: Annotated[
        str,
        Query(description="聚合口径(business=只算业务数据（默认）；all=含验收脚本数据，仅供自检)"),
    ] = "business",
) -> JSONResponse:
    result_dict: AdoptionMetrics = await MetricsService(auth, db).adoption(scene=scene, since_version=since_version, scope=scope)
    return SuccessResponse(data=result_dict, msg="查询采纳率指标成功")
