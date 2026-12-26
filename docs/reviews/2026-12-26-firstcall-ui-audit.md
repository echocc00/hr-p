# 首轮深度沟通（firstcall）UI 审计报告（AC-6）

- **方向**：案件详情新增「首轮沟通」页签（材料录入 → 生成要点 → 20 点判定回填 → 确认定稿），桌面 1440 与移动 390 双视口可用、可及、状态齐备，不引入固定像素宽度。
- **文件**：`frontend/web/src/views/module_coach/case/components/FirstCallPanel.vue`、`frontend/web/src/views/module_coach/case/detail.vue`、`frontend/web/src/api/module_coach/firstcall.ts`、`frontend/web/src/__tests__/module-coach-case-firstcall.spec.ts`；截图证据 `docs/reviews/assets/firstcall-{1440,390}.png`、`docs/reviews/assets/firstcall-points-1440.png`。
- **验收**：vitest 行为/源码审计 6/6 通过（退出码 0）；相关 4 个测试文件 56/56 通过（退出码 0）；`pnpm build`（`vue-tsc --noEmit && vite build`）退出码 0；真实 Chromium 1440/390 实测：20 点 / 4 必确认 / 2 材料渲染完整、`controlsOutsideLabel=0`、两视口 `scrollWidth - innerWidth = 0`、`consoleErrors=[]`、`pageErrors=[]`。**无阻塞项**。

## 1. 审计范围与方法

审计对象是「首轮沟通」页签本身（材料表单、材料列表、版本切换、速览/事实/切入点、20 点判定控件、4 项必确认、注意点、话术、保存/确认按钮），覆盖：

1. **行为守护（vitest + jsdom）**：`module-coach-case-firstcall.spec.ts` 6 个用例（页签加载/空态/表单、提交材料、生成与渲染、保存只提交改动点 + confirm、生成报错可读文案、源码/DOM 可及性审计）；
2. **源码结构扫描**：固定像素宽度、`flex-wrap`、`<label>` 数量、空态/错误/加载/禁用文案；
3. **构建类型检查**：`vue-tsc --noEmit` + `vite build`；
4. **真实浏览器回流（Playwright + Chromium headless）**：起隔离后端（8001）+ 假 LLM 网关（9199）+ 前端 dev server（9527），用 API 造「1 个案件 + 2 条材料 + 1 份已生成要点（M1 已回填但未定稿）」，在 1440×900 与 390×844 两视口截图并采样 DOM 指标。

> 浏览器审计复用本机**已安装**的 Playwright CLI/module（`~/.local/bin/playwright` v1.64.0 与本地 Chromium 缓存）；**未新增任何 npm 依赖**。为临时关闭 dev server 的 `open: true` 使用了临时配置 `vite.audit.config.ts`，审计结束已删除、未提交。

## 2. 证据命令与真实输出

| # | 命令 | 退出码 | 真实输出摘要 |
|---|---|---|---|
| E1 | `cd frontend/web && npx vitest run src/__tests__/module-coach-case-firstcall.spec.ts` | 0 | `Test Files 1 passed (1)` / `Tests 6 passed (6)` |
| E2 | `cd frontend/web && npx vitest run src/__tests__/module-coach-case-firstcall.spec.ts src/__tests__/module-coach-case-detail.spec.ts src/__tests__/module-coach-case-profile.spec.ts src/__tests__/module-coach-recording.spec.ts` | 0 | `Test Files 4 passed (4)` / `Tests 56 passed (56)` |
| E3 | `cd frontend/web && pnpm build` | 0 | `vue-tsc --noEmit && vite build` 完成：`✓ built in 25.57s` |
| E4 | 源码扫描（`FirstCallPanel.vue`） | 0 | `fixed_width_matches: []`；`flex_wrap_occurrences: 5`；`grid_cols_classes: ['grid-cols-1', 'grid-cols-2']`；`label_open_tags: 9`；`firstcall-empty:1`、`firstcall-error:1`、`生成中…/添加中…/保存中…/提交中…/'已确认定稿'` 均存在、`disabled` 9 处 |
| E5 | 真实浏览器（Playwright/Chromium，1440×900 + 390×844） | 0 | `counts@1440: {"points":20,"m":10,"r":10,"closings":4,"materials":2,"facts":3,"entryPoints":2,"m1verdict":"命中","m1strength":"强","m1evidence":"候选人说：收入已经到顶了","controlsOutsideLabel":0,"overflow1440":0}`；`overflow@390: 0`；`consoleErrors: []`；`pageErrors: []` |
| E6 | 破坏验证（临时删 `VIEW_TABS` 首轮项与面板挂载） | 1（预期失败） | `Test Files 1 failed (1)` / `Tests 6 failed (6)`；恢复后 E1 重新 6/6 通过 |

