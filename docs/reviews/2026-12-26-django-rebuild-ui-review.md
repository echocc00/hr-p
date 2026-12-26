---
status: current
date: 2026-12-26
stage_target: toolchain
contract_id: 61
project_id: 103
---

# 视觉评审报告：HRP 工作台骨架（AC-9）· 2026-12-26

> 评审人：主会话（self，按 ui-design Gate 3）；证据目录：`docs/reviews/2026-12-26-django-rebuild-ui/`（6 视口 design-audit）与 `docs/reviews/2026-12-26-django-rebuild-mobile/`（mobile-audit）；六轴评分：`docs/reviews/2026-12-26-django-rebuild-ui-rubric.json`（`judge-rubric --check` 通过，23/30）。
> 设计契约：`django/DESIGN.md`；风格：`enterprise-dense` × `workbench` 宏观结构；signature：案件 6 步进度轨。
> 评审方式：逐张查看 6 视口截图（1440/1920/1024/768/390/360）与 mobile 安全区/键盘/动态字号截图后再落评分，未看截图不得判通过。

## 结论（Verdict）

**Ship with fixes（骨架阶段通过，遗留均为低等级）**：三把审计器 0 Blocker / 0 High / 0 Medium（design/mobile；source 为 0 high / 0 medium，2 条 low），6 视口截图齐全，390 页面无横向滚动，无 `transition: all`。视觉方向成立：左侧 rail + 右主区、hairline 边、单 accent、6 步进度轨在 1440 一屏同排、390 折成 2×3 网格并保持页面无横向滚动。

## 截图路径

design-audit 6 视口（360/390/768/1024/1440/1920）：

- `docs/reviews/2026-12-26-django-rebuild-ui/login/desktop-1440.png`、`docs/reviews/2026-12-26-django-rebuild-ui/login/mobile-390.png`
- `docs/reviews/2026-12-26-django-rebuild-ui/home/desktop-1440.png`、`docs/reviews/2026-12-26-django-rebuild-ui/home/mobile-390.png`
- `docs/reviews/2026-12-26-django-rebuild-ui/case_list/desktop-1440.png`
- `docs/reviews/2026-12-26-django-rebuild-ui/case_detail/desktop-1440.png`、`docs/reviews/2026-12-26-django-rebuild-ui/case_detail/mobile-390.png`、`docs/reviews/2026-12-26-django-rebuild-ui/case_detail/wide-1920.png`

mobile-audit（安全区/键盘/动态字号）：

- `docs/reviews/2026-12-26-django-rebuild-mobile/case_detail/mobile-390-safe-area.png`
- `docs/reviews/2026-12-26-django-rebuild-mobile/home/mobile-390-keyboard.png`
- `docs/reviews/2026-12-26-django-rebuild-mobile/login/landscape-844-safe-area.png`

## 六轴评分

| 轴 | 分数 | 证据 |
|---|---|---|
| Philosophy | 4/5 | 案件详情以 6 步进度轨为唯一主结构，区块围绕「看清走到哪一步」服务；首页统计卡偏通用说明。 |
| Hierarchy | 4/5 | 1440 首屏眼睛先落案件标题 → 当前步「诊断」（accent 左条 + 当前徽标）→ 步骤面板；手机端顺序不变。 |
| Execution | 4/5 | 对齐、hairline 边与间距一致，无横向滚动；残留低等级 `type.scale-unstepped` 与源码 hover 偏多。 |
| Specificity | 4/5 | 建档/诊断/提纲/沟通/判定/反馈与 C-DEMO-001、数据范围「仅本人」长在结构与文案里，不是通用后台。 |
| Restraint | 4/5 | 每屏 accent 仅当前步与主按钮一处，无阴影无渐变；首页统计卡与说明面板略重复但已收敛。 |
| Variety | 3/5 | 案件详情有进度轨/说明条/表单三种形状，列表与首页以面板+表格为主，结构略单一（骨架阶段可接受）。 |

