---
status: current
date: 2026-12-28
stage_target: deliverable
contract_id: 69
project_id: 103
---

# 视觉评审报告：多轮个性化触达（工作台 outreach 三页）· 2026-12-28

> 评审人：主会话（self，按 ui-design Gate 3 看截图打分）；人工验收独立性：用户本人浏览器实操确认见文末「用户验收」与契约 #69 证据（AC-10 `by=user`）。
> 方向：沿用 **A 案卷台 · Claude 暖色修订**（`macro workbench` + `style warm-tactile` + `pairing news-public` + `signature content-crossfade`，D22/D23），本轮不重开方向卡，只新增触达页签名（`django/DESIGN.md` §4、D34）。
> 证据目录：`docs/reviews/2026-12-28-outreach-ui/`（亮色 design-audit 3 页 `outreach_list outreach_new outreach_detail` × 6 视口 = 18 张）、`docs/reviews/2026-12-28-outreach-mobile/`（3 页 × 5 张 = 15 张 mobile-audit：安全区 / 键盘 / 200% 动态字号 / 横屏）；源码审计：`docs/reviews/2026-12-28-outreach-ui-source.json/.md`；六轴评分：`docs/reviews/2026-12-28-outreach-ui-rubric.json`（`judge-rubric --check` 通过，26/30）。
> 快照来源：`render_ui_snapshots --with-outreach`（`seed_demo` 注入演示目标「林嘉」+ 2 条合成事实素材 + FakeLLM 生成的 v1 草稿序列；无真实猎头数据与联系方式）。

## 结论（Verdict）

**Ship（可交付）**：outreach 三页在 warm-tactile 案卷台上成立，三把尺子 0 Blocker / 0 High / 0 Medium，六轴 26/30。目标库为 2×2 统计卡（首卡带「新建目标」）→ 筛选（状态/关键词）→ 6 列软边表格（≤48rem 改字段行卡片）；新建页是一张三列纸面表单；详情页按「目标信息与结果记录 → 已知事实素材 → 生成 4 轮序列 → 最新序列 → 4 张轮次卡（草稿可编辑 / 已确认只读+发送）」线性展开，每轮带轮次、D日、渠道与个性化依据（事实标题 + 服务端摘要 + 来源链接）。

- `ui-source-audit`：41 files，**0 high / 0 medium / 1 low**（既有 `slop.hover-everything` 6 处，本轮未新增 hover 规则）。
- `design-audit`：3 页 × 6 视口 = 18 张，**0 high / 0 critical / 0 blocker / 0 medium**；`outreach_list` 0 findings；`outreach_new` 1 low（行内链接触控高度）；`outreach_detail` 2 low（8 个行内链接触控高度、8/10 面板共享同一 card-kit 签名）。
- `mobile-audit`：3 页 × 5 张 = 15 张（安全区 / 键盘 / 200% 根字号 / 横屏），**0 high / 0 medium / 0 findings**（初版 `outreach_detail` 有 1 high `mobile.dynamic-type-overflow`，已修复并复测）。
- 看图 + 审计迭代中修掉的问题：
  1. `outreach_detail` 在 200% 根字号（32px）下横向溢出 21px（390 视口下内容 411px）。定位为「个性化依据」列表里的 `.badge` 设了 `white-space: nowrap`，最长的「公开演讲：电池寿命预测模型」在 24px 字号下撑到 346px；给 `.outreach-basis__item .badge` 与 `.outreach-meta .badge` 加 `max-inline-size: 100%; white-space: normal; overflow-wrap: anywhere;` 后 `scrollWidth` 回到 390，三页 mobile-audit 全部 `{}`。
  2. 依据徽标允许换行后，desktop 事实素材卡的标题胶囊也保持正常换行，无裁切/重叠。

## 截图路径

design-audit（360/390/768/1024/1440/1920 六视口，全页截图；目录 `docs/reviews/2026-12-28-outreach-ui/`）：