说明：

- 既有详情/档案/录音测试文件原本没有 firstcall 模块桩；`detail.vue` 静态导入 `FirstCallPanel` 会拉入 `@utils` 应用配置链导致测试环境起不来，故按该三份文件既有做法补了 `vi.mock("@/api/module_coach/firstcall", ...)` 桩（不改任何既有断言，E2 56/56 通过）。
- E5 中因登录页在 `CAPTCHA_ENABLE=false` 时仍要求滑块通过（见 F5），浏览器会话用「API 登录拿 token → 通过 `context.addInitScript` 写入 `localStorage` 的 `access_token/refresh_token/remember_me` → 打开 `/#/coach/detail?id=1` → 点击 `case-view-tab-firstcall`」进入目标页；登录交互本身不在本次审计范围。

## 3. 双视口回流证据

截图（均已人工查看）：

- 1440 首屏：`docs/reviews/assets/firstcall-1440.png` —— 顶部「生成首轮深度沟通要点」按钮、两列材料表单（材料类型/标题、链接/可信度、内容整行 + 添加材料）、2 条材料、版本切换 `v1 · 草稿`、候选人速览/职业问题类型/本次通话目标、事实采集起始。
- 1440 点卡片区：`docs/reviews/assets/firstcall-points-1440.png` —— 每点卡片展示 key+名称、依据状态、预判/依据事实/轻问/深问/命中信号/放大抓手，以及「判定 / 强度 / 原话·证据」三个 `label` 包裹控件。
- 390 视口：`docs/reviews/assets/firstcall-390.png` —— 表单/卡片单列堆叠，select 与 textarea 占满容器宽，无横向滚动条（`overflow@390: 0`）。

真实浏览器采样（E5）确认：20 个 `firstcall-point`（10 个 `data-key^="M"` + 10 个 `data-key^="R"`）、4 个 `firstcall-closing-check`、2 条 `firstcall-material-item`、3 条 `firstcall-fact`、2 个 `firstcall-entry-point`；M1 回填值（命中 / 强 / 原话）在重读后正确回显到控件；所有 `input,select,textarea` 均位于 `<label>` 内或带 `aria-label`（越界数 0）；无控制台错误与页面异常。

## 4. 状态核对表

| 状态 | 期望 | 实现/证据 | 结论 |
|---|---|---|---|
| 空态（未生成） | 出现明确提示，不白屏 | `firstcall-empty`：「还没有首轮深度沟通要点，先录入网搜材料，再点生成」（E1 用例 1、源码 E4） | 通过 |
| 空材料 | 列表区提示 | 「还没有录入网搜 / 内线材料」（源码） | 通过 |
| 错误态 | `role="alert"` 展示后端可读文案，不显示原始对象 | `firstcall-error`；生成缺料时显示「请先上传简历或录入至少一条网搜材料」（E1 用例 5）；`readableError` 优先后端 `msg` | 通过 |
| 加载态 | 按钮文案切换且禁止重复提交 | 生成中… / 添加中… / 保存中… / 提交中… / 删除中… 对应 `:disabled`（E4 `disabled` 9 处） | 通过 |
| 表单校验禁用 | 标题或内容为空时「添加材料」禁用 | `:disabled="submittingMaterial || !title.trim() || !content.trim()"`（E4/代码） | 通过 |
| 确认后态 | 已确认定稿按钮禁用并改文案 | `:disabled="saving || activeBrief?.status === 1"`，文案「已确认定稿」（E4） | 通过 |
| 保存失败 | 保留本地编辑，不清空用户刚填的判定 | `catch` 只写 `errorMsg`、不重置 `edits`（代码审阅 + `syncEdits` 仅在加载/成功刷新时调用） | 通过（源码审阅；未做真实断网场景截图） |
| 旧版本切换 | 切换版本重置判定编辑态 | `selectVersion` → `syncEdits(activeBrief)`（E1 用例 4 覆盖版本切换后状态初始化） | 通过 |
| 可及性（label） | 每个控件在 `label` 内或有 `aria-label` | jsdom 断言（E1 用例 6）+ 真实 DOM `controlsOutsideLabel: 0`（E5） | 通过 |
| 响应式 | 仅 flex-wrap / grid，无固定像素宽 | 源码扫描（E4）+ 1440/390 截图与 `overflow=0`（E5） | 通过 |

