# ruff: noqa: RUF001, RUF002
"""触达领域服务：目标与事实、序列生成与对齐、编辑/确认/发送、结果记录与漏斗统计。"""

from __future__ import annotations

import re
from typing import Any

from django.db import transaction
from django.db.models import Count
from django.db.models import Q
from django.utils import timezone

from hrp.audit.services import log_event
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import ModelOutputError
from hrp.integrations.llm import get_llm_client
from hrp.integrations.long_tasks import long_task_slot
from hrp.integrations.urls import is_http_url

from . import alignment
from . import prompts
from .constants import ANGLE_MAX
from .constants import BODY_MAX
from .constants import COMPANY_MAX
from .constants import CREDIBILITY_ALIASES
from .constants import CTA_MAX
from .constants import EMAIL_MAX
from .constants import EMAIL_RE
from .constants import FACT_CONTENT_MAX
from .constants import FACT_TITLE_MAX
from .constants import NAME_MAX
from .constants import NOTES_MAX
from .constants import POSITION_MAX
from .constants import ROUND_SPECS
from .constants import STOPPED_STATUSES
from .constants import SUBJECT_MAX
from .constants import TARGET_STATUSES
from .constants import URL_MAX
from .constants import is_valid_phone_number
from .errors import OutreachError
from .errors import SendError
from .models import OutreachEvent
from .models import OutreachFact
from .models import OutreachSequence
from .models import OutreachTarget
from .models import OutreachTouch
from .sender import get_email_sender

__all__ = [
    "OutreachError",
    "add_fact",
    "confirm_sequence",
    "create_target",
    "delete_fact",
    "edit_touch",
    "generate_sequence",
    "latest_events",
    "latest_sequence",
    "mark_touch_sent",
    "record_declined",
    "record_phone_obtained",
    "record_reply",
    "send_touch_email",
    "target_stats",
    "targets_queryset",
]

EMAIL_PATTERN = re.compile(EMAIL_RE)


def _actor(user: Any) -> Any:
    return user if getattr(user, "is_authenticated", False) else None


def _text(value: Any) -> str:
    return str(value or "").strip()


def _check_max(value: str, limit: int, label: str) -> str:
    if len(value) > limit:
        msg = f"{label}不能超过 {limit} 字"
        raise OutreachError(msg)
    return value


def _validate_optional_url(url: str, label: str) -> str:
    url = _text(url)
    if not url:
        return ""
    _check_max(url, URL_MAX, label)
    if not is_http_url(url, max_length=URL_MAX):
        msg = f"{label}必须以 http:// 或 https:// 开头"
        raise OutreachError(msg)
    return url


def _validate_email(email: str, *, required: bool) -> str:
    email = _text(email)
    if not email:
        if required:
            msg = "目标缺少有效邮箱，无法发送邮件"
            raise OutreachError(msg)
        return ""
    _check_max(email, EMAIL_MAX, "邮箱")
    if not EMAIL_PATTERN.fullmatch(email):
        msg = "邮箱格式不正确"
        raise OutreachError(msg)
    return email


def _normalize_credibility(value: Any) -> str:
    raw = _text(value)
    normalized = CREDIBILITY_ALIASES.get(raw) or CREDIBILITY_ALIASES.get(raw.lower())
    if normalized is None:
        msg = "可信度不合法（仅支持 高/中/低）"
        raise OutreachError(msg)
    return normalized


def create_target(  # noqa: PLR0913
    *,
    user: Any,
    name: str,
    company: str = "",
    position: str = "",
    email: str = "",
    linkedin_url: str = "",
    github_url: str = "",
    notes: str = "",
    team: Any = None,
    lead_post: Any = None,
) -> OutreachTarget:
    """创建触达目标并做字段校验。"""
    name = _text(name)
    if not name:
        msg = "请填写目标姓名"
        raise OutreachError(msg)
    _check_max(name, NAME_MAX, "姓名")
    company = _check_max(_text(company), COMPANY_MAX, "公司")
    position = _check_max(_text(position), POSITION_MAX, "职位")
    email = _validate_email(email, required=False)
    linkedin_url = _validate_optional_url(linkedin_url, "领英链接")
    github_url = _validate_optional_url(github_url, "GitHub 链接")
    notes = _check_max(_text(notes), NOTES_MAX, "备注")
    owner = _actor(user)
    resolved_team = team if team is not None else getattr(user, "team", None)
    target = OutreachTarget.objects.create(
        team=resolved_team,
        owner=owner,
        created_by=owner,
        name=name,
        company=company,
        position=position,
        email=email,
        linkedin_url=linkedin_url,
        github_url=github_url,
        notes=notes,
        status=OutreachTarget.Status.NEW,
        lead_post=lead_post,
    )
    log_event(
        actor=owner,
        action="outreach_target_create",
        obj=target,
        after={
            "name": name,
            "company": company,
            "status": target.status,
            "lead_id": getattr(lead_post, "pk", None),
        },
    )
    return target