- 目标库：`docs/reviews/2026-12-28-outreach-ui/outreach_list/desktop-1440.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_list/wide-1920.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_list/laptop-1024.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_list/tablet-768.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_list/mobile-390.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_list/mobile-360.png`
- 新建目标：`docs/reviews/2026-12-28-outreach-ui/outreach_new/desktop-1440.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_new/wide-1920.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_new/laptop-1024.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_new/tablet-768.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_new/mobile-390.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_new/mobile-360.png`
- 目标详情：`docs/reviews/2026-12-28-outreach-ui/outreach_detail/desktop-1440.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_detail/wide-1920.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_detail/laptop-1024.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_detail/tablet-768.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_detail/mobile-390.png`、`docs/reviews/2026-12-28-outreach-ui/outreach_detail/mobile-360.png`

mobile-audit（安全区 / 键盘 / 200% 动态字号 / 横屏；目录 `docs/reviews/2026-12-28-outreach-mobile/`）：

- 目标详情 200% 根字号：`docs/reviews/2026-12-28-outreach-mobile/outreach_detail/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-28-outreach-mobile/outreach_detail/landscape-844-dynamic-type.png`、`docs/reviews/2026-12-28-outreach-mobile/outreach_detail/mobile-390-safe-area.png`、`docs/reviews/2026-12-28-outreach-mobile/outreach_detail/mobile-390-keyboard.png`
- 目标库：`docs/reviews/2026-12-28-outreach-mobile/outreach_list/mobile-390-safe-area.png`、`docs/reviews/2026-12-28-outreach-mobile/outreach_list/mobile-390-dynamic-type.png`、`docs/reviews/2026-12-28-outreach-mobile/outreach_list/landscape-844-dynamic-type.png`
- 新建目标：`docs/reviews/2026-12-28-outreach-mobile/outreach_new/mobile-390-keyboard.png`、`docs/reviews/2026-12-28-outreach-mobile/outreach_new/mobile-390-dynamic-type.png`

## 六轴评分

评分表：`docs/reviews/2026-12-28-outreach-ui-rubric.json`（`judge-rubric --check`：**26/30**）。

| 轴 | 分数 | 证据 |
|---|---|---|
| Philosophy | 5/5 | 三页共用「触达案卷 + 人工把关」一个想法：奶油底 `#F0EEE6` + 白纸圆角面板（24/16/10px + 暖棕轻影）+ 墨色衬线标题 + 陶土强调 + 墨色药丸主操作；目标库 2×2 统计卡（含观察性计数说明）→ 筛选 → 目标表；新建页三列纸面表单；详情页按「目标信息与结果记录 → 已知事实素材 → 生成序列 → 4 轮卡片（草稿可编辑/已确认只读+发送）」推进，AI 只填草稿、依据由事实派生。 |
| Hierarchy | 4/5 | `outreach_list` 1440：标题「触达」→ 2×2 统计卡（首卡带「新建目标」）→ 筛选（状态/关键词/筛选）→ 目标列表（目标/已知联系方式/状态/最新序列/负责人/操作）；`outreach_new` 1440：单张「目标人选信息」面板三列字段（姓名/公司/职位、邮箱/领英/GitHub、备注）→「创建目标」+「返回触达列表」；`outreach_detail` 1440：目标面板（元信息 + 记录回复/拿到电话/拒绝）→ 已知事实素材 → 多轮个性化触达序列 → 最新序列 v1 → 4 张轮次卡（第 1 轮 D1 邮件 / 第 2 轮 D3 领英 / 第 3 轮 D5 邮件 / 第 4 轮 D7 邮件）；390/768 顺序不变，元信息单列、表格改字段行卡片。扣分点：详情页较长（1440 全页高 4882px），「生成多轮触达序列」与轮次卡在首屏之下。 |
| Execution | 4/5 | 7 档字号、4px 间距、圆角梯队与暖棕阴影一致；本轮修复 200% 根字号下依据徽标溢出（411→390），mobile-audit 三页 0 findings；草稿/已确认/已停止状态与错误/提示横幅可见；`outreach_detail` 残留 2 条 low（行内链接 24–43px、8/10 面板共享 card-kit 签名），`outreach_new` 1 条 low（行内链接），源码 1 条既有 hover low。 |
| Specificity | 5/5 | 版式与词汇只属于「无电话候选人多轮触达」：已知联系方式胶囊（邮箱/领英/GitHub）、观察性转化（已拿电话/目标总数，非行业基准）、已知事实素材（可信度+来源链接+删除）、固定 4 轮 D1/D3/D5/D7、每轮切入角度/标题/备选标题/正文/CTA/个性化依据（事实标题+摘要+来源）、标记已发送 / SMTP 默认关闭 / 记录回复·拿到电话·拒绝、序列历史版本；换成别的产品不成立。 |
| Restraint | 4/5 | 单一陶土强调色相（`#A84A2E`）只落在 logomark、当前导航「触达」、面包屑「触达」与来源/打开链接；主操作（新建目标、筛选、创建目标、记录拿到电话、生成序列、确认序列、标记已发送）为墨色药丸，次操作为 ghost；状态色只作语义（待执行/已发送/已停止、已回复、已拿电话、已拒绝徽标与错误横幅）；无渐变、无新增 hover 规则；扣分来自面板统一圆角/阴影密度的 low。 |
| Variety | 4/5 | 形状有节奏：统计卡网格、单行筛选表单、软边数据表（移动端字段行卡片）、三列新建表单、详情页元信息 dl + 三列表单组、事实素材卡列表、生成说明面板 + 确认条、4 张轮次卡（草稿态编辑表单 + 下方依据；已确认态只读 dl + 发送操作行）、事件列表与序列历史；轮次卡同构但每轮带轮次/D日/渠道/目标标识，属于有意节奏。 |

