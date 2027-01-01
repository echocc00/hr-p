# ruff: noqa: RUF001, RUF003, PLR2004
from __future__ import annotations

import json
from http import HTTPStatus

import pytest

from hrp.accounts.models import DataScope
from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.leads import services
from hrp.leads.importers import MAX_IMPORT_ITEMS
from hrp.leads.importers import LeadImportError
from hrp.leads.importers import compute_dedup_key
from hrp.leads.importers import parse_posts
from hrp.leads.importers import validate_items
from hrp.leads.models import LeadPost
from hrp.leads.services import LeadError

pytestmark = pytest.mark.django_db

PASTE_TWO = """标题：量化研究员（猎头发布）
发布猎头：某匿名猎头
城市：上海
薪资：40-60K
经验：3-5年
学历：硕士
来源：https://example.com/liepin/anonymous-quant-001
外部ID：LP-QUANT-001
职位描述：
负责期货、期权量化策略研究与交易模型开发。
熟悉 Python 与数据分析。
---
标题：期货研究员
城市：上海
发布猎头：某匿名猎头
来源：https://example.com/liepin/anonymous-research-002
职位描述：负责品种研究与交易支持。
"""

PASTE_ONE = """标题：量化研究员（猎头发布）
城市：上海
发布猎头：某匿名猎头
来源：https://example.com/liepin/one-001
职位描述：负责期货量化策略研究与交易模型开发。
"""

CSV_SAMPLE = (
    "标题,发布猎头,城市,薪资,经验,学历,链接,外部ID,职位描述\n"
    "量化研究员,某匿名猎头,上海,40-60K,3-5年,硕士,"
    "https://example.com/liepin/csv-001,LP-CSV-001,负责期货量化策略与交易研究。\n"
)

JSON_SAMPLE = """{
  "jobs": [
    {
      "title": "期货研究员（JSON）",
      "publisher": "某匿名猎头",
      "city": "上海",
      "url": "https://example.com/liepin/json-001",
      "description": "负责品种研究与交易支持。"
    }
  ]
}"""

HTML_JSONLD = """<html><head><title>页面标题</title>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "JobPosting",
  "title": "量化研究员（HTML）",
  "description": "<p>负责期货量化策略与交易研究。</p>",
  "datePosted": "2026-12-20",
  "hiringOrganization": {"@type": "Organization", "name": "某猎头匿名发布"},
  "jobLocation": {"@type": "Place", "address": {"addressLocality": "上海"}},
  "url": "https://example.com/liepin/html-001"
}
</script></head><body><p>页面正文</p></body></html>"""

HTML_FALLBACK = (
    "<html><head><title>期货交易员</title></head>"
    "<body><p>负责期货交易执行与风控。</p></body></html>"
)


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east")
    team_b = Team.objects.create(name="华北一组", code="north")
    user = User.objects.create_user(
        username="consultant", team=team_a, data_scope=DataScope.SELF
    )
    other = User.objects.create_user(
        username="other", team=team_b, data_scope=DataScope.SELF
    )
    lead_user = User.objects.create_user(
        username="lead", team=team_a, data_scope=DataScope.TEAM
    )
    admin = User.objects.create_user(
        username="admin", team=team_a, data_scope=DataScope.ALL, is_superuser=True
    )
    return {
        "team_a": team_a,
        "team_b": team_b,
        "user": user,
        "other": other,
        "lead": lead_user,
        "admin": admin,
    }


# ── 解析器：四格式 ─────────────────────────────────────────────────────────


def test_paste_parses_multiple_blocks_with_multiline_description():
    items = parse_posts(PASTE_TWO, "paste")
    assert len(items) == 2
    first = items[0]
    assert first["title"] == "量化研究员（猎头发布）"
    assert first["publisher"] == "某匿名猎头"
    assert first["city"] == "上海"
    assert first["salary"] == "40-60K"
    assert first["experience"] == "3-5年"
    assert first["education"] == "硕士"
    assert first["source_url"] == "https://example.com/liepin/anonymous-quant-001"
    assert first["external_id"] == "LP-QUANT-001"
    assert "负责期货、期权量化策略研究与交易模型开发。" in first["description"]
    assert "熟悉 Python 与数据分析。" in first["description"]
    second = items[1]
    assert second["title"] == "期货研究员"
    assert second["description"] == "负责品种研究与交易支持。"
    assert second["external_id"] == ""


def test_csv_parses_bom_and_chinese_headers():
    items = parse_posts("\ufeff" + CSV_SAMPLE, "csv")
    assert len(items) == 1
    assert items[0]["title"] == "量化研究员"
    assert items[0]["city"] == "上海"
    assert items[0]["external_id"] == "LP-CSV-001"
    assert items[0]["source_url"] == "https://example.com/liepin/csv-001"


