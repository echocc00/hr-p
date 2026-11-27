"""可插拔的语音转写（ASR）适配器。

- ``base.py``：协议与结果对象；
- ``cloud.py``：云端 OpenAI 兼容转写（**默认**）；
- ``funasr.py``：本地 FunASR（可选，需 torch + 权重）；
- ``factory.py``：按 ``ASR_PROVIDER`` 选后端。
"""
