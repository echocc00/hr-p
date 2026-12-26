#!/usr/bin/env python3
"""检查 FastapiAdmin 上游版本与公开安全公告（只读，零第三方依赖）。

用法（建议用项目 venv 的 Python 3.12，含 tomllib）：
    backend/.venv/bin/python scripts/check_upstream_security.py

退出码：
    0 = 本地版本未落后于上游 tag 且 NVD 无相关 CVE
    1 = 需要人工复核（版本落后 / 检索到 CVE）
    2 = 网络不可达（不能据此判定安全）

接线建议：作为发布前/每周例行检查；也可放进 CI 的定时 job。
配套文档：docs/security/upstream-tracking.md
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "fastapiadmin/FastapiAdmin"
TIMEOUT_SECONDS = 20


def _get_json(url: str) -> object:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "hr-p-upstream-security-check",
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - 固定 https 地址
        return json.load(response)


def _local_version() -> str:
    with (ROOT / "backend" / "pyproject.toml").open("rb") as fh:
        return str(tomllib.load(fh)["project"]["version"])


def _version_tuple(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", value)[:3])


def main() -> int:
    local = _local_version()
    print(f"本地底座版本 (backend/pyproject.toml): {local}")

    needs_review: list[str] = []
    network_failed = False

    try:
        tags = _get_json(f"https://api.github.com/repos/{REPO}/tags?per_page=20")
        names = [tag["name"] for tag in tags if isinstance(tag, dict) and "name" in tag]
        semver_tags = [name for name in names if re.match(r"^v?\d+(?:\.\d+)+$", name)]
        print(f"上游 tags（前 5）: {names[:5]}")
        if semver_tags:
            latest = max(semver_tags, key=_version_tuple)
            if _version_tuple(local) < _version_tuple(latest):
                needs_review.append(f"本地版本 {local} 落后上游 tag {latest}")
    except Exception as exc:  # noqa: BLE001 - 脚本需要容错并给出退出码
        network_failed = True
        print(f"[WARN] GitHub tags 查询失败: {exc}")

    try:
        release = _get_json(f"https://api.github.com/repos/{REPO}/releases/latest")
        if isinstance(release, dict):
            print(f"上游最新 release: {release.get('tag_name')} ({release.get('published_at')})")
    except Exception as exc:  # noqa: BLE001
        network_failed = True
        print(f"[WARN] GitHub release 查询失败: {exc}")

    try:
        nvd = _get_json("https://services.nvd.nist.gov/rest/json/cves/2.0?keywordSearch=FastapiAdmin")
        vulns = nvd.get("vulnerabilities", []) if isinstance(nvd, dict) else []
        print(f"NVD 检索到 {len(vulns)} 条 FastapiAdmin 相关 CVE:")
        for item in vulns:
            cve = item.get("cve", {})
            description = next(
                (d.get("value", "") for d in cve.get("descriptions", []) if d.get("lang") == "en"),
                "",
            )
            print(f"  - {cve.get('id')} | {str(cve.get('published', ''))[:10]} | {description[:160]}")
        if vulns:
            needs_review.append(f"NVD 存在 {len(vulns)} 条相关 CVE，需逐条核对本地是否受影响")
    except Exception as exc:  # noqa: BLE001
        network_failed = True
        print(f"[WARN] NVD 查询失败: {exc}")

    if needs_review:
        print("需人工复核: " + "；".join(needs_review))
        return 1
    if network_failed:
        print("网络不可达：无法完成检查（不能据此判定安全）")
        return 2
    print("OK: 本地版本未落后且 NVD 无相关 CVE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
