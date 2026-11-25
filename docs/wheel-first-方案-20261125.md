---
项目: hr-p
名称: 猎头 AI 辅导工作台
日期: 2026-11-25
状态: 待定版（P4 停下等确认）
---

# 复用调研与拆分方案：猎头 AI 辅导工作台 · 2026-11-25

> 本文档是唯一事实源。后续实施会话先读它再动手。

---

## 1. 需求卡

### 一句话需求

给 20-50 人规模的猎头团队做一套 **AI 辅助工作台**：把「简历筛选 → 找简历漏洞 → 电话沟通辅导 → 拿面试反馈 → 多轮迭代」这条链路做成 **输入 → 输出 → 校验回馈** 的闭环，AI 的判断必须贴着**猎头本人（你）的方法论**跑，而不是给通用建议。

### 业务事实（来自用户原话，非推测）

- 商业模式：帮助求职者面试成功，**收取求职者费用**。转化率 = 付费转化率 = 项目的商业命脉。
- 工作流：筛简历 → 找简历问题 → 电话沟通辅导 → 拿反馈 →（多轮）沟通辅导 → 拿反馈。
- 语音是第二数据源：通话录音 → AI 分析 → **产出下一次沟通的内容**。
- 每个环节都有输入、输出、**校验回馈机制**。
- 「怎么算好的」由用户的方法论和审美定义，AI 必须结合用户的内容来判。

### P0 校准结论（用户已确认）

| 维度 | 结论 | 影响 |
|---|---|---|
| 使用规模 | 20-50 人，多小组、多城市 | 需要小组级数据隔离 + 审计留痕；**不需要**求职者自助端 → 不做多租户 SaaS |
| 数据合规 | 可上云，但敏感字段需脱敏 | 架构留「模型网关 + 脱敏中间件」，不做全离线 |
| 方法论载体 | **已整理成标准的一部分 + 未整理的一部分并存** | 需要「结构化知识 + 隐性经验补录」双轨，不是单纯做知识库 |
| 部署形态 | 用户要求：**先给初步设计方案的对比**（设备组件、大概怎么部署、差异），实现细节暂不展开 | 本文档第 9 节给三形态对比 |
| 成功标准 | 未直接给 | 见下方 §1.1（本文档提出，待用户确认） |

### 1.1 成功标准（本文档提出，待用户纠正）

不能只定「功能能用」。既然目标是**提升转化率**，系统必须自带转化度量，否则无从判断 AI 是否真的有用：

1. **效率**：单份简历从「收到」到「可打电话」的产出耗时 ≤ 5 分钟（现状是人工逐条看，估 30-60 分钟）
2. **质量**：AI 诊断建议的**猎头采纳率** ≥ 60%（这是「校验回馈」是否真的转化的硬指标）
3. **业务**：进入辅导流程的候选人，**沟通 → 面试 → 付费**的漏斗可被系统完整追踪，能按猎头/小组/简历版本切分对比
4. **可归因**：能回答「AI 建议采纳率高的那批简历，面试邀约率是否更高」

> 第 4 条是最有价值的，也是最容易被忽略的。**没有这条，系统只是一个好用的工具，不是一个能证明自己有价值的系统。**

### 技术栈约束（用户未指定 → 本文档选定，理由见模块卡）

Python 后端 + Vue3 前端 + PostgreSQL + 可插拔模型接入。原因：语音栈（FunASR）为 Python 生态，简历解析与 AI 编排同为 Python 生态，**单一语言运行时降低运维复杂度**。

---

## 2. 整轮子调研

### 结论：**无合格整轮子**（判定依据如下）

按 `references/01` 渠道清单执行，实际探测：

- **渠道四态体检**（`probe-channels.sh`，2026-11-25 实测）：`xcomptek/awesome-saas-boilerplates` OK、`EinGuterWaran/awesome-opensource-boilerplates` OK、`openalternative.co` 403 反爬、`opensourcealternative.to` OK、`melvin0008` 与 `RunaCapital` 两条 STALE 降级为线索源。
- **GitHub topic `interview-coach`** 实测：31 个仓库，star 分布 0-6，全部为个人练习项目（`weiyu1029/Interview_Thread_AI` star 4、`double-k-3033/Interview-Dojo` star 0、`Teeshaa10/AI-Interview-Coach` star 0）。
- **整轮子候选逐个评估**：

| 项目 | 地址 | star | license | 判定 |
|---|---|---|---|---|
| Teeshaa10/AI-Interview-Coach | github.com/Teeshaa10/AI-Interview-Coach | 0 | MIT | 淘汰：候选人视角（模拟面试），非猎头视角；需 MongoDB Atlas + ChromaDB 云依赖；无方法论注入机制 |
| interviewcrew/codebase | github.com/interviewcrew/codebase | 4 | MIT | 淘汰：候选人自用工具，Next.js + Stream.io + Ngrok，视频面试方向，非「猎头辅导闭环」 |
| CareerForge AI | github.com/muhammadawaiskhalid/careerforge-ai | 0 | 教育用途声明 | 淘汰：仅 1 commit，PHP 后端，无生产就绪度 |
| Interview-AI | github.com/Saloniparate/Interview-AI | — | — | 淘汰：仅支持英文，无语音功能（作者自述），明确不支持本场景 |
| jennifer88huang/interview-skills | github.com/jennifer88huang/interview-skills | — | 开源 | **仅参考**：结构值得借鉴（`references/` 拆成 jd-parser / resume-parser / question-design / bei-framework 四件套），但是纯 Prompt 文档不是系统 |

**判定依据**：没有任何一个候选同时满足 ① 猎头视角（不是求职者视角）② 语音转写→沟通建议链路 ③ 方法论可注入且可版本化 ④ 多小组数据隔离 ⑤ 生产就绪度。**进入完整 P2→P3，按模块拼装。**

### 检索渠道清单（完整留档）

GitHub topic `interview-coach`、GitHub code/repo 搜索（7 组查询式）、awesome-saas-boilerplates 两个清单、opensourcealternative.to、pypi/npm 检索、web_search 5 组（ASR 中文 / 简历解析 / RAG 知识库 / LLM 网关 / 后台脚手架）。

---

## 3. 模块清单与拆分依据

### 拆分维度选择

**默认纵切（vertical slice）**，但本项目有一个特殊约束：**方法论引擎是所有 AI 产出的共同依赖**，横切它会让所有模块都等它。因此采用**「纵切为主 + 方法论引擎作为被依赖的底座先行」**的混合：

- 方法论引擎不横切全部代码，只以**「可版本化的 rubric 数据 + 一套检索/装配服务」**的形式存在，各业务模块通过接口调用它 → 满足「依赖全走接口、可 mock」。
- 其余模块纵切：每个模块自己带 UI + 校验层 + 持久化。

### 模块素描表

| 候选模块 | 职责一句话 | 依赖 | 被依赖 | 标准件? | 首选来源 |
|---|---|---|---|---|---|
| auth-tenant | 登录、会话、组/角色/数据范围 | — | 全部 | ✅ | FastapiAdmin 内置 |
| case-entity | 候选人/岗位/辅导案件主档 | auth-tenant | 几乎全部 | ✅ | FastapiAdmin CRUD 生成器 |
| resume-parse | 简历文件 → 结构化字段（PDF/DOCX/OCR） | case-entity | diagnosis | ⚠️半标准 | 自研（LLM 结构化）+ pypdf/python-docx |
| rubric-engine | 方法论 → 可版本化评分量表 → AI 评判依据 | — | diagnosis, call-analyze | 🔴**核心件** | 自研 |
| diagnosis | 简历漏洞诊断 → 改写建议 → 猎头审核 | resume-parse, rubric-engine | call-prep | 🔴**核心件** | 自研 |
| call-prep | 沟通前：诊断结果+岗位 → 本次沟通要点与话术 | diagnosis, rubric-engine | call-analyze | 🔴**核心件** | 自研 |
| call-analyze | 通话录音 → 转写/分说话人 → 沟通质量与下次动作 | rubric-engine | call-prep(下一轮) | 🔴**核心件** | FunASR + 自研分析 |
| feedback-loop | 猎头对 AI 产出的采纳/修正 → 反哺 rubric | diagnosis, call-analyze | rubric-engine | 🔴**核心件** | 自研 |
| llm-gateway | 模型接入、脱敏、成本、缓存 | — | 全部 AI 模块 | ✅ | LiteLLM |
| observability | 调用日志、成本、提示词版本、效果指标 | llm-gateway | — | ✅ | Langfuse（可选） |
| conversion-metrics | 转化漏斗度量与归因 | case-entity, feedback-loop | — | ✅ | 自研（基于已有事件表） |