def create_target_from_lead(  # noqa: PLR0913
    *,
    lead: Any,
    user: Any,
    name: str,
    position: str = "",
    email: str = "",
    linkedin_url: str = "",
    github_url: str = "",
    notes: str = "",
) -> OutreachTarget:
    """从线索创建触达目标：默认带入线索公司与标题，并把来源信号素材写为已知事实。"""
    if lead.status == "excluded":
        msg = "线索已排除，不能创建触达目标"
        raise OutreachError(msg)
    target = create_target(
        user=user,
        name=name,
        company=lead.confirmed_company or "",
        position=position or lead.title,
        email=email,
        linkedin_url=linkedin_url,
        github_url=github_url,
        notes=notes,
        team=lead.team if lead.team_id else None,
        lead_post=lead,
    )
    signals = list(lead.source_signals.order_by("id"))
    imported = 0
    for signal in signals:
        for item in signal.source_items or []:
            if not isinstance(item, dict):
                continue
            content = str(item.get("text") or "").strip()
            if not content:
                continue
            item_id = str(item.get("id") or f"S{imported + 1}")
            origin = str(item.get("origin") or "信号来源")
            title = f"{item_id} · {origin}"[:FACT_TITLE_MAX]
            add_fact(
                target=target,
                user=user,
                title=title,
                content=content[:FACT_CONTENT_MAX],
                credibility="medium",
            )
            imported += 1
    return target


def add_fact(  # noqa: PLR0913
    *,
    target: OutreachTarget,
    user: Any,
    title: str,
    content: str,
    source_url: str = "",
    credibility: str = "medium",
) -> OutreachFact:
    """为目标添加一条已知事实素材。"""
    title = _text(title)
    content = _text(content)
    if not title:
        msg = "请填写事实标题"
        raise OutreachError(msg)
    _check_max(title, FACT_TITLE_MAX, "事实标题")
    if not content:
        msg = "请填写事实内容"
        raise OutreachError(msg)
    _check_max(content, FACT_CONTENT_MAX, "事实内容")
    source_url = _validate_optional_url(source_url, "来源链接")
    credibility_value = _normalize_credibility(credibility)
    owner = _actor(user)
    fact = OutreachFact.objects.create(
        target=target,
        title=title,
        content=content,
        source_url=source_url,
        credibility=credibility_value,
        created_by=owner,
    )
    log_event(
        actor=owner,
        action="outreach_fact_add",
        obj=target,
        after={
            "fact_id": fact.pk,
            "title": title,
            "credibility": credibility_value,
        },
    )
    return fact


def delete_fact(*, target: OutreachTarget, fact_id: int, user: Any) -> None:
    """删除目标下的一条事实素材（跨目标 404）。"""
    fact = OutreachFact.objects.filter(pk=fact_id, target=target).first()
    if fact is None:
        msg = "事实素材不存在"
        raise OutreachError(msg, status=404)
    fact_pk = fact.pk
    fact_title = fact.title
    fact.delete()
    log_event(
        actor=_actor(user),
        action="outreach_fact_delete",
        obj=target,
        after={"fact_id": fact_pk, "title": fact_title},
    )


def latest_sequence(target: OutreachTarget) -> OutreachSequence | None:
    return target.sequences.order_by("-version", "-id").first()


def _fact_snapshot(facts: list[OutreachFact]) -> list[dict[str, str]]:
    return [
        {
            "id": f"F{fact.pk}",
            "title": fact.title,
            "content": fact.content,
            "source_url": fact.source_url,
            "credibility": fact.credibility,
        }
        for fact in facts
    ]


def _resolve_channel(spec_channel: str, target: OutreachTarget) -> str:
    if spec_channel != "social":
        return "email"
    if target.linkedin_url:
        return "linkedin"
    if target.github_url:
        return "github"
    return "email"


