"""聊天记录材料（录音 / 文字）的 HTTP 路由（前缀 ``/recording``）。

路由由底座动态路由发现机制自动挂载（``module_coach`` → ``/coach``）——
本文件必须**恰好叫** ``controller.py``，否则端点不会注册。

**权限串**：
- 上传 / 确认：``module_coach:recording:create``（Stage 2 新增的权限串，
  顾问与管理员都有 —— 顾问本来就该能上传通话录音）；
- 列表 / 详情：``module_coach:recording:query``。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, Path, Query, Security, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from ..case.communication_schema import CommunicationOutSchema
from .schema import RecordingConfirmSchema, RecordingOutSchema
from .service import RecordingService

CoachRecordingRouter = APIRouter(route_class=OperationLogRoute, prefix="/recording", tags=["聊天记录材料"])


@CoachRecordingRouter.post("/upload", summary="上传聊天记录材料（录音/文字）", response_model=ResponseSchema[RecordingOutSchema])
async def upload_recording_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:recording:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int, Form(description="所属案件ID", ge=1)],
    round_id: Annotated[int | None, Form(description="所属轮次ID", ge=1)] = None,
    file: Annotated[UploadFile | None, File(description="聊天录音（mp3/m4a/wav）")] = None,
    text: Annotated[str | None, Form(description="文字沟通内容")] = None,
) -> JSONResponse:
    """上传材料 → 转写 → 抽取草稿（**不落沟通记录**）。

    返回的是**草稿**：顾问看过、点「确认」才落沟通记录。

    参数:
    - auth (AuthSchema): 认证信息。
    - db (AsyncSession): 数据库会话。
    - case_id (int): 所属案件 ID。
    - round_id (int | None): 归属轮次 ID（可空）。
    - file (UploadFile | None): 录音文件（与文字二选一）。
    - text (str | None): 文字沟通内容（与录音二选一）。

    返回:
    - JSONResponse: 材料响应（含转写文本与抽取草稿）。
    """
    result_dict: RecordingOutSchema = await RecordingService(auth, db).upload(
        case_id=case_id,
        round_id=round_id,
        file=file,
        text=text,
    )
    return SuccessResponse(data=result_dict, msg="上传聊天记录材料成功")


@CoachRecordingRouter.post(
    "/{id}/confirm",
    summary="确认抽取草稿并落沟通记录",
    response_model=ResponseSchema[CommunicationOutSchema],
)
async def confirm_recording_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:recording:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="材料ID", ge=1)],
    data: Annotated[RecordingConfirmSchema, Body(description="确认参数")],
) -> JSONResponse:
    """顾问确认草稿 → 落沟通记录（幂等：重复确认不会落两条）。

    参数:
    - auth (AuthSchema): 认证信息。
    - db (AsyncSession): 数据库会话。
    - id (int): 材料 ID。
    - data (RecordingConfirmSchema): 确认参数。

    返回:
    - JSONResponse: 落下的沟通记录。
    """
    result_dict: CommunicationOutSchema = await RecordingService(auth, db).confirm(
        recording_id=id,
        case_id=data.case_id,
        round_id=data.round_id,
    )
    return SuccessResponse(data=result_dict, msg="确认并落沟通记录成功")


@CoachRecordingRouter.get("/detail/{id}", summary="获取聊天记录材料详情", response_model=ResponseSchema[RecordingOutSchema])
async def get_recording_detail_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:recording:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    id: Annotated[int, Path(description="材料ID", ge=1)],
) -> JSONResponse:
    """获取材料详情。

    参数:
    - auth (AuthSchema): 认证信息。
    - db (AsyncSession): 数据库会话。
    - id (int): 材料 ID。

    返回:
    - JSONResponse: 材料响应。
    """
    result_dict: RecordingOutSchema = await RecordingService(auth, db).detail(id=id)
    return SuccessResponse(data=result_dict, msg="获取聊天记录材料详情成功")


@CoachRecordingRouter.get("/list", summary="列出案件的聊天记录材料", response_model=ResponseSchema[list[RecordingOutSchema]])
async def list_recording_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:recording:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    case_id: Annotated[int, Query(description="案件ID", ge=1)],
) -> JSONResponse:
    """列出某个案件的聊天记录材料。

    参数:
    - auth (AuthSchema): 认证信息。
    - db (AsyncSession): 数据库会话。
    - case_id (int): 案件 ID。

    返回:
    - JSONResponse: 材料列表。
    """
    result_list: list[RecordingOutSchema] = await RecordingService(auth, db).list_by_case(case_id=case_id)
    return SuccessResponse(data=result_list, msg="查询聊天记录材料列表成功")
