# ruff: noqa: RUF001, RUF002, RUF003, E501
"""前置信号判断摘要（judgment_context）只作 LLM 上下文：不进入关键词抽取、查询与评分。"""

from __future__ import annotations

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.integrations.llm import FakeLLMClient
from hrp.leads import services as lead_services
from hrp.leads.features import build_search_queries
from hrp.leads.features import extract_features
from hrp.leads.models import LeadPost
from hrp.signals import prompts as signal_prompts
from hrp.signals import services as signal_services
from hrp.signals.services import build_judgment_context
from hrp.signals.services import split_source_url

pytestmark = pytest.mark.django_db

JUDGMENT_CONTEXT_MAX = 2000

SIGNAL_MATERIAL = (
    "标题：期货 AI 应用负责人（猎头发布）\n"
    "城市：上海\n"
    "职位描述：华东某期货公司总部拟新设 AI 应用团队，负责期货业务场景的机器学习与算法落地；"
    "要求熟悉期货/衍生品业务，具备模型工程与线上落地经验，3 年以上相关经验，硕士学历。"
)

JUDGMENT_CONTEXT = (
    "范围：范围内\n"
    "建议动作：只核实决定性未知\n"
    "投入路径：先识别公司身份（公司身份未确认）\n"
    "下一步（材料核实）：定位具体期货公司法人主体；主问题：这家公司是谁？"
)


@pytest.fixture
def org():
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(
        username="consultant", team=team, data_scope=DataScope.SELF
    )
    return {"team": team, "user": user}


def _make_lead(org, **overrides) -> LeadPost:
    fields = {
        "team": org["team"],
        "owner": org["user"],
        "created_by": org["user"],
        "source_kind": "paste",
        "title": "期货 AI 应用负责人（猎头发布）",
        "city": "上海",
        "education": "硕士",
        "experience": "3-5年",
        "description": (
            "华东某期货公司总部拟新设 AI 应用团队，负责期货业务场景的机器学习与算法落地；"
            "要求熟悉期货/衍生品业务，具备模型工程与线上落地经验，3 年以上相关经验，硕士学历。"
        ),
        "dedup_key": f"ctx-{LeadPost.objects.count()}-{overrides.get('judgment_context', '')[:4]}",
    }
    fields.update(overrides)
    return LeadPost.objects.create(**fields)


class _RecordingLLM:
    name = "recording"
    model = "recording"

    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def chat_json(self, system: str, user: str):
        self.calls.append((system, user))
        return FakeLLMClient().chat_json(system, user)


# ── build_judgment_context：纯中文摘要，不含英文枚举 ─────────────────────


def test_build_judgment_context_from_fake_lead_judgment_has_no_enum_tokens():
    signal = signal_services.create_signal(user=None, material=SIGNAL_MATERIAL)  # type: ignore[arg-type]
    system, user = signal_prompts.build_prompt(
        {
            "material": signal.raw_material,
            "judgment_at": None,
            "sources": signal.source_items,
            "client_context": None,
            "team_context": None,
        }
    )
    payload = FakeLLMClient().chat_json(system, user)
    context = build_judgment_context(payload)
    assert "范围：" in context
    assert "建议动作：" in context
    assert "投入路径：" in context
    for token in (
        "in_scope",
        "light_verify",
        "identify_first",
        "source_report",
        "material_review",
        "not_applicable",
    ):
        assert token not in context
    assert len(context) <= JUDGMENT_CONTEXT_MAX


def test_build_judgment_context_empty_payload_returns_empty():
    assert build_judgment_context(None) == ""
    assert build_judgment_context({}) == ""
    assert build_judgment_context({"untouched": True}) == ""


# ── convert_to_lead 自动写入中文摘要 ─────────────────────────────────────


def test_convert_to_lead_fills_judgment_context_chinese_summary(org):
    signal = signal_services.create_signal(user=org["user"], material=SIGNAL_MATERIAL)
    run = signal_services.run_assessment(
        signal=signal, user=org["user"], llm=FakeLLMClient()
    )
    signal_services.review_run(run=run, user=org["user"], decision="adopted")
    lead = signal_services.convert_to_lead(run=run, user=org["user"])
    assert lead.judgment_context
    assert "范围：" in lead.judgment_context
    assert "建议动作：" in lead.judgment_context
    assert "投入路径：" in lead.judgment_context
    assert "in_scope" not in lead.judgment_context
    assert "light_verify" not in lead.judgment_context
    assert "identify_first" not in lead.judgment_context
    # 线索正文仍是信号原文，摘要不拼进 JD（不参与确定性特征抽取）
    assert "范围：" not in lead.description
    assert lead.description == SIGNAL_MATERIAL


