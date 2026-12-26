"""/ops（SSH + DB 控制台）默认下线守卫。

背景：底座默认挂载 /api/v1/ops（SshRouter / DbConsoleRouter），业务未使用却扩大攻击面
（CVE-2026-160027 提及的 ticket/ssh/dbconsole 删除绕过端点均在其中）。P0 收紧：
不再挂载 /ops 路由，并从菜单种子移除运维管理节点。
"""

from __future__ import annotations

import json
from pathlib import Path

import app.api.v1.routers as routers


def test_ops_domain_is_not_registered() -> None:
    assert "/ops" not in routers.DOMAIN_CONTROLLERS


def test_no_ops_route_paths_mounted() -> None:
    paths = [getattr(route, "path", "") for route in routers.api_v1.routes]
    ops_paths = [p for p in paths if p.startswith("/ops")]
    assert not ops_paths, f"/ops 路由仍在挂载: {ops_paths[:5]}"


def test_ops_menu_seed_is_removed() -> None:
    menu_json = Path(__file__).resolve().parent.parent / "sql" / "sys_menu.json"
    data = json.loads(menu_json.read_text(encoding="utf-8"))
    ops_roots = [item for item in data if item.get("route_path") == "/ops"]
    assert not ops_roots, "菜单种子仍包含 /ops 运维管理节点"

    def _walk(nodes: list[dict]) -> list[str]:
        found: list[str] = []
        for node in nodes:
            if str(node.get("permission") or "").startswith("module_ops:"):
                found.append(str(node.get("permission")))
            found.extend(_walk(node.get("children") or []))
        return found

    assert not _walk(data), "菜单种子仍包含 module_ops:* 权限节点"
