# HRP 工作台（Django 栈）生产镜像模板。
# 运行期需要 config.settings.production 的必填环境变量，见 django/.env.production.example。
# 基础镜像与 uv 镜像均按 digest 固定。python:3.14-slim 为 OCI image index digest：
# 来源 https://hub.docker.com/v2/repositories/library/python/tags/3.14-slim（2027-01-01 核验：
# registry manifest 原始字节 SHA-256、Docker-Content-Digest 与 tags API digest 一致）。
FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_SYNC=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

COPY --from=ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f /uv /uvx /bin/

WORKDIR /app

# 仅先复制依赖清单，利用镜像层缓存安装运行期依赖
COPY django/pyproject.toml django/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 非 root 运行；应用目录（含 collectstatic 写入的 staticfiles）由 appuser 持有
RUN useradd --create-home --uid 10001 appuser \
    && chown appuser:appuser /app
ENV HOME=/home/appuser

COPY --chown=appuser:appuser django/ ./
USER appuser

EXPOSE 8000

# 启动前默认执行数据库迁移（PostgreSQL 下 migrate_safe 用 advisory lock 防多副本并发迁移；
# 设 HRP_SKIP_MIGRATE=1/true/yes/on 跳过并由独立迁移 job 执行）、收集静态资源
# （WhiteNoise CompressedManifestStaticFilesStorage 需要 manifest），再以 gunicorn 作为最终进程；
# 生产 env 由部署平台注入，切勿打进镜像。
CMD ["sh", "-c", "skip=$(printf '%s' \"${HRP_SKIP_MIGRATE:-0}\" | tr '[:upper:]' '[:lower:]'); case \"$skip\" in 1|true|yes|on) ;; *) uv run --no-sync python manage.py migrate_safe --noinput ;; esac && uv run --no-sync python manage.py collectstatic --noinput && exec uv run --no-sync gunicorn -c gunicorn.conf.py config.wsgi:application"]

# 健康检查：HTTP 探测 /login/（生产默认 HTTPS 跳转时 301 也视为存活，5xx/连接失败为不健康）
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import http.client, sys; c = http.client.HTTPConnection('127.0.0.1', 8000, timeout=3); c.request('GET', '/login/'); r = c.getresponse(); sys.exit(0 if r.status < 500 else 1)"
