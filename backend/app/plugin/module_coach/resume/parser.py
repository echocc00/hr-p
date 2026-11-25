"""简历纯文本抽取 —— 职责单一：把「文件字节流」变成「纯文本 + 失败原因」。

支持格式：
- PDF  → pypdf 逐页抽取；
- DOCX → python-docx 段落拼接；
- DOC  → 外部 antiword 工具（环境未安装时返回明确失败原因）。

本期不做扫描件 OCR：无文本层时返回「疑似扫描件」的明确失败原因，指向后续版本。
"""

import asyncio
import shutil
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

from app.core.logger import logger

MIME_PDF = "application/pdf"
MIME_DOC = "application/msword"
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# 允许上传的 MIME 类型
ALLOWED_MIME: frozenset[str] = frozenset({MIME_PDF, MIME_DOC, MIME_DOCX})

# 失败原因文案
SCANNED_ERROR = "未提取到文本，疑似扫描件，需 OCR（后续版本支持）"
DOC_TOOL_ERROR = "DOC 格式解析需要 antiword 工具，当前环境不可用，请另存为 PDF 或 DOCX 后重试"
PARSE_FAILED_ERROR = "文件解析失败"


def _extract_pdf(content: bytes) -> str:
    """抽取 PDF 文本。

    参数:
    - content (bytes): PDF 文件字节。

    返回:
    - str: 拼接后的文本（可能为空字符串 —— 扫描件无文本层）。
    """
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages).strip()


def _extract_docx(content: bytes) -> str:
    """抽取 DOCX 文本。

    参数:
    - content (bytes): DOCX 文件字节。

    返回:
    - str: 段落拼接后的文本。
    """
    import docx

    document = docx.Document(BytesIO(content))
    return "\n".join(paragraph.text for paragraph in document.paragraphs).strip()


def _extract_doc(content: bytes) -> str:
    """抽取 DOC 文本（依赖外部 antiword 工具）。

    参数:
    - content (bytes): DOC 文件字节。

    返回:
    - str: antiword 输出的文本。

    异常:
    - RuntimeError: 环境未安装 antiword 时抛出。
    """
    antiword = shutil.which("antiword")
    if not antiword:
        raise RuntimeError(DOC_TOOL_ERROR)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".doc", delete=False) as tmp_file:
            tmp_file.write(content)
            tmp_path = Path(tmp_file.name)
        result = subprocess.run(  # noqa: S603
            [antiword, str(tmp_path)],
            capture_output=True,
            timeout=60,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"antiword 解析失败（退出码 {result.returncode}）")
        return result.stdout.decode("utf-8", errors="replace").strip()
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _extract_by_mime(content: bytes, mime_type: str) -> str:
    """按 MIME 类型同步抽取文本。

    参数:
    - content (bytes): 文件字节。
    - mime_type (str): MIME 类型。

    返回:
    - str: 抽取到的文本（可能为空）。

    异常:
    - ValueError: MIME 类型不支持时抛出。
    """
    if mime_type == MIME_PDF:
        return _extract_pdf(content)
    if mime_type == MIME_DOCX:
        return _extract_docx(content)
    if mime_type == MIME_DOC:
        return _extract_doc(content)
    raise ValueError(f"不支持的文件格式：{mime_type}")


async def extract_text(content: bytes, mime_type: str) -> tuple[str | None, str | None]:
    """从简历文件字节流抽取纯文本。

    参数:
    - content (bytes): 文件字节。
    - mime_type (str): MIME 类型。

    返回:
    - tuple[str | None, str | None]: ``(text, error)``。
      抽取成功时 ``text`` 非空、``error`` 为 None；
      抽取失败时 ``text`` 为 None、``error`` 给出可读的失败原因。
    """
    try:
        text = await asyncio.to_thread(_extract_by_mime, content, mime_type)
    except Exception as exc:  # noqa: BLE001 - 解析失败属业务结果，转成可读原因
        logger.warning(f"简历文本抽取失败（{mime_type}）: {exc!s}")
        return None, f"{PARSE_FAILED_ERROR}：{exc!s}"[:500]

    if not text:
        return None, SCANNED_ERROR
    return text, None
