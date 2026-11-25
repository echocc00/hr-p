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
