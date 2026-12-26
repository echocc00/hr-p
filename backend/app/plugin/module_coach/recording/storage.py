"""聊天录音的文件存储 —— 走 coach 共享的存储基元（G6）。

与简历**同一套适配器**（同一份凭据、同一个存储根），只是远端前缀不同：
``resumes/...`` 与 ``recordings/...`` —— 换协议（S3/OSS/COS/OBS）时两者一起切。

上传链路同款：``写临时文件 → 适配器上传 → 删除临时文件``。
临时目录来自 ``coach_settings.RECORDING_TEMP_DIR``（配置外置，不写死路径）。
"""

from pathlib import Path

from app.plugin.module_coach.common.core_adapter import uuid4_str

from ..setting import coach_settings
from ..storage import remove_temp_file, upload_local_file, write_temp_file
from ..storage import suffix_of as _suffix_of

__all__ = [
    "build_remote_path",
    "remove_temp_file",
    "suffix_of",
    "upload_local_file",
    "write_recording_temp_file",
]

# 聊天录音允许的后缀白名单（客户端文件名不可信 —— 只有名单内的后缀会被保留）
ALLOWED_SUFFIXES: frozenset[str] = frozenset({"mp3", "m4a", "wav", "webm", "ogg", "flac"})


def suffix_of(file_name: str | None) -> str:
    """取受信任的文件后缀（白名单内才保留）。

    参数:
    - file_name (str | None): 原始文件名。

    返回:
    - str: 后缀（含点，如 ``.wav``）；不在白名单内则返回空串。
    """
    return _suffix_of(file_name, ALLOWED_SUFFIXES)


def build_remote_path(case_id: int, file_name: str | None) -> str:
    """生成录音在存储适配器中的远端相对路径。

    参数:
    - case_id (int): 所属案件 ID。
    - file_name (str | None): 原始文件名（用于取后缀）。

    返回:
    - str: 远端相对路径（形如 ``recordings/12/<uuid>.wav``）。
    """
    prefix = (coach_settings.RECORDING_STORAGE_PATH_PREFIX or "").strip("/")
    parts = [part for part in (prefix, str(case_id), f"{uuid4_str()}{suffix_of(file_name)}") if part]
    return "/".join(parts)


async def write_recording_temp_file(content: bytes, suffix: str = "") -> Path:
    """把录音内容写入配置的临时目录。

    参数:
    - content (bytes): 文件内容。
    - suffix (str): 文件后缀（含点）。

    返回:
    - Path: 临时文件路径。
    """
    return await write_temp_file(content, suffix, temp_dir=coach_settings.RECORDING_TEMP_DIR)
