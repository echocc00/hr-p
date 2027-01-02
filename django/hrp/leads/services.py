# ruff: noqa: RUF001, RUF002
"""职位线索领域服务：导入/去重、AI 比对、雇主确认、优先级、转案件。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from hrp.audit.services import log_event
from hrp.cases.models import Case
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import ModelOutputError
from hrp.integrations.llm import get_llm_client
from hrp.integrations.long_tasks import long_task_slot

from . import alignment
from . import prompts
from .constants import COMPANY_MAX_CHARS
from .constants import DESCRIPTION_PROMPT_MAX_CHARS
from .constants import JUDGMENT_CONTEXT_PROMPT_MAX
from .constants import PRIORITIES
from .constants import SEARCH_RESULT_LIMIT
from .constants import STATUS_LABELS
from .errors import LeadError
from .features import build_search_queries
from .features import extract_features
from .importers import LeadImportError
from .importers import compute_dedup_key
from .importers import parse_posts
from .link_import import fetch_url_posts
from .models import EmployerCandidate
from .models import LeadMatchRun
from .models import LeadPost
from .search_providers import SearchError
from .search_providers import get_search_provider

__all__ = [
    "ImportResult",
    "LeadError",
    "LeadImportError",
    "confirm_candidate",
    "confirm_manual_company",
    "convert_to_case",
    "exclude_candidate",
    "exclude_lead",
    "import_posts",
    "latest_run",
    "lead_stats",
    "leads_queryset",
    "match_lead",
    "set_priority",
]

MAX_COLLECTED_RESULTS = 15
MAX_RAW_TEXT_CHARS = 20_000
MAX_RAW_PAYLOAD_VALUE_CHARS = 4_000


@dataclass
class ImportResult:
    imported: int
    duplicates: int
    total: int


def _existing_dedup_keys(*, team: Any, owner: Any, keys: list[str]) -> set[str]:
    if not keys:
        return set()
    queryset = LeadPost.objects.filter(dedup_key__in=keys)
    if team is not None:
        queryset = queryset.filter(team=team)
    else:
        queryset = queryset.filter(team__isnull=True, owner=owner)
    return set(queryset.values_list("dedup_key", flat=True))


def _bounded_raw_text(raw_text: str) -> str:
    """限制单行保存的导入原文长度，避免大原文整批复制。"""
    if len(raw_text) <= MAX_RAW_TEXT_CHARS:
        return raw_text
    return f"{raw_text[:MAX_RAW_TEXT_CHARS]}…（已截断）"


def _compact_raw_payload(item: dict[str, Any]) -> dict[str, Any]:
    """限制单行 raw_payload 字符串字段长度（不修改传入的解析结果）。"""
    compact: dict[str, Any] = {}
    for key, value in item.items():
        if isinstance(value, str) and len(value) > MAX_RAW_PAYLOAD_VALUE_CHARS:
            compact[key] = f"{value[:MAX_RAW_PAYLOAD_VALUE_CHARS]}…"
        else:
            compact[key] = value
    return compact


def import_posts(
    *,
    raw_text: str,
    source_kind: str,
    user: Any,
    team: Any = None,
    fetcher: Any = None,
) -> ImportResult:
    """解析并导入职位线索；缺标题/缺正文整批拒绝，重复按 dedup_key 跳过。"""
    if source_kind == "url":
        items = fetch_url_posts(raw_text, fetcher=fetcher)
    else:
        items = parse_posts(raw_text, source_kind)
    resolved_team = team if team is not None else getattr(user, "team", None)
    owner = user if getattr(user, "is_authenticated", False) else None
    total = len(items)
    imported = 0
    duplicates = 0
    raw_text_stored = _bounded_raw_text((raw_text or "").strip())
    with transaction.atomic():
        keys = [compute_dedup_key(item) for item in items]
        existing = _existing_dedup_keys(team=resolved_team, owner=owner, keys=keys)
        seen: set[str] = set()
        for item, key in zip(items, keys, strict=True):
            if key in existing or key in seen:
                duplicates += 1
                continue
            seen.add(key)
            is_first_imported = imported == 0
            LeadPost.objects.create(
                team=resolved_team,
                owner=owner,
                created_by=owner,
                source_kind=source_kind,
                source_url=item.get("source_url", ""),
                external_id=item.get("external_id", ""),
                title=item.get("title", ""),
                publisher=item.get("publisher", ""),
                city=item.get("city", ""),
                salary=item.get("salary", ""),
                experience=item.get("experience", ""),
                education=item.get("education", ""),
                description=item.get("description", ""),
                published_at=item.get("published_at", ""),
                raw_text=raw_text_stored if is_first_imported else "",
                raw_payload=_compact_raw_payload(item),
                dedup_key=key,
                status=LeadPost.Status.NEW,
                priority=LeadPost.Priority.MEDIUM,
            )
            imported += 1
        log_event(
            actor=owner,
            action="lead_import",
            after={
                "source_kind": source_kind,
                "total": total,
                "imported": imported,
                "duplicates": duplicates,
            },
        )
    return ImportResult(imported=imported, duplicates=duplicates, total=total)


def latest_run(lead: LeadPost) -> LeadMatchRun | None:
    return LeadMatchRun.objects.filter(lead=lead).order_by("-version", "-id").first()


def _collect_results(provider: Any, queries: list[str]) -> list[dict[str, str]]:
    collected: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for query in queries:
        try:
            batch = provider.search(query, limit=SEARCH_RESULT_LIMIT)
        except SearchError as exc:
            raise LeadError(exc.message, status=502) from exc
        if not isinstance(batch, list):
            msg = "搜索网关返回结构不符合预期"
            raise LeadError(msg, status=502)
        for item in batch:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            collected.append(
                {
                    "title": str(item.get("title") or "").strip(),
                    "url": url,
                    "snippet": str(item.get("snippet") or "").strip(),
                    "content": str(item.get("content") or "").strip(),
                    "company": str(item.get("company") or "").strip(),
                }
            )
            if len(collected) >= MAX_COLLECTED_RESULTS:
                return collected
    return collected


def match_lead(
    *,
    lead: LeadPost,
    user: Any,
    search_provider: Any = None,
    llm: Any = None,
) -> LeadMatchRun:
    """运行一次 AI 比对：特征 → 多查询搜索 → 规则分 → LLM 对齐 → 版本化落库。"""
    if not (lead.description or "").strip():
        msg = "线索缺少 JD 正文，无法比对"
        raise LeadError(msg)
    features = extract_features(
        title=lead.title,
        description=lead.description,
        city=lead.city,
        education=lead.education,
        experience=lead.experience,
    )
    queries = build_search_queries(features, city=lead.city, title=lead.title)
    try:
        provider = (
            search_provider if search_provider is not None else get_search_provider()
        )
        llm_client = llm if llm is not None else get_llm_client()
    except (SearchError, LLMError) as exc:
        message = getattr(exc, "message", None) or str(exc) or "AI 比对服务暂不可用"
        raise LeadError(message, status=getattr(exc, "status", 502)) from exc
    with long_task_slot(user=user):
        results = _collect_results(provider, queries)
        input_payload = {
            "node": "lead_match",
            "lead": {
                "title": lead.title,
                "city": lead.city,
                "publisher": lead.publisher,
                "education": lead.education,
                "experience": lead.experience,
                "description": lead.description[:DESCRIPTION_PROMPT_MAX_CHARS],
            },
            "judgment_context": (lead.judgment_context or "").strip()[
                :JUDGMENT_CONTEXT_PROMPT_MAX
            ],
            "features": features,
            "queries": queries,
            "results": results,
        }
        system, user_prompt = prompts.build_prompt(input_payload)
        try:
            raw = llm_client.chat_json(system, user_prompt)
            candidates = alignment.align_llm_candidates(raw, results, features)
        except (LLMError, ModelOutputError) as exc:
            raise LeadError(str(exc), status=502) from exc

    provider_name = str(getattr(provider, "name", "") or provider.__class__.__name__)[
        :50
    ]
    llm_name = str(getattr(llm_client, "name", "") or llm_client.__class__.__name__)[
        :50
    ]
    with transaction.atomic():
        previous = LeadMatchRun.objects.filter(lead=lead).order_by("-version").first()
        version = (previous.version if previous else 0) + 1
        run = LeadMatchRun.objects.create(
            lead=lead,
            version=version,
            provider=provider_name,
            llm_provider=llm_name,
            queries=queries,
            input_snapshot=input_payload,
            result_count=len(results),
            candidate_count=len(candidates),
            created_by=user if getattr(user, "is_authenticated", False) else None,
        )
        for item in candidates:
            EmployerCandidate.objects.create(
                run=run,
                lead=lead,
                company=item["company"][:COMPANY_MAX_CHARS],
                confidence=item["confidence"],
                score=item["score"],
                rank=item["rank"],
                matched_points=item["matched_points"],
                mismatched_points=item["mismatched_points"],
                evidence=item["evidence"],
                status=EmployerCandidate.Status.PENDING,
            )
        if candidates and lead.status == LeadPost.Status.NEW:
            lead.status = LeadPost.Status.PENDING_CONFIRM
            lead.save(update_fields=["status", "updated_at"])
        log_event(
            actor=user if getattr(user, "is_authenticated", False) else None,
            action="lead_match",
            obj=lead,
            after={
                "run_id": run.pk,
                "version": version,
                "provider": provider_name,
                "llm_provider": llm_name,
                "result_count": len(results),
                "candidate_count": len(candidates),
            },
        )
    return run


def _get_candidate(lead: LeadPost, candidate_id: int) -> EmployerCandidate:
    candidate = EmployerCandidate.objects.filter(pk=candidate_id, lead=lead).first()
    if candidate is None:
        msg = "候选雇主不存在"
        raise LeadError(msg, status=404)
    return candidate


def confirm_candidate(
    *, lead: LeadPost, candidate_id: int, user: Any
) -> EmployerCandidate:
    """顾问确认某候选雇主：同线索其余候选排他，线索进入已确认雇主。"""
    candidate = _get_candidate(lead, candidate_id)
    if lead.status == LeadPost.Status.CONVERTED:
        msg = "线索已转案件，不能再修改确认雇主"
        raise LeadError(msg)
    actor = user if getattr(user, "is_authenticated", False) else None
    with transaction.atomic():
        candidate.status = EmployerCandidate.Status.CONFIRMED
        candidate.save(update_fields=["status"])
        EmployerCandidate.objects.filter(
            lead=lead,
            status__in=[
                EmployerCandidate.Status.PENDING,
                EmployerCandidate.Status.CONFIRMED,
            ],
        ).exclude(pk=candidate.pk).update(status=EmployerCandidate.Status.EXCLUDED)
        lead.confirmed_company = candidate.company
        lead.confirmed_candidate = candidate
        lead.confirmed_by = actor
        lead.confirmed_at = timezone.now()
        lead.status = LeadPost.Status.CONFIRMED
        lead.save(
            update_fields=[
                "confirmed_company",
                "confirmed_candidate",
                "confirmed_by",
                "confirmed_at",
                "status",
                "updated_at",
            ]
        )
        log_event(
            actor=actor,
            action="lead_confirm",
            obj=lead,
            after={"candidate_id": candidate.pk, "company": candidate.company},
        )
    return candidate


def exclude_candidate(
    *, lead: LeadPost, candidate_id: int, user: Any
) -> EmployerCandidate:
    """排除某候选雇主；已确认候选不能直接排除（需先改选/手工确认）。"""
    candidate = _get_candidate(lead, candidate_id)
    if (
        candidate.status == EmployerCandidate.Status.CONFIRMED
        or lead.confirmed_candidate_id == candidate.pk
    ):
        msg = "已确认的候选雇主不能排除，请先改选其他候选或手工确认"
        raise LeadError(msg)
    candidate.status = EmployerCandidate.Status.EXCLUDED
    candidate.save(update_fields=["status"])
    log_event(
        actor=user if getattr(user, "is_authenticated", False) else None,
        action="lead_candidate_exclude",
        obj=lead,
        after={"candidate_id": candidate.pk, "company": candidate.company},
    )
    return candidate


def confirm_manual_company(*, lead: LeadPost, company: str, user: Any) -> LeadPost:
    """顾问手工确认雇主公司名（不用候选卡）。"""
    company_text = (company or "").strip()
    if not company_text:
        msg = "请填写确认的雇主名称"
        raise LeadError(msg)
    if len(company_text) > COMPANY_MAX_CHARS:
        msg = f"雇主名称过长（最多 {COMPANY_MAX_CHARS} 字）"
        raise LeadError(msg)
    if lead.status == LeadPost.Status.CONVERTED:
        msg = "线索已转案件，不能再修改确认雇主"
        raise LeadError(msg)
    actor = user if getattr(user, "is_authenticated", False) else None
    with transaction.atomic():
        EmployerCandidate.objects.filter(
            lead=lead, status=EmployerCandidate.Status.CONFIRMED
        ).update(status=EmployerCandidate.Status.EXCLUDED)
        lead.confirmed_company = company_text
        lead.confirmed_candidate = None
        lead.confirmed_by = actor
        lead.confirmed_at = timezone.now()
        lead.status = LeadPost.Status.CONFIRMED
        lead.save(
            update_fields=[
                "confirmed_company",
                "confirmed_candidate",
                "confirmed_by",
                "confirmed_at",
                "status",
                "updated_at",
            ]
        )
        log_event(
            actor=actor,
            action="lead_confirm_manual",
            obj=lead,
            after={"company": company_text},
        )
    return lead


def set_priority(*, lead: LeadPost, priority: str, user: Any) -> LeadPost:
    value = (priority or "").strip()
    if value not in PRIORITIES:
        msg = "优先级不合法（只能是 高/中/低）"
        raise LeadError(msg)
    lead.priority = value
    lead.save(update_fields=["priority", "updated_at"])
    log_event(
        actor=user if getattr(user, "is_authenticated", False) else None,
        action="lead_priority",
        obj=lead,
        after={"priority": value},
    )
    return lead


def exclude_lead(*, lead: LeadPost, user: Any) -> LeadPost:
    if lead.status == LeadPost.Status.CONVERTED:
        msg = "已转案件的线索不能排除"
        raise LeadError(msg)
    lead.status = LeadPost.Status.EXCLUDED
    lead.save(update_fields=["status", "updated_at"])
    log_event(
        actor=user if getattr(user, "is_authenticated", False) else None,
        action="lead_exclude",
        obj=lead,
    )
    return lead


def convert_to_case(*, lead: LeadPost, user: Any) -> Case:
    """把已确认雇主的线索转成带 JD 的案件（幂等：重复调用返回同一案件）。"""
    if lead.converted_case_id:
        converted = lead.converted_case
        if converted is not None:
            return converted
    company = (lead.confirmed_company or "").strip()
    if not company:
        msg = "请先确认雇主后再转为案件"
        raise LeadError(msg)
    actor = user if getattr(user, "is_authenticated", False) else None
    with transaction.atomic():
        base_code = f"LEAD-{lead.pk:04d}"
        code = base_code
        suffix = 2
        while Case.objects.filter(team=lead.team, code=code).exists():
            code = f"{base_code}-{suffix}"
            suffix += 1
        case = Case.objects.create(
            team=lead.team,
            owner=actor if actor is not None else lead.owner,
            code=code,
            title=f"{company} · {lead.title}"[:200],
            jd_text=lead.description,
            stage=Case.Stage.PROFILE,
            status=Case.Status.ACTIVE,
        )
        lead.converted_case = case
        lead.status = LeadPost.Status.CONVERTED
        lead.save(update_fields=["converted_case", "status", "updated_at"])
        log_event(
            actor=actor,
            action="lead_convert",
            obj=lead,
            after={"case_id": case.pk, "case_code": code},
        )
    return case


def lead_stats(user: Any) -> dict[str, int]:
    """按可见性统计线索状态与优先级计数（列表统计卡）。"""
    queryset = LeadPost.objects.for_user(user)
    return {
        "total": queryset.count(),
        "new": queryset.filter(status=LeadPost.Status.NEW).count(),
        "pending_confirm": queryset.filter(
            status=LeadPost.Status.PENDING_CONFIRM
        ).count(),
        "confirmed": queryset.filter(status=LeadPost.Status.CONFIRMED).count(),
        "converted": queryset.filter(status=LeadPost.Status.CONVERTED).count(),
        "excluded": queryset.filter(status=LeadPost.Status.EXCLUDED).count(),
        "high_priority": queryset.filter(priority=LeadPost.Priority.HIGH).count(),
    }


def leads_queryset(
    user: Any,
    *,
    status: str = "",
    priority: str = "",
    q: str = "",
) -> Any:
    queryset = LeadPost.objects.for_user(user).select_related(
        "owner", "team", "converted_case", "confirmed_candidate"
    )
    if status in STATUS_LABELS:
        queryset = queryset.filter(status=status)
    if priority in PRIORITIES:
        queryset = queryset.filter(priority=priority)
    keyword = (q or "").strip()
    if keyword:
        queryset = queryset.filter(
            Q(title__icontains=keyword)
            | Q(publisher__icontains=keyword)
            | Q(confirmed_company__icontains=keyword)
            | Q(city__icontains=keyword)
            | Q(description__icontains=keyword)
        )
    return queryset
