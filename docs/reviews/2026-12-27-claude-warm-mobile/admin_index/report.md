# Mobile audit — http://127.0.0.1:52287/admin_index.html

Viewports: mobile-390 (390×844), landscape-844 (844×390) · 5 screenshots in `/Users/mac/soft/AI/minimax/project/hr-p/docs/reviews/2026-12-27-claude-warm-mobile/admin_index`

## LOW · nav.hidden-without-alternative
The navigation is pushed to the end of the page at this width.
- nav#nav-sidebar-inner.bg-base-50: 49 of 49 links do not render here (/admin/, /admin/callprep/, /admin/callprep/callprepitem/, /admin/callprep/callprep/, /admin/diagnosis/, /admin/diagnosis/diagnosis/). The same destinations are reachable further down (/admin/callprep/, /admin/callprep/callprepitem/, /admin/callprep/callprep/, /admin/diagnosis/, /admin/diagnosis/diagnosis/, /admin/diagnosis/diagnosisitem/), so the site can still be navigated — but the way in is at the bottom of the page, not at the top.
- Judged by: 某个 `nav` 或 `[role="navigation"]` 内有 2 个以上 `a[href]`，其中至少一个不渲染（`getClientRects()` 为空），而页面上没有菜单开关控件（nav 内的 button / `[role=button]` / summary / 指向 nav 内的 `[aria-controls]`），并且那些隐藏目标在 nav 之外也没有可见的同 href 链接。隐藏目标在别处仍可达时报 low，无处可达时报 medium。
- Seen at: mobile-390 / safe-area, landscape-844 / safe-area

---

Screenshots are the judgement. Read them before deciding the design is done.