"""首轮深度沟通的数据层（材料 / 要点快照）。

**可见性条件由 Service 层显式注入**（``FirstCallService.scoped_materials_crud`` /
``scoped_briefs_crud``），注入的是「所属案件在当前用户可见范围内」（案件维度口径）。

**未注入时的兜底走的是同一份案件维度条件** —— 复用 ``case/scoped_crud.py`` 的
``CaseDownstreamCRUD``（与事件 / 轮次 / 沟通 / 提纲同源），**不走「创建人维度」**：
那个维度对 ``data_scope=2`` 的用户可能比案件口径**更宽**。
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.plugin.module_coach.common.core_adapter import AuthSchema

from ..case.scoped_crud import CaseDownstreamCRUD
from .model import CoachFirstCallBriefModel, CoachFirstCallMaterialModel
from .schema import BriefCreateSchema, MaterialCreateSchema


class CoachFirstCallMaterialCRUD(CaseDownstreamCRUD[CoachFirstCallMaterialModel, MaterialCreateSchema, dict[str, Any]]):
    """首轮材料数据层 —— 可见性随案件走。"""

    def __init__(
        self,
        auth: AuthSchema,
        db: AsyncSession,
        scope_condition: ColumnElement | None = None,
    ) -> None:
        """初始化材料数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回案件维度条件。
        """
        super().__init__(
            model=CoachFirstCallMaterialModel,
            auth=auth,
            db=db,
            scope_condition=scope_condition,
        )


class CoachFirstCallBriefCRUD(CaseDownstreamCRUD[CoachFirstCallBriefModel, BriefCreateSchema, dict[str, Any]]):
    """首轮要点快照数据层 —— 可见性随案件走。"""

    def __init__(
        self,
        auth: AuthSchema,
        db: AsyncSession,
        scope_condition: ColumnElement | None = None,
    ) -> None:
        """初始化要点数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回案件维度条件。
        """
        super().__init__(
            model=CoachFirstCallBriefModel,
            auth=auth,
            db=db,
            scope_condition=scope_condition,
        )
