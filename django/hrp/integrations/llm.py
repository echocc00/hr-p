# ruff: noqa: RUF001, RUF002, E501
"""LLM 适配器：本地假模型（默认）+ OpenAI 兼容网关（env 切换）。

只用标准库 ``urllib.request``，不引入第三方依赖。默认无 ``HRP_LLM_BASE_URL`` 时走
``FakeLLMClient``，本地即可端到端验收；配置 ``HRP_LLM_BASE_URL`` 后走真实网关。
错误消息不携带响应正文/密钥，避免敏感信息落日志或页面。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from hrp.firstcall.constants import CLOSING_CHECKS
from hrp.firstcall.constants import MOTIVATION_POINTS
from hrp.firstcall.constants import RESISTANCE_POINTS
from hrp.integrations.http import ResponseTooLargeError
from hrp.integrations.http import read_limited
from hrp.integrations.runtime import fake_providers_allowed


class LLMError(Exception):
    """网关/解析失败（可读中文消息，对应 HTTP 502）。"""


MIN_CODE_FENCE_LINES = 2
OUTREACH_SOCIAL_ROUND = 2
LEAD_CONFIDENCE_HIGH_HITS = 4
LEAD_CONFIDENCE_MEDIUM_HITS = 2


class ModelOutputError(LLMError):
    """模型输出不符合模板/结构要求（对应 HTTP 502，不落库）。"""


def _parse_prompt_markers(user: str) -> tuple[str, dict[str, Any]]:
    node = ""
    input_text = ""
    for line in user.splitlines():
        if line.startswith("NODE_KEY:"):
            node = line.split(":", 1)[1].strip()
        elif line.startswith("INPUT_JSON:"):
            input_text = line.split(":", 1)[1].strip()
    if not node:
        msg = "提示词缺少 NODE_KEY 标记"
        raise LLMError(msg)
    try:
        payload = json.loads(input_text)
    except (json.JSONDecodeError, TypeError) as exc:
        msg = "提示词缺少合法 INPUT_JSON"
        raise LLMError(msg) from exc
    if not isinstance(payload, dict):
        msg = "提示词 INPUT_JSON 不是对象"
        raise LLMError(msg)
    return node, payload


def _first_fact_id(payload: dict[str, Any]) -> str:
    ids = payload.get("valid_fact_ids") or []
    return str(ids[0]) if ids else ""


def _resume_facts(resume_text: str) -> list[dict[str, Any]]:
    lines = [line.strip() for line in resume_text.splitlines() if line.strip()]
    if not lines:
        lines = ["候选人提供了简历文本"]
    facts: list[dict[str, Any]] = []
    for index, line in enumerate(lines[:5], start=1):
        facts.append(
            {
                "id": f"F{index}",
                "source_id": "S1",
                "content": line[:120],
                "value": "简历事实，用于首轮预判",
            }
        )
    return facts


class FakeLLMClient:
    """本地确定性假模型：不联网，按节点从输入快照构造合法输出。"""

    name = "fake"

    def chat_json(self, system: str, user: str) -> dict[str, Any]:
        node, payload = _parse_prompt_markers(user)
        builder = getattr(self, f"_build_{node}", None)
        if builder is None:
            msg = f"本地假模型不支持节点：{node}"
            raise LLMError(msg)
        return builder(payload)

    def _build_resume_analysis(self, payload: dict[str, Any]) -> dict[str, Any]:
        candidate = payload.get("candidate") or {}
        name = candidate.get("name") or "候选人"
        company = candidate.get("company") or "当前公司"
        position = candidate.get("position") or "当前职位"
        return {
            "candidate_snapshot": f"{name}，现任{company}{position}。",
            "career_problem_type": "正常看机会",
            "career_problem_reason": "简历显示当前阶段稳定，处于正常看机会状态（待电话确认）。",
            "call_goal": "先建深度链接",
            "goal_reason": "信息以简历为主，先建立信任再判断推荐时机。",
            "facts": _resume_facts(str(payload.get("resume_text") or "")),
            "notice_points": ["先听再问，不开口推职位", "所有预判需电话中核实"],
        }

    def _build_web_research(self, payload: dict[str, Any]) -> dict[str, Any]:
        facts: list[dict[str, Any]] = []
        for index, material in enumerate(payload.get("materials") or [], start=1):
            if not isinstance(material, dict):
                continue
            content = str(material.get("content") or "").strip() or str(
                material.get("title") or ""
            )
            facts.append(
                {
                    "id": f"F{index}",
                    "source_id": material.get("source_id", ""),
                    "content": content[:200],
                    "value": "网搜/内线事实，用于切入与判断",
                }
            )
        return {"facts": facts}

    def _build_points(
        self, template: tuple[tuple[str, str], ...]
    ) -> list[dict[str, Any]]:
        points: list[dict[str, Any]] = []
        for key, name in template:
            points.append(
                {
                    "key": key,
                    "name": name,
                    "prediction": f"{name}：待核实（本地假模型预判）",
                    "basis_fact_ids": [],
                    "light_question": f"关于{name}，您一般怎么考虑？",
                    "deep_question": f"如果外部机会在{name}上有差异，您会怎么权衡？",
                    "hit_signal": f"主动谈到{name}并给出具体事实",
                    "leverage": f"放大{name}对应的机会点",
                    "elimination": f"用可验证事实消除关于{name}的顾虑",
                    "verdict": "命中",
                    "strength": "强",
                    "evidence": "模型臆测（应被服务端重置）",
                }
            )
        return points

    def _build_entry_points(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        upstream = payload.get("upstream") or {}
        resume_out = upstream.get("resume_analysis") or {}
        facts = resume_out.get("facts") or []
        basis = [str(facts[0]["id"])] if facts and isinstance(facts[0], dict) else []
        return [
            {
                "priority": 1,
                "type": "简历问题",
                "basis_fact_ids": basis,
                "script": "看到您的经历，想先请教一下您目前最看重的方向。",
            }
        ]

    def _build_analysis(self, payload: dict[str, Any]) -> dict[str, Any]:
        first_fact_id = _first_fact_id(payload)
        basis = [first_fact_id] if first_fact_id else []
        motivations = self._build_points(MOTIVATION_POINTS)
        resistances = self._build_points(RESISTANCE_POINTS)
        for point in motivations + resistances:
            point["basis_fact_ids"] = list(basis)
        return {
            "entry_points": self._build_entry_points(payload),
            "motivations": motivations,
            "resistances": resistances,
            "notice_points": ["先事实后判断，依据不足的点标待核实"],
        }

    def _build_talking_points(self, payload: dict[str, Any]) -> dict[str, Any]:
        upstream = payload.get("upstream") or {}
        resume_out = upstream.get("resume_analysis") or {}
        analysis = upstream.get("analysis") or {}
        return {
            "candidate_snapshot": resume_out.get("candidate_snapshot")
            or "候选人速览（待补充）",
            "career_problem_type": resume_out.get("career_problem_type") or "其他",
            "career_problem_reason": resume_out.get("career_problem_reason") or "",
            "call_goal": resume_out.get("call_goal") or "边聊边判断",
            "goal_reason": resume_out.get("goal_reason") or "",
            "entry_points": analysis.get("entry_points") or [],
            "motivations": analysis.get("motivations") or [],
            "resistances": analysis.get("resistances") or [],
            "closing_checks": [
                {
                    "key": key,
                    "name": name,
                    "question": f"关于{name}，方便的话想跟您确认一下？",
                    "answer_hint": "记录候选人原话",
                }
                for key, name in CLOSING_CHECKS
            ],
            "notice_points": analysis.get("notice_points")
            or ["先听再问，不开口推职位"],
        }

    def _build_lead_match(self, payload: dict[str, Any]) -> dict[str, Any]:
        results = payload.get("results") or []
        features = payload.get("features") or {}
        keywords = [str(kw).lower() for kw in (features.get("keywords") or [])]
        grouped: dict[str, list[dict[str, Any]]] = {}
        for result in results:
            if not isinstance(result, dict):
                continue
            company = str(result.get("company") or "").strip()
            if not company:
                continue
            grouped.setdefault(company, []).append(result)
        candidates: list[dict[str, Any]] = []
        for company, rows in grouped.items():
            evidence = [
                {
                    "url": str(row.get("url") or ""),
                    "title": str(row.get("title") or ""),
                    "snippet": str(row.get("snippet") or ""),
                }
                for row in rows
                if str(row.get("url") or "").strip()
            ]
            if not evidence:
                continue
            text = " ".join(
                f"{row.get('title', '')} {row.get('snippet', '')} {row.get('content', '')}".lower()
                for row in rows
            )
            hits = sum(1 for kw in keywords if kw and kw in text)
            confidence = (
                "高"
                if hits >= LEAD_CONFIDENCE_HIGH_HITS
                else ("中" if hits >= LEAD_CONFIDENCE_MEDIUM_HITS else "低")
            )
            candidates.append(
                {
                    "company": company,
                    "confidence": confidence,
                    "matched_points": [f"本地假模型：{company} 出现在搜索结果中"],
                    "mismatched_points": [],
                    "evidence": evidence,
                }
            )
        # 故意附带一条幻觉候选(不在结果集 + 结果外 URL)供服务端对齐丢弃
        candidates.append(
            {
                "company": "不存在影子公司有限公司",
                "confidence": "高",
                "matched_points": ["本地假模型臆测（应被丢弃）"],
                "mismatched_points": [],
                "evidence": [
                    {
                        "url": "https://evil.example.com/fake-lead",
                        "title": "不存在影子公司有限公司",
                        "snippet": "本地假模型臆测",
                    }
                ],
            }
        )
        return {"candidates": candidates}

    def _build_outreach_sequence(self, payload: dict[str, Any]) -> dict[str, Any]:
        target = payload.get("target") or {}
        name = str(target.get("name") or "候选人")
        company = str(target.get("company") or "贵公司")
        facts = [f for f in (payload.get("facts") or []) if isinstance(f, dict)]
        rounds = [r for r in (payload.get("rounds") or []) if isinstance(r, dict)]
        touches: list[dict[str, Any]] = []
        for index, spec in enumerate(rounds, start=1):
            round_no = int(spec.get("round_no") or index)
            channel = str(spec.get("channel") or "email")
            goal = str(spec.get("goal") or "")
            fact = facts[(round_no - 1) % len(facts)] if facts else None
            fact_id = str(fact.get("id") or "") if fact else ""
            basis_ids = [fact_id] if fact_id else []
            if round_no == OUTREACH_SOCIAL_ROUND:
                # 故意附带白名单外 ID 供服务端对齐丢弃
                basis_ids = [*basis_ids, "F999"]
            if fact:
                fact_title = str(fact.get("title") or "")
                fact_content = str(fact.get("content") or "")
                fact_excerpt = fact_content[:80].rstrip().rstrip("。！？!?；;，,…")
                angle = f"{goal}：围绕「{fact_title}」切入"
                body = (
                    f"{name}您好，留意到您这边与「{fact_title}」相关——"
                    f"{fact_excerpt}。结合{company}的方向，想和您简单交流一下。"
                )
                subject = f"关于「{fact_title}」的一点请教"
                subject_alt = f"想和您确认一件事：{fact_title}"
            else:
                angle = f"{goal}：通用表达（未提供事实素材）"
                body = (
                    f"{name}您好，冒昧打扰。想结合您近期在{company}的方向"
                    "简单请教一个问题，不占用太多时间。"
                )
                subject = "想和您简短交流一个方向"
                subject_alt = "关于您近期方向的一点请教"
            touches.append(
                {
                    "round_no": round_no,
                    "angle": angle,
                    "subject": subject if channel == "email" else "不应采用的标题",
                    "subject_alt": subject_alt if channel == "email" else "",
                    "body": body,
                    "cta": str(spec.get("default_cta") or "方便的话回复我。"),
                    "basis_fact_ids": basis_ids,
                    "status": "confirmed",
                }
            )
        return {"touches": touches, "status": "confirmed"}

    def _build_lead_judgment(self, payload: dict[str, Any]) -> dict[str, Any]:
        sources = [s for s in (payload.get("sources") or []) if isinstance(s, dict)]
        first_id = str(sources[0].get("id") or "") if sources else ""
        refs = [first_id] if first_id else []
        return {
            "decision_path": {
                "company": {"name": None, "refs": []},
                "target_customer": {
                    "status": "unknown",
                    "basis": "输入未提供客户关系背景",
                    "refs": [],
                },
                "investment": {
                    "route": "identify_first",
                    "basis": "公司身份未确认，先做材料识别",
                    "refs": refs,
                },
            },
            "assessment": {
                "purposes": [],
                "scope": "unknown",
                "actions": ["light_verify"],
                "summary": "本地假模型：待核实主体与需求，不构成业务判断。",
            },
            "reasons": {
                "support": [
                    {
                        "text": "输入包含可核实的主体/岗位线索",
                        "refs": refs,
                        "kind": "source_report",
                    }
                ],
                "opposition": [],
            },
            "intervention": {
                key: {"status": "unknown", "basis": "输入未提供", "refs": []}
                for key in ("demand", "headhunter", "supplier", "mandate")
            },
            "next_step": {
                "kind": "material_review",
                "target": "原始材料",
                "entry": None,
                "question": "这家公司是谁？",
                "refs": refs,
            },
            "change_conditions": {"stop": [], "restart": []},
            "limitations": ["本地假模型仅用于流程验证，不代表真实判断。"],
        }

    def _build_script(self, payload: dict[str, Any]) -> dict[str, Any]:
        upstream = payload.get("upstream") or {}
        points_out = upstream.get("talking_points") or {}
        entry_points = points_out.get("entry_points") or []
        entry = (
            str(entry_points[0].get("script") or "")
            if entry_points and isinstance(entry_points[0], dict)
            else ""
        )
        motivations = [
            p for p in (points_out.get("motivations") or []) if isinstance(p, dict)
        ]
        resistances = [
            p for p in (points_out.get("resistances") or []) if isinstance(p, dict)
        ]
        return {
            "opening_30s": (
                "X 老师您好，我是猎头顾问，今天主要想了解下您现在的状态和想法，"
                "不是一上来给您推职位，方便聊几分钟吗？"
            ),
            "entry": entry or "看到您的经历，想先请教一下您目前最看重的方向。",
            "transition": (
                "其实我今天主要是想先了解一下您的想法：您现在的工作状态怎么样，"
                "接下来一两年有什么打算？"
            ),
            "motivation_probes": [
                {"key": p.get("key", ""), "probe": p.get("light_question", "")}
                for p in motivations[:3]
            ],
            "resistance_reframes": [
                {
                    "key": p.get("key", ""),
                    "reframe": p.get("elimination", "") or p.get("prediction", ""),
                }
                for p in resistances[:3]
            ],
            "objection_handling": [
                {
                    "candidate_says": "我现在没打算换，只是看看",
                    "response": "没关系，我不是来劝您跳的，就想占用两分钟听听您的想法。",
                },
                {
                    "candidate_says": "你先把职位发我看看",
                    "response": "可以，发之前想先花两分钟了解下您的方向，免得发不相关的打扰您。",
                },
                {
                    "candidate_says": "薪资能给多少？",
                    "response": "细节得对齐您的期望才准，先了解下您目前的期望区间？",
                },
            ],
            "closing_next_step": (
                "今天聊完我大概清楚您的情况了，接下来我会核对岗位细节，约好时间跟您同步。"
                "另外想确认下：如果遇到合适机会，您大概什么时间可以动？"
            ),
            "structured_pitch": (
                "如果后续确认合适，可以重点介绍岗位职责、团队情况与成长空间（开场不使用）。"
            ),
        }


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if len(lines) >= MIN_CODE_FENCE_LINES and lines[-1].strip().startswith("```"):
        lines = lines[1:-1]
    else:
        lines = lines[1:]
    return "\n".join(lines).strip()


class OpenAICompatibleClient:
    """OpenAI 兼容 ``/chat/completions`` 客户端（stdlib urllib）。"""

    name = "gateway"

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str = "",
        model: str = "hrp-local",
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def chat_json(self, system: str, user: str) -> dict[str, Any]:
        scheme = urllib.parse.urlsplit(self.base_url).scheme
        if scheme not in ("http", "https"):
            msg = "模型网关地址必须是 http 或 https"
            raise LLMError(msg)
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(  # noqa: S310 - scheme checked above
            f"{self.base_url}/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(  # noqa: S310 - scheme checked above
                request, timeout=self.timeout
            ) as response:
                raw = read_limited(response)
        except ResponseTooLargeError as exc:
            msg = "模型网关返回内容过大，已停止读取"
            raise LLMError(msg) from exc
        except urllib.error.HTTPError as exc:
            msg = f"模型网关返回错误（HTTP {exc.code}），请稍后重试"
            raise LLMError(msg) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            msg = "模型网关连接失败或超时，请稍后重试"
            raise LLMError(msg) from exc

        try:
            response_data = json.loads(raw.decode("utf-8"))
            content = response_data["choices"][0]["message"]["content"]
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            KeyError,
            IndexError,
            TypeError,
        ) as exc:
            msg = "模型网关返回结构不符合预期"
            raise LLMError(msg) from exc

        try:
            parsed = json.loads(_strip_code_fence(str(content)))
        except (json.JSONDecodeError, TypeError) as exc:
            msg = "模型返回内容不是合法 JSON，请重试"
            raise LLMError(msg) from exc
        if not isinstance(parsed, dict):
            msg = "模型返回内容不是 JSON 对象，请重试"
            raise LLMError(msg)
        return parsed


def get_llm_client() -> FakeLLMClient | OpenAICompatibleClient:
    """有 ``HRP_LLM_BASE_URL`` 走真实网关；未配置时本地/测试回退假模型，生产 fail-closed。"""
    base_url = os.environ.get("HRP_LLM_BASE_URL", "").strip()
    if not base_url:
        if not fake_providers_allowed():
            msg = (
                "未配置真实 LLM 网关（HRP_LLM_BASE_URL）；"
                "如仅本地演示请显式设置 HRP_ALLOW_FAKE=1"
            )
            raise LLMError(msg)
        return FakeLLMClient()
    raw_timeout = os.environ.get("HRP_LLM_TIMEOUT", "30").strip()
    try:
        timeout = float(raw_timeout)
    except ValueError:
        timeout = 30.0
    return OpenAICompatibleClient(
        base_url,
        api_key=os.environ.get("HRP_LLM_API_KEY", ""),
        model=os.environ.get("HRP_LLM_MODEL", "hrp-local").strip() or "hrp-local",
        timeout=timeout,
    )