# ── match_lead：摘要只进 LLM 上下文，不进关键词/查询/评分 ────────────────


def test_judgment_context_does_not_change_features_queries_or_scores(org):
    plain = _make_lead(org)
    with_ctx = _make_lead(org, judgment_context=JUDGMENT_CONTEXT)

    run_plain = lead_services.match_lead(
        lead=plain,
        user=org["user"],
        search_provider=lead_services.get_search_provider(),
        llm=lead_services.get_llm_client(),
    )
    run_ctx = lead_services.match_lead(
        lead=with_ctx,
        user=org["user"],
        search_provider=lead_services.get_search_provider(),
        llm=lead_services.get_llm_client(),
    )

    expected_features = extract_features(
        title=plain.title,
        description=plain.description,
        city=plain.city,
        education=plain.education,
        experience=plain.experience,
    )
    expected_queries = build_search_queries(
        expected_features, city=plain.city, title=plain.title
    )
    assert run_ctx.input_snapshot["features"] == expected_features
    assert (
        run_ctx.input_snapshot["features"]["keywords"] == expected_features["keywords"]
    )
    assert "scope" not in run_ctx.input_snapshot["features"]["keywords"]
    assert "role" not in run_ctx.input_snapshot["features"]["keywords"]
    assert run_ctx.input_snapshot["queries"] == expected_queries
    assert run_ctx.input_snapshot["queries"] == run_plain.input_snapshot["queries"]
    assert run_ctx.input_snapshot["results"] == run_plain.input_snapshot["results"]

    def _cand_rows(run):
        return [
            (c.company, c.confidence, c.score, c.rank)
            for c in run.candidates.order_by("rank")
        ]

    assert _cand_rows(run_ctx) == _cand_rows(run_plain)
    assert run_ctx.candidate_count == run_plain.candidate_count


def test_judgment_context_is_in_llm_prompt_only(org):
    lead = _make_lead(org, judgment_context=JUDGMENT_CONTEXT)
    llm = _RecordingLLM()
    run = lead_services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=lead_services.get_search_provider(),
        llm=llm,
    )
    assert len(llm.calls) == 1
    system, user_prompt = llm.calls[0]
    assert "judgment_context" in system
    assert JUDGMENT_CONTEXT.splitlines()[0] in user_prompt
    assert "先识别公司身份" in user_prompt
    assert run.input_snapshot["judgment_context"] == JUDGMENT_CONTEXT
    # 摘要没有混进 JD/正文/关键词
    assert "先识别公司身份" not in run.input_snapshot["lead"]["description"]
    assert "先识别公司身份" not in " ".join(run.input_snapshot["features"]["keywords"])


def test_empty_judgment_context_sends_empty_payload_value(org):
    lead = _make_lead(org)
    llm = _RecordingLLM()
    run = lead_services.match_lead(
        lead=lead,
        user=org["user"],
        search_provider=lead_services.get_search_provider(),
        llm=llm,
    )
    assert run.input_snapshot["judgment_context"] == ""


def test_lead_detail_page_shows_judgment_context(client, org):
    lead = _make_lead(org, judgment_context=JUDGMENT_CONTEXT)
    client.force_login(org["user"])
    body = client.get(f"/leads/{lead.pk}/").content.decode()
    assert "data-judgment-context" in body
    assert "前置信号判断摘要" in body
    assert "先识别公司身份" in body
    assert "不进入关键词抽取" in body


# ── 信号原文来源 URL 剥离到 source_url ───────────────────────────────────


