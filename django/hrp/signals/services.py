# ruff: noqa: RUF001, RUF002
"""市场信号领域服务：创建 / 版本化判断 / 审核 / 反馈留痕 / 转线索 / 统计。"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from hrp.audit.services import log_event
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import ModelOutputError
from hrp.integrations.llm import get_llm_client
from hrp.leads.importers import compute_dedup_key
from hrp.leads.models import LeadPost

from . import prompts
from . import validators
from .constants import ACTION_LABELS
from .constants import COMPANY_MAX
from .constants import CONTEXT_MAX
from .constants import ERROR_MAX
from .constants import FEEDBACK_MAX
from .constants import INTERVENTION_LABELS
from .constants import INTERVENTION_STATUS_LABELS
from .constants import JUDGMENT_AT_MAX
from .constants import JUDGMENT_CONTEXT_MAX
from .constants import NEXT_STEP_KIND_LABELS
from .constants import NOTE_MAX
from .constants import PRIORITIES
from .constants import PROMPT_VERSION
from .constants import PURPOSE_LABELS
from .constants import RAW_MATERIAL_MAX
from .constants import REVIEW_DECISIONS
from .constants import ROUTE_LABELS
from .constants import SCHEMA_VERSION
from .constants import SCOPE_LABELS
from .constants import SOURCE_URL_MAX
from .constants import STATE_LABELS
from .constants import TARGET_CUSTOMER_LABELS
from .constants import TITLE_MAX
from .errors import SignalError
from .models import MarketSignal
from .models import SignalAssessmentFeedback
from .models import SignalAssessmentRun

__all__ = [
    "SignalError",
    "add_feedback",
    "convert_to_lead",
    "create_signal",
    "review_run",
    "run_assessment",
    "signal_stats",
    "signals_queryset",
]


def _actor(user: Any) -> Any:
    return user if getattr(user, "is_authenticated", False) else None


def _snapshot(signal: MarketSignal) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        "material": signal.raw_material,
        "judgment_at": signal.judgment_at or None,
        "sources": signal.source_items,
        "client_context": signal.client_context or None,
        "team_context": signal.team_context or None,
    }
    digest = hashlib.sha256(
        json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    snapshot["input_hash"] = digest
    return snapshot


SOURCE_URL_LINE_RE = re.compile(r"^\s*(?:来源|来源链接|原文链接)\s*[:：]\s*(\S+)\s*$")


def split_source_url(raw_material: str) -> tuple[str, str]:
    """从信号原文剥离「来源：URL」行并返回 (清理后的原文, URL)。

    仅当该行是合法 http(s) URL（长度 ≤ SOURCE_URL_MAX、无空白）时才剥离并返回 URL；
    否则原样返回原文、URL 为空串（不误删普通文本）。
    """
    text = raw_material or ""
    lines = text.splitlines()
    kept: list[str] = []
    url = ""
    removed = False
    for line in lines:
        if not url:
            match = SOURCE_URL_LINE_RE.match(line)
            if match is not None:
                candidate = match.group(1).strip()
                valid = (
                    candidate.startswith(("http://", "https://"))
                    and len(candidate) <= SOURCE_URL_MAX
                    and not any(ch.isspace() for ch in candidate)
                )
                if valid:
                    url = candidate
                    removed = True
                    continue
        kept.append(line)
    if not removed:
        return text, ""
    cleaned = "\n".join(kept).strip("\n")
    return cleaned or text, url


def build_judgment_context(payload: Any) -> str:  # noqa: C901, PLR0912, PLR0915
    """把已采纳的判断输出整理成纯中文摘要（仅作后续线索 AI 比对的 LLM 参考上下文）。

    只输出中文标签与模型生成的中文文本，不携带英文枚举（如 in_scope / light_verify /
    identify_first），避免被线索侧的确定性关键词抽取当成关键词；该摘要不参与关键词、
    搜索查询与匹配分计算，只进入 LLM 提示词。
    """
    if not isinstance(payload, dict):
        return ""
    decision = payload.get("decision_path")
    assessment = payload.get("assessment")
    decision = decision if isinstance(decision, dict) else {}
    assessment = assessment if isinstance(assessment, dict) else {}
    lines: list[str] = []
    scope = str(assessment.get("scope") or "")
    if scope:
        lines.append(f"范围：{SCOPE_LABELS.get(scope, '未知')}")
    purposes = assessment.get("purposes")
    if isinstance(purposes, list) and purposes:
        labels = [PURPOSE_LABELS.get(str(p), str(p)) for p in purposes]
        lines.append("目的：" + "、".join(labels))
    actions = assessment.get("actions")
    if isinstance(actions, list) and actions:
        labels = [ACTION_LABELS.get(str(a), str(a)) for a in actions]
        lines.append("建议动作：" + "、".join(labels))
    summary = str(assessment.get("summary") or "").strip()
    if summary:
        lines.append(f"摘要：{summary}")
    if decision:
        raw_company = decision.get("company")
        company = raw_company if isinstance(raw_company, dict) else {}
        company_name = company.get("name")
        lines.append(
            "公司身份：" + (str(company_name) if company_name else "未确认（匿名）")
        )
    raw_target = decision.get("target_customer")
    target = raw_target if isinstance(raw_target, dict) else {}
    if target:
        status = str(target.get("status") or "")
        basis = str(target.get("basis") or "").strip()
        line = f"目标客户属性：{TARGET_CUSTOMER_LABELS.get(status, '未知')}"
        if basis:
            line += f"（{basis}）"
        lines.append(line)
    raw_investment = decision.get("investment")
    investment = raw_investment if isinstance(raw_investment, dict) else {}
    if investment:
        route = str(investment.get("route") or "")
        basis = str(investment.get("basis") or "").strip()
        line = f"投入路径：{ROUTE_LABELS.get(route, '待判断')}"
        if basis:
            line += f"（{basis}）"
        lines.append(line)
    intervention = payload.get("intervention")
    if isinstance(intervention, dict):
        parts: list[str] = []
        for key in ("demand", "headhunter", "supplier", "mandate"):
            raw_state = intervention.get(key)
            state = raw_state if isinstance(raw_state, dict) else {}
            status = str(state.get("status") or "")
            status_label = INTERVENTION_STATUS_LABELS.get(status, "未知")
            parts.append(f"{INTERVENTION_LABELS[key]}：{status_label}")
        lines.append("介入条件：" + "；".join(parts))
    step = payload.get("next_step")
    if isinstance(step, dict):
        kind = str(step.get("kind") or "")
        target_text = str(step.get("target") or "").strip()
        question = str(step.get("question") or "").strip()
        line = f"下一步（{NEXT_STEP_KIND_LABELS.get(kind, kind)}）"
        if target_text:
            line += f"：{target_text}"
        if question:
            line += f"；主问题：{question}"
        lines.append(line)
    raw_conditions = payload.get("change_conditions")
    conditions = raw_conditions if isinstance(raw_conditions, dict) else {}
    stop = [str(s) for s in (conditions.get("stop") or []) if str(s).strip()]
    restart = [str(s) for s in (conditions.get("restart") or []) if str(s).strip()]
    if stop:
        lines.append("停止条件：" + "；".join(stop))
    if restart:
        lines.append("重启条件：" + "；".join(restart))
    limitations = [str(x) for x in (payload.get("limitations") or []) if str(x).strip()]
    if limitations:
        lines.append("限制：" + "；".join(limitations))
    if not lines:
        return ""
    return "\n".join(lines)[:JUDGMENT_CONTEXT_MAX]


def create_signal(  # noqa: PLR0913
    *,
    user: Any,
    material: str,
    judgment_at: str = "",
    client_context: str = "",
    team_context: str = "",
    sources: list[dict[str, Any]] | None = None,
    team: Any = None,
) -> MarketSignal:
    """校验并创建市场信号；未给 sources 时自动生成 S1..Sn。"""
    normalized = validators.normalize_input(
        material=material,
        judgment_at=judgment_at or None,
        client_context=client_context or None,
        team_context=team_context or None,
        sources=sources,
    )
    raw_material = normalized["material"]
    if len(raw_material) > RAW_MATERIAL_MAX:
        msg = f"线索原文不能超过 {RAW_MATERIAL_MAX} 字。"
        raise SignalError(msg)
    for label, value in (
        ("客户背景", normalized["client_context"]),
        ("团队背景", normalized["team_context"]),
    ):
        if value and len(value) > CONTEXT_MAX:
            msg = f"{label}不能超过 {CONTEXT_MAX} 字。"
            raise SignalError(msg)
    if normalized["judgment_at"] and len(normalized["judgment_at"]) > JUDGMENT_AT_MAX:
        msg = f"判断时点不能超过 {JUDGMENT_AT_MAX} 字。"
        raise SignalError(msg)

    actor = _actor(user)
    with transaction.atomic():
        signal = MarketSignal.objects.create(
            team=team or getattr(user, "team", None),
            owner=actor,
            created_by=actor,
            raw_material=raw_material,
            judgment_at=normalized["judgment_at"] or "",
            source_items=normalized["sources"],
            client_context=normalized["client_context"] or "",
            team_context=normalized["team_context"] or "",
        )
        log_event(
            actor=actor,
            action="signal_create",
            obj=signal,
            after={
                "signal_id": signal.pk,
                "source_count": len(signal.source_items),
                "material_length": len(raw_material),
            },
        )
    return signal


def run_assessment(
    *,
    signal: MarketSignal,
    user: Any,
    llm: Any = None,
) -> SignalAssessmentRun:
    """运行一次信号判断：模型输出只作候选，经服务端校验后版本化落库。"""
    snapshot = _snapshot(signal)
    actor = _actor(user)
    previous = signal.runs.order_by("-version").first()
    version = (previous.version if previous else 0) + 1
    provider = ""
    model_name = ""
    output: dict[str, Any] = {}
    checks: list[str] = []
    error = ""
    status = SignalAssessmentRun.Status.FAILED
    try:
        llm_client = llm if llm is not None else get_llm_client()
        provider = str(
            getattr(llm_client, "name", "") or llm_client.__class__.__name__
        )[:50]
        model_name = str(getattr(llm_client, "model", "") or "")[:100]
        system, user_prompt = prompts.build_prompt(snapshot)
        raw = llm_client.chat_json(system, user_prompt)
        if not isinstance(raw, dict):
            msg = "模型返回内容不是 JSON 对象，请重试"
            raise LLMError(msg)  # noqa: TRY301
        checks = validators.validate_output(signal.source_items, raw)
        output = raw
        status = (
            SignalAssessmentRun.Status.NEEDS_REVISION
            if checks
            else SignalAssessmentRun.Status.GENERATED
        )
    except (LLMError, ModelOutputError) as exc:
        status = SignalAssessmentRun.Status.FAILED
        error = (str(exc) or "AI 判断服务暂不可用")[:ERROR_MAX]
        checks = []
        output = {}

    with transaction.atomic():
        run = SignalAssessmentRun.objects.create(
            signal=signal,
            version=version,
            input_snapshot=snapshot,
            output_payload=output,
            checks=checks,
            error=error,
            prompt_version=PROMPT_VERSION,
            schema_version=SCHEMA_VERSION,
            llm_provider=provider,
            model_name=model_name,
            status=status,
            review_status=SignalAssessmentRun.ReviewStatus.PENDING,
            created_by=actor,
        )
        action = (
            "signal_assessment_failed"
            if status == SignalAssessmentRun.Status.FAILED
            else "signal_assessment_run"
        )
        log_event(
            actor=actor,
            action=action,
            obj=signal,
            after={
                "run_id": run.pk,
                "version": version,
                "status": status,
                "check_count": len(checks),
                "llm_provider": provider,
            },
        )
    return run


def review_run(
    *,
    run: SignalAssessmentRun,
    user: Any,
    decision: str,
    note: str = "",
) -> SignalAssessmentRun:
    """人工审核：仅待审核且无校验错误的运行可采纳/驳回，且不可重复审核。"""
    if decision not in REVIEW_DECISIONS:
        msg = "审核结论不合法。"
        raise SignalError(msg)
    if run.review_status != SignalAssessmentRun.ReviewStatus.PENDING:
        msg = "该判断结果已审核，不能重复审核。"
        raise SignalError(msg)
    if not run.is_reviewable:
        msg = "仅待审核的判断结果可采纳或驳回。"
        raise SignalError(msg)
    note_text = (note or "").strip()
    if len(note_text) > NOTE_MAX:
        msg = f"审核备注不能超过 {NOTE_MAX} 字。"
        raise SignalError(msg)
    actor = _actor(user)
    with transaction.atomic():
        run.review_status = decision
        run.reviewed_by = actor
        run.reviewed_at = timezone.now()
        run.review_note = note_text
        run.save(
            update_fields=[
                "review_status",
                "reviewed_by",
                "reviewed_at",
                "review_note",
            ]
        )
        log_event(
            actor=actor,
            action="signal_assessment_review",
            obj=run.signal,
            after={
                "run_id": run.pk,
                "version": run.version,
                "decision": decision,
            },
        )
    return run


def add_feedback(
    *, run: SignalAssessmentRun, user: Any, text: str
) -> SignalAssessmentFeedback:
    """反馈留痕：不自动训练、不覆盖原运行、不触发模型。"""
    feedback_text = (text or "").strip()
    if not feedback_text:
        msg = "请填写反馈内容。"
        raise SignalError(msg)
    if len(feedback_text) > FEEDBACK_MAX:
        msg = f"反馈内容不能超过 {FEEDBACK_MAX} 字。"
        raise SignalError(msg)
    actor = _actor(user)
    with transaction.atomic():
        feedback = SignalAssessmentFeedback.objects.create(
            run=run,
            reviewer=actor,
            feedback_text=feedback_text,
            rules_changed=False,
        )
        log_event(
            actor=actor,
            action="signal_feedback_add",
            obj=run.signal,
            after={
                "run_id": run.pk,
                "feedback_id": feedback.pk,
                "version": run.version,
            },
        )
    return feedback


def convert_to_lead(  # noqa: PLR0913
    *,
    run: SignalAssessmentRun,
    user: Any,
    title: str = "",
    description: str = "",
    priority: str = "medium",
    confirmed_company: str = "",
) -> LeadPost:
    """把已采纳的判断转为线索（LeadPost）；幂等：同一信号只转一次。"""
    if run.review_status != SignalAssessmentRun.ReviewStatus.ADOPTED:
        msg = "请先采纳该判断结果，再转为线索。"
        raise SignalError(msg)
    if priority not in PRIORITIES:
        msg = "优先级不合法。"
        raise SignalError(msg)
    signal = run.signal
    if signal.lead_post_id:
        existing = signal.lead_post
        if existing is not None:
            return existing
    title_text = (title or "").strip()
    if not title_text:
        first_line = next(
            (line.strip() for line in signal.raw_material.splitlines() if line.strip()),
            "",
        )
        title_text = first_line[:60] or f"市场信号 {signal.pk}"
    if len(title_text) > TITLE_MAX:
        msg = f"线索标题不能超过 {TITLE_MAX} 字。"
        raise SignalError(msg)
    cleaned_material, source_url = split_source_url(signal.raw_material)
    description_text = (
        (description or "").strip() or cleaned_material or signal.raw_material
    )
    company_text = (confirmed_company or "").strip()
    if len(company_text) > COMPANY_MAX:
        msg = f"确认雇主不能超过 {COMPANY_MAX} 字。"
        raise SignalError(msg)
    actor = _actor(user)
    now = timezone.now()
    with transaction.atomic():
        lead = LeadPost.objects.create(
            team=signal.team,
            owner=signal.owner or actor,
            created_by=actor,
            source_kind=LeadPost.SourceKind.PASTE,
            source_url=source_url,
            title=title_text,
            description=description_text,
            raw_text=signal.raw_material[:RAW_MATERIAL_MAX],
            judgment_context=build_judgment_context(run.output_payload),
            dedup_key=compute_dedup_key(
                {
                    "external_id": f"signal-{signal.pk}",
                    "title": title_text,
                    "description": description_text,
                }
            ),
            priority=priority,
            status=(LeadPost.Status.CONFIRMED if company_text else LeadPost.Status.NEW),
            confirmed_company=company_text,
            confirmed_by=actor if company_text else None,
            confirmed_at=now if company_text else None,
        )
        signal.lead_post = lead
        signal.save(update_fields=["lead_post", "updated_at"])
        log_event(
            actor=actor,
            action="signal_convert_lead",
            obj=signal,
            after={"run_id": run.pk, "lead_id": lead.pk},
        )
    return lead


def signal_stats(user: Any) -> dict[str, int]:
    """按可见性统计各状态信号数（列表统计卡）。"""
    items = list(MarketSignal.objects.for_user(user).prefetch_related("runs"))
    stats: dict[str, int] = {"total": len(items)}
    for state in STATE_LABELS:
        stats[state] = 0
    for item in items:
        stats[item.state_code] = stats.get(item.state_code, 0) + 1
    return stats


def signals_queryset(user: Any, *, status: str = "", q: str = "") -> list[MarketSignal]:
    """可见信号列表（状态+关键词筛选；状态由最新运行派生，Python 侧过滤）。"""
    queryset = (
        MarketSignal.objects.for_user(user)
        .select_related("owner", "team", "lead_post")
        .prefetch_related("runs")
    )
    keyword = (q or "").strip()
    if keyword:
        queryset = queryset.filter(
            Q(raw_material__icontains=keyword)
            | Q(judgment_at__icontains=keyword)
            | Q(client_context__icontains=keyword)
            | Q(team_context__icontains=keyword)
        )
    items = list(queryset)
    if status in STATE_LABELS:
        items = [item for item in items if item.state_code == status]
    return items
