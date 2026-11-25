# ============================================================================
# hr-p 后端镜像（FastapiAdmin 底座 + 业务插件）
#
# 构建上下文 = backend/，故 COPY 路径相对 backend/。
# 构建：
#   docker build -f docker/backend.Dockerfile --build-arg DB=postgres backend/
# compose 中已配置好（docker/docker-compose.dev.yaml）。
#
# G5：基础镜像固定 tag，不使用 latest
# G2：容器内工作目录与数据目录统一 POSIX 风格（/app、/app/data）
# ============================================================================
FROM python:3.12-slim

# 数据库驱动变体：postgres（asyncpg 异步 + psycopg 同步）/ mysql / sqlite
ARG DB=postgres

LABEL org.opencontainers.image.title="hrp-backend"
LABEL org.opencontainers.image.description="猎头 AI 辅导工作台后端"

ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    LANG=C.UTF-8 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# ---------- 依赖层（先于源码，便于命中构建缓存）----------
COPY requirements/ /app/requirements/

RUN pip install --no-cache-dir \
      -r /app/requirements/base.txt \
      -r /app/requirements/db/${DB}.txt \
      -r /app/requirements/storage.txt \
      -i https://pypi.tuna.tsinghua.edu.cn/simple

# ---------- 应用层 ----------
COPY . /app/

# 以非 root 用户运行；
# /app/data/uploads 与 /app/static/upload 是卷挂载点，预先建好并授权，
# 命名卷首次挂载时会继承镜像内的属主（非 root 也能写）。
# 注意：/app/data 下还有底座的 IP 归属地离线库（/app/data/ip2region），
# 属于代码资产，**不要**把卷挂在 /app/data 本身，否则会把它遮掉。
RUN useradd --uid 1000 --create-home --shell /usr/sbin/nologin app \
 && mkdir -p /app/logs /app/static/upload /app/data/uploads \
 && chown -R app:app /app
USER app

EXPOSE 8001

# 健康检查：走底座自带健康检查接口（实时探测 DB / Redis）
HEALTHCHECK --interval=15s --timeout=10s --start-period=60s --retries=5 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8001/api/v1/monitor/health/check',timeout=5)" || exit 1

# 应用工厂入口：app:create_app（底座 app/__init__.py 定义）
CMD ["uvicorn", "app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001"]
