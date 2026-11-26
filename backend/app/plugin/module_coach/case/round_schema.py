"""沟通轮次的输入 / 输出模型。

**轮次状态常量**（唯一事实来源；调用方一律用常量，不写裸数字）：

============ ==========================================
值            含义
============ ==========================================
0            准备中（刚建轮次，还没开始聊）
1            沟通中
2            已复盘
3            已放弃
============ ==========================================

⚠️ 这套语义**不等于**底座常见的「1 生效 / 0 历史」——后者用于方法论版本等表，
本表是**轮次生命周期**，两者不可混用。
"""

from pydantic import BaseModel, ConfigDict, Field

from app.core.validator import DateTimeStr

# ── 轮次状态 ──────────────────────────────────────────────
ROUND_STATUS_PREPARING = 0
ROUND_STATUS_IN_PROGRESS = 1
ROUND_STATUS_REVIEWED = 2
ROUND_STATUS_ABANDONED = 3

ROUND_STATUS_TEXT: dict[int, str] = {
    ROUND_STATUS_PREPARING: "准备中",
    ROUND_STATUS_IN_PROGRESS: "沟通中",
    ROUND_STATUS_REVIEWED: "已复盘",
    ROUND_STATUS_ABANDONED: "已放弃",
}


class CaseRoundCreateSchema(BaseModel):
    """创建轮次模型（``round_no`` 由服务端按案件内递增分配，不接受客户端指定）。"""

    case_id: int = Field(..., ge=1, description="所属案件ID")
    goal: str | None = Field(default=None, description="本轮目标")


class CaseRoundInsertSchema(BaseModel):
    """落库用的轮次行模型（比输入模型多一个服务端分配的 ``round_no``）。

    **为什么要分开**：客户端**不许**指定 ``round_no``（它由服务端按案件内递增分配），
    而落库时又必须带上它 —— 一个模型兼顾两者，就等于把「客户端可指定轮次序号」
    这条后门留在 HTTP 契约里。
    """

    case_id: int = Field(..., ge=1, description="所属案件ID")
    round_no: int = Field(..., ge=1, description="轮次序号(案件内递增，服务端分配)")
    status: int = Field(default=0, ge=0, le=3, description="轮次状态(0准备中 1沟通中 2已复盘 3已放弃)")
    goal: str | None = Field(default=None, description="本轮目标")


class CaseRoundStatusUpdateSchema(BaseModel):
    """轮次状态流转模型。"""

    status: int = Field(
        ...,
        ge=0,
        le=3,
        description="轮次状态(0准备中 1沟通中 2已复盘 3已放弃)",
    )
    summary: str | None = Field(default=None, description="本轮小结")


class CaseRoundOutSchema(BaseModel):
    """轮次响应模型。

    **不继承底座 ``BaseSchema``**：轮次表是普通业务表（有软删除），但响应里
    只需要业务字段 + 创建时间；``uuid`` / ``updated_time`` / ``is_deleted``
    对猎头没有意义，故在此显式列出需要的字段。
    """

    model_config = ConfigDict(from_attributes=True)

    id: int | None = Field(default=None, description="主键ID")
    case_id: int = Field(default=0, description="所属案件ID")
    round_no: int = Field(default=0, description="轮次序号(案件内递增)")
    status: int = Field(default=0, description="轮次状态(0准备中 1沟通中 2已复盘 3已放弃)")
    goal: str | None = Field(default=None, description="本轮目标")
    started_at: DateTimeStr | None = Field(default=None, description="沟通开始时间")
    ended_at: DateTimeStr | None = Field(default=None, description="沟通结束时间")
    summary: str | None = Field(default=None, description="本轮小结")
    created_time: DateTimeStr | None = Field(default=None, description="创建时间")
