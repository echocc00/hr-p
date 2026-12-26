# OC-1 独立走查证据 —— 首轮深度沟通（firstcall）

- **走查方式**：fresh verifier（独立子会话，**docs-only**），只读取 `docs/firstcall/使用与验收.md`，未读任何 backend / frontend / scripts 源码或测试；未改仓库文件；临时产物仅落 `/tmp`。
- **走查环境**：隔离后端（SQLite 临时库 + fakeredis 替身 + 随机 admin/顾问口令，端口 8199）+ 假 LLM 网关（端口 9199）；macOS 本机；无 Docker / PostgreSQL / Redis / 外网。
- **结论**：**PASS** —— 第 4 节 8 步 + 负例二 + 收尾逐块按文档原样执行全部符合期望；第 3 节一键验收脚本 10 步全绿（exit 0）。无阻断性摩擦。
- **步数与耗时**：手动走查 8 步 + 负例二 + 收尾，共 11 个代码块；从准备口令（14:08:05）到收尾清理（14:08:56）约 **51 秒**；一键脚本 14:09:00–14:09:05 约 **5 秒**；全程约 **62 秒**（契约 bound：≤8 步、≤2 分钟 → 满足）。业务请求全部毫秒级返回。

## 1. 按文档逐项结果（原样执行）

| 文档步骤 | HTTP / 结果 | 原始输出摘要 |
|---|---|---|
| 1 准备口令与临时目录 | — | `/tmp/hrp-firstcall-walkthrough` 创建，`admin.pw` / `user.pw` 权限 600（走查员为遵守「临时产物落 /tmp」约束设置了 `TMPDIR=/tmp`，未改文档命令） |
| 2 启动假网关 + 隔离后端 | `backend /docs HTTP 200` | 约 3 秒就绪；mock 网关监听 9199；后端 SQLite `/tmp/.../fc.db` |
| 3 管理员登录 | login HTTP **200** | `admin token ok` |
| 4 建案（带 JD） | create case HTTP **200** | `case_id = 1` |
| 5 负例一：无材料生成 | generate HTTP **400** | `msg = 该案件暂无已解析简历，也暂无网搜/内线材料；请先上传简历或录入至少一条网搜材料，再生成首轮深度沟通要点`；随后 `briefs` HTTP 200 且 `data = []`（未落要点） |
| 6 录一条网搜材料 | add material HTTP **200** | `material_id = 1`，`source_type = web_person`，`credibility = 高` |
| 7 生成要点 v1 | generate HTTP **200** | `brief_id = 1`、`version = 1`、`status = 0`；M1–M10 / R1–R10 / C1–C4 齐全且全部 `verdict = 待确认`、`strength = ""`、`evidence = ""`；`facts = 2`（S1 网搜·个人/高、S2 岗位JD/高，均带 `source_ref`）；`entry_points = 2`（`basis_status = 有依据`）；话术 8 字段齐全（`opening_30s` / `entry` / `transition` / `motivation_probes` / `resistance_reframes` / `objection_handling` / `closing_next_step` / `structured_pitch`）；`notice_points = 1`；`call_goal = 先建深度链接`、`career_problem_type = 正常看机会` |
| 8 回填 M1 + 确认定稿 + 重读 | patch HTTP **200** / reread HTTP **200** | `msg = 更新首轮要点成功`，`status = 1`；重读 `status = 1`，M1 = `命中 / 强 / 候选人说：收入到顶了` |
| 附 负例二（顾问 `user`） | login(user) **200**；读要点 **400**；列材料 **400** | 读要点：`该首轮要点不存在或无权查看`；列材料：`案件不存在或无权查看，无法查看首轮沟通材料` |
| 收尾 | — | 进程已停，`pgrep` 无残留，临时目录已删，8199/9199 无监听 |
| 第 3 节 一键脚本（可选） | exit **0** | 10 步全绿，末行 `FIRSTCALL FLOW OK（共 10 步）`，无残留进程/端口占用 |

