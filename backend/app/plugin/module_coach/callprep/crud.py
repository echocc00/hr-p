"""沟通提纲的数据层。

**可见性条件由 Service 层显式注入**（G8，见 ``CallPrepService.scoped_crud``），
注入的是「所属案件在当前用户可见范围内」（案件维度口径）。

**未注入时的兜底走的是同一份案件维度条件** —— 与事件 / 轮次 / 沟通三张案件下游表
同源（``case/scoped_crud.py`` 的 ``CaseDownstreamCRUD``），**不走「创建人维度」**：
那个维度对 ``data_scope=2`` 的用户可能比案件口径**更宽**（Task 1 · D-4）。
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.plugin.module_coach.common.core_adapter import AuthSchema

from ..case.scoped_crud import CaseDownstreamCRUD
from .model import CoachCallPrepModel
from .schema import CallPrepCreateSchema


class CoachCallPrepCRUD(CaseDownstreamCRUD[CoachCallPrepModel, CallPrepCreateSchema, dict[str, Any]]):
    """沟通提纲数据层 —— 可见性随案件走（兜底口径见 ``case/scoped_crud.py``）。"""

    def __init__(
        self,
        auth: AuthSchema,
        db: AsyncSession,
        scope_condition: ColumnElement | None = None,
    ) -> None:
        """初始化提纲数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回案件维度条件。
        """
        super().__init__(
            model=CoachCallPrepModel,
            auth=auth,
            db=db,
            scope_condition=scope_condition,
        )
