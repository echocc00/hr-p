"""辅导工作台（coach）模块配置。

配置全外置（G3）：与底座 ``app.config.setting.Settings`` 同源同文件
（``backend/env/.env.{ENVIRONMENT}``），只是不改动底座 setting.py（底座零改动原则），
模块自有配置单独成类，避免散落的 ``os.environ.get``。

路径约定：
- G1 不写死宿主机绝对路径 —— 相对路径一律按 ``BASE_DIR`` 解析；
- G2 容器内即 POSIX 风格（``BASE_DIR=/app`` → ``/app/static/upload/...``）；
- G6 文件存储走存储适配器，根目录与远端前缀都是配置项，业务代码不感知具体协议。

**例外：``RUBRIC_DIR``（方法论资产目录）按「仓库根」而不是 ``BASE_DIR`` 解析** ——
底座 ``BASE_DIR`` 指向 ``backend/``，而方法论资产在**仓库根**的 ``rubric/``（比 BASE_DIR 高一层）。
解析顺序见 :func:`resolve_rubric_dir`。
"""

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config.path_conf import BASE_DIR, ENV_DIR
from app.modules.task.storage.core.base import DEFAULT_PORTS, StorageAdapterConfig, StorageProtocol

# 仓库根目录：底座 BASE_DIR 指向 backend/，方法论资产在仓库根的 rubric/（比 BASE_DIR 高一层）。
REPO_ROOT: Path = BASE_DIR.parent

# 方法论资产的默认目录名（相对仓库根）
RUBRIC_DIR_NAME: str = "rubric"


def resolve_rubric_dir(raw: str | Path | None) -> Path:
    """解析方法论资产根目录（裁决 A 的三分支顺序）。

    顺序：
    ① env 给的是**绝对路径** → 原样使用（容器内 ``/app/rubric``，只读卷挂载点）；
    ② env 给的是**相对路径** → 按**仓库根**（``BASE_DIR.parent``）解析；
    ③ 未配置（空值）→ 兜底 ``<仓库根>/rubric``。

    相对路径**不能**按 ``BASE_DIR`` 解析：``BASE_DIR`` 指向 ``backend/``，
    而方法论资产在仓库根，本地直跑时会把路径指偏一层（``backend/rubric`` 不存在）。

    参数:
    - raw (str | Path | None): 配置里的原始值（通常是 ``RUBRIC_DIR`` 环境变量）。

    返回:
    - Path: 解析后的绝对路径（绝对路径分支保持调用方给定的原值）。
    """
    text: str = str(raw).strip() if raw is not None else ""
    if not text or text == ".":
        # ③ 兜底分支
        return (REPO_ROOT / RUBRIC_DIR_NAME).resolve()
    candidate = Path(text)
    if candidate.is_absolute():
        # ① 绝对路径分支
        return candidate
    # ② 相对路径分支：按仓库根解析
    return (REPO_ROOT / candidate).resolve()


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

    # ================= 方法论资产目录 =================
    # 绝对路径 → 原样使用（容器内 /app/rubric）；相对路径 → 按**仓库根**解析；
    # 留空 → 兜底 <仓库根>/rubric。解析逻辑见 resolve_rubric_dir。
    RUBRIC_DIR: Path = Path(RUBRIC_DIR_NAME)

    # ================= LLM 网关（配置全外置，G3） =================
    # LiteLLM 网关地址（OpenAI 兼容协议）；**留空则退回底座 settings.OPENAI_BASE_URL**
    # （端点选择顺序见 llm/client.py，裁决 C）。
    LITELLM_BASE_URL: str = ""
    # 档位 → 模型名的映射（裁决 B）：代码只认「档位」，不写死云端模型名。
    LLM_MODEL: str = ""  # default 档（诊断类）
    LLM_MODEL_FAST: str = ""  # fast 档（抽取类，省成本）
    # 结构化输出校验失败时的最大尝试次数（含首次）；超时单位为秒。
    # 约束在**启动期**生效：病态值（0 / 负数 / 非数字）直接拒绝启动，
    # 不允许「配置值与运行期实际行为不一致且无告警」（修复轮 1 / Minor-1）。
    LLM_MAX_ATTEMPTS: int = Field(default=2, ge=1)
    LLM_TIMEOUT: float = Field(default=60.0, gt=0)
    # 注：密钥**不在这里声明** —— 统一读底座 settings.OPENAI_API_KEY
    # （同一份配置不声明两遍，避免配置双轨）。

    @model_validator(mode="after")
    def _resolve_paths(self) -> "CoachSettings":
        """把相对路径解析为绝对路径。

        简历相关的相对路径按 ``BASE_DIR`` 解析（容器内 BASE_DIR=/app）；
        ``RUBRIC_DIR`` 按**仓库根**解析（方法论资产比 BASE_DIR 高一层）。

        参数:
        - 无（校验器入参为模型自身）。

        返回:
        - CoachSettings: 自身（pydantic after-validator 约定）。
        """
        for field_name in ("RESUME_STORAGE_ROOT", "RESUME_TEMP_DIR"):
            value: Path = getattr(self, field_name)
            if not value.is_absolute():
                setattr(self, field_name, (BASE_DIR / value).resolve())
        self.RUBRIC_DIR = resolve_rubric_dir(self.RUBRIC_DIR)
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
