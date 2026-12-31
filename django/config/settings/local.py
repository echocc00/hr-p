import os
from pathlib import Path

import environ

# 本地真实环境变量: django/.env 已被 .gitignore 排除, 仅供本机开发自动加载.
# 必须在导入 base 之前加载: base 里的设置(如 DATABASE_URL)依赖此时已写入进程环境.
# 进程环境变量优先于 .env; 隔离验收脚本可用 HRP_DISABLE_LOCAL_ENV=1 跳过加载;
# 可用 HRP_LOCAL_ENV_FILE 指定替代文件(便于隔离测试, 不必触碰 django/.env).
_BASE_DIR = Path(__file__).resolve().parent.parent.parent
_LOCAL_ENV = environ.Env()
if not _LOCAL_ENV.bool("HRP_DISABLE_LOCAL_ENV", default=False):
    LOCAL_ENV_FILE = Path(
        os.environ.get("HRP_LOCAL_ENV_FILE") or (_BASE_DIR / ".env"),
    )
    if LOCAL_ENV_FILE.is_file():
        _LOCAL_ENV.read_env(str(LOCAL_ENV_FILE), overwrite=False, parse_comments=True)

from .base import *  # noqa: E402, F403
from .base import BASE_DIR  # noqa: E402
from .base import INSTALLED_APPS  # noqa: E402
from .base import MIDDLEWARE  # noqa: E402
from .base import env  # noqa: E402

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = True
# DATABASES: 未设 DATABASE_URL 时本地默认 SQLite (文件 db.sqlite3), 设了则用 URL
if not os.getenv("DATABASE_URL"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(BASE_DIR / "db.sqlite3"),
            "ATOMIC_REQUESTS": True,
        },
    }
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="psbhnxg0Xpi2tGmEV2fshhhiEL70N1OEPV7XkAOKf9revA3PP5aL08jdkbWcmtUP",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
ALLOWED_HOSTS = ["localhost", "0.0.0.0", "127.0.0.1"]  # noqa: S104

# CACHES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#caches
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "",
    },
}

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND",
    default="django.core.mail.backends.console.EmailBackend",
)

# WhiteNoise
# ------------------------------------------------------------------------------
# http://whitenoise.evans.io/en/latest/django.html#using-whitenoise-in-development
INSTALLED_APPS = ["whitenoise.runserver_nostatic", *INSTALLED_APPS]


# django-debug-toolbar
# ------------------------------------------------------------------------------
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#prerequisites
INSTALLED_APPS += ["debug_toolbar"]
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#middleware
MIDDLEWARE += ["debug_toolbar.middleware.DebugToolbarMiddleware"]
# https://django-debug-toolbar.readthedocs.io/en/latest/configuration.html#debug-toolbar-config
DEBUG_TOOLBAR_CONFIG = {
    "DISABLE_PANELS": [
        "debug_toolbar.panels.redirects.RedirectsPanel",
        # Disable profiling panel due to an issue with Python 3.12+:
        # https://github.com/jazzband/django-debug-toolbar/issues/1875
        "debug_toolbar.panels.profiling.ProfilingPanel",
    ],
    "SHOW_TEMPLATE_CONTEXT": True,
}
# https://django-debug-toolbar.readthedocs.io/en/latest/installation.html#internal-ips
INTERNAL_IPS = ["127.0.0.1", "10.0.2.2"]


# django-extensions
# ------------------------------------------------------------------------------
# https://django-extensions.readthedocs.io/en/latest/installation_instructions.html#configuration
INSTALLED_APPS += ["django_extensions"]

# Your stuff...
# ------------------------------------------------------------------------------
