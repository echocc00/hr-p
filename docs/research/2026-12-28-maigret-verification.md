---
status: current
date: 2026-12-28
phase: 2026-12-28-outreach-lookup
---

# 验证：安装 Maigret 并实测检索效果（2026-12-28）

> 输入：用户要求「安装 Maigret，验证下效果」。
> 口径：本次为**本机实测记录**（真实联网、真实 CLI 与适配器调用），不是基准测试；命中结果可能随网络、平台风控与站点数据版本变化。所有 Maigret 返回仍只作为「待人工核实候选」。

## 0. 结论

1. **已安装成功**：Maigret **0.6.7**，通过 `uv tool install --python 3.12 maigret` 隔离安装在 `~/.local/share/uv/tools/maigret`，可执行文件 `~/.local/bin/maigret`（PATH 已包含该目录，`command -v maigret` 命中）。**没有**把它加入项目依赖或修改项目配置文件。
2. **适配器可直接使用**：`HRP_MAIGRET_BIN` 指向 `~/.local/bin/maigret`（或默认 `maigret`）后，`hrp.firstcall.social_search.search_accounts` 无需改代码即可调用并解析结果。
3. **真实效果（默认参数）**：用公开用户名 `torvalds` 跑默认配置（`top-sites=500`、站点超时 6s、总超时 60s）→ **31.0 秒返回 42 条 claimed 候选**，未超时；结果包含 GitHub、Medium、Telegram、Zhihu、Douban 等，可用于后续人工核实。
4. **国内平台覆盖（来自 Maigret 自带站点库 data.json，11,071 站点，updated_at 2026-11-21）**：
   - **在库**：微博 Weibo、知乎 Zhihu、豆瓣 Douban、Bilibili；
   - **不在库**：小红书、抖音、脉脉、微信（含公众号）、快手、今日头条。
   - 其中 **Bilibili 的 id type 是 `bilibili_id`**（不是 `username`），按用户名检索时不会被 `--site Bilibili` 选中；知乎在库 URL 是 API 端点 `https://www.zhihu.com/api/v4/members/{username}`，候选值是 JSON API 链接而非网页主页。
5. **质量与限制**：默认结果存在明显误报/非个人主页链接（例如 `Discord → https://discord.com`、`StackOverflow → https://stackoverflow.com/users/filter?search=torvalds`）；同次运行 CLI 报告大量站点请求失败/被拒（`Request failed 52.29%`、`Access denied`、`Bot protection`），说明结果不完整。**Maigret 的 claimed 不能当事实，必须人工确认**；国内平台空缺由 A 路公开网页链接候选（本次已扩展）与人工录入补足。

## 1. 安装记录

| 步骤 | 命令 | 结果 |
|---|---|---|
| 首次尝试 | `uv tool install --python 3.12 maigret` | 失败：`files.pythonhosted.org` 下载 `pycares==5.2.1` 重试 3 次仍超时（128.6s） |
| 镜像重试 | `UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple uv tool install --python 3.12 --default-index https://pypi.tuna.tsinghua.edu.cn/simple maigret` | 成功，输出 `Installed 1 executable: maigret` |
| 版本确认 | `~/.local/bin/maigret --version` | `maigret 0.6.7` / Python 3.12.16 / aiohttp 3.14.5 |

- 安装位置：`~/.local/share/uv/tools/maigret/`；可执行文件：`~/.local/bin/maigret`（软链）。
- 站点数据：`~/.local/share/uv/tools/maigret/lib/python3.12/site-packages/maigret/resources/data.json`，`db_meta.json`：`version=1`、`updated_at=2026-11-21T10:39:38Z`、`sites_count=11071`。
- 项目代码未新增依赖；`HRP_MAIGRET_BIN` 可显式指定 `~/.local/bin/maigret`。

## 2. 国内平台覆盖检查（data.json 实际条目）

| 平台 | 是否在库 | 配置 URL | id type / 备注 |
|---|---|---|---|
| 微博 Weibo | 在库 | `https://weibo.com/n/{username}` | username；`protection: custom_bot_protection` |
| 知乎 Zhihu | 在库 | `https://www.zhihu.com/api/v4/members/{username}` | username；`errors.account/unhuman = Anti-bot challenge`、`protection: tls_fingerprint`；URL 为 API |
| 豆瓣 Douban | 在库 | `https://www.douban.com/people/{username}/` | username |
| Bilibili | 在库 | `https://space.bilibili.com/{username}` | **`type=bilibili_id`**；按 username 过滤时不在 `--site Bilibili` 结果内（实测提示 `No sites to check`） |
| 小红书 Xiaohongshu | **不在库** | — | — |
| 抖音 Douyin | **不在库** | — | — |
| 脉脉 Maimai | **不在库** | — | — |
| 微信/公众号 Weixin | **不在库** | — | — |
| 快手 Kuaishou | **不在库** | — | — |
| 今日头条 Toutiao | **不在库** | — | — |
| 国际平台（对照） | 在库（示例） | GitHub / LinkedIn / YouTube / Telegram / Medium / Bluesky 等 | GitHub `https://github.com/{username}`、LinkedIn `https://linkedin.com/in/{username}`、YouTube `https://www.youtube.com/@{username}/about` |

