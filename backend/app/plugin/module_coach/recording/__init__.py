"""聊天记录材料（录音 / 文字）子模块。

**职责**：语音/文字材料入库 + 转写 + 抽取草稿。
**不负责**：直接写沟通记录 —— 草稿要顾问确认后才落（见 ``case/communication_service.py``）。

分层：
- ``model.py`` / ``schema.py`` / ``crud.py``：数据层与出入参；
- ``asr/``：可插拔的语音转写适配器（默认云端 OpenAI 兼容，本地 FunASR 可切）；
- ``extract.py``：对话文本 → 沟通草稿（LLM 结构化抽取）；
- ``service.py``：链路编排 + 数据权限；
- ``controller.py``：HTTP 端点。
"""