## 首屏落点

- 目标库 `/outreach/`（1440×900）：第一落点是衬线标题「触达」；第二落点是 2×2 白色圆角统计卡（目标总数 1 带墨色药丸「新建目标」/ 触达中 0 带「待触达 1 · 已拒绝 0」/ 已回复 0 / 已拿电话 0 带说明「观察性转化 0.0%（已拿电话 / 目标总数，仅统计当前可见记录，非行业基准）」）；第三落点是单行筛选面板（状态「全部状态」、关键词「姓名/公司/职位/邮箱/电话」、药丸「筛选」）与目标列表（林嘉 · 某新能源科技 · 算法负责人 · 邮箱/领英/GitHub 胶囊 · 待触达徽标 · v1 · 草稿 已发送 0 / 4 · demo_consultant · 打开目标）。
- 新建目标 `/outreach/new/`（1440×900）：面包屑「触达 / 新建目标」→ 白纸面板「目标人选信息」说明（只填已知公开信息，系统不会自动抓取/枚举/猜测）→ 三列字段（姓名必填/公司/职位 + 邮箱/领英/GitHub）+ 备注 textarea → 墨色药丸「创建目标」与 ghost「返回触达列表」。
- 目标详情 `/outreach/<pk>/`（1440×900）：面包屑「触达 / 林嘉」→ 目标面板（标题「林嘉」+ 待触达徽标 + 浅底元信息：公司/职位/邮箱/领英/GitHub/电话/负责人/备注）→ 三列结果表单（记录回复/备注、电话（必填）+拿到电话备注+「记录拿到电话」、拒绝备注+「记录拒绝」）→「已知事实素材」（2 条事实：公开演讲：电池寿命预测模型 高可信/来源链接、开源项目 batlife 中可信/来源链接，+ 添加事实表单）→「多轮个性化触达序列」说明与「生成多轮触达序列」→ 最新触达序列 v1（草稿 + 模型提供方 fake + 生成时间 +「确认序列」）→ 第 1..4 轮卡片（切入角度/邮件标题/备选标题/正文/CTA/保存本轮 + 个性化依据）→ 序列历史版本。390 手机端顶部为品牌行 + 导航 + 主题切换 → 标题/用户胶囊 → 面包屑 → 元信息单列 → 结果表单单列 → 事实卡 → 生成 → 序列 → 4 轮卡片单列，无横向滚动。
- 移动端（mobile-audit）：390 安全区（47/34px）无遮挡；新建页键盘弹起聚焦「姓名」字段在可见区；200% 根字号（32px）下 390 与横屏 844 三页均无横向溢出、文字不裁切。

## accent 数量

