"""coach 简历上传与纯文本抽取 HTTP 接口集成测试。"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="需要真实 PostgreSQL：设置 RUN_INTEGRATION=1 且 TEST_DB_TYPE=postgres",
)


def _create_case(test_client, auth_headers, name: str) -> int:
    created = test_client.post("/coach/case/create", json={"name": name}, headers=auth_headers)
    assert created.status_code in (200, 201), created.text
    return int(created.json()["data"]["id"])


def test_resume_upload_and_text(test_client, auth_headers) -> None:
    case_id = _create_case(test_client, auth_headers, "李四")
    # 上传一个真实 PDF 字节
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("cv.pdf", b"%PDF-1.4\nminimal", "application/pdf")},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    rid = resp.json()["data"]["id"]
    assert resp.json()["data"]["status"] == 2  # 无文本层 → 解析失败但记录成功
    detail = test_client.get(f"/coach/resume/detail/{rid}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["parse_error"]  # 有明确失败原因


def test_resume_upload_rejects_empty_file(test_client, auth_headers) -> None:
    case_id = _create_case(test_client, auth_headers, "王五")
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code == 400
    assert "空" in resp.json()["msg"]


def test_resume_upload_rejects_unsupported_type(test_client, auth_headers) -> None:
    case_id = _create_case(test_client, auth_headers, "赵六")
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("x.exe", b"MZ\x90\x00", "application/octet-stream")},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code == 400
    assert "格式" in resp.json()["msg"] or "不支持" in resp.json()["msg"]


def test_resume_upload_rejects_fake_signature(test_client, auth_headers) -> None:
    """伪装成 PDF 的任意文件 → 拒绝（文件头与声明类型不符）。"""
    case_id = _create_case(test_client, auth_headers, "孙七")
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("fake.pdf", b"MZ\x90\x00not-a-pdf", "application/pdf")},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code == 400
    assert "与声明的类型不符" in resp.json()["msg"]


def test_resume_upload_rejects_oversized_file(test_client, auth_headers, monkeypatch) -> None:
    """超限文件 → 拒绝（读进内存之前就拦住）。"""
    from app.plugin.module_coach.setting import coach_settings

    monkeypatch.setattr(coach_settings, "RESUME_MAX_SIZE", 1024)
    case_id = _create_case(test_client, auth_headers, "周八")
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("big.pdf", b"%PDF-1.4\n" + b"x" * 4096, "application/pdf")},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code == 400
    assert "超过" in resp.json()["msg"]


def test_resume_upload_doc_error_message_passthrough(test_client, auth_headers, monkeypatch) -> None:
    """DOC 解析失败文案原样透传（不被「文件解析失败：」二次包装）。"""
    from app.plugin.module_coach.resume import parser

    monkeypatch.setattr(parser.shutil, "which", lambda _name: None)
    case_id = _create_case(test_client, auth_headers, "吴九")
    resp = test_client.post(
        "/coach/resume/upload",
        files={"file": ("cv.doc", b"\xd0\xcf\x11\xe0fake-ole-doc", "application/msword")},
        data={"case_id": str(case_id)},
        headers=auth_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    rid = resp.json()["data"]["id"]
    parse_error = resp.json()["data"]["parse_error"]
    assert parse_error.startswith("DOC 格式解析需要 antiword 工具"), parse_error
    assert not parse_error.startswith("文件解析失败："), parse_error

    detail = test_client.get(f"/coach/resume/detail/{rid}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["parse_error"].startswith("DOC 格式解析需要 antiword 工具")
