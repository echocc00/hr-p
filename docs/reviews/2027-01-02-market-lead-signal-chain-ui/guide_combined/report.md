# Design audit — http://127.0.0.1:65038/guide_combined.html

Viewports: 360, 390, 768, 1024, 1440, 1920px · 6 screenshots in `/Users/mac/soft/AI/minimax/project/hr-p/docs/reviews/2027-01-02-market-lead-signal-chain-ui/guide_combined`

## LOW · type.measure-length
4 body column(s) run past 40 Chinese characters per line — the longest is 50.6.
- p.panel__text · 43.8 字/行 · 608px wide · 14px type | p.panel__text · 43.9 字/行 · 608px wide · 14px type | li · 42.4 字/行 · 678px wide · 16px type
- Judged by: 正文行（p / li / dd / blockquote）自身文本 ≥ 60 字符、字号 ≥ 14px、中文占比 ≥ 50%，且每行超过 40 个中文字。`ch` 是「0」的宽度，不是中文字的宽度，所以这里用中文字的实际步进宽度去除栏宽。
- Seen at: tablet-768, laptop-1024, desktop-1440, wide-1920

---

Screenshots are the judgement. Read them before deciding the design is done.