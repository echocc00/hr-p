"""按配置选 ASR 后端（适配器工厂）。

**为什么是工厂**：上层只认 ``AsrAdapter`` 协议，换后端（云端 ↔ 本地）只改
``ASR_PROVIDER`` 配置项，不改业务代码 —— 这就是「可插拔」的落点。

**不认识的后端不静默兜底**：配置写错时直接报错（而不是悄悄用云端）——
「以为在本地跑、实际把候选人语音发上了云」是必须避免的事。
"""

from app.common.enums import RET
from app.core.exceptions import CustomException

from ...setting import coach_settings
from .base import AsrAdapter
from .cloud import build_cloud_adapter
from .funasr import FunAsrAdapter

# 支持的后端名
PROVIDER_CLOUD = "cloud"
PROVIDER_FUNASR = "funasr"
SUPPORTED_PROVIDERS: tuple[str, ...] = (PROVIDER_CLOUD, PROVIDER_FUNASR)


def build_asr_adapter() -> AsrAdapter:
    """按配置构造 ASR 适配器。

    返回:
    - AsrAdapter: 适配器实例。

    异常:
    - CustomException: ``ASR_PROVIDER`` 不在支持列表里时抛出（500）——
      **不静默退回云端**（配置写错时必须让部署者看见）。
    """
    provider = (coach_settings.ASR_PROVIDER or PROVIDER_CLOUD).strip().lower()
    if provider == PROVIDER_CLOUD:
        return build_cloud_adapter()
    if provider == PROVIDER_FUNASR:
        return FunAsrAdapter(
            model_name=coach_settings.ASR_FUNASR_MODEL,
            device=coach_settings.ASR_FUNASR_DEVICE,
        )
    raise CustomException(
        msg=f"未知的语音转写后端（支持：{'、'.join(SUPPORTED_PROVIDERS)}）",
        code=RET.SERVERERR.code,
    )