def _round_specs(target: OutreachTarget) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    for spec in ROUND_SPECS:
        channel = _resolve_channel(str(spec["channel"]), target)
        specs.append(
            {
                "round_no": int(spec["round_no"]),
                "day_offset": int(spec["day_offset"]),
                "channel": channel,
                "goal": str(spec["goal"]),
                "angle_hint": str(spec["angle"]),
                "default_cta": str(spec["default_cta"]),
            }
        )
    return specs


def _assert_not_stopped(target: OutreachTarget, action_label: str) -> None:
    if target.status in STOPPED_STATUSES:
        msg = f"目标已停止触达，不能{action_label}"
        raise OutreachError(msg)


def generate_sequence(
    *,
    target: OutreachTarget,
    user: Any,
    llm: Any = None,
) -> OutreachSequence:
    """按固定 4 轮节奏生成触达序列草稿（模型只填内容，服务端对齐依据）。"""
    _assert_not_stopped(target, "重新生成序列")
    facts = list(target.facts.order_by("id"))
    facts_payload = _fact_snapshot(facts)
    specs = _round_specs(target)
    input_payload = {
        "node": "outreach_sequence",
        "target": {
            "name": target.name,
            "company": target.company,
            "position": target.position,
            "email": target.email,
            "linkedin_url": target.linkedin_url,
            "github_url": target.github_url,
            "notes": target.notes[:NOTES_MAX],
        },
        "facts": facts_payload,
        "valid_fact_ids": [item["id"] for item in facts_payload],
        "rounds": specs,
    }
    system, user_prompt = prompts.build_prompt(input_payload)
    try:
        llm_client = llm if llm is not None else get_llm_client()
    except LLMError as exc:
        message = (
            getattr(exc, "message", None) or str(exc) or "触达序列生成服务暂不可用"
        )
        raise OutreachError(message, status=getattr(exc, "status", 502)) from exc
    with long_task_slot(user=user):
        try:
            raw = llm_client.chat_json(system, user_prompt)
            touches = alignment.align_llm_touches(raw, facts_payload, specs)
        except (LLMError, ModelOutputError) as exc:
            raise OutreachError(str(exc), status=502) from exc
    provider_name = str(
        getattr(llm_client, "name", "") or llm_client.__class__.__name__
    )[:50]
    owner = _actor(user)
    with transaction.atomic():
        locked_target = OutreachTarget.objects.select_for_update().get(pk=target.pk)
        _assert_not_stopped(locked_target, "重新生成序列")
        previous = (
            OutreachSequence.objects.filter(target=locked_target)
            .order_by("-version")
            .first()
        )
        version = (previous.version if previous else 0) + 1
        superseded_ids = list(
            OutreachSequence.objects.filter(
                target=locked_target,
                status__in=[
                    OutreachSequence.Status.DRAFT,
                    OutreachSequence.Status.CONFIRMED,
                ],
            ).values_list("id", flat=True)
        )
        if superseded_ids:
            OutreachSequence.objects.filter(pk__in=superseded_ids).update(
                status=OutreachSequence.Status.SUPERSEDED
            )
            OutreachTouch.objects.filter(
                target=locked_target,
                sequence_id__in=superseded_ids,
                status=OutreachTouch.Status.PENDING,
            ).update(status=OutreachTouch.Status.SKIPPED, updated_at=timezone.now())
        sequence = OutreachSequence.objects.create(
            target=locked_target,
            version=version,
            status=OutreachSequence.Status.DRAFT,
            provider=provider_name,
            input_snapshot=input_payload,
            created_by=owner,
        )
        for item in touches:
            OutreachTouch.objects.create(
                sequence=sequence,
                target=locked_target,
                round_no=item["round_no"],
                day_offset=item["day_offset"],
                channel=item["channel"],
                goal=item["goal"],
                angle=item["angle"],
                subject=item["subject"],
                subject_alt=item["subject_alt"],
                body=item["body"],
                cta=item["cta"],
                basis=item["basis"],
                status=OutreachTouch.Status.PENDING,
            )
        log_event(
            actor=owner,
            action="outreach_sequence_generate",
            obj=locked_target,
            after={
                "sequence_id": sequence.pk,
                "version": version,
                "touch_count": len(touches),
                "provider": provider_name,
            },
        )
    return sequence


def _get_touch(target: OutreachTarget, touch_id: int) -> OutreachTouch:
    touch = (
        OutreachTouch.objects.select_related("sequence", "target")
        .filter(pk=touch_id, target=target)
        .first()
    )
    if touch is None:
        msg = "触达轮次不存在"
        raise OutreachError(msg, status=404)
    return touch


