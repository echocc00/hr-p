from __future__ import annotations

import json
import re
from http import HTTPStatus
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse

from hrp.cases.models import Case

STATIC_RE = re.compile(r'(?P<quote>["\'])/static/')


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

    def handle(self, *args, **options) -> None:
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
        ]
        for name, url in pages:
            manifest.append(self._write(out_dir, name, authed.get(url), static_base))

        payload = {
            "username": username,
            "case_id": case.pk,
            "pages": manifest,
        }
        (out_dir / "manifest.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.stdout.write(
            self.style.SUCCESS(f"已渲染 {len(manifest)} 个页面快照到 {out_dir}"),
        )

    def _write(self, out_dir: Path, name: str, response, static_base: str) -> dict:
        if response.status_code != HTTPStatus.OK:
            msg = f"渲染 {name} 失败: HTTP {response.status_code}"
            raise CommandError(msg)
        html = response.content.decode()
        html = STATIC_RE.sub(lambda m: f"{m.group('quote')}{static_base}/static/", html)
        file_path = out_dir / f"{name}.html"
        file_path.write_text(html, encoding="utf-8")
        return {"name": name, "file": str(file_path), "status": response.status_code}