## 3. 真实检索实测

环境：本机 2026-12-28，直连网络（未给 Maigret 传 `--proxy`），`HRP_MAIGRET_BIN=~/.local/bin/maigret`。

| 场景 | 参数 | 耗时 | 结果 |
|---|---|---|---|
| 适配器：`search_accounts("torvalds")`，较小范围 | `HRP_MAIGRET_TOP_SITES=100`、`SITE_TIMEOUT=5`、`TIMEOUT=90` | 9.4s | 10 条候选：GitHub、Telegram、Medium、Bluesky、Substack、DailyMotion、Zhihu（API URL）、Disqus、MixCloud、NPM |
| 适配器：`search_accounts("torvalds")`，**默认参数** | 默认 `TOP_SITES=500`、`SITE_TIMEOUT=6`、`TIMEOUT=60` | **31.0s** | **42 条候选**，未超时；含 GitHub、Telegram、Medium、Discord、Twitch、StackOverflow、Substack、Academia.edu、Zhihu、Douban、Naver、Trello、MixCloud、HuggingFace、BitBucket、last.fm、Figma、Pastebin 等 |
| 适配器：随机不存在用户名 `noonewouldeverusethis7` | 同 top100 | 8.4s | 0 条候选 |
| 适配器：随机不存在用户名 `zzhrp20261228xyz` | 同 top100 | 8.2s | 0 条候选 |
| 定向 CLI：`--site Weibo` | `maigret torvalds --site Weibo ...` | — | 无 claimed 条目（报告为空）；该站点数据标记 `custom_bot_protection` |
| 定向 CLI：`--site Douban --site Zhihu` | `maigret torvalds --site Douban --site Zhihu ...` | — | Zhihu Claimed（API URL）、Douban Claimed（主页 URL） |
| 定向 CLI：Bilibili | `maigret torvalds --site Bilibili ...` | — | 输出 `No sites to check, exiting!`（因 `type=bilibili_id`，不是 username 站点） |

补充观察：

- CLI 运行默认 top500 时输出告警：`Too many errors of type "Request failed" (52.29%)`、`Connecting failure (12.84%)`、`Access denied (4.59%)`、`Bot protection (3.67%)`，说明有相当比例站点在本机网络/风控下失败，命中列表不完整。
- 对 `https://www.zhihu.com/api/v4/members/torvalds` 单独 `curl` 返回 HTTP 403 风控 JSON（包含 `code: 40362` 与“请求存在异常…限制本次访问”），说明知乎命中受平台风控影响、稳定性有限。
- 候选存在误报/非主页链接：例如 `Discord → https://discord.com`、`StackOverflow → https://stackoverflow.com/users/filter?search=torvalds`；因此现有 UI「待核实」与人工采纳流程不可省略。

## 4. 使用建议与未验证项

- 建议在运行环境显式设置 `HRP_MAIGRET_BIN=$HOME/.local/bin/maigret`（避免不同进程 PATH 不一致）；默认 `TOP_SITES=500` 在本机约 31s，可接受；想更快可设 `HRP_MAIGRET_TOP_SITES=100`（约 9s，覆盖更少）。
- 国内平台线索策略：Maigret 只对微博/知乎/豆瓣/B站（B站需 bilibili_id）有站点配置；小红书/抖音/脉脉/微信/快手/头条不在 Maigret 库内 → 由 **A 路公开网页**（页面外链 + 纯文本链接 + 搜索返回的社交链接，均只作候选不抓站内页）与人工录入覆盖。
- **未验证**：
  1. 不同用户名、不同地区/代理网络下的命中率与误报率（仅 1 个真实用户名 + 2 个随机名样本）；
  2. `--id-type bilibili_id` 的真实检索效果；
  3. 使用代理（如本机 10808）是否能改善 `Access denied` / 风控站点命中；
  4. Maigret 站点库更新（本项目适配器固定 `--no-autoupdate`，后续升级工具才能更新站点库）；
  5. 高并发/同时多次检索下的耗时与平台封禁风险。
