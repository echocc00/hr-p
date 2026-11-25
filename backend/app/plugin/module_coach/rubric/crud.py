"""方法论版本的数据层。

**关于数据权限（data_scope）的显式说明（G8）——本 CRUD 刻意不套用底座的行级过滤**：

底座 ``CRUDBase._build_conditions`` 会按「创建人 / 本部门」给业务表加过滤条件。
方法论**不应该**走这套过滤，原因是产品前提本身：

    AI 的判断必须贴着**猎头本人**的方法论跑。

方法论是**全局资产**——一位猎头的一套判断标准，所有顾问、所有案件共享同一份。
若按创建人/部门隔离，同一个岗位在不同登录人手里会拿到**不同的评判依据**，
「同一套方法论」名存实亡，AI 产出也就无法横向比较、无法沉淀采纳率。

因此本模块的可见性边界由**功能权限**（``module_coach:rubric:*``，type=3 按钮权限）
承担，而不是行级数据权限；发布动作另加**平台管理员专属**校验（G9：AI 不得自动发布方法论）。

这不是「忘了写过滤」，而是把边界换到了正确的维度上 —— 故在此显式落一段说明，
避免后续维护者按「其它模块都有 scope」的习惯误加过滤，把全局方法论又关回个人小圈子。
"""

from sqlalchemy import false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_crud import CRUDBase
from app.core.base_schema import AuthSchema

from .model import CoachRubricVersionModel
from .schema import RubricPublishSchema, RubricVersionOutSchema


class CoachRubricVersionCRUD(CRUDBase[CoachRubricVersionModel, RubricPublishSchema, RubricVersionOutSchema]):
    """方法论版本数据层。

    与 ``CoachCaseCRUD`` 的差别只有一处：**不加 data_scope 条件**（理由见本模块 docstring）。
    其余行为（软删除过滤、查询条件拼装）沿用底座约定。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        """
        super().__init__(model=CoachRubricVersionModel, auth=auth, db=db)

    async def _build_conditions(self, include_deleted: bool = False, **kwargs) -> list[ColumnElement]:
        """拼装查询条件：软删除过滤 + 查询条件（**不加 data_scope**）。

        参数:
        - include_deleted (bool): 是否包含已删除记录。
        - **kwargs: 字段名=值 的查询条件（值支持 ``(操作符, 值)`` 元组）。

        返回:
        - list[ColumnElement]: WHERE 条件列表。
        """
        conditions: list[ColumnElement] = []

        if hasattr(self.model, "is_deleted") and not include_deleted:
            conditions.append(getattr(self.model, "is_deleted") == false())

        for key, value in kwargs.items():
            if value is None or value == "":
                continue
            attr = getattr(self.model, key)
            if isinstance(value, tuple):
                conditions.extend(self._resolve_condition(attr, value))
            else:
                conditions.append(attr == value)
        return conditions
