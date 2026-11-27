"""本地 FunASR 转写 —— 可选后端（``ASR_PROVIDER=funasr``）。

**为什么保留这个口子**（用户决策④）：本地转写不外传候选人语音（合规上更稳），
中文标点与分说话人一体；但它要 ``torch`` + 权重（~2GB+），
**权重商用许可待核**（见 ``docs/wheel-first-方案-20261125.md`` 风险表）。

所以它**不是默认**：默认走云端（零新增依赖、部署轻）。本地机器没装 funasr 时
用这个后端会得到一条**说人话**的错误，而不是 ImportError 堆栈。

**依赖是懒加载的**：模块导入不碰 torch —— 否则「装了 funasr 就得拖着一堆 torch
在每个 worker 里」；只有真的选了本地后端才 import。
"""

import asyncio
from pathlib import Path

from app.common.enums import RET
from app.core.exceptions import CustomException
from app.core.logger import logger

from .base import AsrResult


class FunAsrAdapter:
    """本地 FunASR 转写适配器。"""

    def __init__(self, model_name: str, device: str = "cpu") -> None:
        """初始化本地转写适配器。

        参数:
        - model_name (str): FunASR 模型名。
        - device (str): 推理设备（``cpu`` / ``cuda:0``）。
        """
        self.model_name = model_name
        self.device = device
        self._model: object | None = None

    def _load_model(self) -> object:
        """加载 FunASR 模型（进程内只加载一次）。

        返回:
        - object: FunASR 的 ``AutoModel`` 实例。

        异常:
        - CustomException: 未安装 funasr / torch 时抛出（500，给出可读原因）。
        """
        if self._model is not None:
            return self._model
        try:
            from funasr import AutoModel  # noqa: PLC0415 - 懒加载：选了本地后端才 import
        except ImportError as exc:
            raise CustomException(
                msg="未安装本地语音转写依赖（funasr / torch），请改用云端后端（ASR_PROVIDER=cloud）",
                code=RET.SERVERERR.code,
            ) from exc
        logger.info(f"正在加载本地 FunASR 模型：{self.model_name}（device={self.device}）")
        self._model = AutoModel(model=self.model_name, device=self.device, disable_update=True)
        return self._model

    async def transcribe(self, path: Path) -> AsrResult:
        """把音频文件转写成文字。

        **推理是同步的** → 放线程里跑，不堵事件循环。

        参数:
        - path (Path): 音频文件的本地路径。

        返回:
        - AsrResult: 转写结果。

        异常:
        - CustomException: 依赖缺失（500）或本地推理失败（502）时抛出。
        """
        try:
            model = await asyncio.to_thread(self._load_model)
            result = await asyncio.to_thread(model.generate, input=str(path))
        except CustomException:
            raise
        except Exception as exc:  # noqa: BLE001 - 本地推理失败要落成可读原因
            raise CustomException(msg=f"本地语音转写失败：{type(exc).__name__}", code=RET.BAD_GATEWAY.code) from exc

        text = ""
        if isinstance(result, list) and result and isinstance(result[0], dict):
            text = str(result[0].get("text") or "")
        return AsrResult(text=text)
