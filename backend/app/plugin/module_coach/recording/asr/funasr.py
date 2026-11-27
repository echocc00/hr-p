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
        - AsrResult: 转写结果（时长从时间戳推算；分说话人仅在模型给了句子信息时才有）。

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
        duration_seconds: int | None = None
        speakers: list[dict[str, object]] = []
        if isinstance(result, list) and result and isinstance(result[0], dict):
            first = result[0]
            text = str(first.get("text") or "")
            duration_seconds = _duration_from_timestamps(first.get("timestamp"))
            speakers = _speakers_from_sentence_info(first.get("sentence_info"))
        return AsrResult(text=text, duration_seconds=duration_seconds, speakers=speakers)


def _duration_from_timestamps(timestamps: object) -> int | None:
    """从 FunASR 的时间戳数组推算时长（秒）。

    FunASR 的 ``timestamp`` 形如 ``[[0, 1200], [1300, 2500], ...]``（毫秒）。

    参数:
    - timestamps (object): 时间戳数组。

    返回:
    - int | None: 时长（秒）；取不到时返回 None。
    """
    if not isinstance(timestamps, list) or not timestamps:
        return None
    starts: list[int] = []
    ends: list[int] = []
    for item in timestamps:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            try:
                starts.append(int(item[0]))
                ends.append(int(item[1]))
            except (TypeError, ValueError):
                continue
    if not starts or not ends:
        return None
    return max(0, (max(ends) - min(starts)) // 1000)


def _speakers_from_sentence_info(sentence_info: object) -> list[dict[str, object]]:
    """从 FunASR 的句子信息里取分说话人结果。

    **没有句子信息就没有分说话人** —— 不编（规范 §P3.3 的 ``speakers_json`` 允许为空）。

    参数:
    - sentence_info (object): 句子信息数组。

    返回:
    - list[dict[str, object]]: 分说话人结果；取不到时返回空列表。
    """
    if not isinstance(sentence_info, list):
        return []
    speakers: list[dict[str, object]] = []
    for item in sentence_info:
        if not isinstance(item, dict):
            continue
        entry: dict[str, object] = {"text": str(item.get("text") or "")}
        if item.get("speaker") is not None:
            entry["speaker"] = item.get("speaker")
        if item.get("start") is not None:
            entry["start"] = item.get("start")
        if item.get("end") is not None:
            entry["end"] = item.get("end")
        speakers.append(entry)
    return speakers
