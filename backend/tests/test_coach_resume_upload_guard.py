"""coach 简历上传前置校验单测（修复轮 1 · M-3 大小预检 / M-2 文件头校验）。

- **M-3**：大小上限必须在「读进内存之前」拦住 —— ``UploadFile.size`` 可用时直接拒绝，
  文件内容不进内存；``size`` 不可用（None）时退回「读后校验」。
- **M-2**：不能只信客户端上报的 content_type，要验文件头（magic bytes）。
"""

from __future__ import annotations

import io

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.core.exceptions import CustomException
from app.plugin.module_coach.resume.parser import MIME_DOC, MIME_DOCX, MIME_PDF
from app.plugin.module_coach.resume.service import (
    check_upload_size,
    ensure_signature_matches,
    ensure_size_within_limit,
)

MAX_SIZE = 20 * 1024 * 1024


def _upload(content: bytes, *, size: int | None = None, filename: str = "cv.pdf", content_type: str = MIME_PDF) -> UploadFile:
    """构造一个 UploadFile（size=None 模拟「大小不可用」）。

    参数:
    - content (bytes): 文件内容。
    - size (int | None): 上报的文件大小；None 表示不可用。
    - filename (str): 文件名。
    - content_type (str): MIME 类型。

    返回:
    - UploadFile: 上传文件对象。
    """
    return UploadFile(
        file=io.BytesIO(content),
        size=size,
        filename=filename,
        headers=Headers({"content-type": content_type}),
    )


def test_size_precheck_rejects_oversized_without_reading() -> None:
    """已知大小超限 → 直接拒绝，文件内容不进内存。"""
    file = _upload(b"%PDF-1.4\nsmall", size=30 * 1024 * 1024)

    with pytest.raises(CustomException, match="超过"):
        check_upload_size(file, max_size=MAX_SIZE)

    assert file.file.tell() == 0, "超限文件不应被读入内存"


def test_size_precheck_passes_when_size_unknown() -> None:
    """size 不可用（None）→ 预检放行，退回「读后校验」。"""
    file = _upload(b"%PDF-1.4\nsmall", size=None)

    check_upload_size(file, max_size=MAX_SIZE)  # 不抛异常


def test_size_precheck_accepts_within_limit() -> None:
    """未超限 → 放行。"""
    file = _upload(b"%PDF-1.4\nsmall", size=16)

    check_upload_size(file, max_size=MAX_SIZE)


def test_size_fallback_rejects_oversized_content() -> None:
    """读后兜底校验：内容超限 → 拒绝（size 不可用时的唯一防线）。"""
    with pytest.raises(CustomException, match="超过"):
        ensure_size_within_limit(30 * 1024 * 1024, max_size=MAX_SIZE)


def test_size_fallback_accepts_within_limit() -> None:
    """读后兜底校验：未超限 → 放行。"""
    ensure_size_within_limit(16, max_size=MAX_SIZE)


def test_signature_accepts_matching_magic_bytes() -> None:
    """文件头与声明类型一致 → 放行（PDF / DOCX / DOC）。"""
    ensure_signature_matches(b"%PDF-1.4\nminimal", MIME_PDF)
    ensure_signature_matches(b"PK\x03\x04rest-of-zip", MIME_DOCX)
    ensure_signature_matches(b"\xd0\xcf\x11\xe0rest-of-ole", MIME_DOC)


def test_signature_rejects_mismatched_magic_bytes() -> None:
    """伪装成 PDF 的任意文件 → 拒绝。"""
    with pytest.raises(CustomException, match="与声明的类型不符"):
        ensure_signature_matches(b"MZ\x90\x00", MIME_PDF)

    with pytest.raises(CustomException, match="与声明的类型不符"):
        ensure_signature_matches(b"%PDF-1.4", MIME_DOCX)
