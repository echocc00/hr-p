"""简历诊断的 HTTP 路由（前缀 ``/diagnosis``）。

底座动态路由发现（``app/core/discover.py``）会把本模块的 router 挂到 ``/coach/diagnosis``。

⚠️ 底座会把 controller 模块里**顶层定义的所有 APIRouter 实例**都注册进去，
所以本模块**只定义一个** router 变量（``CoachDiagnosisRouter``），不要另起无关的 router。

权限串（与 ``module_coach:case:detail`` 同一格式）：
- ``module_coach:diagnosis:run``   —— 生成诊断报告（简历 / 聊天记录共用）
- ``module_coach:diagnosis:detail`` —— 诊断报告详情
- ``module_coach:diagnosis:patch`` —— 逐条审核（采纳/不采纳）
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    DiagnosisChatRunSchema,
    DiagnosisOutSchema,
    DiagnosisRunSchema,
    FindingOutSchema,
    FindingStateUpdateSchema,
)
from .service import DiagnosisService

CoachDiagnosisRouter = APIRouter(route_class=OperationLogRoute, prefix="/diagnosis", tags=["简历诊断"])


@CoachDiagnosisRouter.post("/run", summary="生成简历诊断报告", response_model=ResponseSchema[DiagnosisOutSchema])
async def run_diagnosis_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:diagnosis:run"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[DiagnosisRunSchema, Body(description="诊断参数")],
) -> JSONResponse:
    result_dict: DiagnosisOutSchema = await DiagnosisService(auth, db).diagnose(
        case_id=data.case_id,
        resume_id=data.resume_id,
    )
    return SuccessResponse(data=result_dict, msg="生成诊断报告成功")


@CoachDiagnosisRouter.post("/chat", summary="生成沟通记录（聊天记录）诊断报告", response_model=ResponseSchema[DiagnosisOutSchema])
async def run_chat_diagnosis_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:diagnosis:run"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[DiagnosisChatRunSchema, Body(description="聊天记录诊断参数")],
) -> JSONResponse:
    result_dict: DiagnosisOutSchema = await DiagnosisService(auth, db).diagnose_chat(
        case_id=data.case_id,
        round_id=data.round_id,
    )
    return SuccessResponse(data=result_dict, msg="生成沟通记录诊断报告成功")


@CoachDiagnosisRouter.get("/detail/{id}", summary="获取诊断报告详情", response_model=ResponseSchema[DiagnosisOutSchema])
async def get_diagnosis_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:diagnosis:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="诊断报告ID", ge=1)],
) -> JSONResponse:
    result_dict: DiagnosisOutSchema = await DiagnosisService(auth, db).report_detail(id=id)
    return SuccessResponse(data=result_dict, msg="获取诊断报告成功")


@CoachDiagnosisRouter.patch("/finding/{id}", summary="逐条审核诊断漏洞", response_model=ResponseSchema[FindingOutSchema])
async def patch_diagnosis_finding_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:diagnosis:patch"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="漏洞记录ID", ge=1)],
    data: Annotated[FindingStateUpdateSchema, Body(description="审核参数")],
) -> JSONResponse:
    result_dict: FindingOutSchema = await DiagnosisService(auth, db).set_finding_state(
        finding_id=id,
        adopt_state=data.adopt_state,
        adopt_note=data.adopt_note,
    )
    return SuccessResponse(data=result_dict, msg="审核诊断漏洞成功")
