# 破坏验证记录 · 自动查找联系方式（契约 #70 AC-12）· 2026-12-28

> 目的：确认关键守卫不是空转——把实现改坏后，对应单测/脚本必须变红（`exit != 0`）；每次破坏后立即恢复原文件并复核测试全绿。
> 执行方式：脚本化逐项「备份原文 → 单点改坏 → `cd django && uv run pytest -q <target>` → 记录结果 → 恢复原文件」，全部结束后复核 `tests/test_outreach_lookup_{services,public_web,providers,views}.py` **51 passed**。

## 结果汇总

**9 / 9 项按预期变红**；恢复后 51 passed；金路径脚本 `bash scripts/verify_outreach_lookup_flow.sh` 14 checks PASS、旧触达金路径 `bash scripts/verify_outreach_flow.sh` 18 checks PASS。

| # | 改坏点（守卫） | 文件与改动 | 变红命令 | 结果 |
|---|---|---|---|---|
| 1 | 公开网页去掉公网校验（SSRF 防护） | `hrp/outreach/lookup_public_web.py`：`safe_url = validate_public_url(raw_url)` → `safe_url = raw_url` | `pytest -q tests/test_outreach_lookup_public_web.py::test_collect_rejects_private_and_non_http_urls` | RED（1 failed：私网/环回/元数据地址未被拒） |
| 2 | 单来源异常不再隔离 | `hrp/outreach/lookup_services.py`：`except Exception`（来源隔离）→ `except ValueError` | `pytest -q tests/test_outreach_lookup_services.py::test_run_lookup_unconfigured_third_party_records_error_without_fake` | RED（1 failed：`LookupSourceError` 直接向上抛出，未记录到 `run.errors`） |
| 3 | 未配置第三方数据回退 Fake | `hrp/outreach/lookup_providers.py`：`raise LookupSourceError(UNCONFIGURED_MESSAGE)` → `return FakeContactProvider()` | `pytest -q tests/test_outreach_lookup_providers.py::test_unconfigured_provider_raises_and_never_falls_back_to_fake` | RED（1 failed：未抛错，回退假数据） |
| 4 | 采纳候选时不校验值格式 | `hrp/outreach/lookup_services.py`：`value = _validate_adopt_value(...)` → `value = _text(candidate.value)` | `pytest -q tests/test_outreach_lookup_services.py::test_adopt_rejects_declined_target_and_invalid_values` | RED（1 failed：非法邮箱 `bad@` 未被拒） |
| 5 | 采纳电话不走「记录拿到电话」流程 | `hrp/outreach/lookup_services.py`：`record_phone_obtained(...)` → 仅写 `target.phone` | `pytest -q tests/test_outreach_lookup_services.py::test_adopt_phone_runs_phone_flow_and_stops_touches` | RED（1 failed：状态未变 `phone_obtained`、轮次未停止、无事件） |
| 6 | 删除行级范围校验 | `hrp/workbench/outreach_views.py`：`assert_can_access(self.request.user, target, action=action)` → `_ = action` | `pytest -q tests/test_outreach_lookup_views.py::test_cross_scope_post_403_audit_and_no_write` | RED（1 failed：跨范围 POST 未返回 403 / 未写审计） |
| 7 | 查找后候选直接写成「已采纳」（自动采纳） | `hrp/outreach/lookup_services.py`：创建候选 `status=PENDING` → `status=ADOPTED` | `pytest -q tests/test_outreach_lookup_services.py::test_run_lookup_isolates_partial_failures_and_never_writes_target` | RED（1 failed：候选状态不为 pending） |
| 8 | 重复运行把已忽略候选恢复为待确认 | `hrp/outreach/lookup_services.py`：已处理候选 `continue` → dismissed 改回 pending 并 `save()` | `pytest -q tests/test_outreach_lookup_services.py::test_run_lookup_dedupes_candidates_and_keeps_dismissed_state` | RED（1 failed：dismissed 状态被改回 pending） |
| 9 | 已拒绝目标仍允许采纳候选 | `hrp/outreach/lookup_services.py`：declined 目标 `raise OutreachError` → `pass` | `pytest -q tests/test_outreach_lookup_services.py::test_adopt_rejects_declined_target_and_invalid_values` | RED（1 failed：已拒绝目标可采纳） |

## 恢复后复核

```text
cd django && uv run pytest -q tests/test_outreach_lookup_services.py tests/test_outreach_lookup_public_web.py tests/test_outreach_lookup_providers.py tests/test_outreach_lookup_views.py
51 passed
```

另（任务 69 收尾时执行）：

- `bash scripts/verify_outreach_lookup_flow.sh` → `ALL 14 CHECKS PASSED`
- `bash scripts/verify_outreach_flow.sh` → `ALL CHECKS PASSED (18 checks)`

## 未覆盖的破坏点（说明）

- 真实第三方服务商 API / 真实 Maigret 二进制 / 真实公网页面抓取：无 Key、未安装、未在测试中实网调用，仅以本地 mock / 注入 fetcher 验证；破坏点无法对真实外部依赖取证（列入 `unverifiedItems`）。
- DNS 重绑定窗口与既有 `link_import` 相同，属未解决边界（见 `docs/outreach/自动查找使用与验收.md` §6）。
