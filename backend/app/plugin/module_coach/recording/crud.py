"""聊天记录材料的数据层 —— 可见性随案件走。

复用 ``case/scoped_crud.py`` 的 ``CaseDownstreamCRUD``（案件维度兜底）：
材料是**案件的下游数据**，自己没有「归属人」维度 —— 可见性只能由所属案件推导。
"""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.plugin.module_coach.common.core_adapter import AuthSchema

from ..case.scoped_crud import CaseDownstreamCRUD
from .model import CoachRecordingModel
from .schema import RecordingCreateSchema, RecordingUpdateSchema


class CoachRecordingCRUD(CaseDownstreamCRUD[CoachRecordingModel, RecordingCreateSchema, RecordingUpdateSchema]):
    """聊天记录材料数据层 —— 可见性随案件走（兜底口径见 ``case/scoped_crud.py``）。"""

    def __init__(
        self,
        auth: AuthSchema,
        db: AsyncSession,
        scope_condition: ColumnElement | None = None,
    ) -> None:
        """初始化聊天记录材料数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回案件维度条件。
        """
        super().__init__(
            model=CoachRecordingModel,
            auth=auth,
            db=db,
            scope_condition=scope_condition,
        )