### 粒度判据逐条过

| 模块 | 单一业务能力 | 一次会话装得下 | 依赖可 mock | 结论 |
|---|---|---|---|---|
| rubric-engine | ✅ 只负责「方法论→评判依据」 | ✅ 纯数据+服务 | ✅ 存储可 mock | 独立 |
| diagnosis | ✅ 只负责「简历诊断」 | ✅ | ✅ 解析/模型可 mock | 独立 |
| call-analyze | ✅ 只负责「通话复盘」 | ✅ | ✅ ASR 可 mock | 独立 |
| feedback-loop | ✅ 只负责「修正→反哺」 | ✅ | ✅ | 独立 |
| call-prep | ⚠️ 依赖 diagnosis 输出 | ✅ | ✅ | 独立但后置 |
| conversion-metrics | ✅ | ✅ | ✅ | 独立 |

**无传声筒模块**：`call-prep` 只做组装（把 diagnosis 结论 + rubric + JD 装配成沟通提纲），有独立逻辑（优先级排序、必问/可选分层），保留。

### 模块间的关键接口契约（草案）

```
// 全模块共用：方法论快照
GET  /api/rubrics?scene={resume|call|offer}   → RubricSnapshot
     RubricSnapshot { version, dimension[], criterion[], weights, source_refs[] }

// 简历诊断
POST /api/cases/{caseId}/diagnosis             → DiagnosisReport
     DiagnosisReport { rubric_version, findings[{dim, severity, evidence, suggestion, before, after}], adoption{state, note} }

// 沟通提纲
POST /api/cases/{caseId}/call-prep              → CallPrep
     CallPrep { focus[], must_ask[], talking_points[], risks[] }

// 通话复盘
POST /api/cases/{caseId}/call-analysis          → CallAnalysis
     CallAnalysis { transcript_ref, speakers, scores[], signals[], next_actions[] }

// 反馈反哺
POST /api/feedback                              → Feedback
     Feedback { target_type, target_id, decision{adopt|reject|edit}, reason, rubric_dim }
```

**契约载体**：OpenAPI（后端出，前端 `orval` 生成类型，禁止手写）。

---

## 4. 核心功能设计（输入 / 输出 / 校验回馈）

这是本项目的业务主轴。每个环节必须闭环，缺一环就退化成「AI 生成器」。

### 4.1 简历诊断（resume → diagnosis）

| 环节 | 内容 |
|---|---|
| **输入** | 简历文件（PDF/DOCX/图片）、目标岗位 JD、可选：候选人自述背景 |
| **处理** | ① 文件解析（扫描件走 OCR）→ ② LLM 结构化抽取（经历/技能/教育/项目/时间线）→ ③ 按 rubric 逐维度比对 → ④ 生成 finding |
| **输出** | 诊断报告：维度分 + 漏洞清单（每条含 `evidence` 证据片段 / `severity` 严重度 / `suggestion` 建议 / `before`→`after` 改写对照）+ 面试官可能追问点预测 |
| **校验回馈** | 猎头逐条标记 **采纳 / 不采纳 / 改写**；不采纳项带原因 → 进 `feedback_loop` → 汇总为 rubric 修订候选 → **由你决定是否升级方法论版本** |
| **回灌** | 采纳率成为该 rubric 版本的效果指标 |

> **设计要点**：输出必须**逐条**带证据和 before/after，不给「整体建议」。逐条是采纳率可统计的前提。

### 4.2 沟通前准备（diagnosis → call-prep）

| 环节 | 内容 |
|---|---|
| **输入** | 诊断报告、岗位 JD、案件历史（上次沟通记录、已解决/未解决问题） |
| **处理** | 按 rubric 挑出**本次必须解决**的 3-5 个点（优先级 = 严重度 × 求职者敏感度） |
| **输出** | 沟通提纲：本次目标 / 必问清单 / 建议话术（分「温和/直接」两档）/ 风险预警（求职者可能抵触的点）/ 收尾确认项 |
| **校验回馈** | 猎头采纳/修改提纲；实际通话后回填「哪些问了、效果如何」 |

### 4.3 通话复盘（recording → analysis → next round）

| 环节 | 内容 |
|---|---|
| **输入** | 通话录音（mp3/m4a/wav）、案件上下文 |
| **处理** | ① ASR 转写（含标点）→ ② 说话人分离（区分猎头/求职者）→ ③ 按 rubric 评估：信息覆盖度、求职者的疑虑与意向信号、猎头的回应质量 → ④ 生成下次动作 |
| **输出** | 通话复盘：双方发言占比与时长、关键问答对照、**求职者的顾虑清单**（"面试前必须解决"）、意向强度判断、下次沟通必谈项、话术调整建议 |
| **校验回馈** | 猎头确认「这个顾虑判断对不对」→ 对的沉淀为该候选人的下次沟通依据；错的进反馈池修正 rubric |
| **回灌** | 通话复盘是下一轮 `call-prep` 的输入 → **形成你描述的多轮迭代闭环** |

### 4.4 反馈回路（贯穿所有 AI 产出）

```
AI 产出 ──猎头判断──> 采纳/不采纳/改写
   │                        │
   │                        ├─ 不采纳 → 归因到具体 rubric 维度
   │                        │              ↓
   │                        │        rubric 修订候选池（累计 N 次同类反馈 → 触发告警）
   │                        │
   │                        └─ 改写 → 进入「你的改写 vs AI 的改写」对照集 → 可作 few-shot 语料
   ↓
采纳率 / 改写率  →  版本效果指标  →  方法论版本对比
```

> **核心差异化就在这条回路。** 别人的 AI 工作台停在「AI 产出」；你的停在「AI 产出 → 你改 → 改回去影响下一次」。这才是「结合我的方法论」的落地形态，而不是把方法论塞进一个 prompt。

### 4.5 方法论怎么结合（rubric-engine 设计）

你的方法论现在「一部分已整理成标准，一部分没整理」。这决定了不能只做向量知识库，必须**双轨**：

**轨道 A：结构化 rubric（已整理的部分）**

```yaml
# rubric/resume/v3.yaml
version: 3
scene: resume
dimensions:
  - key: impact_quantification
    name: 成果量化
    weight: 0.6
    criteria:
      - level: 3
        desc: 每段经历含可验证的数字/比例/规模
        evidence_hint: "含数字的 bullet 占比"
      - level: 2
        desc: 部分经历含数字
      - level: 1
        desc: 职责描述，无量化结果
    source_ref: "方法论手册 §2.3"
  - key: narrative_consistency
    name: 叙事一致性
    weight: 0.4
    criteria:
      - level: 3
        desc: 经历时间线连续，跳跃有说明
      - level: 1
        desc: 时间线存在无法解释的空档
    source_ref: "方法论手册 §2.4"
```

