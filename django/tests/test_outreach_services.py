# ruff: noqa: RUF001, RUF003, PLR2004
from __future__ import annotations

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.integrations.llm import FakeLLMClient
from hrp.integrations.llm import LLMError
from hrp.outreach import services
from hrp.outreach.errors import OutreachError
from hrp.outreach.models import OutreachEvent
from hrp.outreach.models import OutreachFact
from hrp.outreach.models import OutreachSequence
from hrp.outreach.models import OutreachTarget
from hrp.outreach.models import OutreachTouch

pytestmark = pytest.mark.django_db


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east")
    team_b = Team.objects.create(name="华北一组", code="north")
    user = User.objects.create_user(
        username="consultant", team=team_a, data_scope=DataScope.SELF
    )
    other = User.objects.create_user(
        username="other", team=team_b, data_scope=DataScope.SELF
    )
    lead_user = User.objects.create_user(
        username="lead", team=team_a, data_scope=DataScope.TEAM
    )
    return {
        "team_a": team_a,
        "team_b": team_b,
        "user": user,
        "other": other,
        "lead": lead_user,
    }


def _make_target(org, **overrides) -> OutreachTarget:
    fields = {
        "user": org["user"],
        "name": "林嘉",
        "company": "某新能源科技",
        "position": "算法负责人",
        "email": "lin.jia@example.com",
        "linkedin_url": "https://www.linkedin.com/in/linjia-demo",
        "github_url": "https://github.com/linjia-demo",
    }
    fields.update(overrides)
    return services.create_target(**fields)


def _add_fact(target, user, **overrides) -> OutreachFact:
    fields = {
        "target": target,
        "user": user,
        "title": "公开演讲：电池寿命预测模型",
        "content": "在 2026 新能源汽车算法峰会分享电池寿命预测模型，强调工程落地。",
        "source_url": "https://example.com/news/linjia-talk",
        "credibility": "high",
    }
    fields.update(overrides)
    return services.add_fact(**fields)


def _generated(org, target=None):
    target = target or _make_target(org)
    sequence = services.generate_sequence(
        target=target, user=org["user"], llm=FakeLLMClient()
    )
    return target, sequence


def _confirmed(org, target=None):
    target, sequence = _generated(org, target)
    services.confirm_sequence(target=target, sequence_id=sequence.pk, user=org["user"])
    target.refresh_from_db()
    sequence.refresh_from_db()
    return target, sequence


# ── 目标与事实 ──────────────────────────────────────────────────────────────


def test_create_target_validation(org):
    with pytest.raises(OutreachError) as exc_info:
        services.create_target(user=org["user"], name="   ")
    assert exc_info.value.status == 400
    assert "姓名" in exc_info.value.message

    with pytest.raises(OutreachError) as exc_info:
        services.create_target(user=org["user"], name="林嘉", email="not-an-email")
    assert "邮箱" in exc_info.value.message

    with pytest.raises(OutreachError) as exc_info:
        services.create_target(
            user=org["user"], name="林嘉", linkedin_url="linkedin.com/in/x"
        )
    assert "http://" in exc_info.value.message

    with pytest.raises(OutreachError) as exc_info:
        services.create_target(user=org["user"], name="林" * 101)
    assert "100" in exc_info.value.message

    target = services.create_target(
        user=org["user"],
        name="  林嘉  ",
        company=" 某新能源科技 ",
        email=" lin.jia@example.com ",
    )
    target.refresh_from_db()
    assert target.name == "林嘉"
    assert target.company == "某新能源科技"
    assert target.email == "lin.jia@example.com"
    assert target.status == OutreachTarget.Status.NEW
    assert target.owner == org["user"]
    assert target.team == org["team_a"]
    assert AuditLog.objects.filter(action="outreach_target_create").count() == 1


