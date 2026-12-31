# HRP 工作台（Django 栈）生产镜像模板。
# 运行期需要 config.settings.production 的必填环境变量，见 django/.env.production.example。
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_SYNC=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

WORKDIR /app

# 仅先复制依赖清单，利用镜像层缓存安装运行期依赖
COPY django/pyproject.toml django/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY django/ ./

EXPOSE 8000

# 启动前默认执行数据库迁移（多副本部署请设 HRP_SKIP_MIGRATE=1 并单独跑一次 migrate）、
# 收集静态资源（WhiteNoise CompressedManifestStaticFilesStorage 需要 manifest），
# 再以 gunicorn 作为最终进程；生产 env 由部署平台注入，切勿打进镜像。
CMD ["sh", "-c", "if [ \"${HRP_SKIP_MIGRATE:-0}\" != \"1\" ]; then uv run --no-sync python manage.py migrate --noinput; fi && uv run --no-sync python manage.py collectstatic --noinput && exec uv run --no-sync gunicorn -c gunicorn.conf.py config.wsgi:application"]