> **硬性约束（loader 会直接拒绝不合规的文件）**：
> ① **所有维度的 `weight` 之和必须为 1.0**（允许 ±0.01 误差）—— 权重表达「这个维度在你的方法论里占多大分量」，和不为 1 就无法归一化评分；
> ② 每个维度**必须**有 `source_ref`（指向你的方法论原文出处）与**非空** `criteria`；
> ③ `criteria` 不能用 `[...]` 省略写法，必须逐条列出 `level` 与 `desc`；
> ④ 顶层必须有 `scene`（`resume` / `call`）、`version`、`dimensions`。
> 文件路径约定为 `<scene>/v<version>.yaml`（如 `rubric/resume/v3.yaml`）。

- **来源引用必填**：`source_ref` 指向你的方法论原文，AI 输出每条 finding 必须回引 source_ref → 这保证了「AI 的判断有出处」，也让方法论升级可追溯。
- **版本化**：rubric 有版本号，诊断报告记录当时用的版本 → 可以做「v2 vs v3 的采纳率对比」，证明方法论升级真的有效。
- **权重可调**：你的审美可以先粗后细，先用 3-5 个维度跑通，再扩到 10+ 个。

**轨道 B：隐性经验补录（未整理的部分）**

- **AI 反向提炼**：在每次审核中，如果你改写了 AI 的建议，AI 归纳出「你反复这样改 = 一条隐性规则」，**提交为 rubric 候选**，由你确认。
- **批量访谈补录**（可选，二期）：把你的带教录音转成文本，批量提炼候选规则。这是把「脑子里的方法论」变成资产的主要途径。
- **样本库**：每个维度攒 3-5 个「好简历/差简历」对照样本，作为 few-shot 与评测集。

> 这套设计的验收标准：**三个月后，一个新猎头用这套系统给出的诊断，质量接近你本人给。** 这是方法论真正被「结合」的标志。

### 4.6 转化度量（conversion-metrics）

| 漏斗阶段 | 埋点 | 切分维度 |
|---|---|---|
| 简历进入 | 案件创建 | 猎头/小组/来源 |
| 诊断产出 | 报告生成 | rubric 版本 |
| 诊断采纳 | feedback 记录 | rubric 维度 |
| 首次沟通 | call-prep 使用 | 诊断是否被采纳 |
| 面试邀约 | 手工/接口标记 | 是否用了工作台 |
| 面试通过 | 手工标记 | |
| 付费 | 手工标记 | **转化率分母** |

关键归因：**「用了工作台 vs 没用工作台」的对照组**。没有对照组，任何 AI 功能都无法证明自己提升了转化率。

---

## 5. 模块卡 ×N

### 模块：auth-tenant（标准件）

- **边界**：负责登录、会话、角色、组/城市数据范围、审计日志；不负责业务数据本身
- **契约**：OpenAPI `/api/auth/*`、`/api/users/*`、`/api/groups/*`
- **候选与记分**：
  | 项目 | 记分 | 判定 |
  |---|---|---|
  | FastapiAdmin 内置 RBAC | 维护✓ license✓ MIT 文档✓ 匹配✓ 成本✓ | **选定** |
  | Keycloak | 维护✓ Apache-2.0 文档✓ 匹配⚠️(引入第二运行时 JVM) 成本⚠️ | 备选，重 |
  | better-auth | 维护✓ MIT 文档✓ 匹配⚠️(Node 生态，与 Python 后端分离) 成本⚠️ | 备选 |
- **选型**：**FastapiAdmin 内置 RBAC**，接入形态=**依赖(Adopt)**
- **复用点**：直接复用其用户/角色/菜单/部门/操作日志模块
- **定制点**：① 数据范围扩展为「小组+城市」② 审计日志接业务语义（谁改了哪个 rubric 版本）③ 接入公司 SSO（若需要）
- **粒度自检**：✅✅✅

### 模块：case-entity（标准件）

- **边界**：负责候选人/岗位/辅导案件的主档与状态机；不负责 AI 分析
- **契约**：OpenAPI `/api/cases/*`、`/api/candidates/*`、`/api/jobs/*`
- **候选与记分**：FastapiAdmin 代码生成器（`cli-crud`）｜维护✓ MIT✓ 文档✓ 匹配✓ 成本✓ → **选定，Adopt**
- **定制点**：① 案件状态机（简历待筛/待沟通/辅导中/已面试/已成交）② 案件时间轴聚合所有 AI 产出
- **粒度自检**：✅✅✅

### 模块：resume-parse（半标准件）

- **边界**：负责简历文件 → 结构化字段；不负责「判断好不好」
- **契约**：`POST /api/resumes/parse` → `ResumeStructure { contacts, experiences[], education[], skills[], projects[], raw_text_ref }`
- **候选与记分**：

  | 候选 | 记分 | 判定 |
  |---|---|---|
  | **LLM 结构化抽取 + pypdf/python-docx** | 维护✓ MIT✓ 文档✓ 匹配✓ 成本✓ | **选定** |
  | pyresparser | 维护✗(2019 停更) license✗(GPL-3.0) | **淘汰**：GPL 传染 + 6 年未维护 + 只支持英文 spacy 模型 |
  | ResumeMiner | 维护✓(2026-06) MIT✓ 但 star=0 文档⚠️ | 淘汰：无中文能力、仅 PDF、无测试基线 |
  | OpenResume | license✗(AGPL-3.0) | 淘汰：AGPL 网络传染 |
  | Resume-Matcher (srbhr) | 维护✓ Apache-2.0✓ | **仅参考**：它是 ATS 关键词匹配工具，不做结构化抽取；但其「JD 匹配打分」逻辑可借鉴 |
  | RAGFlow DeepDoc | 维护✓ Apache-2.0✓ 成本⚠️(4C16G+ 起) | 备选：若简历版式极复杂（大量扫描件/表格），作 OCR 兜底 |

- **选型**：**自研（LLM 结构化抽取）+ pypdf/python-docx**，接入形态=**Compose**
- **记分摘要**：维护✓ license✓ 文档✓ 匹配✓ 成本✓（产物形态：直出 `ResumeStructure` JSON schema，具体到字段）
- **放弃项**：pyresparser（GPL + 死项目）、OpenResume（AGPL）
- **定制点**：① 中文简历分节策略 ② 扫描件 OCR 兜底 ③ 保留 raw_text 供引用溯源
- **粒度自检**：✅✅✅

### 模块：rubric-engine（核心件 · 差异化 token ①）

- **边界**：负责方法论 → 可版本化 rubric → 供 AI 调用的评判依据 + 来源引用；不负责生成诊断内容
- **契约**：`GET /api/rubrics?scene=` → `RubricSnapshot`；`POST /api/rubrics` → 新版本；`GET /api/rubrics/{v}/diff`
- **候选与记分**：
  | 候选 | 记分 | 判定 |
  |---|---|---|
  | **自研 YAML rubric + 版本 diff + 检索装配** | 匹配✓ 成本✓ | **选定** |
  | Dify 知识库 | 维护✓ license⚠️(多租户限制条款+LOGO 不可移除) 成本⚠️(8-12 容器) | 淘汰为知识库底座 |
  | FastGPT | 维护✓ license⚠️(Fair Code 多租户需授权) 成本⚠️ | 淘汰 |
  | RAGFlow | 维护✓ Apache-2.0✓ 成本✗(4C16G+ 起，本地跑不起) | 淘汰 |
  | MaxKB | license✗(GPL-3.0) | 淘汰：传染 |
  | Langfuse Prompt 管理 | 维护✓ | **仅参考**：prompt 版本化可借鉴，但 rubric 是结构化数据不是 prompt 文本 |

  > **license 事实核验（读 LICENSE 本体，非 README 截图）**：Dify = Apache-2.0 + 附加条款「未经书面授权不得用于运营多租户环境」「不得移除或修改控制台的 LOGO 和版权信息」；FastGPT = 同类 Fair Code，「未经书面授权不得运营类似 SaaS 的多租户服务」。**单公司自用（不运营多租户 SaaS、不改 LOGO）在条款允许范围内**，但仍不适合做「半结构化 + 需版本 diff + 需被业务代码精确装配」的 rubric 载体 —— 它是给非技术用户拖拽的，版本 diff 与自动化装配都要绕开它。