def test_add_and_delete_fact(org):
    target = _make_target(org)
    with pytest.raises(OutreachError) as exc_info:
        services.add_fact(target=target, user=org["user"], title="", content="内容")
    assert "事实标题" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.add_fact(target=target, user=org["user"], title="标题", content="  ")
    assert "事实内容" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.add_fact(
            target=target,
            user=org["user"],
            title="标题",
            content="内容",
            credibility="unknown",
        )
    assert "可信度" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.add_fact(
            target=target,
            user=org["user"],
            title="标题",
            content="内容",
            source_url="ftp://example.com/a",
        )
    assert "http://" in exc_info.value.message

    fact = services.add_fact(
        target=target,
        user=org["user"],
        title="公开演讲",
        content="分享了电池寿命预测模型。",
        source_url="https://example.com/news/1",
        credibility="高",
    )
    fact.refresh_from_db()
    assert fact.credibility == OutreachFact.Credibility.HIGH
    assert fact.created_by == org["user"]
    assert AuditLog.objects.filter(action="outreach_fact_add").count() == 1

    other_target = _make_target(org, name="另一位目标")
    with pytest.raises(OutreachError) as exc_info:
        services.delete_fact(target=other_target, fact_id=fact.pk, user=org["user"])
    assert exc_info.value.status == 404
    assert "事实素材不存在" in exc_info.value.message

    services.delete_fact(target=target, fact_id=fact.pk, user=org["user"])
    assert not OutreachFact.objects.filter(pk=fact.pk).exists()
    assert AuditLog.objects.filter(action="outreach_fact_delete").count() == 1


# ── 生成序列与版本化 ────────────────────────────────────────────────────────


def test_generate_without_facts_yields_four_rounds_with_empty_basis(org):
    _target, sequence = _generated(org)
    sequence.refresh_from_db()
    assert sequence.status == OutreachSequence.Status.DRAFT
    assert sequence.version == 1
    assert sequence.input_snapshot["node"] == "outreach_sequence"
    assert sequence.input_snapshot["valid_fact_ids"] == []

    touches = list(sequence.touches.order_by("round_no"))
    assert [t.round_no for t in touches] == [1, 2, 3, 4]
    assert [t.day_offset for t in touches] == [1, 3, 5, 7]
    assert [t.channel for t in touches] == [
        OutreachTouch.Channel.EMAIL,
        OutreachTouch.Channel.LINKEDIN,
        OutreachTouch.Channel.EMAIL,
        OutreachTouch.Channel.EMAIL,
    ]
    for touch in touches:
        assert touch.status == OutreachTouch.Status.PENDING
        assert touch.basis == []
        assert touch.is_generic is True
        assert touch.body
        assert touch.cta
        assert touch.angle
    assert touches[0].subject
    assert touches[1].subject == ""
    assert touches[1].subject_alt == ""
    # 模型越权状态字段被忽略
    assert sequence.status == OutreachSequence.Status.DRAFT
    assert AuditLog.objects.filter(action="outreach_sequence_generate").count() == 1


def test_round_two_channel_fallback(org):
    github_target = _make_target(
        org, name="GitHub 目标", linkedin_url="", github_url="https://github.com/x"
    )
    _target, sequence = _generated(org, github_target)
    round2 = sequence.touches.get(round_no=2)
    assert round2.channel == OutreachTouch.Channel.GITHUB
    assert round2.subject == ""

    plain_target = _make_target(org, name="无社交目标", linkedin_url="", github_url="")
    _target, sequence = _generated(org, plain_target)
    round2 = sequence.touches.get(round_no=2)
    assert round2.channel == OutreachTouch.Channel.EMAIL
    assert round2.subject
    assert round2.subject_alt


def test_generate_with_facts_derives_basis_from_server_whitelist(org):
    target = _make_target(org)
    fact = _add_fact(target, org["user"])
    _target, sequence = _generated(org, target)
    round1 = sequence.touches.get(round_no=1)
    round2 = sequence.touches.get(round_no=2)
    expected_basis = {
        "fact_id": f"F{fact.pk}",
        "title": fact.title,
        "excerpt": fact.content[:160],
        "url": fact.source_url,
        "credibility": "high",
    }
    assert round1.basis == [expected_basis]
    # 模型在第 2 轮故意给了白名单外 F999：应被丢弃，仅剩白名单事实
    assert round2.basis == [expected_basis]
    for touch in sequence.touches.all():
        for item in touch.basis:
            assert "F999" not in item["fact_id"]


def test_fake_llm_outreach_body_has_no_double_period(org):
    cases = [
        ("默认事实", "在峰会分享电池寿命预测模型，强调工程落地。"),
        ("截断边界事实", "甲" * 79 + "。后续内容"),
        ("感叹号事实", "在峰会分享电池寿命预测模型！"),
    ]
    for name, content in cases:
        target = _make_target(org, name=name)
        _add_fact(target, org["user"], content=content)
        _target, sequence = _generated(org, target)
        for touch in sequence.touches.all():
            assert "。。" not in touch.body
            assert "！。" not in touch.body


