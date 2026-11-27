"""辅导工作台（coach）模块配置。

配置全外置（G3）：与底座 ``app.config.setting.Settings`` 同源同文件
（``backend/env/.env.{ENVIRONMENT}``），只是不改动底座 setting.py（底座零改动原则），
模块自有配置单独成类，避免散落的 ``os.environ.get``。

路径约定：
- G1 不写死宿主机绝对路径 —— 相对路径一律按 ``BASE_DIR`` 解析；
- G2 容器内即 POSIX 风格（``BASE_DIR=/app`` → ``/app/static/upload/...``）；
- G6 文件存储走存储适配器，根目录与远端前缀都是配置项，业务代码不感知具体协议。

**例外：``RUBRIC_DIR``（方法论资产目录）与 ``SKILLS_DIR``（技能包编译产物目录）
按「仓库根」而不是 ``BASE_DIR`` 解析** ——
底座 ``BASE_DIR`` 指向 ``backend/``，而方法论资产在**仓库根**的 ``rubric/``、
编译产物在**仓库根**的 ``skills/``（都比 BASE_DIR 高一层，且两者同级）。
解析顺序见 :func:`resolve_repo_asset_dir`。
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

# 方法论技能包编译产物的默认目录名（相对仓库根，与 rubric/ 同级）
SKILLS_DIR_NAME: str = "skills"


def resolve_repo_asset_dir(raw: str | Path | None, default_name: str) -> Path:
    """解析「仓库根相对」的资产目录（三分支顺序，裁决 A）。

    顺序：
    ① env 给的是**绝对路径** → 原样使用（容器内 ``/app/rubric``，只读卷挂载点）；
    ② env 给的是**相对路径** → 按**仓库根**（``BASE_DIR.parent``）解析；
    ③ 未配置（空值）→ 兜底 ``<仓库根>/<default_name>``。

    相对路径**不能**按 ``BASE_DIR`` 解析：``BASE_DIR`` 指向 ``backend/``，
    而方法论资产在仓库根，本地直跑时会把路径指偏一层（``backend/rubric`` 不存在）。

    参数:
    - raw (str | Path | None): 配置里的原始值（通常是环境变量）。
    - default_name (str): 未配置时的兜底目录名（相对仓库根）。

    返回:
    - Path: 解析后的绝对路径（绝对路径分支保持调用方给定的原值）。
    """
    text: str = str(raw).strip() if raw is not None else ""
    if not text or text == ".":
        # ③ 兜底分支
        return (REPO_ROOT / default_name).resolve()
    candidate = Path(text)
    if candidate.is_absolute():
        # ① 绝对路径分支
        return candidate
    # ② 相对路径分支：按仓库根解析
    return (REPO_ROOT / candidate).resolve()


def resolve_rubric_dir(raw: str | Path | None) -> Path:
    """解析方法论资产根目录（裁决 A 的三分支顺序）。

    参数:
    - raw (str | Path | None): 配置里的原始值（通常是 ``RUBRIC_DIR`` 环境变量）。

    返回:
    - Path: 解析后的绝对路径（绝对路径分支保持调用方给定的原值）。
    """
    return resolve_repo_asset_dir(raw, RUBRIC_DIR_NAME)


def resolve_skills_dir(raw: str | Path | None) -> Path:
    """解析技能包编译产物根目录（与 ``RUBRIC_DIR`` 同规则：按仓库根）。

    参数:
    - raw (str | Path | None): 配置里的原始值（通常是 ``SKILLS_DIR`` 环境变量）。

    返回:
    - Path: 解析后的绝对路径（绝对路径分支保持调用方给定的原值）。
    """
    return resolve_repo_asset_dir(raw, SKILLS_DIR_NAME)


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
    RECORDING_TEMP_DIR: Path = Path("static/upload/tmp")

    # ================= 限制 =================
    RESUME_MAX_SIZE: int = 20 * 1024 * 1024  # 单个简历文件上限（20MB）
    RECORDING_MAX_SIZE: int = 50 * 1024 * 1024  # 单个聊天录音上限（50MB —— 通话录音比文档长）

    # ================= 聊天录音存储（G6：与简历同一套适配器，只是远端前缀不同） =================
    RECORDING_STORAGE_PATH_PREFIX: str = "recordings"  # 远端路径前缀（相对存储真根）

    # ================= ASR 语音转写（配置全外置，G3） =================
    # 后端选谁：cloud（OpenAI 兼容云端转写接口，默认）/ funasr（本地，可切）。
    # **代码不写死端点与模型名** —— 换服务商只改配置。
    ASR_PROVIDER: str = "cloud"
    # OpenAI 兼容转写端点前缀；留空则退回底座 settings.OPENAI_BASE_URL（同 LLM 的选择顺序）。
    ASR_BASE_URL: str = ""
    # 转写模型名；留空则退回底座 settings.OPENAI_MODEL。
    ASR_MODEL: str = ""
    # 转写接口密钥；留空则退回底座 settings.OPENAI_API_KEY（不重复声明同一份配置）。
    ASR_API_KEY: str = ""
    # 转写超时（秒）—— 录音比文本大，给得比 LLM 宽。
    ASR_TIMEOUT: float = 300.0
    # 识别语种提示（zh / en / 空 = 自动）。
    ASR_LANGUAGE: str = "zh"
    # 响应形态：**只有 verbose_json 才有 duration（时长）与 segments（分说话人）** ——
    # 默认形态只回 text → 时长与分说话人两列会永远是空。
    # 留空 = 不带该参数（走端点默认形态）；填 verbose_json 而网关不支持时，
    # 适配器会**退回默认形态再试一次**并记日志（不假装有分说话人）。
    ASR_RESPONSE_FORMAT: str = "verbose_json"
    # 本地 FunASR 后端的模型名与设备（仅 ASR_PROVIDER=funasr 时生效）。
    ASR_FUNASR_MODEL: str = "paraformer-zh"
    ASR_FUNASR_DEVICE: str = "cpu"

    # ================= 方法论资产目录 =================
    # 绝对路径 → 原样使用（容器内 /app/rubric）；相对路径 → 按**仓库根**解析；
    # 留空 → 兜底 <仓库根>/rubric。解析逻辑见 resolve_rubric_dir。
    RUBRIC_DIR: Path = Path(RUBRIC_DIR_NAME)

    # ================= 技能包编译产物目录 =================
    # 与 RUBRIC_DIR **同规则**（G3：编译目录外置，不在代码里拼 REPO_ROOT/"skills"）：
    # 绝对路径原样用；相对路径按仓库根解析；留空兜底 <仓库根>/skills。
    SKILLS_DIR: Path = Path(SKILLS_DIR_NAME)

    # ================= 方法论装载预算与两段式（G3：全外置） =================
    # 单次装载的方法论 token 预算（超预算**抛错**，绝不静默截断）。
    LLM_CONTEXT_BUDGET: int = 8000
    # 两段式开关：**默认关** —— 两段式多一次模型调用，默认开着会让成本翻倍。
    LLM_TWO_STAGE_ENABLED: bool = False
    # 维度数**超过**它才考虑两段式。默认 2：resume 场景恰好 3 个维度（会真正进两段式），
    # call 场景维度更少（保持单段）。⚠️ 不能取 3 —— 那会让两段式永远触发不了。
    LLM_TWO_STAGE_MIN_DIMENSIONS: int = 2
    # token 计数用的编码名（tiktoken 编码表）。
    LLM_TOKENIZER_ENCODING: str = "cl100k_base"
    # 编码表缓存目录：**随包走**（容器内无需额外挂载），由 ``Path(__file__)`` 推导（G1/G2）。
    # 仓库里已 vendored 一份编码表 → 计数完全离线，不受网络抖动影响。
    LLM_TOKENIZER_CACHE_DIR: Path = Path(__file__).parent / "rubric" / "_tokenizer_cache"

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

        简历与录音相关的相对路径按 ``BASE_DIR`` 解析（容器内 BASE_DIR=/app）；
        ``RUBRIC_DIR`` 与 ``SKILLS_DIR`` 按**仓库根**解析（方法论资产与技能包产物都比 BASE_DIR 高一层）；
        ``LLM_TOKENIZER_CACHE_DIR`` 是**包内**相对路径（编码表随包走），按本文件所在目录解析。

        参数:
        - 无（校验器入参为模型自身）。

        返回:
        - CoachSettings: 自身（pydantic after-validator 约定）。
        """
        for field_name in ("RESUME_STORAGE_ROOT", "RESUME_TEMP_DIR", "RECORDING_TEMP_DIR"):
            value: Path = getattr(self, field_name)
            if not value.is_absolute():
                setattr(self, field_name, (BASE_DIR / value).resolve())
        self.RUBRIC_DIR = resolve_rubric_dir(self.RUBRIC_DIR)
        self.SKILLS_DIR = resolve_skills_dir(self.SKILLS_DIR)
        if not self.LLM_TOKENIZER_CACHE_DIR.is_absolute():
            # 编码表随包走：相对路径按「本文件所在目录」（模块包目录）解析，不按 BASE_DIR/仓库根
            self.LLM_TOKENIZER_CACHE_DIR = (Path(__file__).parent / self.LLM_TOKENIZER_CACHE_DIR).resolve()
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
