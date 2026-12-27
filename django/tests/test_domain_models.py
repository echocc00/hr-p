from __future__ import annotations

import pytest
from django.db import IntegrityError

from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.callprep.models import CallPrep
from hrp.callprep.models import CallPrepItem
from hrp.cases.models import Candidate
from hrp.cases.models import Case
from hrp.cases.models import Resume
from hrp.diagnosis.models import Diagnosis
from hrp.diagnosis.models import DiagnosisItem
from hrp.feedback.models import Feedback
from hrp.firstcall.models import FirstCallBrief
from hrp.firstcall.models import FirstCallMaterial
from hrp.firstcall.models import FirstCallNode
from hrp.firstcall.models import FirstCallPoint
from hrp.integrations.models import IntegrationConfig
from hrp.recording.models import Recording
from hrp.recording.models import Transcript
from hrp.rubric.models import RubricCriterion
from hrp.rubric.models import RubricVersion
from hrp.verdict.models import Verdict

pytestmark = pytest.mark.django_db


@pytest.fixture
def base():
    team = Team.objects.create(name="华东一组", code="east")
    owner = User.objects.create_user(username="owner1", team=team)
    case = Case.objects.create(
        team=team,
        owner=owner,
        code="C-100",
        title="猎头顾问岗位",
        jd_text="岗位职责...",
    )
    return {"team": team, "owner": owner, "case": case}


def test_all_domain_models_have_labels_and_can_be_created(base):
    owner = base["owner"]
    case = base["case"]

    version = RubricVersion.objects.create(
        name="猎头辅导评分表",
        version="v1",
        status=RubricVersion.Status.PUBLISHED,
        checksum="abc123",
        created_by=owner,
    )
    criterion = RubricCriterion.objects.create(
        version=version,
        key="trust",
        title="建立信任",
        description="首轮沟通是否建立信任",
        weight=3,
        order=1,
        is_required=True,
    )
    candidate = Candidate.objects.create(
        case=case,
        name="张三",
        company="某科技",
        position="后端工程师",
        phone="13800000000",
        email="candidate@example.com",
        source="内推",
    )
    resume = Resume.objects.create(
        candidate=candidate,
        file_name="张三.pdf",
        raw_text="简历文本",
        parsed={"skills": ["Python"]},
        is_primary=True,
    )
    diagnosis = Diagnosis.objects.create(
        case=case,
        version=1,
        summary="诊断摘要",
        created_by=owner,
    )
    diagnosis_item = DiagnosisItem.objects.create(
        diagnosis=diagnosis,
        dimension="动机",
        finding="对成长空间敏感",
        evidence="候选人提到希望带团队",
        suggestion="深挖带团队诉求",
        decision=DiagnosisItem.Decision.PENDING,
        order=1,
    )
    callprep = CallPrep.objects.create(case=case, version=1, created_by=owner)
    callprep_item = CallPrepItem.objects.create(
        callprep=callprep,
        section="开场",
        content="自我介绍并说明通话目的",
        order=1,
    )
    recording = Recording.objects.create(
        case=case,
        uploaded_by=owner,
        file_name="call-01.m4a",
        duration_seconds=1800,
    )
    transcript = Transcript.objects.create(
        recording=recording,
        text="通话转写文本",
        segments=[{"start": 0, "end": 5, "text": "你好"}],
        language="zh",
    )
    verdict = Verdict.objects.create(
        case=case,
        round_no=1,
        decision=Verdict.Decision.ADVANCE,
        summary="推荐推进",
        reason="动机与能力匹配",
        confirmed_by=owner,
    )
    material = FirstCallMaterial.objects.create(
        case=case,
        source_type=FirstCallMaterial.SourceType.WEB_PERSON,
        title="岗位 JD",
        content="JD 正文",
        url="https://example.com/jd",
        created_by=owner,
    )
    node = FirstCallNode.objects.create(
        case=case,
        node=FirstCallNode.NodeKey.RESUME_ANALYSIS,
        version=1,
        input_payload={"resume_text": "简历文本"},
        output_payload={"candidate_snapshot": "候选人速览"},
        created_by=owner,
    )
    brief = FirstCallBrief.objects.create(
        case=case,
        version=1,
        payload={"generated": False},
        created_by=owner,
    )
    point = FirstCallPoint.objects.create(
        brief=brief,
        kind=FirstCallPoint.Kind.MOTIVATION,
        key="growth",
        name="成长空间",
        basis="候选人提到希望带团队",
        light_question="你对下一站最看重什么?",
        deep_question="如果团队规模不扩张, 你怎么看?",
        hit_signal="主动提到晋升路径",
        leverage="强调技术负责人路径",
        strength=4,
        evidence_quote="我希望两年内带团队",
        order=1,
    )
    feedback = Feedback.objects.create(
        case=case,
        author=owner,
        content="首轮沟通节奏不错",
        rating=5,
    )
    integration = IntegrationConfig.objects.create(
        provider=IntegrationConfig.Provider.LLM,
        name="主力模型",
        endpoint="https://api.example.com/v1",
        api_key_env="HRP_LLM_API_KEY",
        is_enabled=False,
    )

    for obj, label in [
        (version, "rubric.RubricVersion"),
        (criterion, "rubric.RubricCriterion"),
        (candidate, "cases.Candidate"),
        (resume, "cases.Resume"),
        (diagnosis, "diagnosis.Diagnosis"),
        (diagnosis_item, "diagnosis.DiagnosisItem"),
        (callprep, "callprep.CallPrep"),
        (callprep_item, "callprep.CallPrepItem"),
        (recording, "recording.Recording"),
        (transcript, "recording.Transcript"),
        (verdict, "verdict.Verdict"),
        (material, "firstcall.FirstCallMaterial"),
        (node, "firstcall.FirstCallNode"),
        (brief, "firstcall.FirstCallBrief"),
        (point, "firstcall.FirstCallPoint"),
        (feedback, "feedback.Feedback"),
        (integration, "integrations.IntegrationConfig"),
    ]:
        assert obj._meta.label == label  # noqa: SLF001
        assert str(obj) != ""

    case.refresh_from_db()
    assert case.status == Case.Status.ACTIVE
    assert case.jd_text == "岗位职责..."