- **选型**：**自研**，接入形态=**Build**（占 1 个 innovation token）
- **产物形态**：直出 `RubricSnapshot` JSON，含 `version/dimension/criterion/weights/source_ref` —— 具体到字段，✅
- **放弃项**：Dify/FastGPT/RAGFlow/MaxKB（理由逐条见上）
- **定制点**：① YAML 声明式 rubric ② 版本 diff 与灰度 ③ `source_ref` 强制回引 ④ 反馈自动生成修订候选
- **粒度自检**：✅✅✅

### 模块：diagnosis（核心件 · 差异化 token ②）

- **边界**：负责「简历 + JD + rubric」→ 漏洞清单与改写建议；不负责解析、不负责 rubric 定义
- **契约**：`POST /api/cases/{id}/diagnosis` → `DiagnosisReport`
- **候选与记分**：
  | 候选 | 记分 | 判定 |
  |---|---|---|
  | **自研（LLM + rubric 装配 + 结构化输出）** | 匹配✓ | **选定** |
  | Resume-Matcher | 维护✓ Apache-2.0✓ 匹配⚠️(ATS 关键词匹配，不产出「漏洞+改写」) | **仅参考**：其匹配打分思路可作基线对照 |
  | Teeshaa10/AI-Interview-Coach | 匹配⚠️(无改写建议) 社区✗ | 淘汰 |

- **选型**：**自研**，Build
- **产物形态**：`findings[{dim, severity, evidence, suggestion, before, after, source_ref}]` —— 具体到字段 ✅
- **定制点**：① 强制逐条带证据 ② before/after 对照 ③ 追问点预测 ④ 逐条采纳状态
- **粒度自检**：✅✅✅

### 模块：call-analyze（核心件 · 差异化 token ③）

- **边界**：负责录音 → 转写 → 说话人分离 → 沟通质量评估与下次动作；不负责生成沟通提纲
- **契约**：`POST /api/cases/{id}/call-analysis` → `CallAnalysis`；上传端点 `POST /api/recordings`
- **候选与记分（ASR 层）**：

  | 候选 | 记分 | 判定 |
  |---|---|---|
  | **FunASR** | 维护✓(pushed 2026-11-24, 21.1k star) license✓(MIT，代码) 文档✓ 匹配✓✓(中文/说话人分离/VAD/标点 一体) 产物✓ | **选定** |
  | Whisper | 维护✓ MIT✓ 但匹配✗(无中文标点/无说话人分离，需拼 3-4 个库) | 淘汰 |
  | faster-whisper | 维护✓ MIT✓ 匹配⚠️(同上，且不含分说话人) | 备选（若坚持 Whisper 生态） |
  | SenseVoice | 维护✓ MIT✓ | 备选（情感/事件识别，可叠加） |
  | Qwen3-ASR | 维护✓ Apache-2.0✓ | 备选（多语种） |
  | pyannote | 维护✓ 但 license⚠️(模型需 HF token + 商用条款单独确认) | 备选（若 FunASR 分说话人效果不足） |

  > **license 事实**：FunASR 代码 MIT（GitHub API 核实 `license: MIT`）；**但模型权重另受 FunASR Model License 约束**，商用需单独读权重页 —— 已记为待确认项。**说话人分离用 CAM++**，需确认其权重许可。

  **候选与记分（质检/分析层）**：**未找到成熟开源轮子**（GitHub 搜 `call center conversation analysis` / `speech quality assessment` 最高仅 8 star 且无 license）→ **自研**，但 ASR 层 Adopt FunASR，故本模块整体 = **Compose（FunASR + 自研分析层）**
- **选型**：**Compose**（FunASR 依赖 + 自研分析）
- **产物形态**：`CallAnalysis { transcript_ref, speakers[{role, ratio, duration}], scores[], concerns[], intent_signals[], next_actions[] }` ✅
- **定制点**：① 猎头/求职者角色映射 ② 长录音分段（FunASR VAD 自动切）③ 顾虑清单与下次动作生成 ④ 音频留存期限策略
- **粒度自检**：✅✅✅

### 模块：call-prep（核心件）

- **边界**：负责「诊断 + JD + 历史」→ 本次沟通提纲；不负责判断简历好坏
- **契约**：`POST /api/cases/{id}/call-prep` → `CallPrep`
- **选型**：**自研**，Build
- **定制点**：① 必问/可选分层 ② 优先级排序规则 ③ 温和/直接双档话术 ④ 风险预警
- **粒度自检**：✅✅✅

### 模块：feedback-loop（核心件）

- **边界**：负责 AI 产出的采纳/修正记录与 rubric 修订候选生成；不负责自动改 rubric
- **契约**：`POST /api/feedback`、`GET /api/rubrics/candidates`、`POST /api/rubrics/candidates/{id}/approve`
- **选型**：**自研**，Build
- **关键约束**：**AI 只能提候选，不能自动改 rubric** —— 方法论的最终解释权在你手上，这是设计红线
- **粒度自检**：✅✅✅

### 模块：llm-gateway（标准件）

- **边界**：负责模型接入、密钥、脱敏、成本统计、缓存、故障转移；不负责业务逻辑
- **契约**：内部统一 `chat(model, messages, schema)`；对外暴露成本与调用日志查询
- **候选与记分**：
  | 候选 | 记分 | 判定 |
  |---|---|---|
  | **LiteLLM** | 维护✓(pushed 2026-11-25, 63.9k star) license✓(MIT) 文档✓ 匹配✓ 成本✓ | **选定** |
  | Portkey | 维护✓ Apache-2.0✓(2026-03 开源) | 备选：控制面更重，本项目只需路由+成本 |
  | 直接调云端 SDK | — | 淘汰：多模型切换/成本统计要重写 |

  > **license 事实**：LiteLLM 的 `NOASSERTION` 是因为仓库同时含多种许可声明；LICENSE 本体头部为 MIT 正文，**MIT 商用无忧**。仓库已无 `enterprise/` 目录（实测目录列表：`['.github','litellm','tests']`），说明当前版本未把企业功能放在独立受限目录。

- **选型**：**依赖(Adopt)**
- **定制点**：① 脱敏中间件（PII 识别与替换，在网关层统一做）② 按场景路由不同模型（简历解析用便宜模型、诊断用强模型）③ 提示词缓存降低成本
- **粒度自检**：✅✅✅

### 模块：observability（标准件 · 可选）

- **边界**：负责提示词版本、调用链、成本、评测；不负责业务
- **候选与记分**：Langfuse｜维护✓(pushed 2026-11-25, 37.8k star) license✓(**MIT Expat，但 `ee/` 目录另受 `ee/LICENSE` 约束**) 匹配✓ 成本⚠️
- **选型**：**依赖(Adopt)，二期引入** —— 一期可用「LiteLLM 的成本统计 + 自建事件表」够用
- **粒度自检**：✅✅✅

### 模块：conversion-metrics（标准件）

- **边界**：负责转化漏斗统计与归因；不负责写入业务数据
- **选型**：**自研（基于 case + feedback 事件表）**，Build（低成本，无外部依赖）
- **粒度自检**：✅✅✅

---

## 6. walking skeleton 定义

**贯穿层**：Vue3 UI → FastAPI → PostgreSQL → LiteLLM → 云端模型 API

**第一个端到端功能**（一句话）：
> 上传一份简历 → 点「诊断」→ 屏幕上出现 3 条带证据和 before/after 的漏洞建议 → 猎头点「不采纳」并写原因 → 反馈落库，rubric 候选 +1 → 候选人列表里这个案件状态变成「已诊断」。

