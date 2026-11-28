"""方法论引擎的 HTTP 路由（前缀 ``/rubric``）。

底座动态路由发现（``app/core/discover.py``）会把本模块的 router 挂到 ``/coach/rubric``。

⚠️ 底座会把 controller 模块里**顶层定义的所有 APIRouter 实例**都注册进去，
所以本模块**只定义一个** router 变量（``CoachRubricRouter``），不要另起无关的 router。

权限串（与 ``module_example:demo:detail`` 同一格式）：
- ``module_coach:rubric:query``  —— 版本清单（列表语义）
- ``module_coach:rubric:detail`` —— 当前生效快照（内容语义，返回完整维度与档位）
- ``module_coach:rubric:publish``—— 发布新版本（**再叠加**平台管理员专属校验，G9）
- ``module_coach:rubric:diff``   —— 版本对比

编译技能包（``POST /compile``）**复用发布权限串** —— 编译产物等同可发布资产，
不新增权限串（避免写死的权限串清单三处漂移）。

候选审批（``POST /candidate/{id}/approve`` 与 ``GET /candidate/{id}/draft``）
**同样复用发布权限串**：审批与发布同级别，且**不新增权限串**。
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, Security
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema, PaginationQueryParam
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from ..feedback.schema import ApprovalResult, CandidateEvidenceOutSchema, RubricCandidateApprovalSchema
from ..feedback.service import FeedbackService
from .schema import RubricDiffSchema, RubricOutSchema, RubricPublishSchema, RubricSnapshot, RubricVersionOutSchema
from .service import RubricService
from .skill_schema import SkillCompileRequest, SkillCompileResult, SkillManifest

CoachRubricRouter = APIRouter(route_class=OperationLogRoute, prefix="/rubric", tags=["方法论引擎"])


@CoachRubricRouter.get("/current/{scene}", summary="获取当前生效的方法论快照", response_model=ResponseSchema[RubricSnapshot])
async def get_rubric_current_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    scene: Annotated[str, Path(description="场景(resume|call)")],
) -> JSONResponse:
    result_dict: RubricSnapshot = await RubricService(auth, db).current(scene)
    return SuccessResponse(data=result_dict, msg="获取当前方法论成功")


@CoachRubricRouter.get("/list", summary="分页查询方法论版本", response_model=ResponseSchema[PageResultSchema[RubricVersionOutSchema]])
async def get_rubric_list_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page: Annotated[PaginationQueryParam, Depends()],
    scene: Annotated[str | None, Query(description="场景过滤(resume|call)，为空则不限场景")] = None,
) -> JSONResponse:
    # 底座 PaginationQueryParam 的默认值是 [{"id": "asc"}]（全站统一默认）；
    # 方法论版本列表默认按版本号倒序（新的在前），只有客户端显式指定排序时才用客户端的。
    order_by = None if page.order_by == [{"id": "asc"}] else page.order_by
    result_dict: PageResultSchema[RubricVersionOutSchema] = await RubricService(auth, db).list_versions(
        scene=scene,
        page_no=page.page_no,
        page_size=page.page_size,
        order_by=order_by,
    )
    return SuccessResponse(data=result_dict, msg="查询方法论版本列表成功")


@CoachRubricRouter.post("/publish", summary="发布方法论版本（仅平台管理员）", response_model=ResponseSchema[RubricOutSchema])
async def publish_rubric_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:publish"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[RubricPublishSchema, Body(description="发布参数")],
) -> JSONResponse:
    result_dict: RubricOutSchema = await RubricService(auth, db).publish(
        scene=data.scene,
        file_path=data.file_path,
        published_by=auth.user.id if auth.user else None,
    )
    return SuccessResponse(data=result_dict, msg="发布方法论版本成功")


@CoachRubricRouter.get("/diff/{scene}", summary="对比两个方法论版本", response_model=ResponseSchema[RubricDiffSchema])
async def get_rubric_diff_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:diff"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    scene: Annotated[str, Path(description="场景(resume|call)")],
    from_version: Annotated[int, Query(description="基准版本号", ge=1)],
    to_version: Annotated[int, Query(description="目标版本号", ge=1)],
) -> JSONResponse:
    result_dict: RubricDiffSchema = await RubricService(auth, db).diff(scene=scene, from_version=from_version, to_version=to_version)
    return SuccessResponse(data=result_dict, msg="对比方法论版本成功")


@CoachRubricRouter.get(
    "/versions/{version}/manifest",
    summary="获取某版本的方法论技能包清单（含每维度真实 token 数）",
    response_model=ResponseSchema[SkillManifest],
)
async def get_rubric_manifest_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:detail"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    scene: Annotated[str, Query(description="场景(resume|call)")],
    version: Annotated[int, Path(description="方法论版本号", ge=1)],
) -> JSONResponse:
    # 清单是「只读」语义（与当前生效快照同属 detail 口径），复用 detail 权限串，不新增权限串。
    # 场景走 query 参数：版本号在场景内唯一，跨场景可重号，路径里只带版本号会指向不明。
    result_dict: SkillManifest = await RubricService(auth, db).manifest(scene=scene, version=version)
    return SuccessResponse(data=result_dict, msg="获取方法论技能包清单成功")


@CoachRubricRouter.post("/compile", summary="编译方法论技能包（agentskills.io 规范）", response_model=ResponseSchema[SkillCompileResult])
async def compile_rubric_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:publish"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: Annotated[SkillCompileRequest, Body(description="编译参数（scene + file_path）")],
) -> JSONResponse:
    # controller 只做 HTTP 适配：业务一律委派 RubricService（模块「对外一律走 Service」的约定）
    result_dict: SkillCompileResult = await RubricService(auth, db).compile(scene=data.scene, file_path=data.file_path)
    return SuccessResponse(data=result_dict, msg="编译方法论技能包成功")


@CoachRubricRouter.post(
    "/candidate/{candidate_id}/approve",
    summary="审批方法论修订候选（仅平台管理员，产出草案不发布）",
    response_model=ResponseSchema[ApprovalResult],
)
async def approve_rubric_candidate_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:publish"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    candidate_id: Annotated[int, Path(description="候选ID", ge=1)],
    data: Annotated[RubricCandidateApprovalSchema, Body(description="审批参数（action + note）")],
) -> JSONResponse:
    # 审批 = 采纳或驳回候选。采纳只**产出草案**，方法论生效版本不变（G9）：
    # 生效仍需管理员显式 POST /publish。
    result_dict: ApprovalResult = await FeedbackService(auth, db).approve_candidate(
        candidate_id=candidate_id,
        action=data.action,
        note=data.note,
    )
    return SuccessResponse(data=result_dict, msg="审批方法论修订候选成功")


@CoachRubricRouter.get(
    "/candidate/{candidate_id}/evidence",
    summary="查看产生该候选的猎头原话（仅平台管理员，只读）",
    response_model=ResponseSchema[list[CandidateEvidenceOutSchema]],
)
async def get_rubric_candidate_evidence_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:publish"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    candidate_id: Annotated[int, Path(description="候选ID", ge=1)],
    case_id: Annotated[int | None, Query(description="只看某个案件的证据（可空）", ge=1)] = None,
) -> JSONResponse:
    # 原话是**用户自由文本** → 双闸门：端点挂管理员权限串，服务层再过 ensure_admin()。
    # 与候选列表**分开**：候选表不套 data_scope，原话绝不进候选清单（裁决 P）。
    result_dict: list[CandidateEvidenceOutSchema] = await FeedbackService(auth, db).candidate_evidence(
        candidate_id=candidate_id,
        case_id=case_id,
    )
    return SuccessResponse(data=result_dict, msg="查询候选原话证据成功")


@CoachRubricRouter.get(
    "/candidate/{candidate_id}/draft",
    summary="读取候选审批产出的方法论草案",
    response_model=ResponseSchema[dict],
)
async def get_rubric_candidate_draft_controller(
    auth: Annotated[AuthSchema, Security(AuthPermission(["module_coach:rubric:publish"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    candidate_id: Annotated[int, Path(description="候选ID", ge=1)],
) -> JSONResponse:
    # 返回**审批当时落库**的那份草案（逐字一致），不重新生成。
    result_dict: dict = await FeedbackService(auth, db).candidate_draft(candidate_id=candidate_id)
    return SuccessResponse(data=result_dict, msg="读取方法论草案成功")
