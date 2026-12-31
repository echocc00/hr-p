# ruff: noqa: RUF002, RUF003
"""Gunicorn 生产运行配置（`gunicorn -c gunicorn.conf.py config.wsgi:application`）。

注意：工作台在请求线程内同步执行 LLM 生成、线索比对、公开网页抓取与 Maigret 检索
等长任务（由 `hrp.integrations.long_tasks` 做全局/单用户并发闸，槽位 TTL 默认 300s）。
gunicorn 默认 worker timeout 30s 会误杀合法长请求，因此默认放宽到 330s；
与 `django/.env.production.example` 中的 `GUNICORN_*` 可覆盖项保持一致。
"""

from __future__ import annotations

import os

bind = os.getenv("GUNICORN_BIND", "0.0.0.0:8000")
workers = int(os.getenv("GUNICORN_WORKERS", "2"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "330"))
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = int(os.getenv("GUNICORN_KEEPALIVE", "5"))
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")
# 仅信任反代传入的 X-Forwarded-* 头；直连公网时请改为具体反代 IP。
forwarded_allow_ips = os.getenv("FORWARDED_ALLOW_IPS", "*")
