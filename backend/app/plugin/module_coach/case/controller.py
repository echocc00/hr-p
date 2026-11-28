from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

# 底座动态路由发现只扫文件名恰为 `controller.py` 的文件 → `event_controller.py` 自己
# 不会被扫到，必须在这里 import 进来，发现机制才会把它的 router 一并注册。
# 同理：`workbench_controller.py`（员工岗位工作台）也必须在这里 import。
from .communication_schema import CommunicationCreateSchema, CommunicationOutSchema
from .communication_service import CommunicationService
from .event_controller import CoachCaseEventRouter  # noqa: F401
from .round_schema import CaseRoundCreateSchema, CaseRoundOutSchema, CaseRoundStatusUpdateSchema
from .round_service import CaseRoundService
from .schema import (
    CaseCreateSchema,
    CaseOutSchema,
    CasePaginationQueryParam,
    CaseProfileApplySchema,
    CaseQueryParam,
    CaseStageUpdateSchema,
    CaseUpdateSchema,
)
from .service import CaseService
from .workbench_controller import CoachWorkbenchRouter  # noqa: F401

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
    page: Annotated[CasePaginationQueryParam, Depends()],
    search: Annotated[CaseQueryParam, Query()],
) -> JSONResponse:
    result_dict: PageResultSchema[CaseOutSchema] = await CaseService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
        # 客户端**没传** order_by → None → 走服务层默认「最新创建在前」；
        # 客户端**显式传了** → 照它的来（默认不覆盖显式意图）。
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


@CoachCaseRouter.post(
    "/apply-profile",
    summary="把简历的AI抽取结果应用到档案",
    response_model=ResponseSchema[CaseOutSchema],
)
async def apply_case_profile_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:update"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[CaseProfileApplySchema, Body(description="应用参数")],
) -> JSONResponse:
    """把简历抽取结果应用到档案（**只填空位**，不覆盖顾问手填的值）。

    权限串沿用 ``module_coach:case:update``（N1：不新增权限串）。

    参数:
    - auth (AuthSchema): 认证信息。
    - db (AsyncSession): 数据库会话。
    - data (CaseProfileApplySchema): 应用参数。

    返回:
    - JSONResponse: 案件响应。
    """
    result_dict: CaseOutSchema = await CaseService(auth, db).apply_extracted_profile(
        case_id=data.case_id,
        resume_id=data.resume_id,
    )
    return SuccessResponse(data=result_dict, msg="应用简历抽取结果成功")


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


# ── 沟通轮次（一轮沟通的容器）──────────────────────────────────────────
# 端点直接加在本文件里：底座动态路由发现**只扫文件名恰为 `controller.py` 的文件**
# （`app/core/discover.py`）→ 新建 `round_controller.py` 不会被扫到，端点必然 404。
# 权限串复用既有的 `module_coach:case:*`，不新增权限按钮（避免改动底座种子数据）。


@CoachCaseRouter.post("/rounds", status_code=status.HTTP_201_CREATED, summary="创建沟通轮次", response_model=ResponseSchema[CaseRoundOutSchema])
async def create_case_round_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[CaseRoundCreateSchema, Body(description="创建参数")],
) -> JSONResponse:
    round_row = await CaseRoundService(auth, db).create(case_id=data.case_id, goal=data.goal)
    return SuccessResponse(data=CaseRoundOutSchema.model_validate(round_row), msg="创建沟通轮次成功")


@CoachCaseRouter.get("/rounds/{case_id}", summary="获取案件的沟通轮次", response_model=ResponseSchema[list[CaseRoundOutSchema]])
async def list_case_rounds_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int, Path(description="案件ID", ge=1)],
) -> JSONResponse:
    rounds = await CaseRoundService(auth, db).list_by_case(case_id=case_id)
    result_list: list[CaseRoundOutSchema] = [CaseRoundOutSchema.model_validate(round_row) for round_row in rounds]
    return SuccessResponse(data=result_list, msg="获取沟通轮次成功")


@CoachCaseRouter.patch("/round/{id}", summary="流转沟通轮次状态", response_model=ResponseSchema[CaseRoundOutSchema])
async def update_case_round_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:patch"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="轮次ID", ge=1)],
    data: Annotated[CaseRoundStatusUpdateSchema, Body(description="目标状态")],
) -> JSONResponse:
    round_row = await CaseRoundService(auth, db).update_status(round_id=id, status=data.status, summary=data.summary)
    return SuccessResponse(data=CaseRoundOutSchema.model_validate(round_row), msg="更新沟通轮次状态成功")


# ── 沟通记录（一轮沟通的内容）──────────────────────────────────────────


@CoachCaseRouter.post("/communications", status_code=status.HTTP_201_CREATED, summary="录入沟通记录", response_model=ResponseSchema[CommunicationOutSchema])
async def create_case_communication_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[CommunicationCreateSchema, Body(description="录入参数")],
) -> JSONResponse:
    communication = await CommunicationService(auth, db).create(
        case_id=data.case_id,
        round_id=data.round_id,
        kind=data.kind,
        goal=data.goal,
        discussed=data.discussed,
        concerns=data.concerns,
        outcome=data.outcome,
        next_action=data.next_action,
    )
    return SuccessResponse(data=CommunicationOutSchema.model_validate(communication), msg="录入沟通记录成功")


@CoachCaseRouter.get(
    "/communications/{case_id}",
    summary="获取案件的沟通记录",
    response_model=ResponseSchema[list[CommunicationOutSchema]],
)
async def list_case_communications_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:case:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int, Path(description="案件ID", ge=1)],
) -> JSONResponse:
    communications = await CommunicationService(auth, db).list_by_case(case_id=case_id)
    result_list: list[CommunicationOutSchema] = [CommunicationOutSchema.model_validate(item) for item in communications]
    return SuccessResponse(data=result_list, msg="获取沟通记录成功")
