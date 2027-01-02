# ruff: noqa: RUF001
from __future__ import annotations

import os

from django.conf import settings
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import transaction

from hrp.accounts.models import DataScope
from hrp.accounts.models import Role
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.cases.models import Candidate
from hrp.cases.models import Case
from hrp.cases.models import Resume
from hrp.leads.importers import compute_dedup_key
from hrp.leads.importers import parse_posts
from hrp.leads.models import LeadPost
from hrp.outreach.models import OutreachFact
from hrp.outreach.models import OutreachTarget
from hrp.rubric.models import RubricCriterion
from hrp.rubric.models import RubricVersion
from hrp.signals.models import MarketSignal

DEMO_LEAD_PASTE = """标题：量化研究员（猎头发布）
发布猎头：某头部期货资管（匿名猎头）
城市：上海
薪资：40-60K
经验：3-5年
学历：硕士
来源：https://example.com/liepin/seed-quant-001
职位描述：
负责期货、期权量化策略研究与交易模型开发。
熟悉 Python 与数据分析，3 年以上相关经验，硕士学历。
---
标题：期货研究员（猎头发布）
发布猎头：某期货公司（匿名猎头）
城市：上海
薪资：25-40K
经验：1-3年
学历：本科
来源：https://example.com/liepin/seed-research-002
职位描述：负责期货品种研究、交易策略支持与研究报告撰写，熟悉商品期货与基本面分析。
"""

DEMO_SIGNAL_MATERIAL = (
    "合成脱敏演示信号：华东某期货公司总部拟新设 AI 应用团队，"
    "公开招聘算法负责人，要求熟悉期货业务与机器学习落地。"
)

DEMO_PASSWORD_ENV = "HRP_DEMO_PASSWORD"  # noqa: S105
DEMO_PASSWORD_DEFAULT = "demo-pass-12345"  # noqa: S105
DEMO_PASSWORD_NOTE = "本地种子默认密码, 仅用于本地演示, 不得用于生产"  # noqa: S105