def test_json_accepts_wrapped_and_single_object():
    items = parse_posts(JSON_SAMPLE, "json")
    assert len(items) == 1
    assert items[0]["title"] == "期货研究员（JSON）"
    assert items[0]["source_url"] == "https://example.com/liepin/json-001"

    single = parse_posts(
        '{"title":"单对象","description":"负责交易研究。","url":"https://e.com/1"}',
        "json",
    )
    assert len(single) == 1
    assert single[0]["title"] == "单对象"

    with pytest.raises(LeadImportError):
        parse_posts("{not json", "json")


def test_html_prefers_jsonld_jobposting_and_falls_back_to_body():
    items = parse_posts(HTML_JSONLD, "html")
    assert len(items) == 1
    assert items[0]["title"] == "量化研究员（HTML）"
    assert items[0]["description"] == "负责期货量化策略与交易研究。"
    assert items[0]["city"] == "上海"
    assert items[0]["publisher"] == "某猎头匿名发布"
    assert items[0]["source_url"] == "https://example.com/liepin/html-001"

    fallback = parse_posts(HTML_FALLBACK, "html")
    assert len(fallback) == 1
    assert fallback[0]["title"] == "期货交易员"
    assert "负责期货交易执行与风控。" in fallback[0]["description"]


def test_html_jsonld_graph_list_supported():
    html = (
        '<html><head><script type="application/ld+json">'
        '{"@graph":[{"@type":"WebPage","name":"x"},'
        '{"@type":["JobPosting"],"title":"图内职位","description":"负责期货研究。",'
        '"url":"https://example.com/graph-001"}]}'
        "</script></head><body></body></html>"
    )
    items = parse_posts(html, "html")
    assert len(items) == 1
    assert items[0]["title"] == "图内职位"
    assert items[0]["source_url"] == "https://example.com/graph-001"


def test_missing_title_or_description_is_rejected():
    with pytest.raises(LeadImportError) as exc:
        parse_posts("标题：只有标题\n城市：上海", "paste")
    assert "正文" in str(exc.value)

    with pytest.raises(LeadImportError) as exc:
        parse_posts("职位描述：只有正文没有标题", "paste")
    assert "标题" in str(exc.value)


def test_dedup_key_priority_external_id_then_url_then_fingerprint():
    base = {"title": "T", "city": "上海", "publisher": "P", "description": "D"}
    a = compute_dedup_key({**base, "external_id": "ID1", "source_url": "https://a"})
    b = compute_dedup_key({**base, "external_id": "ID1", "source_url": "https://b"})
    assert a == b
    c = compute_dedup_key({**base, "source_url": "https://a/"})
    d = compute_dedup_key({**base, "source_url": "https://a"})
    assert c == d
    e = compute_dedup_key({**base, "description": "D  "})
    f = compute_dedup_key({**base})
    assert e == f
    g = compute_dedup_key({**base, "title": "另一个岗位"})
    assert g != f


# ── 导入服务：落库/去重/拒绝/审计 ──────────────────────────────────────────


def test_import_posts_persists_and_audits(org):
    result = services.import_posts(
        raw_text=PASTE_TWO, source_kind="paste", user=org["user"]
    )
    assert result.total == 2
    assert result.imported == 2
    assert result.duplicates == 0
    assert LeadPost.objects.count() == 2
    first = LeadPost.objects.get(title="量化研究员（猎头发布）")
    assert first.team == org["team_a"]
    assert first.owner == org["user"]
    assert first.status == LeadPost.Status.NEW
    assert first.priority == LeadPost.Priority.MEDIUM
    assert first.source_kind == "paste"
    assert first.dedup_key


def test_import_posts_duplicate_detection_by_url_and_fingerprint(org):
    first = services.import_posts(
        raw_text=PASTE_ONE, source_kind="paste", user=org["user"]
    )
    assert first.imported == 1
    again = services.import_posts(
        raw_text=PASTE_ONE, source_kind="paste", user=org["user"]
    )
    assert again.imported == 0
    assert again.duplicates == 1
    assert LeadPost.objects.count() == 1

    # 同批内重复也只落一条
    same_batch = services.import_posts(
        raw_text=PASTE_ONE + "\n---\n" + PASTE_ONE,
        source_kind="paste",
        user=org["user"],
    )
    assert same_batch.imported == 0
    assert same_batch.duplicates == 2
    assert LeadPost.objects.count() == 1

    # 无 URL/外部ID 时按规范化指纹去重
    fingerprint_raw = (
        "标题：风控经理\n城市：上海\n发布猎头：某猎头\n职位描述：负责期货风控体系建设。\n"
        "---\n标题：风控经理\n城市：上海\n发布猎头：某猎头\n职位描述：负责期货风控体系建设。"
    )
    fp = services.import_posts(
        raw_text=fingerprint_raw, source_kind="paste", user=org["user"]
    )
    assert fp.imported == 1
    assert fp.duplicates == 1
    assert LeadPost.objects.count() == 2


