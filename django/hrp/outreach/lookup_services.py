# ruff: noqa: RUF001, RUF002, RUF003
"""自动查找领域服务：运行查找、候选去重、个人采纳/忽略与审计。"""

from __future__ import annotations

import logging
import re
from typing import Any

from django.db import transaction
from django.utils import timezone

from hrp.audit.services import log_event
from hrp.integrations.urls import is_http_url

from . import lookup_providers
from . import lookup_public_web
from . import lookup_social
from . import services as outreach_services
from .constants import EMAIL_MAX
from .constants import EMAIL_RE
from .constants import LOOKUP_EVIDENCE_MAX
from .constants import LOOKUP_KINDS
from .constants import LOOKUP_LABEL_MAX
from .constants import LOOKUP_PROVIDER_MAX
from .constants import LOOKUP_SOURCE_LABELS
from .constants import LOOKUP_SOURCES
from .constants import LOOKUP_VALUE_MAX
from .constants import PHONE_MAX
from .constants import URL_MAX
from .constants import is_valid_phone_number
from .errors import OutreachError
from .models import OutreachLookupCandidate
from .models import OutreachLookupRun
from .models import OutreachTarget

logger = logging.getLogger(__name__)
EMAIL_PATTERN = re.compile(EMAIL_RE)

__all__ = [
    "OutreachError",
    "adopt_candidate",
    "dismiss_candidate",
    "latest_lookup_run",
    "lookup_summary",
    "pending_candidates",
    "processed_candidates",
    "run_lookup",
]


def _actor(user: Any) -> Any:
    return user if getattr(user, "is_authenticated", False) else None


def _text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_sources(sources: list[str] | tuple[str, ...] | None) -> list[str]:
    selected: list[str] = []
    for raw in sources or []:
        value = _text(raw)
        if not value:
            continue
        if value not in LOOKUP_SOURCES:
            msg = f"不支持的查找来源：{value[:40]}"
            raise OutreachError(msg)
        if value not in selected:
            selected.append(value)
    if not selected:
        msg = "请至少选择一种查找来源"
        raise OutreachError(msg)
    return selected


def _parse_url_lines(public_urls: str) -> list[str]:
    return [line.strip() for line in (public_urls or "").splitlines() if line.strip()]


def _clean_source_url(url: Any) -> str:
    value = _text(url)
    if not value or len(value) > URL_MAX or not is_http_url(value, max_length=URL_MAX):
        return ""
    return value


def _normalize_candidate_value(  # noqa: PLR0911
    kind: str, raw_value: Any
) -> tuple[str, str]:
    """校验并归一候选值；返回 (值, 可读问题)。"""
    value = _text(raw_value)
    if kind not in LOOKUP_KINDS:
        return "", f"不支持的候选类型：{kind}"
    if not value:
        return "", "候选值为空"
    if kind == "email":
        if len(value) > EMAIL_MAX or not EMAIL_PATTERN.fullmatch(value):
            return "", f"邮箱格式不正确：{value[:40]}"
        return value, ""
    if kind == "phone":
        value = re.sub(r"\s+", " ", value).strip()
        if len(value) > PHONE_MAX or not is_valid_phone_number(value):
            return "", f"电话格式不正确：{value[:40]}"
        return value, ""
    if kind in ("linkedin", "github", "social"):
        if len(value) > URL_MAX:
            return "", f"链接过长：{value[:40]}"
        if not is_http_url(value, max_length=URL_MAX):
            return "", f"链接必须以 http:// 或 https:// 开头：{value[:40]}"
        return value, ""
    return value, ""