def edit_touch(  # noqa: PLR0913
    *,
    target: OutreachTarget,
    touch_id: int,
    user: Any,
    angle: str,
    body: str,
    cta: str,
    subject: str = "",
    subject_alt: str = "",
) -> OutreachTouch:
    """编辑草稿序列中待执行轮次的文案。"""
    touch = _get_touch(target, touch_id)
    if (
        touch.sequence.status != OutreachSequence.Status.DRAFT
        or touch.status != OutreachTouch.Status.PENDING
    ):
        msg = "仅草稿序列的待执行轮次可编辑"
        raise OutreachError(msg)
    angle = _text(angle)
    if not angle:
        msg = "请填写角度"
        raise OutreachError(msg)
    _check_max(angle, ANGLE_MAX, "角度")
    body = _text(body)
    if not body:
        msg = "请填写正文"
        raise OutreachError(msg)
    _check_max(body, BODY_MAX, "正文")
    cta = _text(cta)
    if not cta:
        msg = "请填写 CTA"
        raise OutreachError(msg)
    _check_max(cta, CTA_MAX, "CTA")
    if touch.channel == OutreachTouch.Channel.EMAIL:
        subject = _text(subject)
        if not subject:
            msg = "邮件轮次必须填写标题"
            raise OutreachError(msg)
        _check_max(subject, SUBJECT_MAX, "标题")
        subject_alt = _text(subject_alt)
        _check_max(subject_alt, SUBJECT_MAX, "备选标题")
    else:
        subject = ""
        subject_alt = ""
    before = {
        "angle": touch.angle,
        "subject": touch.subject,
        "body": touch.body[:120],
        "cta": touch.cta,
    }
    touch.angle = angle
    touch.subject = subject
    touch.subject_alt = subject_alt
    touch.body = body
    touch.cta = cta
    touch.save(
        update_fields=[
            "angle",
            "subject",
            "subject_alt",
            "body",
            "cta",
            "updated_at",
        ]
    )
    log_event(
        actor=_actor(user),
        action="outreach_touch_edit",
        obj=target,
        before=before,
        after={
            "touch_id": touch.pk,
            "round_no": touch.round_no,
            "angle": angle,
            "subject": subject,
            "body": body[:120],
            "cta": cta,
        },
    )
    return touch


def lock_target(target: OutreachTarget) -> OutreachTarget:
    return OutreachTarget.objects.select_for_update().get(pk=target.pk)


def _lock_touch(target: OutreachTarget, touch_id: int) -> OutreachTouch:
    touch = (
        OutreachTouch.objects.select_for_update()
        .select_related("sequence", "target")
        .filter(pk=touch_id, target=target)
        .first()
    )
    if touch is None:
        msg = "触达轮次不存在"
        raise OutreachError(msg, status=404)
    return touch


def sync_target_fields(target: OutreachTarget, locked: OutreachTarget) -> None:
    for field in (
        "status",
        "email",
        "phone",
        "phone_obtained_at",
        "linkedin_url",
        "github_url",
        "social_profiles",
        "updated_at",
    ):
        setattr(target, field, getattr(locked, field))


def confirm_sequence(
    *, target: OutreachTarget, sequence_id: int, user: Any
) -> OutreachSequence:
    """确认最新草稿序列：草稿→已确认，目标 new→active。"""
    owner = _actor(user)
    with transaction.atomic():
        locked_target = lock_target(target)
        sequence = (
            OutreachSequence.objects.select_for_update()
            .filter(pk=sequence_id, target=locked_target)
            .first()
        )
        if sequence is None:
            msg = "触达序列不存在"
            raise OutreachError(msg, status=404)
        _assert_not_stopped(locked_target, "确认序列")
        latest = latest_sequence(locked_target)
        if latest is None or latest.pk != sequence.pk:
            msg = "只能确认最新草稿序列"
            raise OutreachError(msg)
        if sequence.status != OutreachSequence.Status.DRAFT:
            msg = "只能确认最新草稿序列"
            raise OutreachError(msg)
        sequence.status = OutreachSequence.Status.CONFIRMED
        sequence.confirmed_by = owner
        sequence.confirmed_at = timezone.now()
        sequence.save(update_fields=["status", "confirmed_by", "confirmed_at"])
        if locked_target.status == OutreachTarget.Status.NEW:
            locked_target.status = OutreachTarget.Status.ACTIVE
            locked_target.save(update_fields=["status", "updated_at"])
            sync_target_fields(target, locked_target)
        log_event(
            actor=owner,
            action="outreach_sequence_confirm",
            obj=locked_target,
            after={"sequence_id": sequence.pk, "version": sequence.version},
        )
    return sequence