- 强调色只有 **1 个色相**：陶土 clay（`--color-accent: #A84A2E`；暗色映射 `#E08A6B`）。同一屏（目标详情 1440）可见 accent 着色约 5 组：陶土圆形 logomark、左侧 rail 当前项「触达」（accent 字 + accent-soft 底）、面包屑「触达」链接、事实来源链接与依据「来源」链接、目标列表「打开目标」链接；这些属于同一组强调。
- 状态色只作语义：`--color-success`（已发送/已拿电话/已确认徽标）、`--color-danger`（错误/已拒绝徽标）、`--color-accent`（待执行/待触达/触达中/已回复等徽标用陶土浅底/中性浅底），不额外引入色相。
- 实心强调只给 logomark；主按钮「新建目标」「筛选」「创建目标」「记录拿到电话」「生成多轮触达序列」「确认序列」「标记已发送」为墨色 `#141413` 药丸（`--color-action`），不计入 accent；无渐变；阴影只有 rest/raised 两档暖棕双层阴影。

## 是否通用

**结构不通用，视觉语言可通用**：三页版式长在「无电话目标 → 录入已知事实 → AI 按固定 4 轮节奏生成草稿 → 顾问编辑/确认/外发 → 记录回复/拿到电话/拒绝」的触达案卷流程上——已知联系方式胶囊、观察性转化计数、已知事实素材（可信度 + 来源 + 删除）、固定 D1/D3/D5/D7 节奏与渠道、每轮切入角度/标题/备选标题/正文/CTA/个性化依据、标记已发送与 SMTP 默认关闭、结果记录与序列历史；这些语义换词就散架。配色、圆角、阴影与表格/表单/徽标组件沿用整站 warm-tactile 案卷台（D22/D23），换主题仍成立；因此「视觉语言通用、结构与词汇专用」。

## 遗留问题

| 等级 | 来源 | 问题 | 处置 |
|---|---|---|---|
| low | ui-source-audit | `slop.hover-everything`：`:hover` 6 处（`workbench.css` 的 `a:hover`、`.btn:hover`、`.btn--primary:hover` + Unfold 模板 hover 工具类） | 与 2026-12-27/28 基线相同；本轮未新增 hover 规则，保留并登记理由 |
| low | design-audit（outreach_detail） | `touch-target-comfort`：mobile-360/390 下 8 个行内链接（面包屑/来源链接/依据来源/打开链接等）高度 24–43px | 行内文字链接语义保留；`:focus-visible` 2px 焦点环与 44px 胶囊按钮/表单控件已覆盖主要操作；记为 accepted low |
| low | design-audit（outreach_detail） | `card-kit`：8/10 圆角/阴影面板共享同一签名（24px 圆角 + 暖棕 rest 阴影） | 这是 warm-tactile 案卷台「全部面板同一张纸」的既有单一深度机制（D23），保留 |
| low | design-audit（outreach_new） | `touch-target-comfort`：1 个行内链接（面包屑「触达」）高度 24–43px | 同上，accepted low |
| 人工（观察，既有共用） | mobile-audit 截图 | 200% 根字号横屏下，左侧 rail 底部 sticky 的主题切换条会压在导航链接上（`docs/reviews/2026-12-28-outreach-mobile/outreach_detail/landscape-844-dynamic-type.png`；既有 lead_detail 同款截图一致） | 属全站共用 base 布局既有行为，非本轮触达页引入；本轮不改共用组件，登记观察供后续统一处理 |
| 人工（观察） | outreach_detail 1440×900 | 页面较长（4882px），「生成多轮触达序列」与轮次卡在首屏之下 | 流程要求先核对目标与事实素材再生成；保留当前顺序，若希望首屏直接触发需产品侧确认信息取舍 |
| 已修 | 看图 + mobile 审计 | `outreach_detail` 200% 根字号下横向溢出 21px（411px in 390px），根因为依据徽标 `white-space: nowrap` 撑宽 | `.outreach-basis__item .badge`、`.outreach-meta .badge` 改为可换行（`max-inline-size:100%; white-space:normal; overflow-wrap:anywhere`）；mobile-audit 三页复测 `{}` |
| 人工（验收） | AC-10 / OC-1 | 用户本人浏览器实操与截图确认 | 待用户回执；结果记录于契约 #69 证据与下方「用户验收」 |

## 用户验收

- 2026-12-28：用户通过验收确认卡片（ask_user requestId `ask_1a9f84c7fdf34b5e3de756eb`）选择 **「确认验收」**，确认触达工作台三页视觉评审报告（截图 27 张、六轴 26/30）与主流程可用；记入契约 #69 证据：AC-10 `pass/by=user`、OC-1 `pass/by=user`（artifact 为本报告 / `docs/outreach/使用与验收.md` §7）。
