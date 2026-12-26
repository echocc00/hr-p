from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.utils.common_util import search_to_dict

# 简历侧的依赖只取「数据层 + 可见性条件 + 领域模型」——
# **不 import resume.service**（它 import 本模块，会成环）。
# 简历可见性仍然随所属案件（``resume/scope.py``），与这里同一口径。
from ..resume.crud import CoachResumeCRUD
from ..resume.model import CoachResumeModel
from ..resume.schema import ResumeStructure
from ..resume.scope import build_resume_scope_condition
from ..rubric.service import RubricService
from .crud import CoachCaseCRUD
from .event_service import EVENT_CASE_STAGE_CHANGED, CaseEventService
from .model import CoachCaseModel
from .origin import DATA_ORIGIN_ACCEPTANCE
from .round_model import CoachCaseRoundModel
from .schema import (
    CaseCreateSchema,
    CaseOutSchema,
    CaseQueryParam,
    CaseStageUpdateSchema,
    CaseUpdateSchema,
)
from .scope import build_case_scope_condition
from .stage import assert_stage_transition


class CaseService:
    """辅导案件服务层。

    数据权限（data_scope）在本层显式处理（G8）：所有查询方法都经 ``scoped_crud()``
    拿到带可见性条件的 CRUD，案件转交后新归属顾问仍能看到自己的案子。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def scoped_crud(self) -> CoachCaseCRUD:
        """构造带数据权限条件的案件 CRUD。

        规则见 ``case/scope.py``：底座 data_scope 条件（仅本人 / 本部门及以下）OR 归属人是本人；
        超管与 data_scope=全部 不受限。

        返回:
        - CoachCaseCRUD: 已带可见性条件的 CRUD。
        """
        condition = await build_case_scope_condition(CoachCaseModel, self.auth, self.db)
        return CoachCaseCRUD(self.auth, self.db, scope_condition=condition)

    async def detail(self, id: int) -> CaseOutSchema:
        """获取案件详情。

        参数:
        - id (int): 案件 ID。

        返回:
        - CaseOutSchema: 案件响应模型。

        异常:
        - CustomException: 案件不存在或当前用户无权查看时抛出。
        """
        obj = await (await self.scoped_crud()).get(id=id)
        if not obj:
            raise CustomException(msg="该案件不存在或无权查看")
        return CaseOutSchema.model_validate(obj)

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: CaseQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[CaseOutSchema]:
        """分页查询案件。

        参数:
        - page_no (int): 当前页码。
        - page_size (int): 每页条数。
        - search (CaseQueryParam | None): 查询参数。
        - order_by (list[dict[str, str]] | None): 排序规则；None → **默认「最新创建在前」**。

        返回:
        - PageResultSchema[CaseOutSchema]: 分页结果。
        """
        offset = (page_no - 1) * page_size
        search_dict: dict[str, Any] = search_to_dict(search, {}) or {}
        # `ids` 是**查询参数名**，不是列名 → 映射到主键列 `id`（CRUD 按列名拼条件）
        if "ids" in search_dict:
            search_dict["id"] = search_dict.pop("ids")
        result = await (await self.scoped_crud()).page(
            offset=offset,
            limit=page_size,
            # 默认口径：**最新创建在前**（`created_time` 降序，`id` 降序兜底同刻）。
            # 只按 `id` 降序不够 —— id 与创建时间未必同序（补录/迁移的旧数据），
            # 用户要的是「最新创建」，不是「最新编号」。
            order_by=order_by or [{"created_time": "desc"}, {"id": "desc"}],
            search=search_dict,
            out_schema=CaseOutSchema,
        )
        # 回填「已沟通轮次数」：猎头要在列表上一眼看出这个人聊了几轮
        # （**一次分组查询**取整页的计数，不是每行查一次）。
        counts = await self._round_counts([int(item.id) for item in result.items])
        for item in result.items:
            item.round_count = counts.get(int(item.id), 0)
        return result

    async def _round_counts(self, case_ids: list[int]) -> dict[int, int]:
        """批量取这些案件的**已沟通轮次数**。

        参数:
        - case_ids (list[int]): 案件 ID 列表。

        返回:
        - dict[int, int]: 案件 ID → 轮次数（没有轮次的案件不在结果里）。
        """
        if not case_ids:
            return {}
        rows = (
            await self.db.execute(
                select(CoachCaseRoundModel.case_id, func.count())
                .where(
                    CoachCaseRoundModel.case_id.in_(case_ids),
                    CoachCaseRoundModel.is_deleted.is_(False),
                )
                .group_by(CoachCaseRoundModel.case_id)
            )
        ).all()
        return {int(row[0]): int(row[1]) for row in rows}

    async def create(self, data: CaseCreateSchema) -> CaseOutSchema:
        """创建案件（归属人 = 当前登录人）。

        **建案时的来源闸门**：把案件标成 ``acceptance``（验收数据）**仅管理员可用** ——
        否则顾问可以把自己的案件标成验收数据，从采纳率里摘出去，
        指标就成了「被度量的人自己挑的数字」。

        参数:
        - data (CaseCreateSchema): 案件创建模型。

        返回:
        - CaseOutSchema: 案件响应模型。

        异常:
        - CustomException: 非管理员试图标记验收数据时抛出（403）。
        """
        if data.data_origin == DATA_ORIGIN_ACCEPTANCE:
            await self._ensure_admin_for_acceptance()
        create_data: dict[str, Any] = data.model_dump(exclude_none=True)
        create_data["owner_id"] = self.auth.user.id if self.auth.user else None
        obj = await CoachCaseCRUD(self.auth, self.db).create(data=create_data)
        return CaseOutSchema.model_validate(obj)

    async def _ensure_admin_for_acceptance(self) -> None:
        """标记验收数据的管理员闸门。

        **复用** ``RubricService.ensure_admin()``（``is_superuser`` 或启用中的
        ADMIN/SUPER_ADMIN 角色）—— 不在 case 侧另写一份角色判据：
        前后端口径漂移是本项目最贵的 bug（见 ``feedback/service.py`` 同一纪律）。

        异常:
        - CustomException: 当前用户既非管理员角色、也非超管时抛出（403）。
        """
        await RubricService(self.auth, self.db).ensure_admin(msg="仅平台管理员可把案件标记为验收数据")

    async def update(self, id: int, data: CaseUpdateSchema) -> CaseOutSchema:
        """更新案件基础信息。

        参数:
        - id (int): 案件 ID。
        - data (CaseUpdateSchema): 更新模型。

        返回:
        - CaseOutSchema: 案件响应模型。

        异常:
        - CustomException: 案件不存在或当前用户无权操作时抛出。
        """
        crud = await self.scoped_crud()
        obj = await crud.get(id=id)
        if not obj:
            raise CustomException(msg="更新失败，该案件不存在或无权操作")
        obj = await crud.update(id=id, data=data)
        return CaseOutSchema.model_validate(obj)

    async def apply_extracted_profile(self, case_id: int, resume_id: int) -> CaseOutSchema:
        """把简历的 AI 抽取结果应用到档案（**只填空位**）。

        **只填空位，不覆盖已有值**（用户决策② / N2：AI 不直接改档案）：
        顾问手填过的字段优先 —— AI 抽错了也不会污染主数据。

        **映射表（口径明确才映射，不猜）**：

        | 档案字段 | 来源 |
        |---|---|
        | ``phone`` | 抽取结果的 ``phone`` |
        | ``email`` | 抽取结果的 ``email`` |
        | ``current_company`` | ``experiences[0].company``（最近一段，抽取时按时间倒序） |
        | ``current_title`` | ``experiences[0].title`` |

        **不映射的字段**：``name``（建档必填、非空，天然不会被覆盖）、
        ``expected_salary`` / ``source`` / ``intention`` / ``tags`` / ``notes``
        —— 抽取结果里没有可靠来源，**宁可留空也不猜**。

        参数:
        - case_id (int): 档案（案件）ID。
        - resume_id (int): 简历 ID。

        返回:
        - CaseOutSchema: 案件响应模型。

        异常:
        - CustomException: 档案/简历不存在或无权操作、简历不属于该档案、
          简历尚无抽取结果时抛出。
        """
        crud = await self.scoped_crud()
        case = await crud.get(id=case_id)
        if not case:
            raise CustomException(msg="应用失败，该档案不存在或无权操作")

        # 简历可见性随所属案件（同一套口径）
        resume_condition = await build_resume_scope_condition(CoachResumeModel, self.auth, self.db)
        resume = await CoachResumeCRUD(self.auth, self.db, scope_condition=resume_condition).get(id=resume_id)
        if not resume:
            raise CustomException(msg="应用失败，该简历不存在或无权查看")
        if resume.case_id != case_id:
            raise CustomException(msg="应用失败，该简历不属于这个档案")
        if resume.structure_status != 1 or not resume.structure_json:
            reason = resume.structure_error or "该简历还没有抽取结果"
            raise CustomException(msg=f"应用失败：{reason}")

        structure = ResumeStructure.model_validate_json(resume.structure_json)
        latest = structure.experiences[0] if structure.experiences else None
        mapping: dict[str, str] = {
            "phone": structure.phone or "",
            "email": structure.email or "",
            "current_company": (latest.company if latest else "") or "",
            "current_title": (latest.title if latest else "") or "",
        }
        # 只填空位：档案里已经有值的字段一律不动
        updates = {key: value for key, value in mapping.items() if value and not getattr(case, key, None)}
        if not updates:
            return CaseOutSchema.model_validate(case)

        obj = await crud.update(id=case_id, data=CaseUpdateSchema(**updates))
        return CaseOutSchema.model_validate(obj)

    async def update_stage(self, id: int, stage: int) -> CaseOutSchema:
        """流转案件阶段。

        **流转合法性由阶段机把关**（``case/stage.py``）：不允许跳过中间阶段、
        不允许从已成交回退 —— 非法流转直接 4xx，**原阶段保持不变**。

        流转成功后写一条 ``case.stage_changed`` 事件（payload 记 from/to），
        让「阶段是怎么走到这一步的」在时间轴上看得见。

        参数:
        - id (int): 案件 ID。
        - stage (int): 目标阶段（0待筛 1待沟通 2辅导中 3已面试 4已成交 5已流失）。

        返回:
        - CaseOutSchema: 案件响应模型。

        异常:
        - CustomException: 案件不存在或当前用户无权操作时抛出；
          阶段流转非法时抛出（4xx，客户端可修正）。
        """
        crud = await self.scoped_crud()
        obj = await crud.get(id=id)
        if not obj:
            raise CustomException(msg="更新失败，该案件不存在或无权操作")
        previous_stage = obj.stage
        assert_stage_transition(previous_stage, stage)
        obj = await crud.update(id=id, data=CaseStageUpdateSchema(stage=stage))
        await CaseEventService(self.auth, self.db).record(
            case_id=id,
            event_type=EVENT_CASE_STAGE_CHANGED,
            payload={"from": previous_stage, "to": stage},
        )
        return CaseOutSchema.model_validate(obj)

    async def delete(self, ids: list[int]) -> None:
        """批量删除案件。

        参数:
        - ids (list[int]): 案件 ID 列表。

        异常:
        - CustomException: 删除对象为空，或存在无权操作的案件时抛出。
        """
        if not ids:
            raise CustomException(msg="删除失败，删除对象不能为空")
        crud = await self.scoped_crud()
        objs: Sequence[CoachCaseModel] = await crud.get_list(search={"id": ("in", ids)})
        obj_map: dict[int, CoachCaseModel] = {o.id: o for o in objs}
        for id_ in ids:
            if id_ not in obj_map:
                raise CustomException(msg="删除失败，该案件不存在或无权操作")
        await crud.delete(ids=ids)
