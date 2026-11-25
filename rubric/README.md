# rubric/ —— 方法论资产目录

本目录存放**猎头本人的方法论 YAML**（面试评估维度、追问脚本、评分锚点等）。

- 这是业务资产，不是代码：**不烘进镜像**，通过 compose 卷挂载到容器内 `/app/rubric`（只读）。
- 容器内路径由 `RUBRIC_DIR` 环境变量指定，见 `docker/.env.development.example`。
- 后续任务会往这里放真实的方法论文件；本骨架阶段只保留目录占位。

文件命名约定（后续任务遵循）：

```
rubric/
├── README.md
└── <维度名>.yaml
```
