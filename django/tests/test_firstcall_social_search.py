# ruff: noqa: RUF001, RUF003, PLR2004
from __future__ import annotations

import json
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest
from django.core.management import call_command

from hrp.accounts.models import Team
from hrp.accounts.models import User
from hrp.audit.models import AuditLog
from hrp.cases.models import Candidate
from hrp.cases.models import Case
from hrp.firstcall import social_search
from hrp.firstcall.models import FirstCallMaterial
from hrp.firstcall.services import add_material
from hrp.firstcall.services import generate_node
from hrp.firstcall.social_search import SocialSearchError
from hrp.integrations.long_tasks import long_task_slot

pytestmark = pytest.mark.django_db

FAKE_MAIGRET = """#!__PYTHON__
import json
import os
import sys
import time
from pathlib import Path

args = sys.argv[1:]
Path(__file__).with_name("argv.json").write_text(
    json.dumps(args, ensure_ascii=False), encoding="utf-8"
)

username = next((a for a in args if not a.startswith("-")), "")
if username == "boom":
    sys.exit(2)
if username == "slow":
    time.sleep(5)
if username == "missing":
    sys.exit(0)

folder = ""
if "--folderoutput" in args:
    folder = args[args.index("--folderoutput") + 1]
out = Path(folder) / f"report_{username}_simple.json"
if username == "badjson":
    out.write_text("{not json", encoding="utf-8")
    sys.exit(0)
if username == "empty":
    out.write_text("{}", encoding="utf-8")
    sys.exit(0)
if username == "many":
    payload = {
        f"Site{i:02d}": {
            "status": {
                "site_name": f"Site{i:02d}",
                "url": f"https://site{i}.example.com/{username}",
                "status": "Claimed",
            }
        }
        for i in range(1, 61)
    }
    out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    sys.exit(0)

long_site = "S" * 100
payload = {
    "GitHub": {
        "url_main": f"https://github.com/{username}",
        "rank": 10,
        "status": {
            "username": username,
            "site_name": "GitHub",
            "url": f"https://github.com/{username}",
            "status": "Claimed",
        },
    },
    "Reddit": {
        "rank": 30,
        "status": {
            "username": username,
            "site_name": "Reddit",
            "url": f"https://www.reddit.com/user/{username}",
            "status": "Claimed",
        },
    },
    "BadSite": {
        "rank": 5,
        "status": {
            "username": username,
            "site_name": "BadSite",
            "url": "javascript:alert(1)",
            "status": "Claimed",
        },
    },
    "LongUrl": {
        "rank": 6,
        "status": {
            "username": username,
            "site_name": "LongUrl",
            "url": "https://example.com/" + "a" * 600,
            "status": "Claimed",
        },
    },
    "AvailableSite": {
        "rank": 7,
        "status": {
            "username": username,
            "site_name": "AvailableSite",
            "url": f"https://available.example.com/{username}",
            "status": "Available",
        },
    },
    "Uncertain": {
        "status": {
            "username": username,
            "site_name": "Uncertain",
            "url": f"https://uncertain.example.com/{username}",
            "status": "Claimed",
        }
    },
    long_site: {
        "rank": 20,
        "status": {
            "site_name": long_site,
            "url": f"https://longsite.example.com/{username}",
            "status": "Claimed",
        }
    },
}
out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
""".replace("__PYTHON__", sys.executable)


def _fake_maigret(tmp_path, monkeypatch, *, timeout: str = "10"):
    script = tmp_path / "fake-maigret"
    script.write_text(FAKE_MAIGRET, encoding="utf-8")
    script.chmod(0o755)
    argv_file = tmp_path / "argv.json"
    monkeypatch.setenv("HRP_MAIGRET_BIN", str(script))
    monkeypatch.setenv("HRP_MAIGRET_TIMEOUT", timeout)
    monkeypatch.setenv("HRP_MAIGRET_SITE_TIMEOUT", "3")
    monkeypatch.setenv("HRP_MAIGRET_TOP_SITES", "10")
    return script, argv_file


