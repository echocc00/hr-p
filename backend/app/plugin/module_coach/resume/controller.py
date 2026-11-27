from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Query, Security, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import ResumeOutSchema, ResumeQueryParam
from .service import ResumeService

CoachResumeRouter = APIRouter(route_class=OperationLogRoute, prefix="/resume", tags=["候选人简历"])


@CoachResumeRouter.post("/upload", summary="上传简历", response_model=ResponseSchema[ResumeOutSchema])
async def upload_resume_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:resume:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    file: Annotated[UploadFile, File(description="简历文件（PDF/DOC/DOCX）")],
    case_id: Annotated[int, Form(description="所属案件ID", ge=1)],
) -> JSONResponse:
    result_dict: ResumeOutSchema = await ResumeService(auth, db).upload(case_id=case_id, file=file)
    return SuccessResponse(data=result_dict, msg="上传简历成功")


@CoachResumeRouter.post(
    "/{id}/extract",
    summary="抽取（或重抽）简历结构化信息",
    response_model=ResponseSchema[ResumeOutSchema],
)
async def extract_resume_structure_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:resume:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="简历ID", ge=1)],
) -> JSONResponse:
    """重抽结构化信息。

    **权限串沿用** ``module_coach:resume:create``（N1：不新增权限串，
    避免改动底座种子数据）—— 它是「写」动作，与上传同一档。

    参数:
    - auth (AuthSchema): 认证信息。
    - db (AsyncSession): 数据库会话。
    - id (int): 简历 ID。

    返回:
    - JSONResponse: 简历响应（含结构化结果与状态）。
    """
    result_dict: ResumeOutSchema = await ResumeService(auth, db).extract_structure(id=id)
    return SuccessResponse(data=result_dict, msg="抽取简历结构化信息成功")


@CoachResumeRouter.get("/detail/{id}", summary="获取简历详情", response_model=ResponseSchema[ResumeOutSchema])
async def get_resume_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:resume:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="简历ID", ge=1)],
) -> JSONResponse:
    result_dict: ResumeOutSchema = await ResumeService(auth, db).detail(id=id)
    return SuccessResponse(data=result_dict, msg="获取简历详情成功")


@CoachResumeRouter.get("/text/{id}", summary="获取简历纯文本", response_model=ResponseSchema[str])
async def get_resume_text_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:resume:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="简历ID", ge=1)],
) -> JSONResponse:
    result_dict: str = await ResumeService(auth, db).get_text(id=id)
    return SuccessResponse(data=result_dict, msg="获取简历文本成功")


@CoachResumeRouter.get("/list", summary="分页查询简历", response_model=ResponseSchema[PageResultSchema[ResumeOutSchema]])
async def get_resume_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:resume:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ResumeQueryParam, Query()],
) -> JSONResponse:
    result_dict: PageResultSchema[ResumeOutSchema] = await ResumeService(auth, db).page(
        page_no=page.page_no,
        page_size=page.page_size,
        search=search,
        order_by=page.order_by,
    )
    return SuccessResponse(data=result_dict, msg="查询简历列表成功")