**为什么是这个**：它一次串起 文件上传 → 解析 → rubric 装配 → LLM 调用 → 结构化输出 → 人工审核 → 反馈回灌 → 案件状态更新 **八个环节**，全部核心组件都过一遍，且**不含语音**（语音是最重的部分，放在骨架跑通之后）。

**CI/测试最低标准**：
- 单测：rubric 装配、finding schema 校验、脱敏规则
- 契约测试：OpenAPI 与前端生成类型一致
- 端到端测试（1 条）：上面那条金路径
- 评测集：从你的历史简历案例中挑 10 份做人工标注基线，每次改 prompt/换模型跑回归

---

## 7. 实施顺序与依赖

| 顺序 | 模块 | 依赖 | 并行可? | 轮子来源 |
|---|---|---|---|---|
| 1 | skeleton（底座+病例+诊断最小闭环） | — | — | FastapiAdmin + 自研 |
| 2 | rubric-engine | 1 | 是 | 自研 |
| 3 | diagnosis 深化（改写对照/追问预测） | 2 | 是 | 自研 |
| 4 | feedback-loop | 3 | 是 | 自研 |
| 5 | llm-gateway 接入 + 脱敏 | 1 | 是 | LiteLLM |
| 6 | call-prep | 3 | 是 | 自研 |
| 7 | call-analyze（ASR + 分说话人） | 2 | 是 | FunASR + 自研 |
| 8 | conversion-metrics | 4 | 是 | 自研 |
| 9 | observability | 8 | 是 | Langfuse（二期） |
| 10 | 语音闭环打通（call-prep ← call-analyze） | 6,7 | — | 自研 |

**skeleton 永远第一；高风险的语音（7）不排太早但也不拖到最后** —— 它是最大的不确定性来源，需要在中段就 spike 验证（见 §8）。

---

## 8. 风险与 spike 清单

| 风险 | 模块 | 影响 | 对策 |
|---|---|---|---|
| **中文电话录音转写质量**（远场/嘈杂/方言/专有名词） | call-analyze | 高 | **Spike（先做）**：拿 10 段真实录音跑 FunASR vs 云端 ASR，对比 CER 与分说话人效果，再定方案。专有名词用 FunASR 热词功能 |
| **FunASR 模型权重商用许可** | call-analyze | 高 | Spike 前读权重页；不可商用则换 Qwen3-ASR(Apache-2.0) 或 Whisper 方案 |
| **CAM++ 说话人分离权重许可** | call-analyze | 中 | 同上核对；备选 pyannote |
| **AI 建议不可用/猎头不采纳** | diagnosis, rubric | **最高** | 溯源到 rubric 质量而非模型质量。Spike：先拿 5 份真实简历做「你本人 vs AI」对照，找出分歧最大的维度，优先补齐你的方法论而非换模型 |
| **方法论隐性部分无法结构化** | rubric-engine | 高 | 双轨设计（§4.5）：AI 反向提炼 + 带教录音批量转写 |
| **猎头不用（改了工作流）** | 全部 | 高 | 嵌入既有流程：诊断结果必须能一键复制成电话话术；移动端/微信侧可读 |
| **数据合规/录音留存** | call-analyze | 中 | 录音原文件设留存期限（默认 90 天），转写文本长期保留；脱敏在网关层统一做 |
| **单机部署跑不动模型** | 部署 | 中 | 推理全走云端 API，内网只跑业务系统；ASR 可选本地 CPU |
| **方法论版本升级引发效果回退** | rubric-engine | 中 | rubric 版本化 + 灰度（新版本先对 10% 案件生效，看采纳率再全量） |
| **轮子库 FastapiAdmin 停止维护** | auth-tenant | 低 | MIT 许可，fork 自维护成本低；重要模块隔离在 `app/business/` |

---

## 9. 部署形态方案（用户明确要求：三形态对比）

### 9.0 三形态对照总表

| 维度 | 形态 A：内网自建 | 形态 B：云托管 + 内网可选 | 形态 C：公网 SaaS |
|---|---|---|---|
| 访问范围 | 仅公司内网/VPN | 公司内网（主）+ 可选公网只读 | 互联网 |
| 简历/录音出内网 | 否 | 脱敏后部分出（模型 API） | 是（已脱敏） |
| 运维工作量 | **高**（服务器+中间件+升级） | **中**（托管 DB/对象存储） | 低 |
| 起步成本 | 高（服务器+机型） | 中 | 低 |
| 弹性 | 弱（固定机器） | 强 | 强 |
| 适合阶段 | 规模化后、数据敏感度高 | **当前阶段推荐** | 对外商业化后 |
| 主要风险 | 运维人力、升级踩坑 | 云厂商锁定 | 合规、数据主控权 |

### 9.1 形态 A：内网自建（全离线）

**设备组件清单**

| 组件 | 规格 | 数量 | 说明 |
|---|---|---|---|
| 应用服务器 | 8C / 16G / 500G SSD | 1 | 跑 FastAPI + Vue + 任务队列 |
| 数据库 | 同机或独立 8C/32G | 1 | PostgreSQL + pgvector |
| 对象存储 | 4C/8G | 1 | 存简历原文件、录音；MinIO 或 Seafile |
| 推理服务器（可选） | GPU 24G+ | 0-1 | 若要本地跑大模型；**不跑则用云端 API 反而更优** |
| ASR 服务器（可选） | 16C / 32G CPU | 0-1 | FunASR CPU 推理，Paraformer 可 CPU 跑 |
| 网络 | 已有内网 + 固定 IP | — | 单入口 Nginx |

**大概怎么部署**
1. 内网一台宿主机装 Docker Compose（`docker compose up -d` 起 Postgres/Redis/MinIO/ASR）
2. 应用容器化部署，Nginx 做唯一入口 + TLS
3. AI 推理：**默认仍走云端 API**（否则要自建 vLLM，GPU 成本 + 运维远超收益）
4. 备份：数据库每日全量 → 对象存储；每季度演练恢复

**差异点**
- 简历、录音**完全不出内网**（只有脱敏后的提示词出网）
- 需要公司有运维或外包运维
- **但**：若 AI 走云端 API，脱敏后数据仍出网 → 「完全不出内网」只成立在你把模型也私有化时，此时成本跳一档

### 9.2 形态 B：云托管业务系统（**推荐当前采用**）

**设备组件清单**

| 组件 | 规格 | 数量 | 说明 |
|---|---|---|---|
| 云主机（应用） | 4C / 8G | 1-2 | 跑应用 + 队列；可按小组扩 |
| 托管数据库 RDS | PostgreSQL 16，2C/8G 起 | 1 | **备份、主从、补丁由云负责** |
| 托管 Redis | 1G | 1 | 队列/缓存 |
| 对象存储 OSS | 按量 | 1 | 简历/录音，带生命周期策略 |
| ASR | 本地小机器 或 云 ASR API | 0-1 | 起步用云 ASR，量大再本地化 |
| LLM | 云端 API（经 LiteLLM 网关） | — | 按调用付费 |

**大概怎么部署**
1. 云上开 RDS + Redis + OSS，本地开发环境 `.env` 指向云服务
2. 应用部署到云主机（或容器服务），Nginx + 域名 + TLS
3. LiteLLM 部署在应用侧或独立小实例，密钥只存在网关
4. OSS 配置生命周期：录音 90 天自动归档/删除

**差异点**
- **数据库维护成本几乎归零**（这是你问的第 3 点，见 §10）
- 弹性：多城市多小组扩容随时加
- 合规：简历/录音在云上，需与云厂商签数据处理协议；脱敏在出网前完成
- 起步快：1-2 周可上线

### 9.3 形态 C：公网 SaaS（多租户）

**设备组件清单**：同 B，但需要额外加 WAF、域名多租户路由、计费（如需要）、以及每租户的数据隔离（行级 + 可选库级）。

**大概怎么部署**
1. 同一套应用，加 `tenant_id` 行级隔离与租户路由
2. 公网域名 + WAF + 限流 + 验证码
3. 若做对外收费：接支付（**注意：Dify/FastGPT 的多租户限制条款在这里会生效**）