def test_generate_versioning_supersedes_previous(org):
    target, first = _generated(org)
    second = services.generate_sequence(
        target=target, user=org["user"], llm=FakeLLMClient()
    )
    first.refresh_from_db()
    assert first.status == OutreachSequence.Status.SUPERSEDED
    assert second.version == 2
    assert second.status == OutreachSequence.Status.DRAFT
    assert OutreachTouch.objects.filter(sequence=second).count() == 4
    assert OutreachTouch.objects.filter(sequence=first).count() == 4
    assert OutreachTouch.objects.filter(sequence=first, status="skipped").count() == 4
    assert OutreachTouch.objects.filter(sequence=second, status="pending").count() == 4


def test_generate_failures_leave_no_rows(org):
    target = _make_target(org)

    class FailingLLM:
        name = "failing"

        def chat_json(self, system, user):
            msg = "模型网关连接失败或超时，请稍后重试"
            raise LLMError(msg)

    with pytest.raises(OutreachError) as exc_info:
        services.generate_sequence(target=target, user=org["user"], llm=FailingLLM())
    assert exc_info.value.status == 502
    assert "模型网关" in exc_info.value.message
    assert OutreachSequence.objects.count() == 0
    assert OutreachTouch.objects.count() == 0

    class BadStructureLLM:
        name = "bad"

        def chat_json(self, system, user):
            return {"touches": [{"round_no": 1}]}

    with pytest.raises(OutreachError) as exc_info:
        services.generate_sequence(
            target=target, user=org["user"], llm=BadStructureLLM()
        )
    assert exc_info.value.status == 502
    assert OutreachSequence.objects.count() == 0
    assert OutreachTouch.objects.count() == 0


# ── 编辑 ────────────────────────────────────────────────────────────────────


def test_edit_touch_draft_persists_and_validates(org):
    target, sequence = _generated(org)
    touch = sequence.touches.get(round_no=1)
    updated = services.edit_touch(
        target=target,
        touch_id=touch.pk,
        user=org["user"],
        angle="新角度",
        subject="新标题",
        subject_alt="备选标题",
        body="新正文内容",
        cta="新 CTA",
    )
    updated.refresh_from_db()
    assert updated.angle == "新角度"
    assert updated.subject == "新标题"
    assert updated.subject_alt == "备选标题"
    assert updated.body == "新正文内容"
    assert updated.cta == "新 CTA"
    assert AuditLog.objects.filter(action="outreach_touch_edit").count() == 1

    social = sequence.touches.get(round_no=2)
    services.edit_touch(
        target=target,
        touch_id=social.pk,
        user=org["user"],
        angle="社交角度",
        subject="不应保留",
        subject_alt="不应保留",
        body="社交正文",
        cta="回复我",
    )
    social.refresh_from_db()
    assert social.subject == ""
    assert social.subject_alt == ""

    with pytest.raises(OutreachError) as exc_info:
        services.edit_touch(
            target=target,
            touch_id=touch.pk,
            user=org["user"],
            angle="角度",
            subject="",
            body="正文",
            cta="CTA",
        )
    assert "标题" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.edit_touch(
            target=target,
            touch_id=touch.pk,
            user=org["user"],
            angle="角度",
            subject="标题",
            body=" ",
            cta="CTA",
        )
    assert "正文" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.edit_touch(
            target=target,
            touch_id=touch.pk,
            user=org["user"],
            angle="角度",
            subject="标" * 201,
            body="正文",
            cta="CTA",
        )
    assert "200" in exc_info.value.message

    other_target = _make_target(org, name="另一位目标")
    with pytest.raises(OutreachError) as exc_info:
        services.edit_touch(
            target=other_target,
            touch_id=touch.pk,
            user=org["user"],
            angle="角度",
            subject="标题",
            body="正文",
            cta="CTA",
        )
    assert exc_info.value.status == 404


def test_edit_touch_rejects_confirmed_sequence(org):
    target, sequence = _confirmed(org)
    touch = sequence.touches.get(round_no=1)
    with pytest.raises(OutreachError) as exc_info:
        services.edit_touch(
            target=target,
            touch_id=touch.pk,
            user=org["user"],
            angle="角度",
            subject="标题",
            body="正文",
            cta="CTA",
        )
    assert "草稿" in exc_info.value.message