## 首屏落点

- 案件详情（1440×900）：第一落点是页头案件标题「高级后端工程师(演示案件)」，第二落点是当前步「诊断」的高亮节点与「当前」徽标，第三落点是步骤面板的「本步骤的业务闭环将在后续阶段实现」说明条。
- 首页：第一落点是「工作台」标题与两张统计卡（可见案件 1 / 评分表版本 1），主行动按钮「打开案件列表」在卡片内。
- 登录页：第一落点是「登录」标题与唯一主按钮（accent 实心「登录」），卡片居中、白面 hairline 边。
- 手机 390：左 rail 折叠为顶部条 +「导航」开关（Alpine `x-open`），6 步进度轨换行成 2×3，页面无横向滚动。

## accent 数量

- 每屏 accent 元素仅 1 组：当前步节点（accent 左条 + 实心数字 + 「当前」描边徽标）或登录页主按钮；链接「案件列表 / 打开案件 / 首轮沟通」为同色系文字链接，不构成多个强调块。
- 全页无渐变、无 rest 阴影、无第二强调色；`--color-danger` 仅用于表单错误态（本组截图未触发）。

## 是否通用

**不通用**：布局与文案直接绑定猎头辅导工作流——6 步顺序（建档→诊断→提纲→沟通→判定→反馈）与 seed 数据（C-DEMO-001、负责人 demo_consultant、数据范围仅本人）决定页面结构；换掉业务词后进度轨与步骤面板的语义不成立。仍属骨架阶段：步骤面板是占位说明 + 禁用文本域，业务内容待后续 phase 填充。

## 遗留问题

| 等级 | 来源 | 问题 | 处置 |
|---|---|---|---|
| low | ui-source-audit | `a11y.no-dark-mode`：未定义深色主题 | 本阶段不做暗色主题（DESIGN.md 只声明浅色 enterprise-dense）；后续如需暗色另立任务并映射 semantic token |
| low | ui-source-audit | `slop.hover-everything`：`:hover` 出现 8 次（rail 链接、按钮、输入、进度轨等交互控件） | 均绑定可交互状态（链接/按钮/输入/步骤节点），未对非交互容器加 hover；保留并在本报告记录理由 |
| low | design-audit | `type.scale-unstepped`：登录页 14→18px、案件详情 14→16→18px 被判「跳级」 | 18px 为 `--text-xl` 首屏标题/数字档、16px 为 `--text-lg` 品牌/面板标题档；骨架阶段保留该阶梯，后续 phase 调整字号体系时统一处理 |
| — | 人工评审 | 步骤面板为占位文案 + 禁用文本域 | 预期行为：业务闭环留后续 phase；已用 `role="status"` 说明条标注 |
| — | 人工评审 | 首页两张统计卡形状相同（Variety 3/5） | 骨架阶段可接受；后续 phase 用真实业务模块替换统计卡 |

## What's working（值得保留）

- 6 步进度轨作为 signature：当前步用「accent 左条 + 实心编号 + 当前徽标」三重编码（不只靠颜色），已完成步有 ✓，1440 同排 6 个、390 换行不溢出。
- 左侧 rail + 顶部条双形态：桌面 220px 导航，手机折叠为顶部条并由 Alpine 控制 `data-open`，`aria-expanded`/`aria-controls` 语义完整。
- 统一的 hairline 面板与 mono 数字/编号（C-DEMO-001、统计数字）强化了「内部工具」语气。

## Could not verify

- 真实浏览器键盘 Tab 顺序、200% 缩放、读屏软件朗读与真实 iPhone 安全区仅通过 mobile-audit 的 Chromium CDP 模拟（`Emulation.setSafeAreaInsetsOverride`）验证，未在真机/读屏软件上人工走查。
- HTMX 步骤切换后的局部刷新仅由 `test_workbench_skeleton.py` 与金路径脚本验证 HTTP 片段，未在截图流程中点击触发。