@pytest.fixture
def org():
    team_a = Team.objects.create(name="华东一组", code="east")
    team_b = Team.objects.create(name="华北一组", code="north")
    user = User.objects.create_user(username="consultant", team=team_a)
    other = User.objects.create_user(username="other", team=team_b)
    case = Case.objects.create(
        team=team_a,
        owner=user,
        code="C-001",
        title="自己的案件",
        jd_text="负责核心服务设计与交付",
        stage=Case.Stage.DIAGNOSIS,
    )
    Candidate.objects.create(
        case=case, name="张三", company="某科技", position="后端工程师"
    )
    other_case = Case.objects.create(
        team=team_b, owner=other, code="C-002", title="他组案件"
    )
    return {
        "user": user,
        "other": other,
        "case": case,
        "other_case": other_case,
    }


def _login(client, user):
    client.force_login(user)


def _post_search(client, case, query, *, hx=False, **extra):
    payload = {"query": query}
    payload.update(extra)
    headers = {"HTTP_HX_REQUEST": "true"} if hx else {}
    return client.post(
        f"/cases/{case.pk}/first-call/social-search/", payload, **headers
    )


# ── normalize_query ────────────────────────────────────────────────────────


def test_normalize_query_accepts_username_and_email_prefix():
    assert social_search.normalize_query("  alice  ") == ("alice", False)
    assert social_search.normalize_query("alice.smith@example.com") == (
        "alice.smith",
        True,
    )
    assert social_search.normalize_query("alice+tag@example.com") == ("alice", True)
    assert social_search.normalize_query("a") == ("a", False)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", "请输入要检索的用户名或邮箱前缀"),
        ("   ", "请输入要检索的用户名或邮箱前缀"),
        ("alice@", "邮箱格式不合法"),
        ("@example.com", "邮箱格式不合法"),
        ("a@b", "邮箱格式不合法"),
        ("alice@@example.com", "邮箱格式不合法"),
        ("+tag@example.com", "邮箱前缀为空"),
        ("-alice", "用户名格式不合法"),
        ("alice smith", "用户名格式不合法"),
        ("alice/bob", "用户名格式不合法"),
        ("中文名", "用户名格式不合法"),
        ("a" * 65, "用户名格式不合法"),
    ],
)
def test_normalize_query_rejects_invalid_input(raw, expected):
    with pytest.raises(SocialSearchError) as exc_info:
        social_search.normalize_query(raw)
    assert expected in exc_info.value.message


# ── search_accounts ────────────────────────────────────────────────────────


def test_search_accounts_calls_maigret_with_fixed_safe_args(tmp_path, monkeypatch):
    _script, argv_file = _fake_maigret(tmp_path, monkeypatch)
    result = social_search.search_accounts("  alice  ")
    args = json.loads(argv_file.read_text(encoding="utf-8"))
    assert args[0] == "alice"
    assert "--json" in args
    assert args[args.index("--json") + 1] == "simple"
    assert "--folderoutput" in args
    folder = args[args.index("--folderoutput") + 1]
    assert Path(folder).is_absolute()
    assert Path(folder).name.startswith("hrp-maigret-")
    for flag in (
        "--no-autoupdate",
        "--no-recursion",
        "--no-color",
        "--no-progressbar",
        "--exclude-tags",
    ):
        assert flag in args, flag
    assert args[args.index("--exclude-tags") + 1] == "porn,dating"
    assert args[args.index("--timeout") + 1] == "3"
    assert args[args.index("--top-sites") + 1] == "10"
    for forbidden in (
        "--confidence",
        "--ai",
        "--cloudflare-bypass",
        "--use-disabled-sites",
        "--all-sites",
    ):
        assert forbidden not in args, forbidden
    # 临时目录在调用结束后被清理
    assert not Path(folder).exists()
    assert result.raw_input == "alice"
    assert result.username == "alice"
    assert result.derived_from_email is False


