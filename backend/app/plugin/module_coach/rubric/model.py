"""方法论版本表 —— 记录「哪份方法论文件在哪个时间被谁发布、当前是否生效」。

设计要点：

- ``file_path`` 存**相对方法论根目录**的路径（如 ``resume/v1.yaml``），
  不存宿主机绝对路径（G1）：同一份资产在容器（``/app/rubric``）与本地（仓库根 ``rubric/``）
  的绝对路径不同，存相对路径才能两边指向同一份文件；
- ``checksum`` 存文件内容指纹（sha256 前 16 位）：方法论文件可能被直接改动，
  指纹用于识别「已发布版本的文件被偷改」；
- ``status``：1 = 当前生效，0 = 历史版本。同一场景下 ``status=1`` 的行**恰好一条**
  （由 Service 层在事务内保证，见 ``rubric/service.py`` 与 ``rubric/crud.py`` 的说明）。

注意：不建真实 FK 约束 —— 底座 ``base_model.py`` 注释说明匿名 FK 在 MySQL 下渲染为
``ibfk_1``，跨方言不可靠；这里用索引 + Service 层校验，与底座风格一致。
"""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.plugin.module_coach.common.core_adapter import JSONType, ModelMixin, UserMixin


class CoachRubricVersionModel(ModelMixin, UserMixin):
    """方法论版本。

    字段说明：
    - ``scene``：场景（resume / call），与 ``rubric/<scene>/`` 目录名一致；
    - ``version``：方法论版本号（同一场景内唯一）；
    - ``status``：1 生效 / 0 历史；
    - ``file_path``：方法论文件相对路径（相对 ``RUBRIC_DIR``）；
    - ``checksum``：文件内容指纹（sha256 前 16 位）；
    - ``manifest``：该版本编译出的**技能包清单**（含每维度真实 token 数与合计）——
      装载预算要按它算，故随发布记录一起落库；存量行为 NULL（未发布过清单的版本）。
    """

    __tablename__: str = "coach_rubric_version"
    __table_args__: dict[str, str] = {"comment": "方法论版本"}

    scene: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="场景(resume|call)")
    version: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="方法论版本号")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True, comment="状态(1生效 0历史)")
    file_path: Mapped[str] = mapped_column(String(512), nullable=False, comment="方法论文件相对路径(相对 RUBRIC_DIR)")
    checksum: Mapped[str] = mapped_column(String(64), nullable=False, comment="内容指纹(sha256前16位)")
    manifest: Mapped[dict[str, Any] | None] = mapped_column(
        JSONType,
        default=None,
        nullable=True,
        comment="技能包清单(含每维度真实token数)",
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="发布时间")
    published_by: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, index=True, comment="发布人ID")
