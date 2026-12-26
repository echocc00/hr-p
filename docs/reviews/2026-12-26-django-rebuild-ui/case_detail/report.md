# Design audit — /var/folders/st/845zkhx54t38jbld4w0xh44h0000gn/T//hrp-ui-GUpF0q/snapshots/case_detail.html

Viewports: 360, 390, 768, 1024, 1440, 1920px · 6 screenshots in `/Users/mac/soft/AI/minimax/project/hr-p/docs/reviews/2026-12-26-django-rebuild-ui/case_detail`

## LOW · type.scale-unstepped
The rendered type scale skips a level: 14.0px → 16.0px, 16.0px → 18.0px, where the page steps by 1.080.
- 14.0px → 16.0px (ratio 1.143) | 16.0px → 18.0px (ratio 1.125)
- Judged by: 静态：手写的 `font-size` ≥ 24px，落在在用标尺覆盖的区间内，却不是标尺上的任何一档。运行时：渲染出的字号几乎处处按同一个比值递进，唯独有一对相邻字号跳过了整整一级——级差不在标尺上。
- Seen at: mobile-360, mobile-390, tablet-768, laptop-1024, desktop-1440, wide-1920

---

Screenshots are the judgement. Read them before deciding the design is done.