def _assert_can_send(target: OutreachTarget, touch: OutreachTouch) -> None:
    if target.status in STOPPED_STATUSES:
        msg = "目标已停止触达，不能再发送"
        raise OutreachError(msg)
    if target.status == OutreachTarget.Status.NEW:
        msg = "请先确认序列后再发送"
        raise OutreachError(msg)
    latest = latest_sequence(target)
    if (
        latest is None
        or latest.pk != touch.sequence_id
        or touch.sequence.status != OutreachSequence.Status.CONFIRMED
    ):
        msg = "请先确认最新序列后再发送"
        raise OutreachError(msg)
    if touch.status == OutreachTouch.Status.SENT:
        msg = "该轮次已标记发送，不能重复标记"
        raise OutreachError(msg)
    if touch.status != OutreachTouch.Status.PENDING:
        msg = "该轮次已停止，不能发送"
        raise OutreachError(msg)


def _record_sent(
    *,
    target: OutreachTarget,
    touch: OutreachTouch,
    user: Any,
    via: str,
    audit_action: str,
) -> OutreachTouch:
    owner = _actor(user)
    now = timezone.now()
    touch.status = OutreachTouch.Status.SENT
    touch.sent_at = now
    touch.sent_by = owner
    touch.sent_via = via
    touch.save(update_fields=["status", "sent_at", "sent_by", "sent_via", "updated_at"])
    OutreachEvent.objects.create(
        target=target,
        touch=touch,
        kind=OutreachEvent.Kind.SENT,
        channel=touch.channel,
        actor=owner,
    )
    log_event(
        actor=owner,
        action=audit_action,
        obj=target,
        after={
            "touch_id": touch.pk,
            "round_no": touch.round_no,
            "channel": touch.channel,
            "via": via,
        },
    )
    return touch


def mark_touch_sent(
    *, target: OutreachTarget, touch_id: int, user: Any
) -> OutreachTouch:
    """人工外发后标记某轮已发送（仅已确认最新序列的待执行轮次）。"""
    with transaction.atomic():
        locked_target = lock_target(target)
        touch = _lock_touch(locked_target, touch_id)
        _assert_can_send(locked_target, touch)
        return _record_sent(
            target=locked_target,
            touch=touch,
            user=user,
            via="manual",
            audit_action="outreach_touch_sent",
        )


def send_touch_email(
    *,
    target: OutreachTarget,
    touch_id: int,
    user: Any,
    sender: Any = None,
) -> OutreachTouch:
    """通过邮件适配器发送邮件轮次（默认关闭；失败不写事件不改状态）。"""
    with long_task_slot(user=user), transaction.atomic():
        locked_target = lock_target(target)
        touch = _lock_touch(locked_target, touch_id)
        _assert_can_send(locked_target, touch)
        if touch.channel != OutreachTouch.Channel.EMAIL:
            msg = "社交轮次不支持系统发送，请人工外发后标记已发送"
            raise OutreachError(msg)
        email = _validate_email(locked_target.email, required=True)
        email_sender = sender if sender is not None else get_email_sender()
        try:
            email_sender.send(to=email, subject=touch.subject, body=touch.body)
        except SendError as exc:
            raise OutreachError(exc.message, status=exc.status) from exc
        return _record_sent(
            target=locked_target,
            touch=touch,
            user=user,
            via="smtp",
            audit_action="outreach_touch_email_sent",
        )


def _stop_pending_touches(target: OutreachTarget) -> int:
    return OutreachTouch.objects.filter(
        target=target, status=OutreachTouch.Status.PENDING
    ).update(status=OutreachTouch.Status.SKIPPED, updated_at=timezone.now())


def record_reply(*, target: OutreachTarget, user: Any, note: str = "") -> OutreachEvent:
    """记录目标已回复：停止剩余待执行轮次，之后禁止再发送。"""
    owner = _actor(user)
    with transaction.atomic():
        locked_target = lock_target(target)
        if locked_target.status in (
            OutreachTarget.Status.PHONE_OBTAINED,
            OutreachTarget.Status.DECLINED,
        ):
            msg = "目标已结束触达，不能再记录回复"
            raise OutreachError(msg)
        locked_target.status = OutreachTarget.Status.REPLIED
        locked_target.save(update_fields=["status", "updated_at"])
        _stop_pending_touches(locked_target)
        event = OutreachEvent.objects.create(
            target=locked_target,
            kind=OutreachEvent.Kind.REPLY,
            detail=_text(note)[:500],
            actor=owner,
        )
        log_event(
            actor=owner,
            action="outreach_reply",
            obj=locked_target,
            after={"event_id": event.pk},
        )
        sync_target_fields(target, locked_target)
    return event


