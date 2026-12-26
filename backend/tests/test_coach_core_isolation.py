"""底座解耦守卫：module_coach 只能通过适配层依赖 FastapiAdmin 底座。

``app/plugin/module_coach/common/core_adapter.py`` 是唯一允许出现 ``from app.<底座>``
的文件。业务文件一律从适配层导入：换底座时只改适配层，业务代码不用跟着改。
"""

from __future__ import annotations

from pathlib import Path

COACH_DIR = Path(__file__).resolve().parent.parent / "app" / "plugin" / "module_coach"
ADAPTER = COACH_DIR / "common" / "core_adapter.py"
SELF_PREFIX = "app.plugin.module_coach"


def _is_direct_platform_import(line: str) -> bool:
    stripped = line.strip()
    if stripped.startswith("from app.") and not stripped.startswith(f"from {SELF_PREFIX}"):
        return True
    return stripped.startswith("import app.") and not stripped.startswith(f"import {SELF_PREFIX}")


def test_coach_imports_platform_only_through_adapter() -> None:
    assert ADAPTER.exists(), f"缺少适配层: {ADAPTER}"
    offenders: list[str] = []
    for path in sorted(COACH_DIR.rglob("*.py")):
        if path == ADAPTER:
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _is_direct_platform_import(line):
                offenders.append(f"{path.relative_to(COACH_DIR)}:{lineno}: {line.strip()}")
    assert not offenders, (
        "以下 module_coach 文件仍直接依赖底座（应改为从 common.core_adapter 导入）：\n"
        + "\n".join(offenders[:40])
        + f"\n... 共 {len(offenders)} 行"
    )