## 2. 走查员补充验证（文档第 2 节错误口径 + 边界）

- 空 PATCH → 400 `缺少可更新内容：请提供 point_updates 或 confirm`
- 非法 key `M11` → 400 `要点 key 不合法：不在首轮沟通模板的 20 点之内`
- 非法 verdict → 400 `判定只能是 命中 / 排除 / 待确认`
- 同一 key 重复更新 → 400 `同一要点不能重复更新：M1`
- 重复 confirm → 200（幂等）
- 不存在的 brief（999999）→ 400 `该首轮要点不存在或无权查看`
- 顾问 `user` 调 generate → 400 `案件不存在或无权查看，无法生成首轮深度沟通要点`；列要点 → 400 `案件不存在或无权查看，无法查看首轮深度沟通要点`
- 无 token / 错 token → 401 `无效认证,请重新登录`
- 删材料 → 200 `删除材料成功`，随后重读 brief 仍 200；重复删 → 400 `该材料不存在或无权查看`
- 材料删空后生成 → 400（与「无简历且无材料」同口径）；重加一条 `internal` 材料后生成 v2 → 200，`version = 2`、`status = 0`、列表版本 `[2, 1]`，v1 仍 `status = 1`、M1 = `命中/强` 未被改写，v2 来源覆盖为 `S1 内线/转介绍·中`、`S2 岗位JD·高`

## 3. 摩擦点（documentation friction）

1. **`TMPDIR` 不等于 `/tmp`**：文档 `WORK="${TMPDIR:-/tmp}/..."` 在 macOS 默认落到 `/var/folders/.../T/`；走查员为把临时产物限制在 `/tmp` 自行 `export TMPDIR=/tmp`。只影响排障时找临时目录，不影响执行。
2. **每个代码块默认从仓库根目录开始**：文档代码块未含 `cd`，复制前需确认当前目录；块内均重设 `WORK/BASE/TOKEN/...`，块间无 shell 变量依赖（除 `$WORK` 下文件），不需要重开同一 shell。
3. **Swagger 地址两处不一致**：后端启动横幅打印 `/api/v1/docs`，文档健康检查用 `/docs`（实测 200 可用），不影响走通。
4. **facts / entry_points 数量说明**：文档只断言 `facts` 非空、`1 <= entry_points <= 3`，实跑 `facts = 2`（JD 计入 S2 来源）、`entry_points = 2`；文档 §2 说明来源字段按「输入材料」覆盖，属合理但未在步骤 7 明示具体数量。
5. **材料被删空后重生成**：与第 5 步同口径返回 400（文档未特别说明该边界，语义自洽）。
6. **`code` 与 `status_code` 两套字段**：响应体同时带业务 `code` 与 HTTP `status_code`，脚本断言 `status_code` 与真实 HTTP 状态一致，无问题；外部调用方需区分。
7. **日志层环境告警（非阻塞）**：隔离启动器只替换 `redis_connect` 为 fakeredis；APScheduler 的 job store 与分布式锁仍触达本机 `localhost:6379`（Connection refused / `unknown command 'eval'`），启动及之后周期性出现，不影响任何业务请求；但长时间观察日志的人可能误以为环境故障（隔离验收启动器已知限制）。

## 4. 结论

- **PASS**：OC-1 的 8 步主流程、20 点与话术产出、判定保存后重读一致、两个负例（无材料 400 且不落要点；另一账号不可见 400）全部由独立 fresh verifier 按文档原样验证通过；步数（8 步）与耗时（约 51 秒）满足契约 bound（≤8 步 / ≤2 分钟）；无阻断性摩擦。
- 走查员对文档提出的摩擦点均为说明层面小项，不改变执行结果；已在本报告如实记录，便于后续修订文档（如补充 `TMPDIR` 提示与 `facts` 来源说明）。
- 清理已确认：无残留进程、临时目录已删除、8199/9199 端口空闲。