## 5. Findings（含 severity 与通过门槛）

| 编号 | Severity | Finding | 通过门槛 | 结果 |
|---|---|---|---|---|
| F1 | Info | 1440 两列 / 390 单列布局成立，两视口无横向溢出；页面使用 `flex-wrap` 与 `grid-cols-1 lg:grid-cols-2`，无 `width: Npx`/`w-[Npx]` 固定宽度 | 源码无固定像素模式且 `overflow <= 0` | **通过**（E4 `fixed_width_matches: []`、E5 overflow 0/0） |
| F2 | Info | 所有表单控件（5 个材料控件 + 20×3 个判定控件）均可通过 `<label>` 到达 | DOM 越界控件数 = 0 | **通过**（E5 `controlsOutsideLabel: 0`） |
| F3 | Info | 空态 / 加载 / 错误 / 禁用四态齐备，按钮不会重复提交 | vitest 用例 1/2/3/4/5 通过 + 源码扫描 | **通过**（E1 6/6） |
| F4 | Low（不阻塞，后续优化） | 20 个要点每点常驻展开「预判/轻问/深问/命中信号/抓手 + 判定/强度/原话」，1480 高视口下首屏只能看到材料与速览，需滚动浏览长列表；通话中快速定位某点（如 R9）需要长滚动 | 不阻塞 AC-6；记录为后续可选优化（点卡片折叠/锚点导航/仅展开命中项） | **记录，不修改** |
| F5 | Low（环境限制，非本功能引入） | 隔离后端 `CAPTCHA_ENABLE=false` 时，底座登录页 `handleSubmit` 仍要求滑块 `isPassing` 才提交（`login/index.vue` 既有逻辑），导致开发环境无法从登录页表单登录；本次视觉审计用 token 注入绕过登录页 | 不影响本功能接口鉴权与首轮页签验收；属底座登录页既有行为，不在本次范围修改 | **记录并披露**（建议另立条目） |
| F6 | Info | 本地假网关生成的快照带 `[mock]` 占位文案（如「[mock] 候选人速览：基于输入材料生成的占位预判（仅本地验收）」），页面原样展示符合「不二次加工」口径 | 页面不编造、只展示后端内容 | **通过**（真实文案质量待试点时接真实模型观察） |
| F7 | Info | 开发环境底座会弹出「新版本已发布」通知与顶栏引导气泡，偶尔覆盖右上角（非本面板元素）；截图中已关闭通知，引导气泡仅覆盖顶栏一角 | 不遮挡本面板主内容 | **通过**（记录截图环境状态） |

## 6. 结论

- 阻塞项：**无**。
- 「首轮沟通」页签在 1440 与 390 视口布局、可及性、状态完整性、构建与行为守护上全部达到 AC-6 的通过门槛；截图与 DOM 指标来自真实 Chromium 对真实前端页面 + 隔离后端的访问。
- 遗留观察项：F4（20 点长列表可折叠/锚点导航，后续优化）、F5（底座登录页在关闭验证码时仍要求滑块的既有行为，建议另立条目处理）。
