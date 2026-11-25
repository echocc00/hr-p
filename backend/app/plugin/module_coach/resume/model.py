from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class CoachResumeModel(ModelMixin, UserMixin):
    """候选人简历文件及其解析出的文本。

    字段说明：
    - ``storage_path``：存储适配器中的相对路径（业务代码不感知本地磁盘还是对象存储）；
    - ``raw_text``：解析出的纯文本，解析失败时为空；
    - ``status``：解析状态（0待解析 1已解析 2解析失败）。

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