def test_search_accounts_passes_minimal_env_without_secrets(tmp_path, monkeypatch):
    _fake_maigret(tmp_path, monkeypatch)
    monkeypatch.setenv("HRP_LLM_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "django-secret-should-not-leak")
    captured: dict[str, object] = {}
    real_run = social_search.subprocess.run

    def recording_run(*args, **kwargs):
        captured["env"] = kwargs.get("env")
        return real_run(*args, **kwargs)

    monkeypatch.setattr(social_search.subprocess, "run", recording_run)
    social_search.search_accounts("alice")
    env = captured["env"]
    assert isinstance(env, dict)
    assert "PATH" in env
    assert "HRP_LLM_API_KEY" not in env
    assert "DJANGO_SECRET_KEY" not in env


def test_search_accounts_parses_sorts_filters_and_builds_materials(
    tmp_path, monkeypatch
):
    _fake_maigret(tmp_path, monkeypatch)
    result = social_search.search_accounts("alice")
    assert [c.site for c in result.candidates] == [
        "GitHub",
        "S" * 80,
        "Reddit",
        "Uncertain",
    ]
    urls = [c.url for c in result.candidates]
    assert "https://github.com/alice" in urls
    assert all(url.startswith(("http://", "https://")) for url in urls)
    assert all(len(url) <= 500 for url in urls)
    assert not any("javascript:" in url for url in urls)
    assert not any("available.example.com" in url or "/aaaa" in url for url in urls)

    github = result.candidates[0]
    assert github.material_title == "社交平台·GitHub：alice"
    content = github.material_content
    assert content.startswith("候选社交账号线索（待人工核实）")
    assert "站点：GitHub" in content
    assert "主页链接：https://github.com/alice" in content
    assert "检索输入：alice" in content
    assert "请打开链接确认是否同一人后再用于后续分析。" in content
    assert len(content) <= 8000
    long_site = result.candidates[1]
    assert len(long_site.material_title) <= 128
    assert long_site.site == "S" * 80


def test_search_accounts_derives_username_from_email(tmp_path, monkeypatch):
    _fake_maigret(tmp_path, monkeypatch)
    result = social_search.search_accounts("alice.smith+work@example.com")
    assert result.raw_input == "alice.smith+work@example.com"
    assert result.username == "alice.smith"
    assert result.derived_from_email is True
    assert result.candidates
    github = next(c for c in result.candidates if c.site == "GitHub")
    assert github.url == "https://github.com/alice.smith"
    assert "由邮箱前缀推导" in github.material_content
    assert "不是按邮箱直查" in github.material_content


def test_search_accounts_caps_candidates_at_fifty(tmp_path, monkeypatch):
    _fake_maigret(tmp_path, monkeypatch)
    result = social_search.search_accounts("many")
    assert len(result.candidates) == 50
    assert result.candidates[0].site == "Site01"
    assert result.candidates[-1].site == "Site50"


def test_search_accounts_empty_result_and_no_db_write(tmp_path, monkeypatch):
    _fake_maigret(tmp_path, monkeypatch)
    result = social_search.search_accounts("empty")
    assert result.candidates == []
    assert FirstCallMaterial.objects.count() == 0

    result = social_search.search_accounts("alice")
    assert result.candidates
    assert FirstCallMaterial.objects.count() == 0


def test_search_accounts_maps_errors_to_readable_chinese(tmp_path, monkeypatch):
    _fake_maigret(tmp_path, monkeypatch)
    with pytest.raises(SocialSearchError) as exc_info:
        social_search.search_accounts("   ")
    assert "请输入要检索的用户名或邮箱前缀" in exc_info.value.message
    assert exc_info.value.status == 400

    with pytest.raises(SocialSearchError) as exc_info:
        social_search.search_accounts("boom")
    assert "退出码 2" in exc_info.value.message
    assert exc_info.value.status == 502

    with pytest.raises(SocialSearchError) as exc_info:
        social_search.search_accounts("missing")
    assert "检索结果文件缺失" in exc_info.value.message
    assert exc_info.value.status == 502

    with pytest.raises(SocialSearchError) as exc_info:
        social_search.search_accounts("badjson")
    assert "检索结果格式不符合预期" in exc_info.value.message
    assert exc_info.value.status == 502

    monkeypatch.setenv("HRP_MAIGRET_BIN", str(tmp_path / "no-such-maigret"))
    with pytest.raises(SocialSearchError) as exc_info:
        social_search.search_accounts("alice")
    assert "未找到 Maigret 检索命令" in exc_info.value.message
    assert exc_info.value.status == 503


def test_search_accounts_timeout_maps_to_readable_error(tmp_path, monkeypatch):
    _fake_maigret(tmp_path, monkeypatch, timeout="0.5")
    with pytest.raises(SocialSearchError) as exc_info:
        social_search.search_accounts("slow")
    assert "超时" in exc_info.value.message
    assert exc_info.value.status == 504
    assert FirstCallMaterial.objects.count() == 0


# ── 来源类型与节点 2 快照 ──────────────────────────────────────────────────


def test_add_material_social_platform_and_web_research_snapshot():
    team = Team.objects.create(name="华东一组", code="east")
    user = User.objects.create_user(username="consultant", team=team)
    case = Case.objects.create(team=team, owner=user, code="C-SP", title="社交平台案件")
    material = add_material(
        case=case,
        user=user,
        source_type="social_platform",
        title="社交平台·GitHub：alice",
        content="候选社交账号线索（待人工核实）",
        url="https://github.com/alice",
        credibility="中",
    )
    assert material.source_type == "social_platform"
    assert material.get_source_type_display() == "社交平台"

    node = generate_node(case=case, node="web_research", user=user)
    entry = node.input_payload["materials"][0]
    assert entry["source_type"] == "social_platform"
    assert entry["source_type_label"] == "社交平台"
    assert node.output_payload["facts"][0]["source_type"] == "social_platform"


# ── 视图：权限 ─────────────────────────────────────────────────────────────


def test_social_search_anonymous_redirected_to_login(client, org):
    r = _post_search(client, org["case"], "alice")
    assert r.status_code == 302
    assert "/login/" in r["Location"]
    assert FirstCallMaterial.objects.count() == 0


def test_social_search_other_scope_gets_403_and_audit(client, org):
    _login(client, org["other"])
    before = AuditLog.objects.filter(action="permission_denied").count()
    r = _post_search(client, org["case"], "alice")
    assert r.status_code == 403
    assert AuditLog.objects.filter(action="permission_denied").count() == before + 1
    assert FirstCallMaterial.objects.count() == 0


def test_social_search_missing_case_404_and_get_405(client, org):
    _login(client, org["user"])
    r = client.post("/cases/999999/first-call/social-search/", {"query": "alice"})
    assert r.status_code == 404
    r = client.get(f"/cases/{org['case'].pk}/first-call/social-search/")
    assert r.status_code == 405


# ── 视图：HTMX partial 与整页回退 ──────────────────────────────────────────


def test_social_search_htmx_returns_partial_without_writing_materials(
    client, org, tmp_path, monkeypatch
):
    _login(client, org["user"])
    _fake_maigret(tmp_path, monkeypatch)
    case = org["case"]
    r = _post_search(client, case, "alice", hx=True)
    assert r.status_code == 200
    body = r.content.decode()
    assert "<html" not in body.lower()
    assert "GitHub" in body
    assert "https://github.com/alice" in body
    assert "待人工核实" in body
    assert "确认并添加为材料" in body
    assert f'action="/cases/{case.pk}/first-call/materials/add/"' in body
    assert 'name="source_type" value="social_platform"' in body
    assert 'name="credibility" value="中"' in body
    assert "命中 4 条" in body
    assert FirstCallMaterial.objects.count() == 0


def test_social_search_htmx_error_and_empty_states(client, org, tmp_path, monkeypatch):
    _login(client, org["user"])
    case = org["case"]
    _fake_maigret(tmp_path, monkeypatch)

    r = _post_search(client, case, "   ", hx=True)
    assert r.status_code == 400
    assert r["X-HTMX-Error-Fragment"] == "1"
    body = r.content.decode()
    assert "请输入要检索的用户名或邮箱前缀" in body
    assert 'role="alert"' in body
    assert "<html" not in body.lower()

    r = _post_search(client, case, "empty", hx=True)
    assert r.status_code == 200
    assert "X-HTMX-Error-Fragment" not in r
    assert "未发现公开主页线索" in r.content.decode()

    monkeypatch.setenv("HRP_MAIGRET_BIN", str(tmp_path / "no-such-maigret"))
    r = _post_search(client, case, "alice", hx=True)
    assert r.status_code == 503
    assert r["X-HTMX-Error-Fragment"] == "1"
    assert "未找到 Maigret 检索命令" in r.content.decode()
    assert FirstCallMaterial.objects.count() == 0


def test_social_search_non_htmx_renders_full_page(client, org, tmp_path, monkeypatch):
    _login(client, org["user"])
    _fake_maigret(tmp_path, monkeypatch)
    case = org["case"]
    r = _post_search(client, case, "alice")
    assert r.status_code == 200
    body = r.content.decode()
    assert "<html" in body.lower()
    assert 'data-node="web_research"' in body
    assert "社交平台检索助手（Maigret）" in body
    assert "GitHub" in body
    assert 'value="alice"' in body
    assert FirstCallMaterial.objects.count() == 0

    r = _post_search(client, case, "   ")
    assert r.status_code == 400
    body = r.content.decode()
    assert "请输入要检索的用户名或邮箱前缀" in body
    assert 'data-node="web_research"' in body


def test_social_search_non_htmx_preserves_first_call_page(
    client, org, tmp_path, monkeypatch
):
    _login(client, org["user"])
    _fake_maigret(tmp_path, monkeypatch)
    case = org["case"]
    r = _post_search(client, case, "alice", page="first_call")
    assert r.status_code == 200
    body = r.content.decode()
    assert "首轮沟通" in body
    assert "社交平台检索助手（Maigret）" in body
    assert 'name="page" value="first_call"' in body


def test_social_search_view_rejects_when_long_task_slots_full(client, org, monkeypatch):
    monkeypatch.setenv("HRP_LONG_TASK_MAX_CONCURRENCY", "1")
    _login(client, org["user"])
    case = org["case"]
    monkeypatch.setattr(
        social_search,
        "search_accounts",
        lambda raw: pytest.fail("并发已满时不应执行社交检索"),
    )
    with long_task_slot():
        r = _post_search(client, case, "alice", hx=True)
    assert r.status_code == 429
    assert r["X-HTMX-Error-Fragment"] == "1"
    assert "并发" in r.content.decode()


# ── 页面结构与人工确认后落库 ───────────────────────────────────────────────


@pytest.mark.parametrize("url_suffix", ["", "first-call/"])
def test_chain_pages_render_social_platform_option_and_search_block(
    client, org, url_suffix
):
    _login(client, org["user"])
    case = org["case"]
    r = client.get(f"/cases/{case.pk}/{url_suffix}")
    assert r.status_code == 200
    body = r.content.decode()
    assert "data-social-search" in body
    assert 'for="social-search-query"' in body
    assert 'id="social-search-query"' in body
    assert 'name="query"' in body
    assert f'action="/cases/{case.pk}/first-call/social-search/"' in body
    assert f'hx-post="/cases/{case.pk}/first-call/social-search/"' in body
    assert 'hx-target="#social-search-results"' in body
    assert 'id="social-search-results"' in body
    assert "社交平台检索助手（Maigret）" in body
    assert "人工确认" in body
    assert '<option value="social_platform"' in body
    assert "社交平台" in body


class _FirstConfirmFormParser(HTMLParser):
    """从 HTMX partial 中解析第一条「确认并添加为材料」表单的隐藏字段。"""

    def __init__(self, action_suffix: str) -> None:
        super().__init__(convert_charrefs=True)
        self.action_suffix = action_suffix
        self.in_form = False
        self.done = False
        self.action = ""
        self.fields: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        attr = dict(attrs)
        if tag == "form" and attr.get("action", "").endswith(self.action_suffix):
            self.in_form = True
            self.action = attr["action"]
        elif tag == "input" and self.in_form and attr.get("name"):
            self.fields[attr["name"]] = attr.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form" and self.in_form:
            self.in_form = False
            self.done = True


def test_confirm_form_parsed_from_partial_posts_to_material_add(
    client, org, tmp_path, monkeypatch
):
    _login(client, org["user"])
    _fake_maigret(tmp_path, monkeypatch)
    case = org["case"]
    r = _post_search(client, case, "alice", hx=True)
    assert r.status_code == 200
    parser = _FirstConfirmFormParser("/first-call/materials/add/")
    parser.feed(r.content.decode())
    assert parser.done is True
    assert parser.action == f"/cases/{case.pk}/first-call/materials/add/"
    fields = dict(parser.fields)
    fields.pop("csrfmiddlewaretoken", None)
    assert fields["source_type"] == "social_platform"
    assert fields["credibility"] == "中"
    assert fields["title"] == "社交平台·GitHub：alice"
    assert fields["url"] == "https://github.com/alice"
    assert fields["content"].startswith("候选社交账号线索（待人工核实）")
    assert "请打开链接确认是否同一人后再用于后续分析。" in fields["content"]
    assert FirstCallMaterial.objects.count() == 0

    r = client.post(parser.action, fields)
    assert r.status_code == 302
    assert r["Location"] == f"/cases/{case.pk}/#node-web_research"
    material = FirstCallMaterial.objects.get(case=case)
    assert material.source_type == "social_platform"
    assert material.credibility == "中"
    assert material.title == "社交平台·GitHub：alice"
    assert material.url == "https://github.com/alice"


def test_confirm_material_from_candidate_saves_social_platform(client, org):
    _login(client, org["user"])
    case = org["case"]
    r = client.post(
        f"/cases/{case.pk}/first-call/materials/add/",
        {
            "page": "",
            "source_type": "social_platform",
            "credibility": "中",
            "title": "社交平台·GitHub：alice",
            "url": "https://github.com/alice",
            "content": "候选社交账号线索（待人工核实）\n站点：GitHub",
        },
    )
    assert r.status_code == 302
    assert r["Location"] == f"/cases/{case.pk}/#node-web_research"
    material = FirstCallMaterial.objects.get(case=case)
    assert material.source_type == "social_platform"
    assert material.credibility == "中"
    body = client.get(f"/cases/{case.pk}/").content.decode()
    assert "社交平台·GitHub：alice" in body
    assert "社交平台" in body


def test_confirm_material_preserves_first_call_page(client, org):
    _login(client, org["user"])
    case = org["case"]
    r = client.post(
        f"/cases/{case.pk}/first-call/materials/add/",
        {
            "page": "first_call",
            "source_type": "social_platform",
            "credibility": "中",
            "title": "社交平台·GitHub：alice",
            "url": "https://github.com/alice",
            "content": "候选社交账号线索（待人工核实）",
        },
    )
    assert r.status_code == 302
    assert r["Location"] == f"/cases/{case.pk}/first-call/#node-web_research"


def test_seed_demo_keeps_materials_empty_after_social_platform_added():
    call_command("seed_demo", "--force")
    case = Case.objects.get(code="C-DEMO-001")
    assert FirstCallMaterial.objects.filter(case=case).count() == 0
