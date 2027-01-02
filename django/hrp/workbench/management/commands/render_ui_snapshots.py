# ruff: noqa: RUF001
from __future__ import annotations

import json
import re
from http import HTTPStatus
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse

from hrp.cases.models import Case
from hrp.cases.models import Resume
from hrp.firstcall import services as firstcall_services
from hrp.firstcall.constants import NODE_ORDER
from hrp.firstcall.models import FirstCallMaterial
from hrp.firstcall.models import FirstCallNode
from hrp.integrations.llm import FakeLLMClient
from hrp.leads import services as lead_services
from hrp.leads.models import LeadPost
from hrp.leads.search_providers import FakeSearchProvider
from hrp.outreach import lookup_providers
from hrp.outreach import lookup_services as outreach_lookup_services
from hrp.outreach import services as outreach_services
from hrp.outreach.models import OutreachTarget
from hrp.signals import services as signal_services
from hrp.signals.models import MarketSignal

STATIC_RE = re.compile(r'(?P<quote>["\'])/static/')
SNAPSHOT_RESUME_TEXT = "快照用合成简历\n负责核心服务设计与交付"


class Command(BaseCommand):
    help = "渲染工作台静态快照(登录页 + 登录后页面), 供 ui-design 审计器离线使用"

    def add_arguments(self, parser) -> None:
        parser.add_argument("--out", required=True, help="快照输出目录")
        parser.add_argument(
            "--static-base",
            default="http://127.0.0.1:8000",
            help="静态资源基地址(把 /static/ 改写为该地址下的 /static/)",
        )
        parser.add_argument(
            "--username",
            default="demo_consultant",
            help="用于渲染登录后页面的用户名(需已存在且至少有一个可见案件)",
        )
        parser.add_argument(
            "--with-chain",
            action="store_true",
            help=(
                "用本地假模型为首个可见案件生成 5 节点链路(幂等: 最新行非 stale 则跳过)"
            ),
        )
        parser.add_argument(
            "--with-leads",
            action="store_true",
            help=(
                "用本地假搜索与假模型为最前一条可见线索生成比对与候选"
                "（幂等：已有 pending 候选则跳过）"
            ),
        )
        parser.add_argument(
            "--with-outreach",
            action="store_true",
            help=(
                "用本地假模型为最前一条可见触达目标生成 4 轮序列草稿"
                "（幂等：已有序列则跳过）"
            ),
        )
        parser.add_argument(
            "--with-signals",
            action="store_true",
            help=(
                "用本地假模型为最前一条可见市场信号生成一条待审核判断"
                "（幂等：已有运行则跳过），并渲染信号三页"
            ),
        )
        parser.add_argument(
            "--admin-username",
            default="demo_admin",
            help="用于渲染管理后台快照的 staff 用户名(用户不存在或非 staff 时跳过)",
        )

    def handle(self, *args, **options) -> None:  # noqa: C901, PLR0915
        out_dir = Path(options["out"])
        out_dir.mkdir(parents=True, exist_ok=True)
        static_base = str(options["static_base"]).rstrip("/")
        username = str(options["username"])

        user_model = get_user_model()
        user = user_model.objects.filter(username=username).first()
        if user is None:
            msg = f"用户 {username} 不存在; 请先运行 seed_demo 或指定 --username"
            raise CommandError(msg)
        case = Case.objects.for_user(user).order_by("id").first()
        if case is None:
            msg = f"用户 {username} 没有可见案件; 请先运行 seed_demo"
            raise CommandError(msg)
        if options["with_chain"]:
            self._ensure_chain(case, user)
        lead = LeadPost.objects.for_user(user).order_by("id").first()
        if options["with_leads"] and lead is not None:
            self._ensure_lead_match(lead, user)
        outreach_target = OutreachTarget.objects.for_user(user).order_by("id").first()
        if options["with_outreach"] and outreach_target is not None:
            self._ensure_outreach_sequence(outreach_target, user)
            self._ensure_outreach_lookup(outreach_target, user)
        signal_item = MarketSignal.objects.for_user(user).order_by("id").first()
        if options["with_signals"] and signal_item is not None:
            self._ensure_signal_run(signal_item, user)

        manifest = []
        anonymous = Client(SERVER_NAME="127.0.0.1")
        manifest.append(
            self._write(
                out_dir, "login", anonymous.get(reverse("workbench:login")), static_base
            ),
        )

        authed = Client(SERVER_NAME="127.0.0.1")
        authed.force_login(user)
        pages = [
            ("home", reverse("workbench:home")),
            ("case_list", reverse("workbench:case_list")),
            ("case_detail", reverse("workbench:case_detail", args=[case.pk])),
            ("first_call", reverse("workbench:first_call", args=[case.pk])),
            ("interview", reverse("workbench:interview", args=[case.pk])),
            ("rubric_list", reverse("workbench:rubric_list")),
            (
                "case_detail_expanded",
                reverse("workbench:case_detail", args=[case.pk]) + "?expand=all",
            ),
            (
                "first_call_expanded",
                reverse("workbench:first_call", args=[case.pk]) + "?expand=all",
            ),
            ("leads", reverse("workbench:lead_list")),
            ("lead_import", reverse("workbench:lead_import")),
        ]
        if lead is not None:
            pages.append(
                ("lead_detail", reverse("workbench:lead_detail", args=[lead.pk]))
            )
        pages.append(("guide_home", reverse("workbench:guide_home")))
        pages.append(("guide_signal", reverse("workbench:guide_signal")))
        pages.append(("guide_lead", reverse("workbench:guide_lead")))
        pages.append(("guide_case", reverse("workbench:guide_case")))
        pages.append(("guide_outreach", reverse("workbench:guide_outreach")))
        pages.append(("guide_combined", reverse("workbench:guide_combined")))
        pages.append(("signal_list", reverse("workbench:signal_list")))
        pages.append(("signal_new", reverse("workbench:signal_new")))
        if signal_item is not None:
            pages.append(
                (
                    "signal_detail",
                    reverse("workbench:signal_detail", args=[signal_item.pk]),
                )
            )
        pages.append(("outreach_list", reverse("workbench:outreach_list")))
        pages.append(("outreach_new", reverse("workbench:outreach_new")))
        if outreach_target is not None:
            pages.append(
                (
                    "outreach_detail",
                    reverse("workbench:outreach_detail", args=[outreach_target.pk]),
                )
            )
        for name, url in pages:
            manifest.append(self._write(out_dir, name, authed.get(url), static_base))

        admin_username = str(options["admin_username"])
        admin_user = (
            user_model.objects.filter(
                username=admin_username, is_staff=True, is_active=True
            )
            .order_by("id")
            .first()
        )
        if admin_user is not None:
            manifest.append(
                self._write(
                    out_dir,
                    "admin_login",
                    anonymous.get(reverse("admin:login")),
                    static_base,
                ),
            )
            admin_client = Client(SERVER_NAME="127.0.0.1")
            admin_client.force_login(admin_user)
            admin_pages = [
                ("admin_index", reverse("admin:index")),
                ("admin_case_list", reverse("admin:cases_case_changelist")),
                (
                    "admin_case_change",
                    reverse("admin:cases_case_change", args=[case.pk]),
                ),
            ]
            for name, url in admin_pages:
                manifest.append(
                    self._write(out_dir, name, admin_client.get(url), static_base)
                )

        payload = {
            "username": username,
            "admin_username": admin_user.username if admin_user is not None else None,
            "case_id": case.pk,
            "lead_id": lead.pk if lead is not None else None,
            "outreach_target_id": (
                outreach_target.pk if outreach_target is not None else None
            ),
            "signal_id": signal_item.pk if signal_item is not None else None,
            "pages": manifest,
        }
        (out_dir / "manifest.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.stdout.write(
            self.style.SUCCESS(f"已渲染 {len(manifest)} 个页面快照到 {out_dir}"),
        )

    def _ensure_signal_run(self, signal_item: MarketSignal, user) -> None:
        if signal_item.runs.exists():
            return
        with patch(
            "hrp.signals.services.get_llm_client",
            return_value=FakeLLMClient(),
        ):
            signal_services.run_assessment(signal=signal_item, user=user)

    def _ensure_lead_match(self, lead: LeadPost, user) -> None:
        latest = lead_services.latest_run(lead)
        if latest is not None and latest.candidates.filter(status="pending").exists():
            return
        with (
            patch(
                "hrp.leads.services.get_llm_client",
                return_value=FakeLLMClient(),
            ),
            patch(
                "hrp.leads.services.get_search_provider",
                return_value=FakeSearchProvider(),
            ),
        ):
            lead_services.match_lead(lead=lead, user=user)

    def _ensure_outreach_sequence(self, target: OutreachTarget, user) -> None:
        if target.sequences.exists():
            return
        with patch(
            "hrp.outreach.services.get_llm_client",
            return_value=FakeLLMClient(),
        ):
            outreach_services.generate_sequence(target=target, user=user)

    def _ensure_outreach_lookup(self, target: OutreachTarget, user) -> None:
        if target.lookup_candidates.exists():
            return
        outreach_lookup_services.run_lookup(
            target=target,
            user=user,
            sources=["third_party"],
            contact_provider=lookup_providers.FakeContactProvider(),
        )

    def _ensure_chain(self, case: Case, user) -> None:
        with patch(
            "hrp.firstcall.services.get_llm_client",
            return_value=FakeLLMClient(),
        ):
            for node in NODE_ORDER:
                latest = (
                    FirstCallNode.objects.filter(case=case, node=node)
                    .order_by("-version")
                    .first()
                )
                if latest is not None and not latest.is_stale:
                    continue
                if node == "resume_analysis":
                    has_resume = (
                        Resume.objects.filter(candidate__case=case)
                        .exclude(raw_text="")
                        .exists()
                    )
                    if has_resume:
                        firstcall_services.generate_node(
                            case=case, node=node, user=user
                        )
                    else:
                        firstcall_services.generate_node(
                            case=case,
                            node=node,
                            user=user,
                            resume_text=SNAPSHOT_RESUME_TEXT,
                        )
                elif node == "web_research":
                    if not FirstCallMaterial.objects.filter(case=case).exists():
                        firstcall_services.add_material(
                            case=case,
                            user=user,
                            source_type="web_person",
                            title="公开报道(快照合成)",
                            content="主导过核心系统重构",
                            credibility="高",
                        )
                    firstcall_services.generate_node(case=case, node=node, user=user)
                else:
                    firstcall_services.generate_node(case=case, node=node, user=user)

    def _write(self, out_dir: Path, name: str, response, static_base: str) -> dict:
        if response.status_code != HTTPStatus.OK:
            msg = f"渲染 {name} 失败: HTTP {response.status_code}"
            raise CommandError(msg)
        html = response.content.decode()
        html = STATIC_RE.sub(lambda m: f"{m.group('quote')}{static_base}/static/", html)
        file_path = out_dir / f"{name}.html"
        file_path.write_text(html, encoding="utf-8")
        return {"name": name, "file": str(file_path), "status": response.status_code}
