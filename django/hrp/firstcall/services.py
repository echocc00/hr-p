# ruff: noqa: RUF001, RUF002
"""首轮深度沟通 5 节点链路服务：生成、串联、过期传播、材料、判定回填。

- 每个节点是一个功能：显式输入快照 → 模型（假模型或 OpenAI 兼容网关）→ 强制对齐 →
  版本化落库 → 下游标记过期；
- 下游只消费上游的落库输出；上游最新行不存在或已过期时拒绝生成（400，不落行）；
- 模型/网关失败（``LLMError`` / ``ModelOutputError``）映射为 502 可读中文，不落半成品。
"""

from __future__ import annotations

import copy
from typing import Any

from django.db import IntegrityError
from django.db import transaction

from hrp.cases.models import Resume
from hrp.integrations.llm import LLMError
from hrp.integrations.llm import ModelOutputError
from hrp.integrations.llm import get_llm_client
from hrp.integrations.long_tasks import long_task_slot
from hrp.integrations.urls import is_http_url

from . import alignment
from . import prompts
from .constants import CREDIBILITIES
from .constants import DEFAULT_CREDIBILITY
from .constants import JD_PROMPT_MAX_CHARS
from .constants import MATERIAL_CONTENT_MAX_CHARS
from .constants import MATERIAL_TITLE_MAX_CHARS
from .constants import NO_JD_TEXT
from .constants import NODE_LABELS
from .constants import NODE_ORDER
from .constants import POINT_KEYS
from .constants import RESUME_PROMPT_MAX_CHARS
from .constants import SOURCE_TYPE_LABELS
from .constants import SOURCE_TYPES
from .constants import STRENGTHS
from .constants import VERDICTS
from .models import FirstCallMaterial
from .models import FirstCallNode

UPSTREAM: dict[str, list[str]] = {
    "resume_analysis": [],
    "web_research": [],
    "analysis": ["resume_analysis", "web_research"],
    "talking_points": ["resume_analysis", "web_research", "analysis"],
    "script": ["talking_points"],
}


def _transitive_dependents(node: str) -> list[str]:
    result: set[str] = set()
    frontier = {node}
    while frontier:
        current = frontier.pop()
        for candidate in NODE_ORDER:
            if current in UPSTREAM[candidate] and candidate not in result:
                result.add(candidate)
                frontier.add(candidate)
    return [later for later in NODE_ORDER if later in result]


DEPENDENTS: dict[str, list[str]] = {
    node: _transitive_dependents(node) for node in NODE_ORDER
}

EVIDENCE_MAX_CHARS = 2000
URL_MAX_CHARS = 500
STATUS_LABELS: dict[str, str] = {
    "missing": "未生成",
    "ready": "待生成",
    "generated": "已生成",
    "stale": "已过期",
}


class NodeError(Exception):
    """服务层可读错误（携带建议 HTTP 状态码）。"""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _latest_nodes(case: Any) -> dict[str, FirstCallNode]:
    latest: dict[str, FirstCallNode] = {}
    for row in FirstCallNode.objects.filter(case=case).order_by("-version", "-id"):
        latest.setdefault(row.node, row)
    return latest


def _latest_material_rows(case: Any) -> list[FirstCallMaterial]:
    return list(FirstCallMaterial.objects.filter(case=case).order_by("id"))


def _latest_resume_text(case: Any) -> str:
    rows = list(
        Resume.objects.filter(candidate__case=case).order_by("-is_primary", "-id")
    )
    for row in rows:
        if row.raw_text and row.raw_text.strip():
            return row.raw_text.strip()
    return ""


def _candidate_snapshot(case: Any) -> dict[str, str]:
    candidate = getattr(case, "candidate", None)
    if candidate is None:
        return {"name": "", "company": "", "position": ""}
    return {
        "name": candidate.name or "",
        "company": candidate.company or "",
        "position": candidate.position or "",
    }


def _material_entries(case: Any) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for index, material in enumerate(_latest_material_rows(case), start=1):
        entries.append(
            {
                "source_id": f"S{index}",
                "source_type": material.source_type,
                "source_type_label": SOURCE_TYPE_LABELS.get(
                    material.source_type, "其他"
                ),
                "title": material.title,
                "url": material.url or "",
                "content": (material.content or "")[:MATERIAL_CONTENT_MAX_CHARS],
                "credibility": material.credibility or DEFAULT_CREDIBILITY,
            }
        )
    return entries