def record_phone_obtained(
    *, target: OutreachTarget, user: Any, phone: str, note: str = ""
) -> OutreachEvent:
    """记录已拿到电话：校验号码、保存电话、停止剩余轮次，之后禁止再发送/生成。"""
    phone = _text(phone)
    if not is_valid_phone_number(phone):
        msg = "请填写有效的电话号码（7–20 位数字，可含空格/+/-/括号，最长 32 字符）"
        raise OutreachError(msg)
    owner = _actor(user)
    with transaction.atomic():
        locked_target = lock_target(target)
        if locked_target.status == OutreachTarget.Status.DECLINED:
            msg = "目标已拒绝，不能记录拿到电话"
            raise OutreachError(msg)
        locked_target.phone = phone
        locked_target.status = OutreachTarget.Status.PHONE_OBTAINED
        locked_target.phone_obtained_at = timezone.now()
        locked_target.save(
            update_fields=["phone", "status", "phone_obtained_at", "updated_at"]
        )
        _stop_pending_touches(locked_target)
        event = OutreachEvent.objects.create(
            target=locked_target,
            kind=OutreachEvent.Kind.PHONE_OBTAINED,
            phone=phone,
            detail=_text(note)[:500],
            actor=owner,
        )
        log_event(
            actor=owner,
            action="outreach_phone_obtained",
            obj=locked_target,
            after={"event_id": event.pk, "status": locked_target.status},
        )
        sync_target_fields(target, locked_target)
    return event


def record_declined(
    *, target: OutreachTarget, user: Any, note: str = ""
) -> OutreachEvent:
    """记录目标拒绝：停止剩余轮次，之后禁止再发送/生成。"""
    owner = _actor(user)
    with transaction.atomic():
        locked_target = lock_target(target)
        if locked_target.status == OutreachTarget.Status.PHONE_OBTAINED:
            msg = "已拿到电话的目标不能标记拒绝"
            raise OutreachError(msg)
        locked_target.status = OutreachTarget.Status.DECLINED
        locked_target.save(update_fields=["status", "updated_at"])
        _stop_pending_touches(locked_target)
        event = OutreachEvent.objects.create(
            target=locked_target,
            kind=OutreachEvent.Kind.DECLINED,
            detail=_text(note)[:500],
            actor=owner,
        )
        log_event(
            actor=owner,
            action="outreach_declined",
            obj=locked_target,
            after={"event_id": event.pk},
        )
        sync_target_fields(target, locked_target)
    return event


def target_stats(user: Any) -> dict[str, Any]:
    """可见目标的漏斗统计（观察性计数，非行业基准）。"""
    queryset = OutreachTarget.objects.for_user(user)
    rows = queryset.values("status").annotate(count=Count("id"))
    counts = {row["status"]: int(row["count"]) for row in rows}
    total = sum(counts.values())
    phone = counts.get(OutreachTarget.Status.PHONE_OBTAINED, 0)
    rate = round(phone / total * 100, 1) if total else 0.0
    return {
        "total": total,
        "new": counts.get(OutreachTarget.Status.NEW, 0),
        "active": counts.get(OutreachTarget.Status.ACTIVE, 0),
        "replied": counts.get(OutreachTarget.Status.REPLIED, 0),
        "phone_obtained": phone,
        "declined": counts.get(OutreachTarget.Status.DECLINED, 0),
        "conversion_rate": rate,
    }


def targets_queryset(user: Any, *, status: str = "", q: str = "") -> Any:
    """按可见性与筛选条件返回目标列表查询集。"""
    queryset = OutreachTarget.objects.for_user(user).select_related("owner", "team")
    status = _text(status)
    if status in TARGET_STATUSES:
        queryset = queryset.filter(status=status)
    q = _text(q)
    if q:
        queryset = queryset.filter(
            Q(name__icontains=q)
            | Q(company__icontains=q)
            | Q(position__icontains=q)
            | Q(email__icontains=q)
            | Q(phone__icontains=q)
        )
    return queryset


def latest_events(target: OutreachTarget, *, limit: int = 5) -> list[OutreachEvent]:
    return list(
        target.events.select_related("actor").order_by("-created_at", "-id")[:limit]
    )