def test_split_source_url_variants():
    text = "标题：某岗位\n来源：https://example.com/a?x=1\n职位描述：负责算法"
    cleaned, url = split_source_url(text)
    assert url == "https://example.com/a?x=1"
    assert cleaned == "标题：某岗位\n职位描述：负责算法"
    assert "来源" not in cleaned

    # 半角冒号 / 来源链接 别名 / 尾部空格
    cleaned2, url2 = split_source_url("正文\n来源链接:  https://example.com/b  \n尾巴")
    assert url2 == "https://example.com/b"
    assert cleaned2 == "正文\n尾巴"

    # 非法 scheme 不剥离、不设 URL
    for bad in (
        "来源：ftp://example.com/a",
        "来源：javascript:alert(1)",
        "来源：不是链接",
    ):
        kept, kept_url = split_source_url(f"正文\n{bad}\n尾巴")
        assert kept_url == ""
        assert bad in kept

    # 超长 URL 不剥离
    long_url = "https://example.com/" + "a" * 500
    kept, kept_url = split_source_url(f"正文\n来源：{long_url}")
    assert kept_url == ""
    assert long_url in kept

    # 无来源行时原样返回
    plain = "标题：某岗位\n职位描述：负责算法"
    assert split_source_url(plain) == (plain, "")


def _adopted_run(org, material: str):
    signal = signal_services.create_signal(user=org["user"], material=material)
    run = signal_services.run_assessment(
        signal=signal, user=org["user"], llm=FakeLLMClient()
    )
    signal_services.review_run(run=run, user=org["user"], decision="adopted")
    return run


def test_convert_to_lead_strips_source_url_line_into_source_url(org):
    material = (
        "标题：期货 AI 应用负责人（猎头发布）\n"
        "城市：上海\n"
        "来源：https://example.com/compare/lead-signal-001\n"
        "职位描述：华东某期货公司总部拟新设 AI 应用团队，负责机器学习与算法落地。"
    )
    run = _adopted_run(org, material)
    lead = signal_services.convert_to_lead(run=run, user=org["user"])
    assert lead.source_url == "https://example.com/compare/lead-signal-001"
    assert "https://example.com/compare/lead-signal-001" not in lead.description
    assert "来源：" not in lead.description
    assert "标题：期货 AI 应用负责人（猎头发布）" in lead.description
    assert "职位描述：华东某期货公司总部拟新设 AI 应用团队" in lead.description
    assert lead.description.startswith(
        "标题：期货 AI 应用负责人（猎头发布）\n城市：上海\n职位描述："
    )
    # 原文归档保留完整原文（含来源行）
    assert lead.raw_text == material
    # 摘要与来源 URL 都不污染 line keywords
    features = extract_features(
        title=lead.title,
        description=lead.description,
        city=lead.city,
        education=lead.education,
        experience=lead.experience,
    )
    keywords = features["keywords"]
    for token in ("https", "example.com", "compare", "lead", "signal"):
        assert token not in keywords
    assert keywords == ["期货", "算法", "机器学习", "ai"]


def test_convert_to_lead_without_url_keeps_material_and_empty_source_url(org):
    run = _adopted_run(org, SIGNAL_MATERIAL)
    lead = signal_services.convert_to_lead(run=run, user=org["user"])
    assert lead.source_url == ""
    assert lead.description == SIGNAL_MATERIAL


def test_convert_to_lead_invalid_source_url_not_stripped(org):
    material = "标题：某岗位\n来源：javascript:alert(1)\n职位描述：负责期货算法落地。"
    run = _adopted_run(org, material)
    lead = signal_services.convert_to_lead(run=run, user=org["user"])
    assert lead.source_url == ""
    assert "来源：javascript:alert(1)" in lead.description


def test_convert_to_lead_stripped_lead_keywords_match_manual_import(org):
    """同信息经「信号→转线索」后关键词/查询与手动粘贴导入一致（无 URL token）。"""
    material = (
        "标题：期货 AI 应用负责人（猎头发布）\n"
        "城市：上海\n"
        "来源：https://example.com/compare/lead-signal-001\n"
        "职位描述：华东某期货公司总部拟新设 AI 应用团队，负责期货业务场景的机器学习与算法落地；"
        "要求熟悉期货/衍生品业务，具备模型工程与线上落地经验，3 年以上相关经验，硕士学历。"
    )
    run = _adopted_run(org, material)
    lead = signal_services.convert_to_lead(
        run=run, user=org["user"], title="期货 AI 应用负责人（猎头发布）"
    )
    assert lead.source_url == "https://example.com/compare/lead-signal-001"
    assert "https" not in lead.description
    features = extract_features(
        title=lead.title,
        description=lead.description,
        city=lead.city,
        education=lead.education,
        experience=lead.experience,
    )
    assert "https" not in features["keywords"]
    assert "example.com" not in features["keywords"]
    queries = build_search_queries(features, city=lead.city, title=lead.title)
    assert "https" not in " ".join(queries)
    assert features["city"] == "上海"
