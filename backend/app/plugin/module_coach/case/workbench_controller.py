"""员工岗位工作台的接口层。

**路由为什么放在单独的文件里**：底座动态路由发现
（``app/core/discover.py``）**只扫文件名恰为 ``controller.py`` 的文件**
→ 本文件自己不会被扫到。故必须由**已被发现**的 ``case/controller.py``
``import`` 进来（见那里的 ``# noqa: F401`` 与原因注释），
发现机制才会把 ``CoachWorkbenchRouter`` 一并注册进 ``/coach`` 容器。

**权限串**：沿用既有的 ``module_coach:case:query``（与「我的工作台」菜单行
同一个串）—— **不新增**权限串，避免改动底座种子数据与角色授权矩阵。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .workbench_service import WorkbenchCaseDetail, WorkbenchService, WorkbenchSummary

CoachWorkbenchRouter = APIRouter(route_class=OperationLogRoute, prefix="/workbench", tags=["辅导工作台"])


@CoachWorkbenchRouter.get("/summary", summary="获取工作台聚合", response_model=ResponseSchema[WorkbenchSummary])
async def get_workbench_summary_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """工作台聚合：四类待办 + 阶段分布 + 最近事件流 + 我的案件。

    参数:
    - auth: 认证上下文（可见性按案件维度过滤）。
    - db: 数据库会话。

    返回:
    - JSONResponse: 聚合结果。
    """
    result = await WorkbenchService(auth, db).summary()
    return SuccessResponse(data=result, msg="获取工作台聚合成功")


@CoachWorkbenchRouter.get(
    "/case/{case_id}",
    summary="获取工作台案件详情",
    response_model=ResponseSchema[WorkbenchCaseDetail],
)
async def get_workbench_case_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int, Path(description="案件ID", ge=1)],
) -> JSONResponse:
    """工作台案件详情：案件 + 事件 + 轮次 + 沟通记录。

    参数:
    - auth: 认证上下文。
    - db: 数据库会话。
    - case_id (int): 案件 ID（不可见 → 4xx）。

    返回:
    - JSONResponse: 案件详情。
    """
    result = await WorkbenchService(auth, db).case_detail(case_id=case_id)
    return SuccessResponse(data=result, msg="获取工作台案件详情成功")
