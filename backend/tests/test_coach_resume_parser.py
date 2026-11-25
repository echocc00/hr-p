"""coach 简历纯文本抽取单测（修复轮 1 · I-4）。

守护「已知业务失败文案原样透传」：
``DOC 格式解析需要 antiword 工具…`` 不能被通用包装改成
``文件解析失败：DOC 格式解析需要 antiword 工具…``（实现者报告承诺的是原样文案）。
"""

from __future__ import annotations

from app.plugin.module_coach.resume import parser
from app.plugin.module_coach.resume.parser import DOC_TOOL_ERROR, MIME_DOC, MIME_PDF, extract_text


async def test_doc_missing_antiword_error_is_not_double_wrapped(monkeypatch) -> None:
    """antiword 缺失时的失败文案原样透传（不被「文件解析失败：」二次包装）。

    参数:
    - monkeypatch (pytest.MonkeyPatch): 用于把 ``shutil.which`` 打成「找不到 antiword」。
    """
    monkeypatch.setattr(parser.shutil, "which", lambda _name: None)

    text, error = await extract_text(b"\xd0\xcf\x11\xe0fake-doc", MIME_DOC)

    assert text is None
    assert error is not None
    assert error.startswith("DOC 格式解析需要 antiword 工具"), f"实际文案: {error}"
    assert not error.startswith("文件解析失败："), f"实际文案: {error}"
    assert error == DOC_TOOL_ERROR


async def test_unknown_error_still_wrapped(monkeypatch) -> None:
    """非业务的意外异常仍走通用包装（保留前缀与具体原因，便于排障）。

    参数:
    - monkeypatch (pytest.MonkeyPatch): 用于替换内部抽取函数。
    """

    def _boom(_content: bytes, _mime_type: str) -> str:
        raise RuntimeError("磁盘炸了")

    monkeypatch.setattr(parser, "_extract_by_mime", _boom)

    text, error = await extract_text(b"%PDF-1.4", MIME_PDF)

    assert text is None
    assert error is not None
    assert error.startswith("文件解析失败："), f"实际文案: {error}"
    assert "磁盘炸了" in error
