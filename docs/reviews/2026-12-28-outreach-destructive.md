# 多轮个性化触达 · 破坏验证记录（契约 #69 AC-6/AC-5）

- 日期：2026-12-28
- 方法：临时备份并改坏关键实现（或页面钩子/权限检查），运行对应 pytest/金路径脚本，确认**必须失败（exit != 0）**；随后原样恢复并复跑确认全绿。驱动器：`/tmp/outreach_destructive.py`（一次性脚本，不入库）。
- 汇总：**7 / 7 项按预期变红**；恢复后 `pytest` 63 passed、`bash scripts/verify_outreach_flow.sh` 18 checks PASS。

| # | 破坏点 | 改动 | 目标命令 | 实际结果 |
|---|---|---|---|---|
| 1 | 对齐白名单过滤 | `alignment._derive_basis` 删除 `fact_id not in allowed` 判断 | `uv run pytest -q tests/test_outreach_alignment.py` | 红（exit 1，7 failed：F999 白名单丢弃/依据派生等用例失败） |
| 2 | 重复发送守卫 | `services._assert_can_send` 删除 `SENT`/非 `PENDING` 守卫 | `pytest tests/test_outreach_services.py tests/test_outreach_views.py` | 红（exit 1，2 failed：`test_mark_touch_sent_state_machine`、`test_confirm_and_mark_sent_with_duplicate_guard`） |
| 3 | 电话号码校验 | `services.record_phone_obtained` 跳过 `PHONE_PATTERN.fullmatch` | 同上 | 红（exit 1，2 failed：服务/视图号码校验用例） |
| 4 | 发送适配器默认关闭 | `sender.DisabledEmailSender.send` 改为直接 `return None` 不抛错 | `uv run pytest -q tests/test_outreach_sender.py` | 红（exit 1，2 failed：默认关闭可读错误与无事件用例） |
| 5 | UI 轮次钩子 | `outreach_detail.html` 将 `data-touch-round` 改为 `data-round` | `uv run pytest -q tests/test_outreach_views.py` | 红（exit 1，`test_generate_renders_rounds_and_basis` 失败） |
| 6 | 行级权限检查 | `outreach_views._OutreachAccessMixin.get_target` 删除 `assert_can_access` | 同上 | 红（exit 1，`test_cross_scope_gets_403_audit_and_no_write` 失败） |
| 7 | 金路径重复发送负例 | `services._assert_can_send` 删除 `SENT`/非 `PENDING` 守卫 | `bash scripts/verify_outreach_flow.sh` | 红（exit 1：`FAIL: POST /outreach/2/touches/5/send/ 期望 400，实际 302`） |

## 结论

- 关键断言（白名单依据、重复发送拒绝、电话格式校验、发送器默认关闭、UI `data-*` 钩子、行级越权 403、金路径负例）均能区分正确实现与破坏实现，不是空转断言。
- 破坏验证完成后已恢复全部文件并复跑：pytest 63 passed；金路径 18 checks PASS。
