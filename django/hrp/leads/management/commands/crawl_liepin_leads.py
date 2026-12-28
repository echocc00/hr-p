# ruff: noqa: RUF001, RUF002
"""低频抓取猎聘「猎头发布」职位的管理命令（默认关闭）。"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError

from hrp.leads.crawler import DEFAULT_MAX_PAGES
from hrp.leads.crawler import DEFAULT_PAGE_SIZE
from hrp.leads.crawler import CrawlError
from hrp.leads.crawler import crawl_liepin


class Command(BaseCommand):
    help = (
        "低频抓取猎聘公开搜索页「猎头发布」职位线索"
        "（默认关闭；需 HRP_LIEPIN_ENABLED=1，每日上限默认 50，"
        "Cookie 可选，仅建议个人低频使用）"
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--keyword",
            required=True,
            help="搜索关键词（如 量化研究员）",
        )
        parser.add_argument(
            "--city",
            required=True,
            help="城市名或城市编码（如 上海 或 020）",
        )
        parser.add_argument(
            "--user",
            default="demo_consultant",
            help="线索归属用户名（默认 demo_consultant）",
        )
        parser.add_argument(
            "--max-pages",
            type=int,
            default=DEFAULT_MAX_PAGES,
            help=f"最多翻页数（默认 {DEFAULT_MAX_PAGES}，仍受每日上限约束）",
        )
        parser.add_argument(
            "--page-size",
            type=int,
            default=DEFAULT_PAGE_SIZE,
            help=f"每页条数（默认 {DEFAULT_PAGE_SIZE}）",
        )

    def handle(self, *args, **options) -> None:
        username = str(options["user"])
        user_model = get_user_model()
        user = user_model.objects.filter(username=username).first()
        if user is None:
            msg = f"用户 {username} 不存在"
            raise CommandError(msg)
        try:
            result = crawl_liepin(
                user=user,
                keyword=str(options["keyword"]),
                city=str(options["city"]),
                max_pages=int(options["max_pages"]),
                page_size=int(options["page_size"]),
            )
        except CrawlError as exc:
            raise CommandError(exc.message) from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"抓取完成：fetched={result.fetched} imported={result.imported} "
                f"duplicates={result.duplicates} skipped={result.skipped} "
                f"limit_reached={result.limit_reached}"
            )
        )