class Command(BaseCommand):
    help = "创建本地演示数据(2 团队 / 3 用户 / 2 案件 / 1 评分表), 幂等可重复执行"

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--force",
            action="store_true",
            help="在 DEBUG=False 环境显式允许写入演示账号与演示数据（生产环境勿用）",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        if not settings.DEBUG and not options.get("force"):
            msg = (
                "seed_demo 仅在 DEBUG=True 的本地环境允许执行；"
                "当前 DEBUG=False（疑似生产/测试环境），"
                "已拒绝写入演示账号（含默认口令超管）。"
                "如确认是隔离演示/验收环境，可显式追加 --force。"
            )
            raise CommandError(msg)
        password = os.environ.get(DEMO_PASSWORD_ENV, DEMO_PASSWORD_DEFAULT)

        team_hq, _ = Team.objects.get_or_create(
            code="east-1",
            defaults={"name": "华东一组", "city": "上海"},
        )
        team_sub, _ = Team.objects.get_or_create(
            code="east-1-a",
            defaults={"name": "华东一组A队", "city": "上海", "parent": team_hq},
        )
        role, _ = Role.objects.get_or_create(
            code="consultant",
            defaults={"name": "顾问", "data_scope": DataScope.SELF},
        )

        consultant = self._ensure_user(
            "demo_consultant",
            password=password,
            fields={
                "name": "演示顾问",
                "team": team_hq,
                "role": role,
                "data_scope": DataScope.SELF,
                "is_staff": False,
                "is_superuser": False,
            },
        )
        lead = self._ensure_user(
            "demo_lead",
            password=password,
            fields={
                "name": "演示组长",
                "team": team_hq,
                "role": role,
                "data_scope": DataScope.TEAM,
                "is_staff": False,
                "is_superuser": False,
            },
        )
        self._ensure_user(
            "demo_admin",
            password=password,
            fields={
                "name": "演示管理员",
                "team": team_hq,
                "role": None,
                "data_scope": DataScope.ALL,
                "is_staff": True,
                "is_superuser": True,
            },
        )

        case_one, _ = Case.objects.get_or_create(
            team=team_hq,
            code="C-DEMO-001",
            defaults={
                "owner": consultant,
                "title": "高级后端工程师(演示案件)",
                "jd_text": "负责核心服务设计与交付。",
                "stage": Case.Stage.DIAGNOSIS,
            },
        )
        case_two, _ = Case.objects.get_or_create(
            team=team_sub,
            code="C-DEMO-002",
            defaults={
                "owner": lead,
                "title": "技术负责人(演示案件)",
                "jd_text": "负责小团队管理与技术选型。",
                "stage": Case.Stage.CALLPREP,
            },
        )
        candidate_one, _ = Candidate.objects.get_or_create(
            case=case_one,
            defaults={"name": "张三", "company": "某科技", "position": "后端工程师"},
        )
        Resume.objects.get_or_create(
            candidate=candidate_one,
            file_name="demo-resume.txt",
            defaults={
                "raw_text": (
                    "张三\n某科技 后端工程师\n"
                    "五年后端经验, 负责支付核心服务设计与重构.\n"
                    "主导过核心系统重构与稳定性治理."
                ),
                "is_primary": True,
            },
        )
        Candidate.objects.get_or_create(
            case=case_two,
            defaults={"name": "李四", "company": "某出行", "position": "技术主管"},
        )

        rubric, _ = RubricVersion.objects.get_or_create(
            name="猎头辅导评分表",
            version="v1",
            defaults={
                "status": RubricVersion.Status.PUBLISHED,
                "checksum": "demo",
                "created_by": consultant,
            },
        )
        RubricCriterion.objects.get_or_create(
            version=rubric,
            key="trust",
            defaults={
                "title": "建立信任",
                "description": "首轮沟通是否建立信任",
                "weight": 3,
                "order": 1,
            },
        )
        RubricCriterion.objects.get_or_create(
            version=rubric,
            key="evidence",
            defaults={
                "title": "证据充分",
                "description": "关键判断是否有原话依据",
                "weight": 3,
                "order": 2,
            },
        )

        self._ensure_leads(consultant=consultant, team=team_hq)
        self._ensure_outreach(consultant=consultant, team=team_hq)
        self._ensure_signals(consultant=consultant, team=team_hq)

        message = (
            "演示数据就绪: 2 团队 / 3 用户 / 2 案件 / 1 评分表 / "
            "2 职位线索 / 1 触达目标 / 1 市场信号 "
            f"(用户 demo_consultant, demo_lead, demo_admin; 密码取 {DEMO_PASSWORD_ENV} "
            f"或本地默认值, {DEMO_PASSWORD_NOTE})"
        )
        self.stdout.write(self.style.SUCCESS(message))

    def _ensure_leads(self, *, consultant: User, team: Team) -> None:
        items = parse_posts(DEMO_LEAD_PASTE, "paste")
        for item in items:
            key = compute_dedup_key(item)
            LeadPost.objects.get_or_create(
                team=team,
                dedup_key=key,
                defaults={
                    "owner": consultant,
                    "created_by": consultant,
                    "source_kind": LeadPost.SourceKind.PASTE,
                    "source_url": item.get("source_url", ""),
                    "external_id": item.get("external_id", ""),
                    "title": item.get("title", ""),
                    "publisher": item.get("publisher", ""),
                    "city": item.get("city", ""),
                    "salary": item.get("salary", ""),
                    "experience": item.get("experience", ""),
                    "education": item.get("education", ""),
                    "description": item.get("description", ""),
                    "published_at": item.get("published_at", ""),
                    "raw_text": DEMO_LEAD_PASTE,
                    "raw_payload": item,
                    "status": LeadPost.Status.NEW,
                    "priority": LeadPost.Priority.MEDIUM,
                },
            )

    def _ensure_outreach(self, *, consultant: User, team: Team) -> None:
        target, _ = OutreachTarget.objects.get_or_create(
            team=team,
            owner=consultant,
            name="林嘉",
            company="某新能源科技",
            defaults={
                "position": "算法负责人",
                "email": "lin.jia@example.com",
                "linkedin_url": "https://www.linkedin.com/in/linjia-demo",
                "github_url": "https://github.com/linjia-demo",
                "notes": "合成脱敏演示目标：电池寿命预测/算法方向，"
                "用于演示多轮个性化触达流程。",
                "status": OutreachTarget.Status.NEW,
            },
        )
        OutreachFact.objects.get_or_create(
            target=target,
            title="公开演讲：电池寿命预测模型",
            defaults={
                "content": "在 2026 新能源汽车算法峰会分享电池寿命预测模型，"
                "强调工程落地与线上验证。",
                "source_url": "https://example.com/news/linjia-talk",
                "credibility": OutreachFact.Credibility.HIGH,
                "created_by": consultant,
            },
        )
        OutreachFact.objects.get_or_create(
            target=target,
            title="开源项目 batlife",
            defaults={
                "content": "GitHub 开源电池寿命预测项目，1200+ star，"
                "含可复现实验脚本。",
                "source_url": "https://github.com/linjia-demo/batlife",
                "credibility": OutreachFact.Credibility.MEDIUM,
                "created_by": consultant,
            },
        )

    def _ensure_user(self, username: str, *, password: str, fields: dict) -> User:
        user, created = User.objects.get_or_create(username=username, defaults=fields)
        changed = False
        for key, value in fields.items():
            if getattr(user, key) != value:
                setattr(user, key, value)
                changed = True
        if created:
            user.set_password(password)
            changed = True
        if changed:
            user.save()
        return user

    def _ensure_signals(self, *, consultant: User, team: Team) -> None:
        MarketSignal.objects.get_or_create(
            team=team,
            owner=consultant,
            raw_material=DEMO_SIGNAL_MATERIAL,
            defaults={
                "created_by": consultant,
                "judgment_at": "2026-10-10",
                "client_context": "该客户属于本团队明确想进入的目标客户。",
                "team_context": "团队擅长期货 AI 与风险管理方向交付。",
                "source_items": [
                    {
                        "id": "S1",
                        "text": DEMO_SIGNAL_MATERIAL,
                        "origin": "用户输入",
                        "known_at": "2026-10-10",
                    },
                    {
                        "id": "S2",
                        "text": "该客户属于本团队明确想进入的目标客户。",
                        "origin": "用户背景",
                        "known_at": "2026-10-10",
                    },
                    {
                        "id": "S3",
                        "text": "团队擅长期货 AI 与风险管理方向交付。",
                        "origin": "用户背景",
                        "known_at": "2026-10-10",
                    },
                ],
            },
        )