**差异点**
- 适合**你把工具卖给同行猎头公司**时
- 当前「收求职者钱」的模式**不需要**这个形态——求职者不需要登录（否则涉及求职者侧的多租户与更严格的隐私合规）
- 【推测】若未来想让求职者自助查看诊断报告，需要单独设计求职者侧端口与授权模型，建议二期再考虑

### 9.4 推荐路径

```
现在 → 形态 B（云托管，快速验证闭环与转化率）
     ↓ 出现「数据不能出网」的硬性要求
形态 A（内网自建，保留云 ASR/LLM）
     ↓ 决定把工具卖给同行
形态 C（多租户 SaaS，重新评估 license 与合规）
```

---

## 10. 数据库怎么维护

### 10.1 技术选型

**PostgreSQL 16 + pgvector**。理由：结构化数据 + 简历/转写文本的向量检索，一个库搞定；不像 MongoDB 那样把权限和事务搞复杂；比 MySQL 更适合这个规模。

### 10.2 分层与库职责

| 层 | 表 | 说明 |
|---|---|---|
| 业务层 | `candidates`, `jobs`, `cases`, `case_events` | 案件主档与时间轴 |
| AI 产出层 | `resumes`, `resume_structures`, `diagnosis_reports`, `findings`, `call_preps`, `call_analyses`, `transcripts` | 每次 AI 产出都存快照 + 记录当时 rubric 版本 |
| 方法论层 | `rubrics`, `rubric_versions`, `rubric_dimensions`, `rubric_candidates` | 版本化 rubric 与修订候选 |
| 反馈层 | `feedbacks` | 采纳/不采纳/改写记录 |
| 审计层 | `audit_logs`（FastapiAdmin 自带） | 谁改了什么 |
| 向量层 | pgvector 扩展，挂在 `transcripts` / `rubric_documents` 上 | 检索用 |

**关键设计**：`diagnosis_reports` 记录 `rubric_version` 外键 —— 这样「v2 vs v3 的采纳率对比」才做得出。

### 10.3 维护策略（回答「谁来维护、怎么维护」）

| 事项 | 方案 | 责任方 |
|---|---|---|
| 备份 | 托管 RDS 自动备份（保留 7 天）+ 每日 pg_dump 到 OSS（保留 30 天） | 云托管则云负责；自建则需脚本 |
| **恢复演练** | **每季度一次**，从备份恢复到临时库跑完整性校验 —— **没演练过的备份不算备份** | 技术负责人 |
| Schema 迁移 | Alembic，迁移脚本进版本库，禁止手改生产表 | 开发 |
| 索引/膨胀 | 每月 `REINDEX` 热点表 + `VACUUM` 分析 | 脚本 |
| 慢查询 | 开 `pg_stat_statements`，周会看 Top 10 | 开发 |
| 数据保留 | 录音原文件 90 天；转写文本长期；`feedbacks` 长期（这是资产） | 需你确认保留期 |
| 版本升级 | 大版本升级（16→17）年度一次，小版本跟随云托管 | 技术负责人 |
| 备份责任划分 | **托管 RDS 时：备份是云的责任，你的责任是「定期演练恢复」**；自建时：备份脚本是你的责任 | — |

### 10.4 成本量级估算

20-50 人规模：PostgreSQL 2C/8G + Redis 1G + 对象存储几十 GB + 1-2 台 4C/8G 云主机 → **月度基础设施成本约在几百到一千多元人民币量级**（不含 AI 调用）。AI 调用是大头，按简历诊断每次约几万 token 计算，50 人团队日均 30 份简历 → 需要在网关层做预算告警。

> 【待确认】实际单价取决于你选的云厂商与机型，需按目标厂商报价核算。

---

## 11. 权限怎么设定

### 11.1 角色设计（4 个，够用且不过度）

| 角色 | 能做什么 | 不能做什么 |
|---|---|---|
| **管理员**（你/总部） | 全部；**唯一可编辑 rubric 与发布新版本**；配置脱敏规则与模型 | — |
| **小组长** | 本组全部数据；看本组转化指标；导出本组报告 | 编辑 rubric、跨组数据 |
| **顾问**（猎头） | 自己负责的案件；提交诊断/反馈/录音；看自己的转化数据 | 他人案件、rubric 编辑、跨组指标 |
| **观察者** | 只读指定案件与报告 | 提交任何数据 |

### 11.2 数据范围（Data Scope）

三级隔离，**行级实现，不做多租户库**：

```
管理员   → 全库
小组长   → dept_id = 本组
顾问     → owner_id = 本人
观察者   → 被显式授权的 case_id 集合
```

> 这是「多小组、多城市」场景下最容易出事的地方。**默认必须是顾问只能看到自己的案件**，而不是靠前端隐藏。

### 11.3 敏感数据分级

| 级别 | 内容 | 规则 |
|---|---|---|
| L1 公开 | rubric、方法论文档 | 全员可读 |
| L2 内部 | 诊断报告、沟通提纲、转化指标 | 按 data scope |
| L3 敏感 | 简历原文件、**通话录音原文件** | 额外权限位 + 下载审计 + 保留期 |
| L4 机密 | 脱敏规则、模型密钥、rubric 未发布版本 | 仅管理员 |

### 11.4 关键权限规则（写进实现，不是口号）

1. **方法论的最终解释权在管理员** —— AI 只能提 rubric 修订候选，不能自动改 rubric（§5 feedback-loop）
2. **所有 admin 路由显式鉴权**，不靠「URL 没人知道」
3. **录音下载留痕**：谁在什么时候下载了哪个候选人的录音，写入审计表
4. **改密码/停用账号后，所有会话立即失效**
5. **审计日志不可删除**（只追加）
6. **脱敏规则本身是机密配置**（防止内部人看哪些字段被脱敏从而反推原值）

---

## 12. 这个项目怎么维护

### 12.1 维护的四个层次

| 层次 | 内容 | 谁做 | 频率 |
|---|---|---|---|
| **内容维护** | rubric 修订、隐性规则补录、样本库扩充 | **你（业务 owner）** | 每周（这是最重要的一层） |
| **运维维护** | 部署、备份、监控、告警、成本 | 技术负责人 / 外包 | 日常 + 季度演练 |
| **代码维护** | 功能迭代、bug 修复、依赖升级 | 开发（可 AI 辅助） | 双周迭代 |
| **效果维护** | 评测集跑分、采纳率趋势、rubric 版本对比 | 技术负责人 + 你 | 每月 |

### 12.2 关键机制

**1. 评测集（Golden Set）**
从你的历史案例中挑 20-30 份简历 + 你的原始判断做标注。每次改 prompt / 换模型 / 升 rubric 版本，都跑一遍回归。**没有评测集，任何 AI 改动都是赌博。**

**2. 依赖升级节奏**
- 每月：安全补丁（自动）
- 每季：依赖小版本升级（手动，需跑评测集）
- 每年：框架大版本（如 FastAPI 0.x → 1.x、Vue 3 大版本）
- **锁定版本号，不用 `latest` 标签**（生产事故常见来源）

**3. 成本治理**
LiteLLM 网关统一记录每次调用成本，按小组/场景归集。设置预算上限与告警。经验做法：
- 简历结构化抽取 → 便宜模型（规则+小模型足够）
- 诊断生成 → 强模型
- 沟通提纲 → 中等模型
- 提示词缓存（系统提示词超 1K token 时缓存可显著降本）

**4. 模型可替换性**
所有 AI 调用经网关，**换模型不改业务代码**。这是长期维护的关键 —— 半年后模型换代时，你不需要动业务层。

**5. 归档与知识沉淀**
每个项目的方案文档、rubric 版本、评测结果都进版本库 + 轮子库。新人入职能看懂「为什么这么设计」。

