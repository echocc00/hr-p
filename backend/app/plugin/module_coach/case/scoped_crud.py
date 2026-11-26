"""案件下游表的**共用**数据层 —— 一份实现、一处正确。

案件事件 / 沟通轮次 / 沟通记录都是**案件的下游数据**：
它们自己没有「归属人」维度，可见性只能由**所属案件**推导（裁决 K）。

本模块把这件事做成**一个泛型基类** ``CaseDownstreamCRUD``，case 包里的三张下游表
（事件 / 轮次 / 沟通）的 CRUD 都继承它：

- **注入了**可见性条件时 → 用注入的条件（Service 层显式注入，G8）；
- **未注入**时 → 兜底走**同一份案件维度条件**
  （``diagnosis.scope.build_case_scoped_condition``），**不是**「创建人维度」。

**为什么兜底必须是案件维度**（修复轮 1 · D-4 的结论）：底座的
``created_id`` 维度与**案件**维度**不同构** —— 对 ``data_scope=2``（本部门及以下）
的用户，兜底条件是「记录创建人在本部门」，而案件口径是
「案件创建人在本部门 OR 案件归属人是我」→ **前者不是后者的子集**
（反例：案件由 Z 创建、归属 U；U 写过记录；案件转交给 W → U 按案件口径看不见，
按创建人维度却看得见）。故兜底一律复用 ``build_case_scoped_condition``，
让「绕过 Service 也不会更宽」成为**真命题**（而不是只对 ``data_scope=1`` 成立）。

**为什么这件事值得抽基类**：Task 1 的事件 CRUD、Task 2 的轮次 CRUD 与沟通 CRUD
需要**同一份**兜底口径。抄三份 → 改一处忘另一处 = 越权漏洞。本基类让
「兜底 = 案件维度」这条不变量只写在**一个地方**。

⚠️ **诊断 / 反馈表的 CRUD 没有并入本基类**（它们口径**不同**，不是遗漏）：
``diagnosis/crud.py`` 的兜底是「底座条件 **AND** 案件可见」（fail closed，更严），
而本基类是「案件可见」（fail open 到案件维度，与 Task 1 的 D-4 结论一致）。
两者差一个「AND」→ 语义不同，并进来会**悄悄改掉**诊断表的可见性口径。
本轮只统一 case 包内三张表的口径；诊断 / 反馈的收敛留到专门一轮（需要各自补守护用例）。
"""

from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy import false
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_crud import CRUDBase
from app.core.base_schema import AuthSchema

from ..diagnosis.scope import build_case_scoped_condition

# 事件表只继承 ``UserMixin``（只追加语义，不继承 ``ModelMixin``），
# 故这里的模型类型变量**不加** ``ModelMixin`` 约束 ——
# 约束只在静态检查期生效，运行期无影响（与 ``CoachCaseEventCRUD`` 的既有说明一致）。
ModelType = TypeVar("ModelType")
CreateSchemaType = TypeVar("CreateSchemaType", bound=BaseModel)
UpdateSchemaType = TypeVar("UpdateSchemaType", bound=BaseModel)


class CaseDownstreamCRUD(CRUDBase[ModelType, CreateSchemaType, UpdateSchemaType]):
    """案件下游表的通用数据层 —— **可见性条件默认走案件维度**。

    参数:
    - model: 模型类（必须含 ``case_id`` 列 —— 可见性维度）。
    - auth: 认证信息模型。
    - db: 数据库会话。
    - scope_condition: 可见性条件；None 时退回**案件维度**条件
      （超管 / data_scope=全部 时该条件为 None，即「不受限」，与底座逐字一致）。
    """

    def __init__(
        self,
        model: type,
        auth: AuthSchema,
        db: AsyncSession,
        scope_condition: ColumnElement | None = None,
    ) -> None:
        """初始化案件下游表数据层。

        参数:
        - model (type): 模型类。
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时走案件维度兜底。
        """
        super().__init__(model=model, auth=auth, db=db)
        self.scope_condition = scope_condition

    async def _build_conditions(self, include_deleted: bool = False, **kwargs) -> list[ColumnElement]:
        """拼装查询条件：软删除过滤 + 案件维度可见性 + 查询条件。

        参数:
        - include_deleted (bool): 是否包含已删除记录。
        - **kwargs: 字段名=值 的查询条件（值支持 ``(操作符, 值)`` 元组）。

        返回:
        - list[ColumnElement]: WHERE 条件列表。
        """
        conditions: list[ColumnElement] = []

        if hasattr(self.model, "is_deleted") and not include_deleted:
            conditions.append(getattr(self.model, "is_deleted") == false())

        scope_condition = self.scope_condition
        if scope_condition is None:
            # 兜底：**与 Service 路径同一份条件**（案件维度）——
            # 不用「创建人维度」（D-4：对 data_scope=2 的用户它可能比案件口径更宽）。
            # 超管 / data_scope=全部 时该条件为 None（底座语义：不受限），与底座逐字一致。
            scope_condition = await build_case_scoped_condition(self.model, self.auth, self.db)
        if scope_condition is not None:
            conditions.append(scope_condition)

        for key, value in kwargs.items():
            if value is None or value == "":
                continue
            attr = getattr(self.model, key)
            if isinstance(value, tuple):
                conditions.extend(self._resolve_condition(attr, value))
            else:
                conditions.append(attr == value)
        return conditions
