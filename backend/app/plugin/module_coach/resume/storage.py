"""简历文件存储 —— 走 coach 共享的存储基元（G6）。

业务代码只认「远端相对路径」，不认磁盘路径：
- 本地协议：适配器把相对路径落到配置的根目录下；
- 对象存储（S3/OSS/COS/OBS）：只改配置即可切换，业务代码零改动。

上传链路（适配器的 upload 接口以「本地文件路径」为入参，故先落临时文件）：
``写临时文件 → 适配器上传 → 删除临时文件``。
临时目录来自 ``coach_settings.RESUME_TEMP_DIR``（配置外置，不写死路径）。

本模块只保留**简历特有**的部分（远端路径怎么拼、后缀白名单），
通用基元在 ``coach/storage.py``。
"""

from pathlib import Path

from app.utils.common_util import uuid4_str

from ..setting import coach_settings
from ..storage import (
    build_storage_adapter,
    remove_temp_file,
    upload_local_file,
    write_temp_file,
)
from ..storage import suffix_of as _suffix_of

__all__ = [
    "build_remote_path",
    "build_storage_adapter",
    "remove_temp_file",
    "suffix_of",
    "upload_local_file",
    "write_temp_file",
]

# 简历允许的后缀白名单（客户端文件名不可信 —— 只有名单内的后缀会被保留）
ALLOWED_SUFFIXES: frozenset[str] = frozenset({"pdf", "doc", "docx"})


def suffix_of(file_name: str | None) -> str:
    """取受信任的文件后缀（白名单内才保留）。

    参数:
    - file_name (str | None): 原始文件名。

    返回:
    - str: 后缀（含点，如 ``.pdf``）；不在白名单内则返回空串。
    """
    return _suffix_of(file_name, ALLOWED_SUFFIXES)


def build_remote_path(case_id: int, file_name: str | None) -> str:
    """生成简历在存储适配器中的远端相对路径。

    参数:
    - case_id (int): 所属案件 ID。
    - file_name (str | None): 原始文件名（用于取后缀）。

    返回:
    - str: 远端相对路径（形如 ``resumes/12/<uuid>.pdf``）。
    """
    prefix = (coach_settings.RESUME_STORAGE_PATH_PREFIX or "").strip("/")
    parts = [part for part in (prefix, str(case_id), f"{uuid4_str()}{suffix_of(file_name)}") if part]
    return "/".join(parts)


async def write_resume_temp_file(content: bytes, suffix: str = "") -> Path:
    """把简历内容写入配置的临时目录。

    参数:
    - content (bytes): 文件内容。
    - suffix (str): 文件后缀（含点）。

    返回:
    - Path: 临时文件路径。
    """
    return await write_temp_file(content, suffix, temp_dir=coach_settings.RESUME_TEMP_DIR)