def test_import_posts_missing_fields_rejects_whole_batch(org):
    bad = "标题：正常职位\n职位描述：负责期货研究。\n---\n标题：缺正文职位\n城市：上海"
    with pytest.raises(LeadError) as exc:
        services.import_posts(raw_text=bad, source_kind="paste", user=org["user"])
    assert exc.value.status == HTTPStatus.BAD_REQUEST
    assert LeadPost.objects.count() == 0


def test_import_posts_rejects_empty_payload_and_unknown_kind(org):
    with pytest.raises(LeadError):
        services.import_posts(raw_text="   ", source_kind="paste", user=org["user"])
    with pytest.raises(LeadError):
        services.import_posts(raw_text=PASTE_ONE, source_kind="xml", user=org["user"])
    assert LeadPost.objects.count() == 0


def test_import_posts_supports_all_four_formats(org):
    for kind, raw in [
        ("csv", CSV_SAMPLE),
        ("json", JSON_SAMPLE),
        ("html", HTML_JSONLD),
    ]:
        result = services.import_posts(raw_text=raw, source_kind=kind, user=org["user"])
        assert result.imported == 1, kind
    assert LeadPost.objects.count() == 3
    html_post = LeadPost.objects.get(title="量化研究员（HTML）")
    assert html_post.source_kind == "html"
    assert html_post.city == "上海"


# ── 可见性 ─────────────────────────────────────────────────────────────────


def test_data_scope_visibility_for_users(org):
    services.import_posts(raw_text=PASTE_ONE, source_kind="paste", user=org["user"])
    assert LeadPost.objects.for_user(org["user"]).count() == 1
    assert LeadPost.objects.for_user(org["lead"]).count() == 1
    assert LeadPost.objects.for_user(org["admin"]).count() == 1
    assert LeadPost.objects.for_user(org["other"]).count() == 0

    # 同 team 同 dedup_key 在他组 user 下可独立导入
    other_team_lead = LeadPost.objects.create(
        team=org["team_b"],
        owner=org["other"],
        title="他组线索",
        description="负责交易。",
        dedup_key=LeadPost.objects.first().dedup_key,
    )
    assert LeadPost.objects.count() == 2
    assert LeadPost.objects.for_user(org["other"]).get().pk == other_team_lead.pk
    assert LeadPost.objects.for_user(org["user"]).get().pk != other_team_lead.pk


def test_status_and_priority_choices(org):
    services.import_posts(raw_text=PASTE_ONE, source_kind="paste", user=org["user"])
    lead = LeadPost.objects.get()
    lead.priority = LeadPost.Priority.HIGH
    lead.save()
    lead.refresh_from_db()
    assert lead.get_priority_display() == "高"
    assert lead.get_status_display() == "待比对"


@pytest.mark.parametrize(
    "bad_url",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "http://",
        "https:///no-host",
    ],
)
def test_unsafe_source_url_scheme_is_rejected(bad_url):
    raw = (
        "标题：量化研究员（猎头发布）\n"
        f"来源：{bad_url}\n"
        "职位描述：负责量化策略研究，熟悉 Python。"
    )
    with pytest.raises(LeadImportError) as exc_info:
        parse_posts(raw, "paste")
    assert "来源链接" in exc_info.value.message


def test_paste_import_rejects_more_than_max_items():
    raw = "\n---\n".join(
        f"标题：职位{i}\n来源：https://example.com/jobs/{i}\n"
        f"职位描述：负责量化研究 {i}。"
        for i in range(MAX_IMPORT_ITEMS + 1)
    )
    with pytest.raises(LeadImportError) as exc_info:
        parse_posts(raw, "paste")
    assert f"最多 {MAX_IMPORT_ITEMS} 条" in exc_info.value.message


def test_csv_import_rejects_more_than_max_items():
    rows = ["标题,职位描述"]
    rows.extend(f"职位{i},负责量化研究 {i}。" for i in range(MAX_IMPORT_ITEMS + 1))
    with pytest.raises(LeadImportError) as exc_info:
        parse_posts("\n".join(rows), "csv")
    assert f"最多 {MAX_IMPORT_ITEMS} 条" in exc_info.value.message


