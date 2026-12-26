"""聊天记录材料（录音 / 文字）的领域模型。

字段说明：
- ``storage_path``：存储适配器中的相对路径（业务代码不感知本地磁盘还是对象存储）；
- ``transcript``：转写全文（文字材料就是它本身）；
- ``speakers_json``：分说话人结果（原文 JSON）；
- ``extracted_json``：AI 抽取出的**沟通记录草稿**（原文 JSON）；
- ``status``：处理状态（0待处理 1已转写 2已抽取 3失败）；
- ``confirmed_communication_id``：顾问确认后落下的沟通记录 ID（**幂等确认**的依据）。

**为什么 AI 的抽取结果不直接进 ``coach_communication``**（用户决策② / N2 的同一条原则）：
AI 抽错会污染沟通事实 —— 而沟通事实是后续诊断、推进、复盘的依据。
草稿先落在本表，顾问在档案页看过、点「确认」才落沟通记录。

**失败不丢材料**：转写或抽取失败 → ``status=3`` + ``error`` 记原因，
录音本身仍在库里（顾问可**重新上传**同一段录音，也可自己读原文补录沟通记录 ——
本表**没有重试端点**，别把注释写成有）。

注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
"""

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachRecordingModel(ModelMixin, UserMixin):
    """聊天记录材料（录音 / 文字）及其转写与抽取结果。"""

    __tablename__: str = "coach_recording"
    __table_args__: dict[str, str] = {"comment": "聊天记录材料(录音/文字)"}

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID")
    round_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="所属轮次ID(可空)")
    kind: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="材料类型(0文字 1语音)")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原始文件名")
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False, comment="存储适配器中的相对路径")
    file_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="文件字节数")
    mime_type: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="MIME 类型")
    duration_seconds: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="语音时长(秒)")
    transcript: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="转写全文")
    speakers_json: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="分说话人结果(JSON)")
    extracted_json: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="抽取出的沟通草稿(JSON)")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="处理状态(0待处理 1已转写 2已抽取 3失败)")
    error: Mapped[str | None] = mapped_column(String(512), default=None, nullable=True, comment="失败原因")
    confirmed_communication_id: Mapped[int | None] = mapped_column(
        Integer, default=None, nullable=True, comment="确认后落下的沟通记录ID(幂等确认)"
    )
