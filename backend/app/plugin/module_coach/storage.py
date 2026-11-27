"""coach 模块的文件存储基元 —— 简历与聊天录音走**同一条**链路（G6）。

统一链路：``写临时文件 → 适配器上传 → 删临时文件``。

业务代码只认「远端相对路径」，不认磁盘路径：
- 本地协议：适配器把相对路径落到配置的根目录下；
- 对象存储（S3/OSS/COS/OBS）：只改配置即可切换，业务代码零改动。

**为什么单独成模块**：简历（PDF/DOC/DOCX）与聊天录音（mp3/m4a/wav）是两类材料，
但「落存储」这件事完全一样 —— 抄两份 → 改一处忘另一处 = 有个材料类型存到了
别的协议下。本模块是**唯一一份**实现，``resume/storage.py`` 与
``recording/storage.py`` 各自只提供「远端路径怎么拼」这层业务差异。

临时目录来自配置（``RESUME_TEMP_DIR`` / ``RECORDING_TEMP_DIR``）——
不写死宿主机绝对路径（G1），配置全外置（G3）。
"""

import asyncio
from pathlib import Path

from app.core.logger import logger
from app.modules.task.storage.core.base import BaseStorageAdapter
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.utils.common_util import uuid4_str

from .setting import coach_settings


def build_storage_adapter() -> BaseStorageAdapter:
    """按配置构造存储适配器实例。

    返回:
    - BaseStorageAdapter: 适配器实例（调用方负责 close）。
    """
    return StorageAdapterFactory.create(coach_settings.storage_adapter_config())


async def write_temp_file(content: bytes, suffix: str = "", *, temp_dir: Path) -> Path:
    """把上传内容写入配置的临时目录。

    **写失败不留孤儿**：``write_bytes`` 中途抛错（磁盘满等）会留下一个
    半个的临时文件 → 这里显式删掉。

    参数:
    - content (bytes): 文件内容。
    - suffix (str): 文件后缀（含点，如 ``.pdf``）。
    - temp_dir (Path): 临时目录（来自配置，不写死路径）。

    返回:
    - Path: 临时文件路径。
    """
    await asyncio.to_thread(temp_dir.mkdir, parents=True, exist_ok=True)
    tmp_path = temp_dir / f"{uuid4_str()}{suffix}"
    try:
        await asyncio.to_thread(tmp_path.write_bytes, content)
    except OSError:
        await remove_temp_file(tmp_path)
        raise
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


def suffix_of(file_name: str | None, allowed_suffixes: frozenset[str]) -> str:
    """取受信任的文件后缀（白名单内才保留）。

    **为什么要白名单**：客户端上传的文件名是**不可信输入** ——
    直接取后缀等于让客户端决定服务端用什么扩展名存文件。
    不在白名单内的后缀一律丢弃（存成无扩展名），后缀只用于「识别与展示」。

    参数:
    - file_name (str | None): 原始文件名。
    - allowed_suffixes (frozenset[str]): 允许的后缀集合（不含点，小写）。

    返回:
    - str: 后缀（含点，如 ``.pdf``）；不在白名单内则返回空串。
    """
    name = file_name or ""
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return f".{suffix}" if suffix in allowed_suffixes else ""
