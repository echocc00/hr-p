"""沟通记录的服务层 —— 一轮沟通的内容。

**职责**：

- ``create``：录入一条沟通记录，并写一条 ``communication.created`` 事件；
- ``list_by_case``：列出案件的沟通记录。

**数据权限（G8）**：沟通记录是**案件的下游数据**，可见性随案件走 ——
每一条查询都经 ``scoped_crud()`` 拿到带**案件维度**条件的 CRUD，
写操作前先过 ``ensure_case_visible`` 这道闸门。

**事件载荷**：只写 ``{"round_id": ...}`` —— 沟通原文**绝不进事件**。
这条约束由 ``case/event_service.py`` 的**载荷键白名单**强制（不是口头约定）：
``communication.created`` 只允许 ``round_id`` 一个键，多带一个键就报错。

**G10**：沟通原文只入库、只经接口读出，**不落到任何仓库文件**。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException

from ..diagnosis.scope import build_case_scoped_condition
from .communication_model import CoachCommunicationModel
from .communication_schema import CommunicationCreateSchema
from .event_service import EVENT_COMMUNICATION_CREATED, CaseEventService
from .round_model import CoachCaseRoundModel
from .round_service import CaseRoundService, CoachCaseRoundCRUD
from .scope import ensure_case_visible
from .scoped_crud import CaseDownstreamCRUD


def select_latest_round_communications(
    communications: list[CoachCommunicationModel],
) -> tuple[int | None, list[CoachCommunicationModel]]:
    """挑出「最新一轮」的沟通记录，并给出它归属的轮次 ID。

    **口径分工（两条，别再混成一条）**：

    - **聊天诊断 / 面试判定**问的是「**这一轮**聊得怎么样 / 过没过」→ 用本函数
      （``round_id`` **最大**的那一轮；给了 ``round_id`` 时由调用方直接取那一轮，
      不经过本函数）；
    - **沟通提纲**问的是「**下一轮**该聊什么」→ 用的是**本次那一轮的上一轮**
      （``round_service.select_previous_round_material``）—— 提纲**不再**走本函数。
      ⚠️ 两者**刻意不同**：拿「最新一轮」去装配提纲，会在第 2 轮已有沟通时拿
      **第 2 轮自己**当上一轮（自指）。

    一条沟通记录都没有 → ``(None, [])``（调用方自行处理空材料）。
    全是「未归轮次」的沟通（``round_id`` 为空）→ 视为全部材料，轮次 ID 返回 ``None``。

    参数:
    - communications (list[CoachCommunicationModel]): 案件的**全部**沟通记录。

    返回:
    - tuple[int | None, list[CoachCommunicationModel]]: (轮次 ID, 该轮沟通记录)。
    """
    if not communications:
        return None, []
    round_ids = [item.round_id for item in communications if item.round_id is not None]
    if not round_ids:
        return None, list(communications)
    latest = max(round_ids)
    return latest, [item for item in communications if item.round_id == latest]


async def resolve_round_communications(
    case_id: int,
    round_id: int | None,
    *,
    auth: AuthSchema,
    db: AsyncSession,
    action: str = "无法读取该轮沟通记录",
) -> tuple[int | None, list[CoachCommunicationModel]]:
    """解析「要处理的那一轮」及其沟通记录。

    **口径唯一**：聊天诊断（判这一轮聊得怎么样）、面试判定（判这一轮过没过）
    问的都是「哪一轮」—— 两处各算一次必然漂移
    （诊断判的是第 1 轮、判定读的是第 2 轮，结论就对不上了）。

    口径：给了 ``round_id`` → 那一轮（轮次必须存在、可见**且**属于该案件）；
    不给 → 该案件**最新一轮**（``round_id`` 最大那轮；全是未归轮的沟通时取全部、
    轮次 ID 返回 ``None``）。

    参数:
    - case_id (int): 案件 ID。
    - round_id (int | None): 轮次 ID；None 表示取最新一轮。
    - auth (AuthSchema): 认证上下文。
    - db (AsyncSession): 数据库会话。
    - action (str): 报错文案里的动作名。

    返回:
    - tuple[int | None, list[CoachCommunicationModel]]: (解析出的轮次 ID, 该轮沟通记录)。

    异常:
    - CustomException: 案件不存在或无权查看、轮次不存在或与案件不匹配时抛出（4xx）。
    """
    await ensure_case_visible(case_id=case_id, auth=auth, db=db, action=action)
    communications = await CommunicationService(auth, db).list_by_case(case_id=case_id)
    if round_id is not None:
        round_row = await CoachCaseRoundCRUD(auth, db).get(id=round_id)
        if not round_row:
            raise CustomException(msg="该沟通轮次不存在或无权操作")
        if round_row.case_id != case_id:
            raise CustomException(msg="沟通轮次与案件不匹配")
        return round_id, [item for item in communications if item.round_id == round_id]
    return select_latest_round_communications(communications)


class CoachCommunicationCRUD(CaseDownstreamCRUD[CoachCommunicationModel, CommunicationCreateSchema, dict]):
    """沟通记录数据层 —— 可见性随案件走（兜底口径见 ``case/scoped_crud.py``）。"""

    def __init__(
        self,
        auth: AuthSchema,
        db: AsyncSession,
        scope_condition: ColumnElement | None = None,
    ) -> None:
        """初始化沟通记录数据层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话。
        - scope_condition (ColumnElement | None): 可见性条件；None 时退回案件维度条件。
        """
        super().__init__(
            model=CoachCommunicationModel,
            auth=auth,
            db=db,
            scope_condition=scope_condition,
        )


class CommunicationService:
    """沟通记录服务层 —— 对外唯一入口。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化服务层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话（事务边界在 HTTP 层，CRUD 只 flush 不 commit）。
        """
        self.auth = auth
        self.db = db

    # ============================================================
    # 可见性入口（G8）
    # ============================================================

    async def scoped_crud(self) -> CoachCommunicationCRUD:
        """构造带可见性条件的沟通 CRUD（案件维度）。

        返回:
        - CoachCommunicationCRUD: 已带可见性条件的沟通 CRUD。
        """
        condition = await build_case_scoped_condition(CoachCommunicationModel, self.auth, self.db)
        return CoachCommunicationCRUD(self.auth, self.db, scope_condition=condition)

    # ============================================================
    # 写
    # ============================================================

    async def create(
        self,
        case_id: int,
        round_id: int | None = None,
        kind: int = 0,
        goal: str | None = None,
        discussed: str | None = None,
        concerns: str | None = None,
        outcome: str | None = None,
        next_action: str | None = None,
    ) -> CoachCommunicationModel:
        """录入一条沟通记录，并写一条 ``communication.created`` 事件。

        **写前两道闸门**：
        ① 案件可见（不许往别人的案子里塞东西）—— **本服务自己的闸门**，
           错误信息指名「无法录入沟通记录」，用例据此断言「拦下它的是哪一道闸门」；
        ② 轮次可见**且**属于该案件（轮次与案件不匹配 = 数据串味，直接拒）。

        **轮次兜底（没给 ``round_id`` → 归到该案件的最新一轮）**：
        不归轮次的沟通，候选人档案页就**看不到「哪一轮聊了什么」** —— 每轮下面
        都是空的，所有对话堆在页面最底部的「未归轮次的沟通」区，还分不清哪条属于
        哪一轮（实测缺陷：UI 的录入/上传/确认三条链路都不传轮次）。
        口径：**最新一轮 = ``round_no`` 最大的那一轮**；该案件**还没有轮次** →
        保持 ``None``（没轮次可归，不硬造一个）。
        显式传了 ``round_id`` → **照它的来**（兜底不得覆盖显式意图）。

        **顺序**：先校验、后写行 —— 闸门在任何 INSERT **之前**触发，
        越权请求**不会留下任何行**（用例按事务内计数断言这一点）。
        事件写入在行之后：事件语义是「沟通已录入」，必须晚于那一行存在。

        **两道闸门不是重复实现**：本服务这道守「写沟通行」，事件服务那道守「写事件」
        （Task 1 的契约：直接调 ``CaseEventService.record`` 也必须被拦）。本路径上
        本服务这道**先**触发 → 该路径的**唯一拦截点**可被用例指名（靠错误信息里的
        业务动作名区分；事件服务那道抛的是通用文案）。

        参数:
        - case_id (int): 所属案件 ID。
        - round_id (int | None): 所属轮次 ID；None → **兜底到最新一轮**。
        - kind (int): 来源（0 人工录入 / 1 AI 产出）。
        - goal (str | None): 沟通目标。
        - discussed (str | None): 沟通内容原文。
        - concerns (str | None): 候选人顾虑。
        - outcome (str | None): 沟通结论。
        - next_action (str | None): 下一步动作。

        返回:
        - CoachCommunicationModel: 新建的沟通记录。

        异常:
        - CustomException: 案件不存在或无权查看、轮次不存在或与案件不匹配时抛出（4xx）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法录入沟通记录",
        )
        if round_id is None:
            # 兜底：没指定轮次 → 归到该案件的最新一轮（没有轮次则保持 None）
            round_id = await self._latest_round_id(case_id=case_id)
        if round_id is not None:
            await self._ensure_round_in_case(round_id=round_id, case_id=case_id)

        obj = await CoachCommunicationCRUD(self.auth, self.db).create(
            data=CommunicationCreateSchema(
                case_id=case_id,
                round_id=round_id,
                kind=kind,
                goal=goal,
                discussed=discussed,
                concerns=concerns,
                outcome=outcome,
                next_action=next_action,
            )
        )

        # 留痕：时间轴上多一条 communication.created（载荷只有 round_id —— 原文不进事件）
        await CaseEventService(self.auth, self.db).record(
            case_id=case_id,
            event_type=EVENT_COMMUNICATION_CREATED,
            payload={"round_id": round_id},
        )
        # 轮次状态跟着事实走：该轮若还挂「准备中」→ 自动「沟通中」
        # （顾问自己录了 = 这一轮已经聊了；已复盘/已放弃/已结束的轮次不动）
        if round_id is not None:
            await CaseRoundService(self.auth, self.db).mark_started_if_preparing(round_id)
        return obj

    async def _latest_round_id(self, case_id: int) -> int | None:
        """取该案件的**最新一轮**（``round_no`` 最大那轮）的 ID；还没有轮次 → ``None``。

        **口径**：与「最新一轮」在别处的用法一致 —— ``round_no`` 最大的那一轮。
        只看**未软删**的轮次（软删的轮次不该再算「最新」）。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - int | None: 最新一轮的 ID；该案件还没有轮次时返回 ``None``。
        """
        row = (
            await self.db.execute(
                select(CoachCaseRoundModel.id)
                .where(CoachCaseRoundModel.case_id == case_id, CoachCaseRoundModel.is_deleted.is_(False))
                .order_by(CoachCaseRoundModel.round_no.desc(), CoachCaseRoundModel.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        return int(row) if row is not None else None

    async def _ensure_round_in_case(self, round_id: int, case_id: int) -> None:
        """校验轮次存在、可见，且属于该案件。

        参数:
        - round_id (int): 轮次 ID。
        - case_id (int): 案件 ID。

        异常:
        - CustomException: 轮次不存在 / 无权查看，或轮次与案件不匹配时抛出（4xx）。
        """
        round_row = await CoachCaseRoundCRUD(self.auth, self.db).get(id=round_id)
        if not round_row:
            raise CustomException(msg="该沟通轮次不存在或无权操作")
        if round_row.case_id != case_id:
            raise CustomException(msg="沟通轮次与案件不匹配")

    # ============================================================
    # 读
    # ============================================================

    async def list_by_case(self, case_id: int) -> list[CoachCommunicationModel]:
        """列出某个案件的沟通记录（按写入顺序）。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - list[CoachCommunicationModel]: 沟通记录列表。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法查看该案件的沟通记录",
        )
        objs = await (await self.scoped_crud()).get_list(
            search={"case_id": case_id},
            order_by=[{"id": "asc"}],
        )
        return list(objs)