### 12.3 人员配置（最小可行）

| 角色 | 投入 | 说明 |
|---|---|---|
| 业务 owner（你） | **每周 2-4 小时** | 定义/维护 rubric、审核 AI 产出、做效果判断。**这是项目成败的决定因素** |
| 技术负责人 | 0.5-1 人 | 架构、部署、评测集、二次开发 |
| 兼职运维 | 按需 | 可外包 |

> **诚实的风险提示**：这个项目最大的单点依赖是「你持续投入时间维护方法论」。如果只有技术投入而没有内容投入，系统会退化成通用 AI 工具 —— 那种工具市面上很多，付费猎头不会为你付钱。

---

## 13. Innovation Token 预算（3 个）

| token 花在哪 | 技术 | 为什么值得 |
|---|---|---|
| ① rubric-engine | 自研 YAML rubric + 版本 + source_ref 回引 | 这是「结合我的方法论」的载体，别人抄不走 |
| ② diagnosis | 自研逐条 finding + 证据 + before/after + 采纳状态 | 采纳率是唯一能证明 AI 有用的指标 |
| ③ call-analyze | Compose(FunASR + 自研分析) | 语音→下次沟通动作，是转化率引擎 |

**0 token 的模块**（选 boring 成熟方案）：FastapiAdmin（RBAC/CRUD）、LiteLLM（网关）、pgvector（向量）、PostgreSQL（存储）、Langfuse（二期观测）、FunASR（ASR）、Nginx/Docker（部署）。

---

## 14. 诚实边界

【推测，未验证】
- FunASR 在真实电话录音（远场、嘈杂、方言、专业术语）上的表现，未用你的真实数据验证 → §8 已列为必须先做的 Spike
- 云厂商与机型报价未核，§10.4 成本为量级估算
- 语音分离模型（CAM++）权重许可未逐条核对
- 「三形态」的运维成本差异幅度是经验判断，未按你们公司现状核算

【待确认】
- 录音保留期限（默认 90 天）与转写文本保留期，需你定
- 是否需要接入公司 SSO / 企业微信 / 飞书
- 你的历史简历案例有多少可作为评测集（决定评测集能不能建起来）
- 是否需要求职者侧查看报告（决定形态 C 是否提前）
- 现有方法论已整理部分以什么形式存在（Word/表格/飞书文档）→ 影响 rubric 初始录入方式
- FunASR Model License 与模型权重的商用条款

【已验证事实】
- FunASR：MIT（代码），21,119 star，pushed 2026-11-24（GitHub API 实测）
- FastapiAdmin：MIT，1,339 star，pushed 2026-11-16；含 RBAC/部门/操作日志/代码生成；实时功能单实例
- LiteLLM：MIT 正文，63,855 star，pushed 2026-11-25；无 `enterprise/` 目录
- Langfuse：MIT Expat + `ee/` 目录另授权，37,813 star
- Dify：Apache-2.0 + 「不得用于运营多租户环境」「不得移除 LOGO/版权信息」附加条款（读 LICENSE 本体）
- FastGPT：Fair Code + 「不得运营类似 SaaS 的多租户服务」附加条款（读 LICENSE 本体）
- RAGFlow：Apache-2.0，94,670 star；MaxKB：GPL-3.0（传染，淘汰）
- pyresparser：GPL-3.0 且 2019 年停更（淘汰）；OpenResume：AGPL-3.0（淘汰）
- srbhr/Resume-Matcher：Apache-2.0，29,411 star，pushed 2026-11-20
- 无成熟「通话质检」开源轮子（最高 8 star 且无 license）
- 本机环境：Apple M4 / 16GB / Node 24 / Python 3.9.6 / **无 Docker、无 pnpm、无 ffmpeg**

【本机环境注意】
- 本机无 Docker → 骨架开发前需装 Docker Desktop 或改用原生部署
- Python 3.9.6 偏旧（FastapiAdmin 要求 3.12+）→ 需装新版 Python 或用 uv 管理
- 无 ffmpeg → 音频预处理（格式转换/重采样）需补装

---

## 15. 定版确认清单 —— 2026-11-25 已确认

| # | 问题 | 用户决定 | 影响 |
|---|---|---|---|
| 1 | 技术栈是否最佳实践 | 见 §15.1 复核结论 | 底座已实测核实，非仅凭文档 |
| 2 | 方法论录入 | **后置**，先搭框架验证原型 | 骨架阶段用 **占位 rubric**，真实方法论后续补 |
| 3 | 语音 Spike | **后置** | 移到 §7 实施顺序末尾，先不阻塞骨架 |
| 4 | 可迁移性 | **当前 macOS 仅开发环境，后续迁移 Linux 云主机** | 见 §15.2 新增硬约束 |
| 5 | 版本管理 | **项目文件夹建 Git 仓库，持续维护版本** | 见 §15.3 分支策略 |
| 6 | 部署形态 | 未直接指定 | 按**形态 B（云托管）** 落地，Linux 云主机为部署目标 |
| 7 | 求职者侧 | 未回答 | 暂不做，形态 C 再说 |

### 15.1 技术栈复核（基于实测底座代码，非文档转述）

用户问「这些技术栈是目前调研下来的最佳实践吗」。**诚实回答：不是"最佳实践"意义上的最优解，而是「在已核实约束下的 boring 选择」。** 区别在于：

**已实测核实的部分**（2026-11-25 浅克隆 `fastapiadmin/FastapiAdmin` 实测）：

| 项 | 实测结果 |
|---|---|
| 后端质量 | pytest **1240 passed**，行覆盖 **97%**（`docs/COVERAGE-PLAN.md` 自述基线） |
| 前端质量 | vitest **94 passed**，**250 个接口**、**31 个 Web 路由** |
| Python 约束 | `requires-python >= 3.12`，`.python-version` = `3.12` |
| 关键依赖已锁定 | `alembic==1.18.4`、`fastapi==0.138.2`、`sqlalchemy==2.0.51`、`asyncpg==0.31.0`、`psycopg[binary]==3.3.2`、`uvicorn==0.49.0` |
| 迁移机制 | `alembic.ini` + `app/alembic/versions/`（现有 3 个迁移），`env.py` 从 `settings.ASYNC_DB_URI` 取 URL → **配置驱动，迁移到 Linux 只需改 env** |
| 扩展机制 | `app/plugin/module_*/plugin.toml` 声明式注册 + `app/modules/` 运行时加载 |
| 代码生成器 | `templates/python/{model,schema,controller,crud,service,plugin.toml}.jinja2` + `templates/vue/index.vue.jinja2` + `templates/ts/api.ts.jinja2` |
| 容器化 | `docker/docker-compose.yaml`（mysql/redis/backend/nginx）+ `docker/.env.example`（38 项配置，含 `SECRET_KEY`/`DATA_ENCRYPTION_KEY`/`PROD_CORS_ORIGINS`） |
| 前端栈 | Vue 3.5.34 / Vite 7.1.5 / Element Plus 2.14.3 / Pinia 3.0.4 / TypeScript 6.0.3 / vitest 4.1.7 / pnpm 9.15.3 |
| RBAC 完整度 | `modules/system/` 含 `auth/user/role/dept/menu/position/dict/params/log/notice/ticket` 11 个子模块 |

**关键代码发现（影响我们的设计）**：

`backend/app/core/base_crud.py` 的类注释原文：

> 数据权限由 Service 层负责 —— Service 层忘记过滤 = 越权风险。

→ 这**印证了方案 §11.2 的设计**：data_scope 必须在 Service 层实现，不能只在 CRUD 层。实现时必须逐个 Service 检查过滤条件。CRUD 基类只自动填 `created_id/updated_id`，**不过滤**。

**未达"最佳实践"的地方（诚实列出）**：

