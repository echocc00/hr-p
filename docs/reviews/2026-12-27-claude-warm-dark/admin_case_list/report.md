# Design audit — http://127.0.0.1:51258/admin_case_list.html

Viewports: 360, 390, 768, 1024, 1440, 1920px · 6 screenshots in `/Users/mac/soft/AI/minimax/project/hr-p/docs/reviews/2026-12-27-claude-warm-dark/admin_case_list`

## LOW · touch-target-comfort
9 target(s) pass WCAG AA (24px) but sit under the 44px (WCAG AAA / Apple HIG) and 48px (Material Design) platform guidelines.
- a.align-middle.inline-block, a.align-middle.inline-block, a.addlink.border, input.appearance-none.bg-white, a, a
- Seen at: mobile-360, mobile-390

## LOW · headings
2 <h1> elements; one is usually right.
- Judged by: 页面没有 `<h1>`，或者有 1 个以上 `<h1>`。读屏软件按标题层级导航，`<h1>` 缺失或重复，页面就没有可导航的结构。
- Seen at: mobile-360, mobile-390, tablet-768, laptop-1024, desktop-1440, wide-1920

## LOW · heading-order
Heading level skipped (h1 -> h3).
- Screen-reader users navigate by heading depth.
- Seen at: mobile-360, mobile-390, tablet-768, laptop-1024, desktop-1440, wide-1920

---

Screenshots are the judgement. Read them before deciding the design is done.