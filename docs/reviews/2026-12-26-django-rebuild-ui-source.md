---
status: current
date: 2026-12-26
stage_target: toolchain
contract_id: 61
project_id: 103
---


UI source audit — /Users/mac/soft/AI/minimax/project/hr-p/django
Scanned 25 files · 2 findings (0 high, 0 medium, 2 low)
Coverage: 12 rule groups ran · 0 test file(s) skipped


── LOW ──

[a11y.no-dark-mode] No dark-mode or theme switching mechanism
  where: django/hrp/static/workbench/css/tokens.css
  why:   Theme tokens are usually the cheapest way to make a product feel finished.
  fix:   Define semantic tokens once, then map them per mode.

[slop.hover-everything] Hover transition on nearly every surface (8×)
  where: django/hrp/static/workbench/css/workbench.css:133
  why:   django/hrp/static/workbench/css/workbench.css:133, django/hrp/static/workbench/css/workbench.css:166, django/hrp/static/workbench/css/workbench.css:283, django/hrp/static/workbench/css/workbench.css:306
  judge: 源码里 `:hover` 伪类出现 4 次及以上。命中数由规则自己的 budget 分级。
  fix:   If everything reacts, nothing is emphasized. Reserve motion for state that changes.

