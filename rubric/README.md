# rubric/ —— 方法论资产目录

本目录存放**猎头本人的方法论 YAML**（评判维度、档位标准、取证提示等）。它是业务资产，不是代码。

> **当前状态（v0.2.0）**：现行 Django 栈尚未接入本目录的 YAML loader 与发布流程；修改这里的 YAML **不会**影响工作台数据。Django 侧 `hrp.rubric` 只有模型、迁移、后台与只读列表（见下节）。旧的 FastAPI 版 loader / 发布接口（`POST /coach/rubric/publish`、`GET /coach/rubric/current/{scene}`、`GET /coach/rubric/diff/{scene}`、`coach_rubric_version` 表、compose 卷挂载 `/app/rubric` 与 `RUBRIC_DIR`）随旧栈冻结于 `v0.1.0-fastapiadmin-maintenance`，现行栈不再提供。

## 目录结构与命名约定

```
rubric/
├── README.md
├── resume/            # 场景目录：目录名 = scene 取值
│   ├── v1.yaml        # 版本文件：v<version>.yaml
│   └── v2.yaml
└── call/
    └── v1.yaml
```

约定：

1. **场景目录名**与 `scene` 取值对应 —— 目前为 `resume`（简历）与 `call`（通话）。
2. **版本文件名**为 `v<version>.yaml`，`<version>` 为正整数，与 YAML 内 `version` 字段一致。
3. 同一场景可有多个版本文件；改动方法论时新增版本文件，不覆盖旧版本内容。

## YAML 内容约定

每份方法论文件顶层字段：

| 字段 | 说明 |
|---|---|
| `scene` | 场景（`resume` / `call`），与所在目录名一致 |
| `version` | 版本号（正整数），与文件名里的版本号一致 |
| `dimensions` | 评判维度列表（至少一个） |

每个维度：

| 字段 | 说明 |
|---|---|
| `key` | 维度标识（机器可读，跨版本保持稳定，版本 diff 靠它对齐） |
| `name` | 维度名称（人读） |
| `weight` | 权重；同一场景下所有维度的权重之和为 1.0（允许 ±0.01 浮点误差） |
| `source_ref` | **必填**：方法论原文出处（如「方法论手册 §2.3」） |
| `criteria` | 各档位判定标准（至少一条） |

档位（`criteria` 每一项）：

| 字段 | 说明 |
|---|---|
| `level` | 档位分值 |
| `desc` | 该档位的判定描述 |
| `evidence_hint` | 可选：取证提示（AI 判断时要找的证据形态） |

`source_ref` 必填不是形式主义：AI 产出的每条判断都要能回引到方法论原文，否则「AI 跑的是你的方法论」这句话无法验证，方法论升级也无从追溯。

当前 `rubric/resume/v1.yaml`、`rubric/resume/v2.yaml`、`rubric/call/v1.yaml` 的 `source_ref` 仍是占位文案，待猎头本人补真实出处。

## 现行 Django 侧（`django/hrp/rubric/`）

- 模型：`RubricVersion`（`name`、`version`、`status` = `draft` / `published` / `archived`、`checksum`、`published_at`、`created_by`、时间戳；`name + version` 唯一）与 `RubricCriterion`（`version` 外键、`key`、`title`、`description`、`weight`、`order`、`is_required`；`version + key` 唯一）。
- 页面：`/rubric/` 为评分表版本只读列表；编辑走 `/admin/`（Unfold 后台，仅 staff）。
- 种子：`python manage.py seed_demo` 创建 1 个评分表版本（`猎头辅导评分表 v1`，`published`，2 条维度：`trust`、`evidence`），**不读取本目录 YAML**。
- 当前 Django 代码未读取 `rubric/` 下的任何 YAML，也没有校验、发布、版本 diff 或按场景取当前版本的接口；`weight` 在模型中为整数，与 YAML 的 0.0–1.0 小数权重口径不同。

## 后续接入时要补的

接入 YAML loader / 校验 / 发布流程后，再在本文件补充「改 YAML → 发布 → 生效」的操作步骤与生效口径；在那之前，本目录是**方法论内容的唯一人工维护来源**，改动只在此留档。
