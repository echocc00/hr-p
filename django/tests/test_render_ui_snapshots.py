# ruff: noqa: RUF001
from __future__ import annotations

import json

import pytest
from django.core.management import call_command

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.cases.models import Case
from hrp.firstcall.models import FirstCallNode
from hrp.leads.models import LeadMatchRun
from hrp.leads.models import LeadPost
from hrp.outreach.models import OutreachFact
from hrp.outreach.models import OutreachLookupCandidate
from hrp.outreach.models import OutreachSequence
from hrp.outreach.models import OutreachTarget
from hrp.signals.models import MarketSignal

pytestmark = pytest.mark.django_db

EXPECTED_NODE_COUNT = 5
EXPECTED_LOOKUP_CANDIDATES = 3


def test_render_ui_snapshots(tmp_path):  # noqa: PLR0915
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(
        username="snap", team=team, data_scope=DataScope.SELF
    )
    Case.objects.create(team=team, owner=user, code="C-SNAP", title="快照案件")
    lead = LeadPost.objects.create(
        team=team,
        owner=user,
        created_by=user,
        title="量化研究员（快照线索）",
        publisher="某匿名猎头",
        city="上海",
        education="硕士",
        description="负责期货、期权量化策略研究与交易模型开发，熟悉 Python。",
        source_url="https://example.com/liepin/snap-001",
        dedup_key="snap-lead-1",
        source_kind="paste",
    )
    outreach_target = OutreachTarget.objects.create(
        team=team,
        owner=user,
        created_by=user,
        name="林嘉",
        company="某新能源科技",
        position="算法负责人",
        email="lin.jia@example.com",
        linkedin_url="https://www.linkedin.com/in/linjia-demo",
        github_url="https://github.com/linjia-demo",
    )
    OutreachFact.objects.create(
        target=outreach_target,
        title="公开演讲：电池寿命预测模型",
        content="在峰会分享电池寿命预测模型，强调工程落地与线上验证。",
        source_url="https://example.com/news/linjia-talk",
        credibility="high",
        created_by=user,
    )
    MarketSignal.objects.create(
        team=team,
        owner=user,
        created_by=user,
        raw_material="合成脱敏快照信号：某期货公司总部拟新设 AI 应用团队。",
        judgment_at="2026-10-10",
        source_items=[
            {
                "id": "S1",
                "text": "合成脱敏快照信号：某期货公司总部拟新设 AI 应用团队。",
                "origin": "用户输入",
                "known_at": "2026-10-10",
            }
        ],
    )
    User.objects.create_superuser(
        username="snap_admin", team=team, data_scope=DataScope.ALL
    )

    out = tmp_path / "snaps"
    call_command(
        "render_ui_snapshots",
        out=str(out),
        static_base="http://127.0.0.1:9999",
        username="snap",
        with_chain=True,
        with_leads=True,
        with_outreach=True,
        with_signals=True,
        admin_username="snap_admin",
    )

    for page in [
        "login",
        "home",
        "case_list",
        "case_detail",
        "first_call",
        "interview",
        "rubric_list",
        "case_detail_expanded",
        "first_call_expanded",
        "leads",
        "lead_import",
        "lead_detail",
        "signal_list",
        "signal_new",
        "signal_detail",
        "guide_home",
        "guide_signal",
        "guide_lead",
        "guide_case",
        "guide_outreach",
        "guide_combined",
        "outreach_list",
        "outreach_new",
        "outreach_detail",
        "admin_login",
        "admin_index",
        "admin_case_list",
        "admin_case_change",
    ]:
        assert (out / f"{page}.html").exists()

    detail = (out / "case_detail.html").read_text(encoding="utf-8")
    assert 'data-node="resume_analysis"' in detail
    assert 'data-node="script"' in detail
    assert "data-final-result" in detail
    assert "http://127.0.0.1:9999/static/workbench/css/tokens.css" in detail
    assert 'href="/static/' not in detail
    assert FirstCallNode.objects.count() == EXPECTED_NODE_COUNT

    leads_html = (out / "leads.html").read_text(encoding="utf-8")
    assert "量化研究员（快照线索）" in leads_html
    lead_detail = (out / "lead_detail.html").read_text(encoding="utf-8")
    assert "data-match-form" in lead_detail
    signal_detail = (out / "signal_detail.html").read_text(encoding="utf-8")
    assert "data-run-form" in signal_detail
    assert 'data-run-status="generated_pending_review"' in signal_detail
    assert "data-run-adopt" in signal_detail
    assert MarketSignal.objects.get().runs.count() == 1
    assert "data-candidate" in lead_detail
    assert "data-candidate-confidence" in lead_detail
    assert "data-evidence-link" in lead_detail
    assert LeadMatchRun.objects.filter(lead=lead).count() == 1

    outreach_html = (out / "outreach_detail.html").read_text(encoding="utf-8")
    assert "data-fact-form" in outreach_html
    assert "data-generate-form" in outreach_html
    assert "data-touch" in outreach_html
    assert 'data-touch-round="1"' in outreach_html
    assert 'data-touch-round="4"' in outreach_html
    assert "data-touch-basis" in outreach_html
    assert "公开演讲：电池寿命预测模型" in outreach_html
    assert "data-outreach-lookup" in outreach_html
    assert "data-lookup-form" in outreach_html
    assert "data-lookup-candidate" in outreach_html
    assert "data-candidate-demo" in outreach_html
    assert "自动查找联系方式" in outreach_html
    assert OutreachSequence.objects.filter(target=outreach_target).count() == 1
    lookup_count = OutreachLookupCandidate.objects.filter(
        target=outreach_target
    ).count()
    assert lookup_count == EXPECTED_LOOKUP_CANDIDATES

    # 再次运行应保持幂等且不新增版本
    call_command(
        "render_ui_snapshots",
        out=str(tmp_path / "snaps2"),
        static_base="http://127.0.0.1:9999",
        username="snap",
        with_chain=True,
        with_leads=True,
        with_outreach=True,
        with_signals=True,
        admin_username="snap_admin",
    )
    assert FirstCallNode.objects.count() == EXPECTED_NODE_COUNT
    assert LeadMatchRun.objects.filter(lead=lead).count() == 1
    assert OutreachSequence.objects.filter(target=outreach_target).count() == 1
    assert (
        OutreachLookupCandidate.objects.filter(target=outreach_target).count()
        == lookup_count
    )
    assert MarketSignal.objects.get().runs.count() == 1

    login = (out / "login.html").read_text(encoding="utf-8")
    assert "http://127.0.0.1:9999/static/workbench/css/tokens.css" in login

    admin_index = (out / "admin_index.html").read_text(encoding="utf-8")
    assert "HRP 管理后台" in admin_index

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert {page["name"] for page in manifest["pages"]} == {
        "login",
        "home",
        "case_list",
        "case_detail",
        "first_call",
        "interview",
        "rubric_list",
        "case_detail_expanded",
        "first_call_expanded",
        "leads",
        "lead_import",
        "lead_detail",
        "signal_list",
        "signal_new",
        "signal_detail",
        "guide_home",
        "guide_signal",
        "guide_lead",
        "guide_case",
        "guide_outreach",
        "guide_combined",
        "outreach_list",
        "outreach_new",
        "outreach_detail",
        "admin_login",
        "admin_index",
        "admin_case_list",
        "admin_case_change",
    }
    assert manifest["admin_username"] == "snap_admin"
    assert manifest["lead_id"] == lead.pk