# ── 确认与发送 ──────────────────────────────────────────────────────────────


def test_confirm_sequence_requires_latest_draft(org):
    target, first = _generated(org)
    state = services.confirm_sequence(
        target=target, sequence_id=first.pk, user=org["user"]
    )
    target.refresh_from_db()
    state.refresh_from_db()
    assert state.status == OutreachSequence.Status.CONFIRMED
    assert state.confirmed_by == org["user"]
    assert state.confirmed_at is not None
    assert target.status == OutreachTarget.Status.ACTIVE

    with pytest.raises(OutreachError) as exc_info:
        services.confirm_sequence(target=target, sequence_id=first.pk, user=org["user"])
    assert "最新草稿序列" in exc_info.value.message

    second = services.generate_sequence(
        target=target, user=org["user"], llm=FakeLLMClient()
    )
    first.refresh_from_db()
    assert first.status == OutreachSequence.Status.SUPERSEDED
    with pytest.raises(OutreachError) as exc_info:
        services.confirm_sequence(target=target, sequence_id=first.pk, user=org["user"])
    assert "最新草稿序列" in exc_info.value.message
    services.confirm_sequence(target=target, sequence_id=second.pk, user=org["user"])

    with pytest.raises(OutreachError) as exc_info:
        services.confirm_sequence(target=target, sequence_id=999999, user=org["user"])
    assert exc_info.value.status == 404


def test_mark_touch_sent_state_machine(org):
    target, sequence = _generated(org)
    touch1 = sequence.touches.get(round_no=1)
    with pytest.raises(OutreachError) as exc_info:
        services.mark_touch_sent(target=target, touch_id=touch1.pk, user=org["user"])
    assert "请先确认序列" in exc_info.value.message
    assert OutreachEvent.objects.count() == 0

    services.confirm_sequence(target=target, sequence_id=sequence.pk, user=org["user"])
    target.refresh_from_db()
    sent = services.mark_touch_sent(target=target, touch_id=touch1.pk, user=org["user"])
    sent.refresh_from_db()
    assert sent.status == OutreachTouch.Status.SENT
    assert sent.sent_via == "manual"
    assert sent.sent_by == org["user"]
    assert sent.sent_at is not None
    events = OutreachEvent.objects.filter(target=target, kind="sent")
    assert events.count() == 1
    assert events.first().touch_id == touch1.pk
    assert events.first().channel == "email"

    with pytest.raises(OutreachError) as exc_info:
        services.mark_touch_sent(target=target, touch_id=touch1.pk, user=org["user"])
    assert "不能重复标记" in exc_info.value.message
    assert OutreachEvent.objects.filter(target=target, kind="sent").count() == 1

    other_target = _make_target(org, name="另一位目标")
    with pytest.raises(OutreachError) as exc_info:
        services.mark_touch_sent(
            target=other_target, touch_id=touch1.pk, user=org["user"]
        )
    assert exc_info.value.status == 404


# ── 结果记录与状态机 ────────────────────────────────────────────────────────


def test_record_reply_stops_remaining_and_blocks_send(org):
    target, sequence = _confirmed(org)
    touch1 = sequence.touches.get(round_no=1)
    services.mark_touch_sent(target=target, touch_id=touch1.pk, user=org["user"])
    event = services.record_reply(target=target, user=org["user"], note="对方回了邮件")
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.REPLIED
    assert event.kind == OutreachEvent.Kind.REPLY
    assert event.detail == "对方回了邮件"
    statuses = list(
        sequence.touches.exclude(round_no=1)
        .order_by("round_no")
        .values_list("status", flat=True)
    )
    assert statuses == ["skipped", "skipped", "skipped"]
    assert sequence.touches.get(round_no=1).status == "sent"

    touch3 = sequence.touches.get(round_no=3)
    with pytest.raises(OutreachError) as exc_info:
        services.mark_touch_sent(target=target, touch_id=touch3.pk, user=org["user"])
    assert "已停止触达" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.generate_sequence(target=target, user=org["user"], llm=FakeLLMClient())
    assert "已停止触达" in exc_info.value.message
    # 已回复后仍可继续记录拿到电话
    services.record_phone_obtained(
        target=target, user=org["user"], phone="138-0000-0000"
    )
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.PHONE_OBTAINED


