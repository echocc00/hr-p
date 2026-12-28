# Design audit — http://127.0.0.1:54242/outreach_detail.html

Viewports: 360, 390, 768, 1024, 1440, 1920px · 6 screenshots in `/Users/mac/soft/AI/minimax/project/hr-p/docs/reviews/2026-12-28-outreach-lookup-ui/outreach_detail`

## LOW · touch-target-comfort
13 target(s) pass WCAG AA (24px) but sit under the 44px (WCAG AAA / Apple HIG) and 48px (Material Design) platform guidelines.
- a, a, input, input, input, a
- Seen at: mobile-360, mobile-390

## LOW · card-kit
9/14 rounded/shadowed surfaces share one signature.
- 24px|rgba(88, 68, 44, 0.06) 0px 1px 2px 0px, rgba(88, 68, 44, 0.14) 0px 8px 20px -16px|16px — if this is your one depth mechanism, keep it; otherwise vary the treatment by role (raised, outlined, flat, tinted).
- Seen at: mobile-360, mobile-390, tablet-768, laptop-1024, desktop-1440, wide-1920

---

Screenshots are the judgement. Read them before deciding the design is done.