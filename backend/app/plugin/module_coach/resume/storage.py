"""简历文件存储 —— 统一走底座存储适配器（G6）。

业务代码只认「远端相对路径」，不认磁盘路径：
- 本地协议：适配器把相对路径落到配置的根目录下；
- 对象存储（S3/OSS/COS/OBS）：只改配置即可切换，业务代码零改动。

上传链路（适配器的 upload 接口以「本地文件路径」为入参，故先落临时文件）：
``写临时文件 → 适配器上传 → 删除临时文件``。
临时目录来自 ``coach_settings.RESUME_TEMP_DIR``（配置外置，不写死路径）。
"""

import asyncio
from pathlib import Path

from app.core.logger import logger
from app.modules.task.storage.core.base import BaseStorageAdapter
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.utils.common_util import uuid4_str

from ..setting import coach_settings


def build_storage_adapter() -> BaseStorageAdapter:
    """按配置构造存储适配器实例。

    返回:
    - BaseStorageAdapter: 适配器实例（调用方负责 close）。
    """
    return StorageAdapterFactory.create(coach_settings.storage_adapter_config())


async def write_temp_file(content: bytes, suffix: str = "") -> Path:
    """把上传内容写入配置的临时目录。

    参数:
    - content (bytes): 文件内容。
    - suffix (str): 文件后缀（含点，如 ``.pdf``）。

    返回:
    - Path: 临时文件路径。
    """
    temp_dir = coach_settings.RESUME_TEMP_DIR
    await asyncio.to_thread(temp_dir.mkdir, parents=True, exist_ok=True)
    tmp_path = temp_dir / f"{uuid4_str()}{suffix}"
    await asyncio.to_thread(tmp_path.write_bytes, content)
    return tmp_path


async def remove_temp_file(path: Path) -> None:
    """删除临时文件（上传后必须清理）。

    参数:
    - path (Path): 临时文件路径。
    """
    try:
        await asyncio.to_thread(path.unlink, True)
    except OSError as exc:
        logger.warning(f"清理临时文件失败: {path} —— {exc!s}")


async def upload_local_file(local_path: Path, remote_path: str) -> str:
    """把本地临时文件上传到存储适配器。

    参数:
    - local_path (Path): 本地临时文件路径。
    - remote_path (str): 远端相对路径。

    返回:
    - str: 远端路径。
    """
    adapter = build_storage_adapter()
    try:
        return await adapter.upload(str(local_path), remote_path)
    finally:
        await adapter.close()


def suffix_of(file_name: str | None) -> str:
    """取受信任的文件后缀（白名单内才保留）。

    参数:
    - file_name (str | None): 原始文件名。

    返回:
    - str: 后缀（含点，如 ``.pdf``）；不在白名单内则返回空串。
    """
    suffix = (file_name or "").rsplit(".", 1)[-1].lower() if "." in (file_name or "") else ""
    return f".{suffix}" if suffix in {"pdf", "doc", "docx"} else ""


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
