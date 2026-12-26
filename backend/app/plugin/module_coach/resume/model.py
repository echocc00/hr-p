from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import ModelMixin, UserMixin


class CoachResumeModel(ModelMixin, UserMixin):
    """候选人简历文件及其解析出的文本。

    字段说明：
    - ``storage_path``：存储适配器中的相对路径（业务代码不感知本地磁盘还是对象存储）；
    - ``raw_text``：解析出的纯文本，解析失败时为空；
    - ``status``：解析状态（0待解析 1已解析 2解析失败）；
    - ``structure_json``：**AI 结构化抽取结果**（原文 JSON），由 ``structure_status`` 标记其状态；
    - ``structure_status``：结构化抽取状态（0未抽取 1已抽取 2抽取失败）。

    **为什么抽取结果存简历上、不直接写档案**（用户决策② / N2）：
    抽取结果先落在「待确认」区，顾问显式「应用」才写档案、且**只填空位** ——
    AI 一手改客户信息出错时，主数据不会被污染。

    注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
    ``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
    """

    __tablename__: str = "coach_resume"
    __table_args__: dict[str, str] = {"comment": "候选人简历"}

    case_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="所属案件ID")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="原始文件名")
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False, comment="存储适配器中的相对路径")
    file_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="文件字节数")
    mime_type: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="MIME 类型")
    raw_text: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="解析出的纯文本")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="解析状态(0待解析 1已解析 2解析失败)")
    parse_error: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="解析失败原因")
    structure_json: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="结构化抽取结果原文(JSON)")
    structure_status: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, index=True, comment="结构化抽取状态(0未抽取 1已抽取 2抽取失败)"
    )
    structure_error: Mapped[str | None] = mapped_column(String(512), default=None, nullable=True, comment="结构化抽取失败原因")