def _fact_ids(output_payload: dict[str, Any]) -> list[str]:
    facts = output_payload.get("facts") or []
    return [
        str(fact["id"]) for fact in facts if isinstance(fact, dict) and fact.get("id")
    ]


def _check_prerequisites(
    *,
    case: Any,
    node: str,
    latest: dict[str, FirstCallNode],
    resume_text: str | None = None,
) -> None:
    if node == "resume_analysis":
        if not (resume_text or "").strip() and not _latest_resume_text(case):
            msg = "请先填写或上传简历文本"
            raise NodeError(msg)
        return
    if node == "web_research":
        if not FirstCallMaterial.objects.filter(case=case).exists():
            msg = "请先录入至少一条网搜/内线材料"
            raise NodeError(msg)
        return
    for upstream_key in UPSTREAM[node]:
        upstream_row = latest.get(upstream_key)
        label = NODE_LABELS[upstream_key]
        if upstream_row is None:
            msg = f"请先完成上游节点：{label}"
            raise NodeError(msg)
        if upstream_row.is_stale:
            msg = f"上游节点 {label} 已过期，请先重新生成上游"
            raise NodeError(msg)


def _upstream_refs(
    *, node: str, latest: dict[str, FirstCallNode]
) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for upstream_key in UPSTREAM[node]:
        upstream_row = latest[upstream_key]
        refs.append(
            {
                "node": upstream_key,
                "id": upstream_row.id,
                "version": upstream_row.version,
            }
        )
    return refs


def _build_input_payload(
    *,
    case: Any,
    node: str,
    latest: dict[str, FirstCallNode],
    resume_text: str | None,
    jd_text: str | None,
) -> dict[str, Any]:
    candidate = _candidate_snapshot(case)
    raw_jd = (jd_text if jd_text is not None else (case.jd_text or "")).strip()
    jd_value = raw_jd[:JD_PROMPT_MAX_CHARS] if raw_jd else NO_JD_TEXT

    if node == "resume_analysis":
        text = (resume_text or "").strip() or _latest_resume_text(case)
        return {
            "node": node,
            "candidate": candidate,
            "jd_text": jd_value,
            "resume_text": text[:RESUME_PROMPT_MAX_CHARS],
        }
    if node == "web_research":
        return {
            "node": node,
            "candidate": candidate,
            "jd_text": jd_value,
            "materials": _material_entries(case),
        }

    upstream_outputs = {
        upstream_key: latest[upstream_key].output_payload
        for upstream_key in UPSTREAM[node]
        if upstream_key in latest
    }
    if node in ("analysis", "talking_points"):
        fact_ids: list[str] = []
        for base_key in ("resume_analysis", "web_research"):
            if base_key in latest:
                fact_ids.extend(_fact_ids(latest[base_key].output_payload))
        return {
            "node": node,
            "candidate": candidate,
            "jd_text": jd_value,
            "upstream": upstream_outputs,
            "valid_fact_ids": fact_ids,
        }
    # script
    return {
        "node": node,
        "candidate": candidate,
        "upstream": upstream_outputs,
        "valid_point_keys": sorted(POINT_KEYS),
    }


def _align_output(
    *, node: str, raw: dict[str, Any], input_payload: dict[str, Any]
) -> dict[str, Any]:
    if node == "resume_analysis":
        return alignment.align_resume_analysis(raw)
    if node == "web_research":
        return alignment.align_web_research(raw, input_payload.get("materials") or [])
    if node == "analysis":
        return alignment.align_analysis(
            raw, set(input_payload.get("valid_fact_ids") or [])
        )
    if node == "talking_points":
        return alignment.align_talking_points(
            raw, set(input_payload.get("valid_fact_ids") or [])
        )
    return alignment.align_script(raw, POINT_KEYS)


