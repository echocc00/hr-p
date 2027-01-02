# ruff: noqa: RUF002, RUF003
"""工作台「使用指南」视图：登录可见、导航入口、架构图、图文内容与静态截图。"""

from __future__ import annotations

from http import HTTPStatus
from pathlib import Path

import pytest

from hrp.accounts.models import User

pytestmark = pytest.mark.django_db

GUIDE_URLS = [
    "/guide/",
    "/guide/signal/",
    "/guide/lead/",
    "/guide/case/",
    "/guide/outreach/",
    "/guide/combined/",
]

GUIDE_IMAGES = [
    "home.png",
    "signal_list.png",
    "signal_new.png",
    "signal_detail.png",
    "leads.png",
    "lead_import.png",
    "lead_detail.png",
    "outreach_list.png",
    "outreach_new.png",
    "outreach_detail.png",
    "case_detail.png",
    "first_call.png",
]


@pytest.fixture
def user():
    return User.objects.create_user(username="guide_user")


def test_guide_pages_require_login(client):
    for url in GUIDE_URLS:
        response = client.get(url)
        assert response.status_code == HTTPStatus.FOUND, url
        assert "/login/" in response["Location"], url


def test_guide_images_exist_in_static():
    static_dir = (
        Path(__file__).resolve().parents[1] / "hrp" / "static" / "workbench" / "guide"
    )
    missing = [name for name in GUIDE_IMAGES if not (static_dir / name).exists()]
    assert missing == []


def test_sidebar_has_guide_entry(client, user):
    client.force_login(user)
    body = client.get("/").content.decode()
    assert 'href="/guide/"' in body
    assert "使用指南" in body


def test_guide_home_has_scenario_architecture_diagram(client, user):
    client.force_login(user)
    response = client.get("/guide/")
    assert response.status_code == HTTPStatus.OK
    body = response.content.decode()
    assert "使用指南" in body
    assert "data-guide-diagram" in body
    assert "功能与场景架构图" in body
    assert "场景 A" in body
    assert "场景 B" in body
    assert "场景 C" in body
    for label in ("信号", "线索", "案件与首轮沟通", "触达", "相互补喂"):
        assert label in body
    for url in GUIDE_URLS:
        assert f'href="{url}"' in body
    # 不是技术栈架构图：不出现技术栈词条标题
    assert "技术栈" not in body


def test_guide_signal_page_content_and_images(client, user):
    client.force_login(user)
    body = client.get("/guide/signal/").content.decode()
    assert "信号是做什么的" in body
    assert "开始判断" in body
    assert "采纳判断" in body
    assert "转为线索" in body
    assert "judgment_context" in body
    assert "workbench/guide/signal_list.png" in body
    assert "workbench/guide/signal_new.png" in body
    assert "workbench/guide/signal_detail.png" in body


def test_guide_lead_page_content_and_images(client, user):
    client.force_login(user)
    body = client.get("/guide/lead/").content.decode()
    assert "线索是做什么的" in body
    assert "开始 AI 比对" in body
    assert "转为案件" in body
    assert "前置信号判断摘要" in body
    assert "workbench/guide/leads.png" in body
    assert "workbench/guide/lead_import.png" in body
    assert "workbench/guide/lead_detail.png" in body


def test_guide_case_page_content_and_images(client, user):
    client.force_login(user)
    body = client.get("/guide/case/").content.decode()
    for node in ("简历分析", "网搜事实", "动力 / 阻力分析", "沟通要点", "结构化话术"):
        assert node in body
    assert "workbench/guide/case_detail.png" in body
    assert "workbench/guide/first_call.png" in body


def test_guide_outreach_page_content_and_images(client, user):
    client.force_login(user)
    body = client.get("/guide/outreach/").content.decode()
    assert "触达是做什么的" in body
    assert "生成多轮触达序列" in body
    assert "拿到电话" in body
    assert "第 1 轮" in body
    assert "第 4 轮" in body
    assert "workbench/guide/outreach_list.png" in body
    assert "workbench/guide/outreach_new.png" in body
    assert "workbench/guide/outreach_detail.png" in body


def test_guide_combined_page_content(client, user):
    client.force_login(user)
    body = client.get("/guide/combined/").content.decode()
    assert "方向 A" in body
    assert "方向 B" in body
    assert "客户背景" in body
    assert "judgment_context" in body
    assert "来源链接" in body
    assert "不构成准确率" in body
