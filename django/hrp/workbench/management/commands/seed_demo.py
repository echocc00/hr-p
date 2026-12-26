from __future__ import annotations

import os

from django.core.management.base import BaseCommand
from django.db import transaction

from hrp.accounts.models import DataScope
from hrp.accounts.models import Role
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.cases.models import Candidate
from hrp.cases.models import Case
from hrp.cases.models import Resume
from hrp.rubric.models import RubricCriterion
from hrp.rubric.models import RubricVersion

DEMO_PASSWORD_ENV = "HRP_DEMO_PASSWORD"  # noqa: S105
DEMO_PASSWORD_DEFAULT = "demo-pass-12345"  # noqa: S105
DEMO_PASSWORD_NOTE = "本地种子默认密码, 仅用于本地演示, 不得用于生产"  # noqa: S105


class Command(BaseCommand):
    help = "创建本地演示数据(2 团队 / 3 用户 / 2 案件 / 1 评分表), 幂等可重复执行"

    @transaction.atomic
    def handle(self, *args, **options) -> None:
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

        message = (
            "演示数据就绪: 2 团队 / 3 用户 / 2 案件 / 1 评分表 "
            f"(用户 demo_consultant, demo_lead, demo_admin; 密码取 {DEMO_PASSWORD_ENV} "
            f"或本地默认值, {DEMO_PASSWORD_NOTE})"
        )
        self.stdout.write(self.style.SUCCESS(message))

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
