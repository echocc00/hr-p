"""语音转写（ASR）适配器协议。

**为什么可插拔**（用户决策④）：云端转写与本地 FunASR 的部署形态差别很大
（一个要密钥与网络、一个要权重与算力），但对上层是**同一件事** ——
「把一段音频变成文字」。本模块把这个差别关在一个协议后面：
业务层只调 ``transcribe(path)``，换后端只改配置（``ASR_PROVIDER``），不改业务代码。

**结果对象是「鸭子类型」友好**：约定只有三个属性 —— ``text`` / ``duration_seconds`` /
``speakers``。上层按属性读，不做 isinstance 判断 → 测试里换个小对象就能替换真适配器。
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass
class AsrResult:
    """转写结果。

    字段:
    - ``text``：转写全文；
    - ``duration_seconds``：音频时长（秒），端点没给时为 None；
    - ``speakers``：分说话人结果（``[{"speaker": "A", "text": "..."}]`` 这类），
      端点不支持时为空列表。
    """

    text: str
    duration_seconds: int | None = None
    speakers: list[dict[str, object]] = field(default_factory=list)


@runtime_checkable
class AsrAdapter(Protocol):
    """语音转写适配器协议。"""

    async def transcribe(self, path: Path) -> AsrResult:
        """把音频文件转写成文字。

        参数:
        - path (Path): 音频文件的本地路径。

        返回:
        - AsrResult: 转写结果。

        异常:
        - CustomException: 端点不可达 / 超时 / 返回错误 / 未配置时抛出。
        """
        ...