def test_json_import_enforces_max_items_and_accepts_boundary():
    def _payload(count: int) -> str:
        return json.dumps(
            {
                "jobs": [
                    {"title": f"职位{i}", "description": f"负责量化研究 {i}。"}
                    for i in range(count)
                ]
            },
            ensure_ascii=False,
        )

    assert len(parse_posts(_payload(MAX_IMPORT_ITEMS), "json")) == MAX_IMPORT_ITEMS
    with pytest.raises(LeadImportError) as exc_info:
        parse_posts(_payload(MAX_IMPORT_ITEMS + 1), "json")
    assert f"最多 {MAX_IMPORT_ITEMS} 条" in exc_info.value.message


def test_html_import_rejects_more_than_max_items():
    graph = [
        {
            "@context": "https://schema.org",
            "@type": "JobPosting",
            "title": f"职位{i}",
            "description": f"负责量化研究 {i}。",
        }
        for i in range(MAX_IMPORT_ITEMS + 1)
    ]
    html = (
        '<html><head><script type="application/ld+json">'
        + json.dumps({"@graph": graph}, ensure_ascii=False)
        + "</script></head><body></body></html>"
    )
    with pytest.raises(LeadImportError) as exc_info:
        parse_posts(html, "html")
    assert f"最多 {MAX_IMPORT_ITEMS} 条" in exc_info.value.message


# ── 来源字段：纯文本平台标签窄置空（方案 B） ─────────────────────────────────


@pytest.mark.parametrize(
    ("source_kind", "raw"),
    [
        (
            "paste",
            (
                "标题：量化研究员\n发布猎头：某匿名猎头\n来源：猎聘\n"
                "职位描述：负责量化策略研究。"
            ),
        ),
        (
            "csv",
            "标题,发布猎头,来源,职位描述\n量化研究员,某匿名猎头,猎聘,负责量化策略研究。\n",
        ),
        (
            "json",
            json.dumps(
                {
                    "title": "量化研究员",
                    "publisher": "某匿名猎头",
                    "source_url": "猎聘",
                    "description": "负责量化策略研究。",
                },
                ensure_ascii=False,
            ),
        ),
    ],
)
def test_plain_text_source_label_is_cleared_to_blank(source_kind, raw):
    items = parse_posts(raw, source_kind)
    assert len(items) == 1
    assert items[0]["source_url"] == ""


def test_html_snapshot_plain_source_label_is_cleared():
    html = (
        '<html><head><script type="application/ld+json">'
        + json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "JobPosting",
                "title": "量化研究员",
                "description": "负责量化策略研究。",
                "url": "猎聘",
            },
            ensure_ascii=False,
        )
        + "</script></head><body></body></html>"
    )
    items = parse_posts(html, "html")
    assert len(items) == 1
    assert items[0]["source_url"] == ""


@pytest.mark.parametrize(
    "label", ["猎聘", "BOSS直聘", "内推", "猎聘 内推", "猎聘：某猎头", "LinkedIn"]
)
def test_plain_source_labels_are_accepted(label):
    raw = f"标题：量化研究员\n来源：{label}\n职位描述：负责量化策略研究。"
    items = parse_posts(raw, "paste")
    assert items[0]["source_url"] == ""


@pytest.mark.parametrize(
    "bad_source",
    [
        "www.liepin.com",
        "liepin.com/job/1",
        "//evil.example.com/job",
        "猎聘/官网",
        "mailto:hr@example.com",
        "ftp://example.com/job",
        "x" * 51,
    ],
)
def test_url_like_or_overlong_source_values_are_rejected(bad_source):
    raw = f"标题：量化研究员\n来源：{bad_source}\n职位描述：负责量化策略研究。"
    with pytest.raises(LeadImportError) as exc:
        parse_posts(raw, "paste")
    assert "来源链接" in exc.value.message
    assert "发布猎头" in exc.value.message


def test_validate_items_still_rejects_plain_label_for_link_import_path():
    with pytest.raises(LeadImportError) as exc:
        validate_items(
            [
                {
                    "title": "量化研究员",
                    "description": "负责量化策略研究。",
                    "source_url": "猎聘",
                }
            ]
        )
    assert "来源链接" in exc.value.message


def test_plain_source_label_keeps_external_id_priority():
    plain = parse_posts(
        "标题：量化研究员\n外部ID：LP-1\n来源：猎聘\n职位描述：负责策略研究。",
        "paste",
    )[0]
    with_url = parse_posts(
        "标题：量化研究员\n外部ID：LP-1\n"
        "来源：https://www.liepin.com/a/83265277.shtml\n"
        "职位描述：负责策略研究。",
        "paste",
    )[0]
    assert plain["source_url"] == ""
    assert compute_dedup_key(plain) == compute_dedup_key(with_url)


