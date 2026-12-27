
UI source audit — /Users/mac/soft/AI/minimax/project/hr-p/django
Scanned 32 files · 1 findings (0 high, 0 medium, 1 low)
Coverage: 12 rule groups ran · 0 test file(s) skipped


── LOW ──

[slop.hover-everything] Hover transition on nearly every surface (6×)
  where: django/hrp/static/workbench/css/workbench.css:62
  why:   django/hrp/static/workbench/css/workbench.css:62, django/hrp/static/workbench/css/workbench.css:321, django/hrp/static/workbench/css/workbench.css:346, django/hrp/templates/unfold/widgets/related_widget_wrapper.html:13
  judge: 源码里 `:hover` 伪类出现 4 次及以上。命中数由规则自己的 budget 分级。
  fix:   If everything reacts, nothing is emphasized. Reserve motion for state that changes.

