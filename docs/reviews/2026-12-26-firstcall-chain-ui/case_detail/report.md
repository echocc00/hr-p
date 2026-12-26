# Design audit — /var/folders/st/845zkhx54t38jbld4w0xh44h0000gn/T//hrp-ui-VgxBqN/snapshots/case_detail.html

Viewports: 360, 390, 768, 1024, 1440, 1920px · 6 screenshots in `/Users/mac/soft/AI/minimax/project/hr-p/docs/reviews/2026-12-26-firstcall-chain-ui/case_detail`

## LOW · type.scale-unstepped
The rendered type scale skips a level: 14.0px → 16.0px, 16.0px → 18.0px, where the page steps by 1.080.
- 14.0px → 16.0px (ratio 1.143) | 16.0px → 18.0px (ratio 1.125)
- Judged by: 静态：手写的 `font-size` ≥ 24px，落在在用标尺覆盖的区间内，却不是标尺上的任何一档。运行时：渲染出的字号几乎处处按同一个比值递进，唯独有一对相邻字号跳过了整整一级——级差不在标尺上。
- Seen at: mobile-360, mobile-390, tablet-768, laptop-1024, desktop-1440, wide-1920

## LOW · type.measure-length
3 body column(s) run past 40 Chinese characters per line — the longest is 49.6.
- p.panel__text · 49.6 字/行 · 694px wide · 14px type | p · 49.6 字/行 · 694px wide · 14px type | p · 49.6 字/行 · 694px wide · 14px type
- Judged by: 正文行（p / li / dd / blockquote）自身文本 ≥ 60 字符、字号 ≥ 14px、中文占比 ≥ 50%，且每行超过 40 个中文字。`ch` 是「0」的宽度，不是中文字的宽度，所以这里用中文字的实际步进宽度去除栏宽。
- Seen at: tablet-768, laptop-1024, desktop-1440, wide-1920

---

Screenshots are the judgement. Read them before deciding the design is done.