def _collect_public_web(
    target: OutreachTarget,
    *,
    urls: list[str],
    fetcher: Any,
    search_provider: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    result = lookup_public_web.collect_public_web_candidates(
        target,
        urls=urls,
        fetcher=fetcher,
        search_provider=search_provider,
    )
    collected = [
        {
            "source": "public_web",
            "provider": (cand.provider or "public_web")[:LOOKUP_PROVIDER_MAX],
            "kind": cand.kind,
            "value": cand.value,
            "label": cand.label,
            "source_url": cand.source_url,
            "evidence": cand.evidence,
        }
        for cand in result.candidates
    ]
    errors = [{"source": "public_web", "message": message} for message in result.errors]
    return collected, errors


def _collect_third_party(
    target: OutreachTarget, *, contact_provider: Any
) -> list[dict[str, Any]]:
    provider = (
        contact_provider
        if contact_provider is not None
        else lookup_providers.get_contact_provider()
    )
    provider_name = str(getattr(provider, "name", "") or "third_party")[
        :LOOKUP_PROVIDER_MAX
    ]
    return [
        {
            "source": "third_party",
            "provider": str(getattr(item, "provider", "") or provider_name)[
                :LOOKUP_PROVIDER_MAX
            ],
            "kind": item.kind,
            "value": item.value,
            "label": item.label,
            "source_url": item.source_url,
            "evidence": item.evidence,
        }
        for item in provider.enrich(target)
    ]


def _collect_social(
    target: OutreachTarget, *, username_text: str, social_search: Any
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    result = lookup_social.collect_social_candidates(
        target, raw_usernames=username_text, search_fn=social_search
    )
    collected = [
        {
            "source": "social",
            "provider": cand.provider[:LOOKUP_PROVIDER_MAX] or "maigret",
            "kind": cand.kind,
            "value": cand.value,
            "label": cand.label,
            "source_url": cand.source_url,
            "evidence": cand.evidence,
        }
        for cand in result.candidates
    ]
    errors = [{"source": "social", "message": message} for message in result.errors]
    return collected, errors


def _collect_source(  # noqa: PLR0913
    source: str,
    *,
    target: OutreachTarget,
    urls: list[str],
    username_text: str,
    fetcher: Any,
    contact_provider: Any,
    social_search: Any,
    search_provider: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    if source == "public_web":
        return _collect_public_web(
            target, urls=urls, fetcher=fetcher, search_provider=search_provider
        )
    if source == "third_party":
        return _collect_third_party(target, contact_provider=contact_provider), []
    return _collect_social(
        target, username_text=username_text, social_search=social_search
    )


def _persist_candidates(
    target: OutreachTarget,
    run: OutreachLookupRun,
    collected: list[dict[str, Any]],
    errors: list[dict[str, str]],
    actor: Any,
) -> tuple[int, int]:
    created_count = 0
    updated_count = 0
    for item in collected:
        kind = _text(item.get("kind")).lower()
        value, problem = _normalize_candidate_value(kind, item.get("value"))
        if problem:
            errors.append(
                {
                    "source": str(item.get("source") or ""),
                    "message": f"已忽略不合法的候选：{problem}",
                }
            )
            continue
        source = str(item.get("source") or "")
        fields = {
            "provider": _text(item.get("provider"))[:LOOKUP_PROVIDER_MAX],
            "label": _text(item.get("label"))[:LOOKUP_LABEL_MAX],
            "source_url": _clean_source_url(item.get("source_url")),
            "evidence": _text(item.get("evidence"))[:LOOKUP_EVIDENCE_MAX],
        }
        existing = OutreachLookupCandidate.objects.filter(
            target=target, source=source, kind=kind, value=value
        ).first()
        if existing is not None:
            if existing.status != OutreachLookupCandidate.Status.PENDING:
                continue
            changed_fields: list[str] = []
            if existing.run_id != run.pk:
                existing.run = run
                changed_fields.append("run")
            for field_name, field_value in fields.items():
                if field_value and getattr(existing, field_name) != field_value:
                    setattr(existing, field_name, field_value)
                    changed_fields.append(field_name)
            if changed_fields:
                existing.save(update_fields=changed_fields)
                updated_count += 1
            continue
        OutreachLookupCandidate.objects.create(
            target=target,
            run=run,
            source=source,
            provider=fields["provider"],
            kind=kind,
            value=value[:LOOKUP_VALUE_MAX],
            label=fields["label"],
            source_url=fields["source_url"],
            evidence=fields["evidence"],
            status=OutreachLookupCandidate.Status.PENDING,
            created_by=actor,
        )
        created_count += 1
    return created_count, updated_count


def run_lookup(  # noqa: PLR0913
    *,
    target: OutreachTarget,
    user: Any,
    sources: list[str] | tuple[str, ...],
    public_urls: str = "",
    usernames: str = "",
    fetcher: Any = None,
    contact_provider: Any = None,
    social_search: Any = None,
    search_provider: Any = None,
) -> OutreachLookupRun:
    """按所选来源运行自动查找：部分失败隔离、候选去重、绝不修改目标字段。"""
    selected = _normalize_sources(sources)
    urls = _parse_url_lines(public_urls)
    username_text = _text(usernames)
    actor = _actor(user)
    run = OutreachLookupRun.objects.create(
        target=target,
        sources=selected,
        query_snapshot={
            "name": target.name,
            "company": target.company,
            "position": target.position,
            "public_urls": urls,
            "usernames": username_text,
            "sources": selected,
        },
        errors=[],
        created_by=actor,
    )
    collected: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for source in selected:
        try:
            items, source_errors = _collect_source(
                source,
                target=target,
                urls=urls,
                username_text=username_text,
                fetcher=fetcher,
                contact_provider=contact_provider,
                social_search=social_search,
                search_provider=search_provider,
            )
        except OutreachError as exc:
            message = str(exc.message or "").strip() or "该来源执行失败，请稍后重试"
            errors.append({"source": source, "message": message})
            continue
        except Exception as exc:
            # 非受控异常只记录类型到服务端日志，页面/数据库仅显示固定安全文案。
            logger.warning("自动查找来源 %s 执行异常：%s", source, type(exc).__name__)
            logger.debug("自动查找来源 %s 异常详情", source, exc_info=True)
            errors.append({"source": source, "message": "该来源执行失败，请稍后重试"})
            continue
        collected.extend(items)
        errors.extend(source_errors)

    created_count, updated_count = _persist_candidates(
        target, run, collected, errors, actor
    )
    run.errors = errors
    run.save(update_fields=["errors"])
    log_event(
        actor=actor,
        action="outreach_lookup_run",
        obj=target,
        after={
            "run_id": run.pk,
            "sources": selected,
            "created_count": created_count,
            "updated_count": updated_count,
            "error_count": len(errors),
        },
    )
    return run


def lookup_summary(run: OutreachLookupRun) -> dict[str, Any]:
    """自动查找运行摘要（来源标签、可读错误列表、候选与错误计数），供视图/模板使用。"""
    sources = [str(source) for source in (run.sources or []) if str(source)]
    raw_errors = run.errors if isinstance(run.errors, list) else []
    errors: list[dict[str, str]] = []
    for item in raw_errors:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "")
        errors.append(
            {
                "source": source,
                "source_label": LOOKUP_SOURCE_LABELS.get(source, source),
                "message": str(item.get("message") or ""),
            }
        )
    return {
        "run_id": run.pk,
        "sources": sources,
        "source_labels": [LOOKUP_SOURCE_LABELS.get(s, s) for s in sources],
        "errors": errors,
        "error_count": len(errors),
        "candidate_count": run.candidates.count(),
    }


def _get_candidate(
    target: OutreachTarget, candidate_id: int
) -> OutreachLookupCandidate:
    candidate = OutreachLookupCandidate.objects.filter(
        pk=candidate_id, target=target
    ).first()
    if candidate is None:
        msg = "候选不存在"
        raise OutreachError(msg, status=404)
    return candidate


def _validate_adopt_value(kind: str, raw_value: str) -> str:
    if kind == "phone":
        value, problem = _normalize_candidate_value(kind, raw_value)
        if problem:
            msg = "候选电话格式不正确（需 7–20 位数字，可含空格/+/-/括号）"
            raise OutreachError(msg)
        return value
    if kind == "email":
        if len(raw_value) > EMAIL_MAX or not EMAIL_PATTERN.fullmatch(raw_value):
            msg = "候选邮箱格式不正确"
            raise OutreachError(msg)
        return raw_value
    if kind in ("linkedin", "github", "social"):
        if len(raw_value) > URL_MAX or not is_http_url(raw_value, max_length=URL_MAX):
            msg = "候选链接必须以 http:// 或 https:// 开头"
            raise OutreachError(msg)
        return raw_value
    msg = "不支持的候选类型"
    raise OutreachError(msg)


def _apply_adopt_value(
    *,
    target: OutreachTarget,
    candidate: OutreachLookupCandidate,
    value: str,
    user: Any,
) -> tuple[str, dict[str, Any]]:
    kind = candidate.kind
    before: dict[str, Any] = {}
    if kind == "email":
        before["email"] = target.email
        target.email = value
        target.save(update_fields=["email", "updated_at"])
        return "email", before
    if kind == "linkedin":
        before["linkedin_url"] = target.linkedin_url
        target.linkedin_url = value
        target.save(update_fields=["linkedin_url", "updated_at"])
        return "linkedin_url", before
    if kind == "github":
        before["github_url"] = target.github_url
        target.github_url = value
        target.save(update_fields=["github_url", "updated_at"])
        return "github_url", before
    if kind == "social":
        profiles = list(target.social_profiles or [])
        before["social_profiles"] = [
            dict(item) for item in profiles if isinstance(item, dict)
        ]
        exists = any(
            isinstance(item, dict) and item.get("url") == value for item in profiles
        )
        if not exists:
            platform = _text(candidate.label)[:80] or "社交平台"
            profiles.append({"platform": platform, "url": value})
        target.social_profiles = profiles
        target.save(update_fields=["social_profiles", "updated_at"])
        return "social_profiles", before
    before["phone"] = target.phone
    before["status"] = target.status
    source_label = LOOKUP_SOURCE_LABELS.get(candidate.source, candidate.source)
    note = f"自动查找采纳（来源：{source_label}/{candidate.provider or 'unknown'}）"
    outreach_services.record_phone_obtained(
        target=target, user=user, phone=value, note=note
    )
    return "phone", before


def _assert_can_adopt(
    candidate: OutreachLookupCandidate, target: OutreachTarget
) -> None:
    if candidate.status == OutreachLookupCandidate.Status.ADOPTED:
        msg = "该候选已采纳"
        raise OutreachError(msg)
    if candidate.status == OutreachLookupCandidate.Status.DISMISSED:
        msg = "该候选已忽略，不能采纳"
        raise OutreachError(msg)
    if target.status == OutreachTarget.Status.DECLINED:
        msg = "目标已拒绝，不能采纳联系方式"
        raise OutreachError(msg)


def _assert_can_dismiss(candidate: OutreachLookupCandidate) -> None:
    if candidate.status == OutreachLookupCandidate.Status.ADOPTED:
        msg = "该候选已采纳，不能忽略"
        raise OutreachError(msg)
    if candidate.status == OutreachLookupCandidate.Status.DISMISSED:
        msg = "该候选已忽略"
        raise OutreachError(msg)


def adopt_candidate(
    *, target: OutreachTarget, candidate_id: int, user: Any
) -> OutreachLookupCandidate:
    """人工采纳候选：按类型写入目标字段；电话走「记录拿到电话」流程。"""
    candidate = _get_candidate(target, candidate_id)
    _assert_can_adopt(candidate, target)
    value = _validate_adopt_value(candidate.kind, _text(candidate.value))
    actor = _actor(user)
    before: dict[str, Any] = {"candidate_id": candidate.pk, "kind": candidate.kind}
    with transaction.atomic():
        locked_target = outreach_services.lock_target(target)
        locked_candidate = (
            OutreachLookupCandidate.objects.select_for_update()
            .filter(pk=candidate.pk, target=locked_target)
            .first()
        )
        if locked_candidate is None:
            msg = "候选不存在"
            raise OutreachError(msg, status=404)
        _assert_can_adopt(locked_candidate, locked_target)
        field_name, field_before = _apply_adopt_value(
            target=locked_target, candidate=locked_candidate, value=value, user=user
        )
        before.update(field_before)
        locked_candidate.status = OutreachLookupCandidate.Status.ADOPTED
        locked_candidate.adopted_at = timezone.now()
        locked_candidate.adopted_by = actor
        locked_candidate.save(update_fields=["status", "adopted_at", "adopted_by"])
        log_event(
            actor=actor,
            action="outreach_lookup_candidate_adopt",
            obj=locked_target,
            before=before,
            after={
                "candidate_id": locked_candidate.pk,
                "source": locked_candidate.source,
                "provider": locked_candidate.provider,
                "kind": locked_candidate.kind,
                "value": value,
                "field": field_name,
            },
        )
        outreach_services.sync_target_fields(target, locked_target)
    return locked_candidate


def dismiss_candidate(
    *, target: OutreachTarget, candidate_id: int, user: Any
) -> OutreachLookupCandidate:
    """人工忽略候选（仅待确认可忽略）。"""
    candidate = _get_candidate(target, candidate_id)
    _assert_can_dismiss(candidate)
    with transaction.atomic():
        locked_target = outreach_services.lock_target(target)
        locked_candidate = (
            OutreachLookupCandidate.objects.select_for_update()
            .filter(pk=candidate.pk, target=locked_target)
            .first()
        )
        if locked_candidate is None:
            msg = "候选不存在"
            raise OutreachError(msg, status=404)
        _assert_can_dismiss(locked_candidate)
        locked_candidate.status = OutreachLookupCandidate.Status.DISMISSED
        locked_candidate.save(update_fields=["status"])
        log_event(
            actor=_actor(user),
            action="outreach_lookup_candidate_dismiss",
            obj=locked_target,
            after={
                "candidate_id": locked_candidate.pk,
                "source": locked_candidate.source,
                "kind": locked_candidate.kind,
            },
        )
    return locked_candidate


def latest_lookup_run(target: OutreachTarget) -> OutreachLookupRun | None:
    return target.lookup_runs.order_by("-created_at", "-id").first()


def pending_candidates(target: OutreachTarget) -> list[OutreachLookupCandidate]:
    return list(
        target.lookup_candidates.filter(
            status=OutreachLookupCandidate.Status.PENDING
        ).order_by("-created_at", "-id")
    )


def processed_candidates(
    target: OutreachTarget, *, limit: int = 10
) -> list[OutreachLookupCandidate]:
    return list(
        target.lookup_candidates.exclude(
            status=OutreachLookupCandidate.Status.PENDING
        ).order_by("-adopted_at", "-created_at", "-id")[:limit]
    )