def generate_node(
    *,
    case: Any,
    node: str,
    user: Any,
    resume_text: str | None = None,
    jd_text: str | None = None,
) -> FirstCallNode:
    """生成某节点的新版本；失败（缺料/跳步/过期/模型错误）抛 NodeError 且不落行。"""
    if node not in NODE_ORDER:
        msg = "未知节点"
        raise NodeError(msg, status=404)
    latest = _latest_nodes(case)
    _check_prerequisites(case=case, node=node, latest=latest, resume_text=resume_text)
    input_payload = _build_input_payload(
        case=case,
        node=node,
        latest=latest,
        resume_text=resume_text,
        jd_text=jd_text,
    )
    refs = _upstream_refs(node=node, latest=latest)

    system, user_prompt = prompts.build_prompt(node, input_payload)
    with long_task_slot(user=user):
        try:
            raw = get_llm_client().chat_json(system, user_prompt)
            output = _align_output(node=node, raw=raw, input_payload=input_payload)
        except (LLMError, ModelOutputError) as exc:
            raise NodeError(str(exc), status=502) from exc

    try:
        with transaction.atomic():
            previous = (
                FirstCallNode.objects.filter(case=case, node=node)
                .order_by("-version")
                .first()
            )
            version = (previous.version if previous else 0) + 1
            created = FirstCallNode.objects.create(
                case=case,
                node=node,
                version=version,
                input_payload=input_payload,
                output_payload=output,
                upstream_refs=refs,
                created_by=user,
            )
            stale_reason = f"上游 {NODE_LABELS[node]} 已更新到 v{version}"
            for dependent in DEPENDENTS[node]:
                dependent_latest = (
                    FirstCallNode.objects.filter(case=case, node=dependent)
                    .order_by("-version")
                    .first()
                )
                if dependent_latest is not None:
                    dependent_latest.is_stale = True
                    dependent_latest.stale_reason = stale_reason
                    dependent_latest.save(update_fields=["is_stale", "stale_reason"])
    except IntegrityError as exc:
        msg = "节点版本冲突，请重试"
        raise NodeError(msg, status=400) from exc
    return created


def add_material(  # noqa: PLR0913
    *,
    case: Any,
    user: Any,
    source_type: str,
    title: str,
    content: str,
    url: str = "",
    credibility: str = DEFAULT_CREDIBILITY,
) -> FirstCallMaterial:
    """录入一条网搜/内线材料（校验枚举与长度上限）。"""
    if source_type not in SOURCE_TYPES:
        msg = "材料来源类型不合法"
        raise NodeError(msg)
    credibility_value = (credibility or "").strip() or DEFAULT_CREDIBILITY
    if credibility_value not in CREDIBILITIES:
        msg = "可信度只能是 高/中/低"
        raise NodeError(msg)
    title_text = (title or "").strip()
    if not title_text:
        msg = "材料标题不能为空"
        raise NodeError(msg)
    if len(title_text) > MATERIAL_TITLE_MAX_CHARS:
        msg = f"材料标题过长（最多 {MATERIAL_TITLE_MAX_CHARS} 字）"
        raise NodeError(msg)
    content_text = (content or "").strip()
    if not content_text:
        msg = "材料内容不能为空"
        raise NodeError(msg)
    if len(content_text) > MATERIAL_CONTENT_MAX_CHARS:
        msg = f"材料内容过长（最多 {MATERIAL_CONTENT_MAX_CHARS} 字）"
        raise NodeError(msg)
    url_text = (url or "").strip()
    if len(url_text) > URL_MAX_CHARS:
        msg = "材料链接过长（最多 500 字）"
        raise NodeError(msg)
    if url_text and not is_http_url(url_text, max_length=URL_MAX_CHARS):
        msg = "材料链接必须以 http:// 或 https:// 开头且包含有效主机名"
        raise NodeError(msg)
    return FirstCallMaterial.objects.create(
        case=case,
        source_type=source_type,
        title=title_text,
        content=content_text,
        url=url_text,
        credibility=credibility_value,
        created_by=user,
    )


def delete_material(*, case: Any, material_id: int) -> None:
    """删除当前案件的材料；不属于当前案件一律 404。"""
    try:
        material = FirstCallMaterial.objects.get(pk=material_id, case=case)
    except FirstCallMaterial.DoesNotExist as exc:
        msg = "材料不存在"
        raise NodeError(msg, status=404) from exc
    material.delete()


def _validate_point_updates(updates: Any) -> dict[str, dict[str, str]]:
    if not isinstance(updates, dict) or not updates:
        msg = "没有需要保存的判定"
        raise NodeError(msg)
    validated: dict[str, dict[str, str]] = {}
    for key, change in updates.items():
        key_text = str(key)
        if key_text not in POINT_KEYS:
            msg = "存在未知要点 key"
            raise NodeError(msg)
        if not isinstance(change, dict):
            msg = "判定数据格式不合法"
            raise NodeError(msg)
        verdict = str(change.get("verdict", "")).strip()
        if verdict not in VERDICTS:
            msg = "判定只能是 命中/排除/待确认"
            raise NodeError(msg)
        strength = str(change.get("strength", "") or "").strip()
        if strength and strength not in STRENGTHS:
            msg = "强度只能是 强/中/弱 或留空"
            raise NodeError(msg)
        evidence = str(change.get("evidence", "") or "").strip()
        if len(evidence) > EVIDENCE_MAX_CHARS:
            msg = f"证据过长（最多 {EVIDENCE_MAX_CHARS} 字）"
            raise NodeError(msg)
        validated[key_text] = {
            "verdict": verdict,
            "strength": strength,
            "evidence": evidence,
        }
    return validated


