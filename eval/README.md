# eval · 效果基线（Golden Set）

> **历史说明（2026-12-31）**：本目录是旧 FastAPI 栈阶段的评测工具，面向已冻结的旧栈 API（默认 `http://127.0.0.1:8001`），未迁移到现行 Django 栈；保留仅作历史参考。现行 Django 栈的回归门为 `make test` / `make lint` / `make typecheck` / `make verify` 与 `.github/workflows/ci.yml`。

> 方案 §4 自陈过一句狠话：「评测集（Golden Set）……**没有评测集，任何 AI 改动都是赌博**」。
> 这个目录就是那个评测集。**它之前只存在于方案里，现在落地了。**

## 它是什么

一套**可复现的效果回归护栏**：

- `samples/` —— 6 个**合成**样本（不是真实简历），每个带人工标注的期望结果；
- `run_eval.py` —— 执行器（**纯标准库**，不引新依赖）：建案 → 传简历 → 跑诊断 → 与标注对齐 → 打分 → 比基线；
- `results/` —— 每次跑的结果（`latest.json`）+ 基线（`baseline.json`）。

## 它测什么

| 指标 | 含义 | 为什么重要 |
|---|---|---|
| `dimension_recall` | 该报的维度报出来了吗 | 漏报 = 猎头看不到问题 |
| `dimension_precision` | 报出来的维度该报吗 | 误报 = 猎头不信任工具 |
| `forbidden_hit_rate` | 明确**不该**报的维度报了吗 | 最硬的误报证据（样本里白纸黑字写了"禁报"） |
| `severity_exact` / `severity_within1` | 严重度判得准吗 | severity 直接决定沟通提纲优先级 |
| **`evidence_grounding`** | AI 给的"证据原文"**真能在简历里找到吗** | 🔴 项目里 `evidence` 只有提示词软约束、**零代码校验** —— AI 编造的原文会直接进库显示给猎头。这个指标把"编造率"变成可测数字 |
| `source_ref_placeholder_rate` | 出处里还有多少"占位"字样 | 把 A7（方法论真实内容未录入）**每次跑都被点名** |

## 它不测什么（**这一节比上一节重要**）

- ❌ **它不验"对不对"，只验"没变坏"。**
  样本里的 `expected` 是**按当前方法论版本 `rubric/resume/v2.yaml` 人工标注**的，
  而 v2 自己写明：「维度与档位都是按转化率逻辑推的**初稿**，等用户给出手册原文后再出 v3」。
  → **真基线（猎头本人的标准）仍然是第 1 步的事**（把方法论原文录进 rubric v3）。
  在那之前，本工具守的是「别把已经对的东西改坏」。
- ❌ **接假网关时，它只是 harness 自检。**
  假网关（`scripts/mock_llm_gateway.py`）返回**编造**的 JSON：
  每维度一条、severity 循环 1/2/3、证据取材料首行、且**硬截前 3 个维度**
  （`mock_llm_gateway.py` 的 `keys[:3]`）—— 4 维方法论里第 4 维（`decision_momentum`）
  在 mock 下**永远报不出来**，所以 mock 下的 recall/precision **没有业务含义**。
  执行器会检测 `model_name` 含 `mock` 并**大声标注**，且**拒绝保存 mock 基线**
  （把假数字钉死成标准，之后每次真跑都"回退"——比没有基线更坏）。

## 怎么跑

```bash
# 1) 起后端（对着真实模型跑才有意义）
export HRP_BACKEND_ROOT_URL=http://127.0.0.1:8001
export HRP_USERNAME=admin HRP_PASSWORD='<口令>'

# 2) 跑一次
python3 eval/run_eval.py

# 3) 人工确认这次结果可接受 → 存基线
python3 eval/run_eval.py --save-baseline

# 4) 之后每次改完 rubric / prompt / 模型再跑 → 有指标回退则退出码非 0（可直接进 CI）
python3 eval/run_eval.py
```

退出码：`0` 通过 / `1` 有指标回退或拒绝存基线 / `2` 跑不起来（登录失败等）。

## 样本设计（为什么是这 6 个）

| 样本 | 考点 |
|---|---|
| `s01` 四个维度全缺 | 压住漏报下限；四个维度都该报出来 |
| `s02` 只缺薪酬 | 该报的报 + 不该报的不报（误报考点） |
| `s03` 四项齐全 | **期望零漏洞** —— 任何一条 finding 都是误报（precision 硬上限） |
| `s04` 有数字但无过程 | 测**维度区分度**：value_evidence 对、pitch_readiness 缺 —— 两个维度混为一谈就说明没在按维度判 |
| `s05` 决策要素只给一半 | 测 severity **中间档**（level 2 ≠ level 3）—— 最容易被判错的一档 |
| `s06` 薪酬只给区间 | 同一维度的另一种中间档 —— 验模型是不是只会判「3」 |

## 数据合规

- 样本全部是**合成文本**（我写的假简历），**不含任何真实个人信息** → 可以入库。
- 将来要加**真实客户**的简历，必须**先脱敏**再进 `samples/`（与仓库既有纪律一致：
  简历与录音一律不入 Git，评测集只留脱敏后的期望标注）。
- 执行器建的案件一律标 `data_origin=acceptance` —— **口径上它们不算业务数据**
  （旧栈冻结时见 `backend/app/plugin/module_coach/case/origin.py`，位于 tag `v0.1.0-fastapiadmin-maintenance`）。
  ⚠️ 说准确点：**本工具现在不写任何反馈行**（它只建案 + 跑诊断 + 自己打分），
  所以它**目前并不会**污染采纳率；标 `acceptance` 是**防将来污染**
  —— 若以后加了「让模型或人写入审核反馈」的环节，这些行会自动被剔在业务口径外。

## 技术说明

- **DOCX 而不是 PDF**：后端只认 PDF/DOC/DOCX 且验文件头。
  验收脚本里的最小 PDF 走 Helvetica + latin-1，**中文会被替换成 '?'** —— 简历正文是中文，那条路走不通。
  DOCX 是 ZIP + XML，用标准库 `zipfile` 真写，UTF-8 原样保留，后端 `python-docx` 逐段拼接。
- **证据比对用的是抽取出来的原文**（上传响应里的 `raw_text`），不是样本里的原串 ——
  那是 AI **实际看到的**东西。
- **比对时忽略空白与标点**（`_PUNCT`）：排版符号不该影响"这句是不是原文"的判断。