def test_plain_source_label_import_persists_blank_and_dedups_by_fingerprint(org):
    raw = (
        "标题：量化研究员（猎头发布）\n"
        "城市：上海\n"
        "发布猎头：某匿名猎头\n"
        "来源：猎聘\n"
        "职位描述：负责期货量化策略研究与交易模型开发。"
    )
    first = services.import_posts(raw_text=raw, source_kind="paste", user=org["user"])
    assert first.imported == 1
    lead = LeadPost.objects.get()
    assert lead.source_url == ""
    assert "来源：猎聘" in lead.raw_text
    expected = compute_dedup_key(
        {
            "title": lead.title,
            "city": lead.city,
            "publisher": lead.publisher,
            "description": lead.description,
        }
    )
    assert lead.dedup_key == expected

    again = services.import_posts(raw_text=raw, source_kind="paste", user=org["user"])
    assert again.imported == 0
    assert again.duplicates == 1


def test_plain_source_label_fingerprint_key_differs_from_url_key(org):
    url_raw = (
        "标题：量化研究员（猎头发布）\n"
        "城市：上海\n"
        "发布猎头：某匿名猎头\n"
        "来源：https://www.liepin.com/a/83265277.shtml\n"
        "职位描述：负责期货量化策略研究与交易模型开发。"
    )
    plain_raw = url_raw.replace("https://www.liepin.com/a/83265277.shtml", "猎聘")
    first = services.import_posts(
        raw_text=url_raw, source_kind="paste", user=org["user"]
    )
    second = services.import_posts(
        raw_text=plain_raw, source_kind="paste", user=org["user"]
    )
    assert first.imported == 1
    assert second.imported == 1
    assert LeadPost.objects.count() == 2
    assert LeadPost.objects.values("dedup_key").distinct().count() == 2


def test_import_posts_stores_raw_text_once_per_batch(org):
    result = services.import_posts(
        raw_text=PASTE_TWO, source_kind="paste", user=org["user"]
    )
    assert result.imported == 2
    rows = list(LeadPost.objects.order_by("id"))
    assert rows[0].raw_text == PASTE_TWO.strip()
    assert rows[1].raw_text == ""
    assert all(row.source_kind == "paste" for row in rows)


def test_import_posts_full_duplicate_batch_does_not_store_or_overwrite_raw_text(org):
    first = services.import_posts(
        raw_text=PASTE_TWO, source_kind="paste", user=org["user"]
    )
    assert first.imported == 2
    stored_before = list(
        LeadPost.objects.order_by("id").values_list("raw_text", flat=True)
    )
    assert sum(1 for value in stored_before if value) == 1

    again = services.import_posts(
        raw_text=PASTE_TWO, source_kind="paste", user=org["user"]
    )
    assert again.imported == 0
    assert again.duplicates == 2
    stored_after = list(
        LeadPost.objects.order_by("id").values_list("raw_text", flat=True)
    )
    assert stored_after == stored_before
    assert sum(1 for value in stored_after if value) == 1


def test_import_posts_bounds_raw_storage_for_large_batch(org):
    padding = "岗位职责说明" * 1600
    jobs = [
        {"title": f"量化职位{i}", "description": f"{padding} 序号{i}"}
        for i in range(MAX_IMPORT_ITEMS)
    ]
    raw = json.dumps({"jobs": jobs}, ensure_ascii=False)
    assert len(raw) > 1_900_000

    result = services.import_posts(raw_text=raw, source_kind="json", user=org["user"])
    assert result.imported == MAX_IMPORT_ITEMS

    rows = list(LeadPost.objects.all())
    assert sum(len(row.raw_text) for row in rows) <= services.MAX_RAW_TEXT_CHARS + 20
    assert sum(1 for row in rows if row.raw_text) == 1
    first_row = min(rows, key=lambda row: row.pk)
    assert first_row.raw_text.endswith("（已截断）")
    stored_payload = sum(
        len(json.dumps(row.raw_payload, ensure_ascii=False)) for row in rows
    )
    assert stored_payload <= MAX_IMPORT_ITEMS * 6_000
    assert all(
        len(value) <= services.MAX_RAW_PAYLOAD_VALUE_CHARS + 1
        for row in rows
        for value in row.raw_payload.values()
        if isinstance(value, str)
    )
    assert all(len(row.description) > 9000 for row in rows)