def update_talking_points(*, case: Any, updates: dict[str, Any]) -> FirstCallNode:
    """回填沟通要点判定（原地更新当前版本 output_payload，不新建版本、幂等）。"""
    validated = _validate_point_updates(updates)
    node_row = (
        FirstCallNode.objects.filter(case=case, node="talking_points")
        .order_by("-version")
        .first()
    )
    if node_row is None:
        msg = "请先生成沟通要点"
        raise NodeError(msg)

    payload = copy.deepcopy(node_row.output_payload or {})
    found: set[str] = set()
    for group in ("motivations", "resistances"):
        for point in payload.get(group) or []:
            if not isinstance(point, dict):
                continue
            key = str(point.get("key", ""))
            if key in validated:
                point.update(validated[key])
                found.add(key)
    if found != set(validated):
        msg = "要点不存在于当前沟通要点版本"
        raise NodeError(msg)

    node_row.output_payload = payload
    node_row.save(update_fields=["output_payload"])
    return node_row


def _upstream_ready(
    *,
    node: str,
    has_resume: bool,
    has_materials: bool,
    latest: dict[str, FirstCallNode],
) -> bool:
    if node == "resume_analysis":
        return has_resume
    if node == "web_research":
        return has_materials
    return all(
        latest.get(upstream) is not None and not latest[upstream].is_stale
        for upstream in UPSTREAM[node]
    )


def _node_status_and_reason(
    *,
    node: str,
    row: FirstCallNode | None,
    ready: bool,
    latest: dict[str, FirstCallNode],
) -> tuple[str, str]:
    if row is not None and row.is_stale:
        return "stale", row.stale_reason or "上游已更新，请重新生成"
    if row is not None:
        return "generated", ""
    if ready:
        return "ready", ""
    if node == "resume_analysis":
        return "missing", "请先填写或上传简历文本"
    if node == "web_research":
        return "missing", "请先录入至少一条网搜/内线材料"
    missing_cols = [NODE_LABELS[up] for up in UPSTREAM[node] if latest.get(up) is None]
    return "missing", "请先完成上游节点：" + "、".join(missing_cols)


def chain_state(case: Any) -> dict[str, Any]:
    """返回 5 节点链路状态（供模板渲染与测试断言）。"""
    latest = _latest_nodes(case)
    has_resume = bool(_latest_resume_text(case))
    has_materials = FirstCallMaterial.objects.filter(case=case).exists()

    upstream_ready = {
        node: _upstream_ready(
            node=node,
            has_resume=has_resume,
            has_materials=has_materials,
            latest=latest,
        )
        for node in NODE_ORDER
    }
    statuses: dict[str, str] = {}
    reasons: dict[str, str] = {}
    items: list[dict[str, Any]] = []
    for node in NODE_ORDER:
        row = latest.get(node)
        status, reason = _node_status_and_reason(
            node=node, row=row, ready=upstream_ready[node], latest=latest
        )
        statuses[node] = status
        reasons[node] = reason
        refs = (
            [
                {
                    **ref,
                    "label": NODE_LABELS.get(
                        str(ref.get("node", "")), str(ref.get("node", ""))
                    ),
                }
                for ref in (row.upstream_refs or [])
                if isinstance(ref, dict)
            ]
            if row is not None
            else []
        )
        items.append(
            {
                "key": node,
                "label": NODE_LABELS[node],
                "status": status,
                "status_label": STATUS_LABELS[status],
                "latest": row,
                "ready": upstream_ready[node],
                "upstream_labels": [NODE_LABELS[up] for up in UPSTREAM[node]],
                "refs": refs,
            }
        )

    return {
        "items": items,
        "by_key": latest,
        "statuses": statuses,
        "ready": upstream_ready,
        "reasons": reasons,
        "labels": NODE_LABELS,
        "upstream": UPSTREAM,
        "status_labels": STATUS_LABELS,
    }
