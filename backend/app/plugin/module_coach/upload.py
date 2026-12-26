"""上传材料的前置校验基元 —— 简历与聊天录音共用。

**为什么单独成模块**：大小与空文件的校验规则对两类材料完全一样，
抄两份 → 改一处忘另一处 = 有一类材料少了道闸门。本模块是**唯一一份**实现。

**两道闸门**：
① 读进内存**之前**按 ``UploadFile.size`` 预检（超限直接拒，不占内存）；
② 读完之后按实际字节数兜底（``size`` 不可用时以这道为准）。
"""

from fastapi import UploadFile

from app.plugin.module_coach.common.core_adapter import CustomException


def size_error(max_size: int) -> str:
    """生成大小超限的报错文案。

    参数:
    - max_size (int): 上限字节数。

    返回:
    - str: 报错文案（如「上传失败，文件超过 20MB 限制」）。
    """
    if max_size >= 1024 * 1024:
        limit = f"{max_size / (1024 * 1024):g}MB"
    else:
        limit = f"{max_size}B"
    return f"上传失败，文件超过 {limit} 限制"


def check_upload_size(file: UploadFile, max_size: int) -> None:
    """上传前大小预检 —— 在读进内存之前拦住超限文件。

    ``UploadFile.size`` 由 multipart 的 content-length 推断（Starlette），
    不可用时为 None；此时预检放行，由 ``ensure_size_within_limit`` 在读完后兜底。

    参数:
    - file (UploadFile): 上传的文件。
    - max_size (int): 上限字节数。

    异常:
    - CustomException: 文件超限时抛出（此时文件内容尚未读入内存）。
    """
    size = getattr(file, "size", None)
    if size is not None and size > max_size:
        raise CustomException(msg=size_error(max_size))


def ensure_size_within_limit(actual_size: int, max_size: int) -> None:
    """读入内容后的兜底大小校验。

    参数:
    - actual_size (int): 实际字节数。
    - max_size (int): 上限字节数。

    异常:
    - CustomException: 内容超限时抛出。
    """
    if actual_size > max_size:
        raise CustomException(msg=size_error(max_size))
