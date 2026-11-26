---
name: coach-resume-v1
description: 按简历方法论逐维度诊断与评估素材质量：当你需要对照档位标准打分、产出可执行的改进建议时，适用本技能包（共 3 个评判维度）。
compatibility: 需要 coach 方法论技能装载器按需装载 references 分片；产物为 Markdown + YAML，无外部依赖与网络调用
metadata:
  scene: resume
  version: '1'
---

# 简历方法论 · v1

> 编译来源：`rubric/resume/v1.yaml`（内容指纹 `d4d756ba9e2eec33`）
> 本文件是**索引**：维度清单常驻上下文，完整档位标准在 `references/<维度 key>.md`（**只允许一层深**）。

## 何时用

- 当需要按简历方法论评估素材质量、逐维度打分并给出改进建议时，适用本技能包。

## 维度索引

| 维度 key | 名称 | 权重 | 一句摘要 |
| --- | --- | --- | --- |
| `impact_quantification` | 成果量化 | 0.4 | 每段经历都含可验证的数字或比例 |
| `narrative_consistency` | 叙事一致性 | 0.3 | 经历时间线连续，跳跃有说明 |
| `job_alignment` | 岗位对齐 | 0.3 | 简历核心卖点与 JD 首要要求一一对应 |

## 使用方式

1. 先读上表，判断**哪些维度与当前任务相关**（维度多时按需装载，不必全量读入）。
2. 需要某维度细节时读 `references/<维度 key>.md` —— 该文件含该维度的权重、方法论出处与全部档位标准。