def test_record_phone_obtained_validates_and_stops(org):
    target, sequence = _confirmed(org)
    with pytest.raises(OutreachError) as exc_info:
        services.record_phone_obtained(target=target, user=org["user"], phone="")
    assert "有效的电话号码" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.record_phone_obtained(target=target, user=org["user"], phone="abc")
    assert "有效的电话号码" in exc_info.value.message
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.ACTIVE
    assert sequence.touches.filter(status="pending").count() == 4

    event = services.record_phone_obtained(
        target=target, user=org["user"], phone="+86 138-0000-0000", note="电话沟通"
    )
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.PHONE_OBTAINED
    assert target.phone == "+86 138-0000-0000"
    assert target.phone_obtained_at is not None
    assert event.kind == OutreachEvent.Kind.PHONE_OBTAINED
    assert event.phone == "+86 138-0000-0000"
    assert sequence.touches.filter(status="skipped").count() == 4
    assert sequence.touches.filter(status="pending").count() == 0

    touch1 = sequence.touches.get(round_no=1)
    with pytest.raises(OutreachError) as exc_info:
        services.mark_touch_sent(target=target, touch_id=touch1.pk, user=org["user"])
    assert "已停止触达" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.generate_sequence(target=target, user=org["user"], llm=FakeLLMClient())
    assert "已停止触达" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.record_declined(target=target, user=org["user"])
    assert (
        "不能再标记拒绝" in exc_info.value.message
        or "不能标记拒绝" in exc_info.value.message
    )
    with pytest.raises(OutreachError) as exc_info:
        services.record_reply(target=target, user=org["user"])
    assert "已结束触达" in exc_info.value.message


def test_record_declined_stops_remaining(org):
    target, sequence = _confirmed(org)
    event = services.record_declined(target=target, user=org["user"], note="暂不考虑")
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.DECLINED
    assert event.kind == OutreachEvent.Kind.DECLINED
    assert sequence.touches.filter(status="skipped").count() == 4
    touch1 = sequence.touches.get(round_no=1)
    with pytest.raises(OutreachError) as exc_info:
        services.mark_touch_sent(target=target, touch_id=touch1.pk, user=org["user"])
    assert "已停止触达" in exc_info.value.message
    with pytest.raises(OutreachError) as exc_info:
        services.record_phone_obtained(
            target=target, user=org["user"], phone="13800000000"
        )
    assert "已拒绝" in exc_info.value.message


# ── 统计与可见性 ────────────────────────────────────────────────────────────


def test_target_stats_and_scope(org):
    t1 = _make_target(org, name="目标一")
    _make_target(org, name="目标二")
    services.record_phone_obtained(target=t1, user=org["user"], phone="13800000001")
    t3 = _make_target(org, name="目标三")
    services.record_reply(target=t3, user=org["user"])
    _make_target(org, name="目标四-公司X", company="星河科技")

    stats = services.target_stats(org["user"])
    assert stats["total"] == 4
    assert stats["phone_obtained"] == 1
    assert stats["replied"] == 1
    assert stats["declined"] == 0
    assert stats["conversion_rate"] == 25.0

    assert services.target_stats(org["other"])["total"] == 0
    assert services.target_stats(org["lead"])["total"] == 4

    queryset = services.targets_queryset(org["user"], status="phone_obtained")
    assert list(queryset.values_list("name", flat=True)) == ["目标一"]
    queryset = services.targets_queryset(org["user"], q="星河")
    assert list(queryset.values_list("name", flat=True)) == ["目标四-公司X"]
    assert services.targets_queryset(org["user"], status="bogus").count() == 4
    assert services.targets_queryset(org["other"]).count() == 0
    assert services.latest_sequence(t1) is None
    assert services.latest_events(t1)[0].kind == "phone_obtained"


@pytest.mark.parametrize(
    "phone",
    [
        "---",
        "+()",
        "123",
        "123456",
        "138000000000000000000",
        "+86 138-0000-0000x",
    ],
)
def test_record_phone_obtained_rejects_invalid_numbers(org, phone):
    target, sequence = _confirmed(org)
    with pytest.raises(OutreachError) as exc_info:
        services.record_phone_obtained(target=target, user=org["user"], phone=phone)
    assert "有效的电话号码" in exc_info.value.message
    target.refresh_from_db()
    assert target.status == OutreachTarget.Status.ACTIVE
    assert sequence.touches.filter(status="pending").count() == 4