| 项 | 现状 | 是否可接受 |
|---|---|---|
| 简历解析 | 无开箱即用的中文解析器（pyresparser GPL 且死、OpenResume AGPL、ResumeMiner 0 star） | ✅ 接受。用 LLM 结构化抽取绕过，避开 license 雷 |
| 知识库底座 | 放弃 Dify/FastGPT/RAGFlow，自研 YAML rubric | ✅ 接受。理由：半结构化 + 版本 diff + 代码装配需求，拖拽式平台是负资产 |
| 通话质检 | 无成熟开源轮子（最高 8 star 无 license） | ✅ 接受。Compose(FunASR + 自研) |
| 数据库 | 用 PostgreSQL 而非 MySQL（底座默认 MySQL 8.0） | ⚠️ **需确认**：底座 compose 默认是 MySQL。改 PG 需验证 alembic 迁移兼容性（底座已带 asyncpg/psycopg，代码层支持，但 compose 与初始化脚本是 MySQL 的） |
| 前端 | Element Plus 而非 shadcn/Naive | ✅ 接受，中文团队最熟 |

> **待办**：底座默认 MySQL 与方案选型 PG 的不一致必须在骨架阶段第一件事解决 —— 见 §15.4。

### 15.2 新增硬约束：可迁移性（macOS 开发 → Linux 云主机）

用户第 4 条反馈是**本次最重要的约束补充**，它改变了技术决策的权重。

**具体要求**：当前环境（macOS / Apple M4 / 16GB）**仅是开发环境**，最终部署到 **Linux 云主机**。

**由此产生的设计约束**（全部写进实施计划的 Global Constraints）：

| 约束 | 理由 | 落地方式 |
|---|---|---|
| **一切配置外置，零硬编码路径** | macOS `/Users/mac/...` 在 Linux 不存在 | 配置全部走 `.env` / `settings`；禁止 `os.path` 硬编码绝对路径 |
| **路径必须 POSIX 风格 + 容器内路径一致** | macOS 与 Linux 路径语义差异 | 代码内统一 `/app/data` 风格；卷挂载点与容器内路径解耦 |
| **数据库必须是 Linux 上有官方稳定镜像的** | 本地 MySQL 与云 PG 行为差异 | 优先 PG（官方 `postgres:16-alpine`）；**避免依赖 macOS 本地 DB 服务** |
| **GPU 依赖全部隔离为可选服务** | 开发机无 GPU，Linux 云主机可能有 | ASR/推理做独立 compose profile（`--profile asr`），主服务不依赖 |
| **不得依赖 macOS 系统特性** | keychain / launchd / homebrew | 密钥只走 env / Docker secrets；不写 `~/Library` |
| **文件存储走适配器抽象** | macOS 本地 FS vs Linux 对象存储 | 底座已有 `local_storage_adapter` / `s3_adapter` → **直接复用其适配器**，本地开发用 local，Linux 部署切 S3/OSS |
| **端口/地址/证书全外置** | 内外网差异 | `PROD_CORS_ORIGINS`、`HTTP_PORT`、`HTTPS_PORT` 已由底座 .env 覆盖 |
| **构建可复现** | 开发机与生产机差异 | 锁 `uv.lock` + `pnpm-lock.yaml`（底座已有）；**镜像 tag 不用 `latest`** |

**当前环境缺口（骨架开工前必须解决）**：

| 缺口 | 影响 | 解决 |
|---|---|---|
| **无 Docker** | 无法用 compose 复现生产拓扑 | 装 Docker Desktop（含 compose v2）—— **这是可迁移性验证的前提，不能跳** |
| **无 Homebrew** | 无法 brew install | 用 uv 装 Python 3.12（`uv python install 3.12`），不用 brew |
| **Python 3.9.6** | 底座要求 ≥3.12 | 同上，uv 管理版本 |
| **无 pnpm** | 前端锁 pnpm 9.15.3 | `corepack enable`（Node 24 自带 corepack）→ 零额外安装 |
| **无 ffmpeg** | 音频预处理（语音阶段） | 后置到语音任务再装，不阻塞骨架 |

> **决策**：Docker 缺失不是「先跳过」的项。可迁移性如果不在开发机上演证过一次，到 Linux 上第一次跑就是全新排障。**骨架第一个任务就是让 `docker compose up` 在本机跑通**——这既是骨架，也是可迁移性的第一次验收。

### 15.3 版本管理策略

用户第 5 条：项目文件夹建 Git 仓库，持续维护版本。

**仓库结构**（单仓，backend/frontend 同仓）：

```
hr-p/
├── .git/
├── docs/                       # 方案与计划（本文件在此）
├── backend/                    # FastapiAdmin 后端（含我们的业务模块）
├── frontend/                   # FastapiAdmin 前端
├── docker/                     # compose 与环境模板（本地 dev + Linux prod 两套）
├── rubric/                     # ★ 我们的核心资产：方法论 YAML（不在 backend 内）
│   ├── resume/v1.yaml
│   └── call/v1.yaml
├── eval/                       # ★ 评测集（黄金集）
│   ├── resumes/                # 样本简历（脱敏）
│   ├── expected/               # 人工标注的期望 finding
│   └── run_eval.py
├── scripts/                    # 运维脚本（备份、部署、迁移）
└── README.md
```

**为什么 rubric 和 eval 放在仓库根而非 backend 内**：
1. `rubric/` 是**业务方法论资产**，改它等于改业务规则，不等于改代码 → 单独目录便于 code review 时区分「改代码」vs「改方法论」
2. `eval/` 是**效果基线**，需要与代码版本配对 → 独立目录方便 CI 直接跑
3. 两者都能被 Docker 挂载进容器，**不烘进镜像** → 改方法论不用重新构建镜像

**分支策略**（轻量，适合单人主导 + AI 辅助）：

| 分支 | 用途 | 生命周期 |
|---|---|---|
| `main` | 始终可运行（对应 walking skeleton 不断线） | 长期 |
| `feat/<模块>-<短描述>` | 每个功能模块一条 | 合并后删除 |
| `spike/<主题>` | 探索性验证（如语音效果） | 验证完即删或转正 |
| `fix/<简述>` | 紧急修复 | 合并后删除 |

**提交规范**：Conventional Commits（底座前端已装 commitlint）：
```
feat(rubric): 新增简历量化维度
fix(diagnosis): 修复证据片段为空时的渲染
chore(deps): 升级 alembic 到 1.18.5
docs(plan): 更新实施计划 Task 3 验收标准
```
**约定**：每个 Task 完成后立即提交（对应 writing-plans 的 Task 末尾 commit 步骤），保证任何时刻可回滚到可用状态。

**里程碑打 tag**（便于迁移到 Linux 时定位版本）：
`v0.1.0-skeleton`（骨架跑通）→ `v0.2.0-rubric`（方法论引擎）→ `v0.3.0-diagnosis`（诊断闭环）→ `v0.4.0-voice`（语音）

### 15.4 骨架阶段待解决的矛盾（按优先级）

| # | 矛盾 | 处理 |
|---|---|---|
| 1 | **底座默认 MySQL，方案选 PG** | 优先试 PG（`postgres:16-alpine`）；若底座初始化脚本强绑 MySQL，则**尊重底座用 MySQL 8.0**（避免改底座核心，boring 优先），向量检索改用外部向量库或 PG 另开实例。**决策点在 Task 1，不拖到后面** |
| 2 | **无 Docker** | Task 1 第一步装 Docker Desktop |
| 3 | **Python 3.9.6 vs 要求 3.12** | uv 装 3.12，不动系统 Python |
| 4 | **无 pnpm** | `corepack enable && corepack prepare pnpm@9.15.3 --activate` |
| 5 | **占位 rubric 内容** | 骨架阶段用**最小占位 rubric**（3 个维度）跑通机制，真实方法论后置（用户第 2 条决定） |

---

*定版完成。下一步：writing-plans 出实施计划 → Task 1 起从骨架开工。*
