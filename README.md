# 猎头 AI 辅导工作台（hr-p）

给猎头团队用的 AI 辅助工作台：把「简历筛选 → 找简历漏洞 → 电话沟通辅导 → 拿面试反馈 → 多轮迭代」做成 **输入 → 输出 → 校验回馈** 的闭环，AI 的判断贴着**猎头本人（你）的方法论**跑。

## 当前状态

🚧 **骨架开发中**。方案已定版，见 [`docs/wheel-first-方案-20261125.md`](docs/wheel-first-方案-20261125.md)。

| 阶段 | 状态 |
|---|---|
| 复用调研与拆分（P1-P4） | ✅ 完成 |
| 实施计划 | ⏳ 编写中 |
| walking skeleton（骨架） | ⏸ 未开始 |
| 方法论真实内容录入 | ⏸ 后置 |
| 语音链路（FunASR） | ⏸ 后置 |

## 技术栈

| 层 | 选型 | 理由 |
|---|---|---|
| 底座 | [FastapiAdmin](https://github.com/fastapiadmin/FastapiAdmin) (MIT) | 实测 1240 pytest / 97% 行覆盖；自带 RBAC、部门、操作日志、代码生成器 |
| 后端 | Python 3.12 + FastAPI 0.138 + SQLAlchemy 2.0 | 与 FunASR 语音栈同运行时 |
| 前端 | Vue 3.5 + Vite 7 + Element Plus 2.14 + TS 6 | 中文团队最熟，底座原生 |
| 数据库 | PostgreSQL 16（与底座默认 MySQL 的取舍见方案 §15.4） | pgvector 支持向量检索 |
| LLM 网关 | [LiteLLM](https://github.com/BerriAI/litellm) (MIT) | 路由/成本统计/fallback，换模型不改业务代码 |
| 语音 | [FunASR](https://github.com/modelscope/FunASR) (MIT) | 中文 ASR 事实标准，含 VAD+标点+说话人分离 |
| 容器 | Docker Compose | **可迁移性**：本地与 Linux 云主机同一套拓扑 |

## 目录结构

```
hr-p/
├── docs/          # 方案文档与实施计划
├── backend/       # FastapiAdmin 后端（业务模块在 app/plugin/ 下）
├── frontend/      # FastapiAdmin 前端
├── docker/        # compose 与环境模板（dev / prod 两套）
├── rubric/        # ★ 方法论 YAML（业务资产，不烘进镜像）
├── eval/          # ★ 评测集（效果基线）
└── scripts/       # 运维脚本
```

## 开发环境准备

当前开发机为 macOS（Apple M4 / 16GB），**仅用于开发**，部署目标为 Linux 云主机。

```bash
# 1. Docker Desktop（含 compose v2）—— 可迁移性验证的前提，必装
# 2. Python 3.12（用 uv 管理，不动系统 Python）
curl -LsSf https://astral.sh/uv/install.sh | sh
uv python install 3.12

# 3. pnpm（Node 自带 corepack，零额外安装）
corepack enable && corepack prepare pnpm@9.15.3 --activate
```

## 开发命令

```bash
# 后端
cd backend && uv sync && uv run uvicorn app.main:app --reload

# 前端
cd frontend/web && pnpm install && pnpm dev

# 测试
cd backend && uv run pytest
cd frontend/web && pnpm test
```

## 版本管理

- 分支：`main`（始终可运行）/ `feat/*` / `spike/*` / `fix/*`
- 提交：Conventional Commits，每个 Task 完成后立即提交
- 里程碑 tag：`v0.1.0-skeleton` → `v0.2.0-rubric` → `v0.3.0-diagnosis` → `v0.4.0-voice`

## 不可提交的内容

`.gitignore` 已排除：**密钥**（`.env*`）、**业务敏感数据**（简历/录音/转写，`.gitignore` 的 `data/`、`uploads/`、`recordings/`）、评测集原始简历文件。

> 简历与通话录音含个人信息，一律不入 Git。评测集只保留**脱敏后的期望标注**。

## License

底座 FastapiAdmin 为 MIT 许可，保留其版权声明。本项目为私有业务系统。