def test_rubric_version_unique_name_version(base):
    RubricVersion.objects.create(name="表A", version="v1")
    with pytest.raises(IntegrityError):
        RubricVersion.objects.create(name="表A", version="v1")


def test_rubric_criterion_unique_version_key(base):
    version = RubricVersion.objects.create(name="表B", version="v1")
    RubricCriterion.objects.create(version=version, key="k1", title="维度1")
    with pytest.raises(IntegrityError):
        RubricCriterion.objects.create(version=version, key="k1", title="维度1")


def test_case_unique_team_code(base):
    team = base["team"]
    Case.objects.create(team=team, owner=base["owner"], code="C-200", title="案件A")
    with pytest.raises(IntegrityError):
        Case.objects.create(team=team, owner=base["owner"], code="C-200", title="案件B")


def test_first_call_brief_unique_case_version(base):
    case = base["case"]
    FirstCallBrief.objects.create(case=case, version=2)
    with pytest.raises(IntegrityError):
        FirstCallBrief.objects.create(case=case, version=2)


def test_first_call_point_unique_brief_kind_key(base):
    brief = FirstCallBrief.objects.create(case=base["case"], version=3)
    FirstCallPoint.objects.create(
        brief=brief,
        kind=FirstCallPoint.Kind.MOTIVATION,
        key="growth",
        name="成长空间",
    )
    with pytest.raises(IntegrityError):
        FirstCallPoint.objects.create(
            brief=brief,
            kind=FirstCallPoint.Kind.MOTIVATION,
            key="growth",
            name="成长空间",
        )


def test_first_call_material_source_choices_and_credibility_default(base):
    case = base["case"]
    material = FirstCallMaterial.objects.create(
        case=case,
        source_type=FirstCallMaterial.SourceType.INTERNAL,
        title="内线消息",
        content="团队近期有调整",
    )
    assert material.credibility == "中"
    assert [c[0] for c in FirstCallMaterial.SourceType.choices] == [
        "web_person",
        "web_company",
        "market",
        "internal",
        "social_platform",
        "other",
    ]
    assert FirstCallMaterial.SourceType.SOCIAL_PLATFORM.label == "社交平台"
    credibility_field = FirstCallMaterial._meta.get_field("credibility")  # noqa: SLF001
    assert [c[0] for c in credibility_field.choices] == [
        "高",
        "中",
        "低",
    ]


def test_first_call_node_unique_case_node_version(base):
    case = base["case"]
    FirstCallNode.objects.create(
        case=case,
        node=FirstCallNode.NodeKey.RESUME_ANALYSIS,
        version=1,
    )
    with pytest.raises(IntegrityError):
        FirstCallNode.objects.create(
            case=case,
            node=FirstCallNode.NodeKey.RESUME_ANALYSIS,
            version=1,
        )
