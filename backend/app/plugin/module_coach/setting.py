"""辅导工作台（coach）模块配置。

配置全外置（G3）：与底座 ``app.config.setting.Settings`` 同源同文件
（``backend/env/.env.{ENVIRONMENT}``），只是不改动底座 setting.py（底座零改动原则），
模块自有配置单独成类，避免散落的 ``os.environ.get``。

路径约定：
- G1 不写死宿主机绝对路径 —— 相对路径一律按 ``BASE_DIR`` 解析；
- G2 容器内即 POSIX 风格（``BASE_DIR=/app`` → ``/app/static/upload/...``）；
- G6 文件存储走存储适配器，根目录与远端前缀都是配置项，业务代码不感知具体协议。
"""

import os
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config.path_conf import BASE_DIR, ENV_DIR
from app.modules.task.storage.core.base import DEFAULT_PORTS, StorageAdapterConfig, StorageProtocol


class CoachSettings(BaseSettings):
    """coach 模块配置项（环境变量名与字段名同名，大小写敏感）。"""

    model_config = SettingsConfigDict(
        env_file=ENV_DIR / f".env.{os.getenv('ENVIRONMENT', 'dev')}",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # ================= 简历文件存储（G6：走适配器，不写死磁盘路径） =================
    RESUME_STORAGE_PROTOCOL: str = "local"  # local / s3 / oss / cos / obs / ftp / ftps / sftp
    RESUME_STORAGE_ROOT: Path = Path("static/upload/coach")  # local 协议的存储根目录
    RESUME_STORAGE_HOST: str = ""  # 对象存储的接入主机（local 协议不用）
    RESUME_STORAGE_PORT: int = 0  # 0 表示按协议取默认端口
    RESUME_STORAGE_USERNAME: str = ""  # AccessKey / 用户名
    RESUME_STORAGE_PASSWORD: str = ""  # SecretKey / 密码
    RESUME_STORAGE_BUCKET: str = ""  # 对象存储桶名
    RESUME_STORAGE_ENDPOINT: str = ""  # 对象存储接入点
    RESUME_STORAGE_SCHEME: str = "https"  # 对象存储访问协议
    RESUME_STORAGE_REGION: str = ""  # 对象存储区域
    RESUME_STORAGE_PATH_PREFIX: str = "resumes"  # 远端路径前缀（相对存储真根）

    # ================= 临时目录（先落临时文件 → 适配器上传 → 删临时文件） =================
    RESUME_TEMP_DIR: Path = Path("static/upload/tmp")

    # ================= 限制 =================
    RESUME_MAX_SIZE: int = 20 * 1024 * 1024  # 单个简历文件上限（20MB）

    @model_validator(mode="after")
    def _resolve_paths(self) -> "CoachSettings":
        """把相对路径按 BASE_DIR 解析为绝对路径（容器内 BASE_DIR=/app）。

        参数:
        - 无（校验器入参为模型自身）。

        返回:
        - CoachSettings: 自身（pydantic after-validator 约定）。
        """
        for field_name in ("RESUME_STORAGE_ROOT", "RESUME_TEMP_DIR"):
            value: Path = getattr(self, field_name)
            if not value.is_absolute():
                setattr(self, field_name, (BASE_DIR / value).resolve())
        return self

    def storage_adapter_config(self) -> StorageAdapterConfig:
        """构造底座存储适配器配置。

        返回:
        - StorageAdapterConfig: 适配器配置（local 协议用 ``host`` 作存储根目录）。
        """
        protocol = StorageProtocol(self.RESUME_STORAGE_PROTOCOL.strip().lower())
        if protocol == StorageProtocol.LOCAL:
            host: str | None = str(self.RESUME_STORAGE_ROOT)
        else:
            host = self.RESUME_STORAGE_HOST or None
        return StorageAdapterConfig(
            protocol=protocol,
            host=host,
            port=self.RESUME_STORAGE_PORT or DEFAULT_PORTS.get(protocol, 0),
            username=self.RESUME_STORAGE_USERNAME or None,
            password=self.RESUME_STORAGE_PASSWORD or None,
            bucket=self.RESUME_STORAGE_BUCKET or None,
            endpoint=self.RESUME_STORAGE_ENDPOINT or None,
            scheme=self.RESUME_STORAGE_SCHEME,
            region=self.RESUME_STORAGE_REGION or None,
            path_prefix=self.RESUME_STORAGE_PATH_PREFIX or None,
        )


@lru_cache(maxsize=1)
def get_coach_settings() -> CoachSettings:
    """返回 coach 模块配置单例。

    返回:
    - CoachSettings: 模块配置。
    """
    return CoachSettings(_env_file=ENV_DIR / f".env.{os.getenv('ENVIRONMENT', 'dev')}")  # pyright: ignore[reportCallIssue]


coach_settings = get_coach_settings()
