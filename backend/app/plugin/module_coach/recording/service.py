"""聊天记录材料（录音 / 文字）的服务层 —— 语音链路的中枢。

**链路**：上传 → 转写（ASR）→ AI 抽取成**沟通草稿** → 顾问确认 → 落沟通记录。

**为什么 AI 不直接落沟通记录**（与档案同原则，用户决策② / N2）：
AI 抽错会污染沟通事实 —— 而沟通事实是后续诊断、推进、复盘的依据。
草稿先落在 ``coach_recording``，顾问在档案页看过、点「确认」才落沟通记录。

**失败不丢材料**：转写或抽取失败 → 状态记 3（失败）+ 原因，
录音本身**仍在库里**（顾问可**重新上传**同一段录音 —— 本模块**没有重试端点** ——
也可自己读原文补录沟通记录）。AI 挂了不该让顾问的通话记录「消失」。

⚠️ **边界**：「不丢材料」说的是 **AI 侧失败**（转写 / 抽取）；
**存储上传失败**发生在落行之前 → 整段素材不入库（顾问重传即可），不是这一条覆盖的。

**数据权限（G8）**：材料是**案件的下游数据**，可见性随案件走 ——
写操作前先过 ``ensure_case_visible`` 这道闸门，读操作走带案件维度条件的 CRUD。

**注入点**（测试用假实现替换，不真调云端）：
- ``build_asr_adapter``：ASR 适配器工厂；
- ``extract_communication_draft``：草稿抽取函数。
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger

from ..case.communication_schema import CommunicationOutSchema
from ..case.communication_service import CommunicationService, CoachCommunicationCRUD
from ..case.round_service import CoachCaseRoundCRUD
from ..case.scope import ensure_case_visible
from ..diagnosis.scope import build_case_scoped_condition
from ..setting import coach_settings
from ..upload import check_upload_size, ensure_size_within_limit
from .asr.factory import build_asr_adapter
from .crud import CoachRecordingCRUD
from .extract import extract_communication_draft
from .model import CoachRecordingModel
from .schema import (
    KIND_AUDIO,
    KIND_TEXT,
    STATUS_EXTRACTED,
    STATUS_FAILED,
    STATUS_TRANSCRIBED,
    CommunicationDraft,
    RecordingCreateSchema,
    RecordingOutSchema,
    RecordingUpdateSchema,
)
from .storage import build_remote_path, remove_temp_file, suffix_of, upload_local_file, write_recording_temp_file

# 允许的音频 MIME（mp3 / m4a / wav 为主，兼容 webm / ogg / flac）
ALLOWED_AUDIO_MIME: frozenset[str] = frozenset(
    {
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/vnd.wave",
        "audio/webm",
        "audio/ogg",
        "audio/flac",
    }
)

# 浏览器常把音频报成 octet-stream → 这类「无类型」的上传按后缀推断
_GENERIC_MIME: frozenset[str] = frozenset({"", "application/octet-stream", "binary/octet-stream"})

# 后缀 → MIME（用于无类型上传的推断）
_MIME_BY_SUFFIX: dict[str, str] = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
}

# 各音频格式的文件头（magic bytes）：客户端上报的 content_type 可以伪造，
# 文件头不会 —— 用来挡住「改名成 .wav 的任意文件」被存进存储适配器。
def _signature_matches(content: bytes, mime_type: str) -> bool:
    """校验文件头与声明的音频类型是否一致。

    参数:
    - content (bytes): 文件内容。
    - mime_type (str): 声明的 MIME 类型。

    返回:
    - bool: 文件头与类型一致（或该类型无需校验）时返回 True。
    """
    if mime_type in ("audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"):
        return content[:4] == b"RIFF" and content[8:12] == b"WAVE"
    if mime_type in ("audio/mpeg", "audio/mp3"):
        # ID3 标签，或裸帧同步头（11 个同步位）
        if content[:3] == b"ID3":
            return True
        return len(content) >= 2 and content[0] == 0xFF and content[1] & 0xE0 == 0xE0
    if mime_type in ("audio/mp4", "audio/m4a", "audio/x-m4a"):
        return len(content) >= 12 and content[4:8] == b"ftyp"
    if mime_type == "audio/webm":
        return content[:4] == b"\x1a\x45\xdf\xa3"
    if mime_type == "audio/ogg":
        return content[:4] == b"OggS"
    if mime_type == "audio/flac":
        return content[:4] == b"fLaC"
    return True


def resolve_audio_mime(content_type: str | None, file_name: str | None) -> str:
    """判定上传材料的 MIME（类型不可信时按后缀推断）。

    参数:
    - content_type (str | None): 客户端声明的 MIME。
    - file_name (str | None): 原始文件名（用于推断后缀）。

    返回:
    - str: 认定的 MIME。

    异常:
    - CustomException: 不是受支持的音频类型时抛出（400）。
    """
    declared = (content_type or "").strip().lower()
    if declared in ALLOWED_AUDIO_MIME:
        return declared
    if declared in _GENERIC_MIME:
        suffix = Path(file_name or "").suffix.lower()
        inferred = _MIME_BY_SUFFIX.get(suffix)
        if inferred:
            return inferred
    raise CustomException(msg=f"不支持的文件格式：{declared or '未知'}，仅支持 mp3/m4a/wav")


def _safe_error_text(exc: Exception) -> str:
    """把异常压成**可安全落库、可安全展示**的原因。

    **为什么要压**：``str(exc)`` 里可能带 URL（``httpx.InvalidURL`` 直接继承
    ``Exception``，不是 ``HTTPError`` → 不走 ``except HTTPError`` 那道闸），
    而 base_url 里若配了 ``https://user:pass@host/v1``，**凭据会落库并出现在
    顾问屏幕上**。

    规则：
    - ``CustomException`` → 用自己的文案（**本模块写的，不含 URL**）；
    - 其它异常 → **只留异常类型名**，细节进服务端日志。

    参数:
    - exc (Exception): 捕获到的异常。

    返回:
    - str: 可落库的原因（≤500 字符）。
    """
    if isinstance(exc, CustomException):
        return str(exc)[:500]
    return f"{type(exc).__name__}（详情见服务端日志）"


def _parse_draft(extracted_json: str | None) -> CommunicationDraft | None:
    """把存档里的抽取结果解析成沟通草稿。

    **坏 JSON 不抛错** —— 返回 None，让调用方给「暂无可确认的草稿」这条可读提示
    （存档坏了不该让顾问看到一个 500）。

    参数:
    - extracted_json (str | None): ``extracted_json`` 列的原文。

    返回:
    - CommunicationDraft | None: 草稿；为空或解析失败时返回 None。
    """
    if not extracted_json:
        return None
    try:
        return CommunicationDraft.model_validate_json(extracted_json)
    except ValidationError:
        return None


class RecordingService:
    """聊天记录材料服务层 —— 对外唯一入口。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        """初始化服务层。

        参数:
        - auth (AuthSchema): 认证信息模型。
        - db (AsyncSession): 数据库会话（事务边界在 HTTP 层，CRUD 只 flush 不 commit）。
        """
        self.auth = auth
        self.db = db

    # ============================================================
    # 可见性入口（G8）
    # ============================================================

    async def scoped_crud(self) -> CoachRecordingCRUD:
        """构造带可见性条件的材料 CRUD（案件维度）。

        返回:
        - CoachRecordingCRUD: 已带可见性条件的材料 CRUD。
        """
        condition = await build_case_scoped_condition(CoachRecordingModel, self.auth, self.db)
        return CoachRecordingCRUD(self.auth, self.db, scope_condition=condition)

    # ============================================================
    # 写
    # ============================================================

    async def upload(
        self,
        case_id: int,
        round_id: int | None = None,
        file: UploadFile | None = None,
        text: str | None = None,
    ) -> RecordingOutSchema:
        """上传聊天记录材料（录音或文字）→ 转写 → 抽取草稿。

        **返回的是草稿，不是沟通记录**：顾问确认后才落沟通记录。

        **失败不丢材料**：转写或抽取失败 → 状态记「失败」+ 原因，
        材料仍在库里（顾问可重试，也可自己读原文补录）。

        参数:
        - case_id (int): 所属案件 ID。
        - round_id (int | None): 归属轮次 ID（可空 —— 未归轮的先记着）。
        - file (UploadFile | None): 上传的录音文件（mp3/m4a/wav）。
        - text (str | None): 文字沟通内容（与录音二选一）。

        返回:
        - RecordingOutSchema: 材料响应（含转写文本与抽取草稿）。

        异常:
        - CustomException: 案件不存在/无权访问、轮次与案件不匹配、
          文件格式不支持、文件为空或超限时抛出（4xx）。
        """
        # ① 案件必须存在且在当前用户可见范围内（数据权限）
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法在该案件下上传聊天记录材料",
        )
        # ② 轮次必须属于该案件（不匹配 = 数据串味，直接拒）
        if round_id is not None:
            await self._ensure_round_in_case(round_id=round_id, case_id=case_id)

        body_text: str = (text or "").strip()
        if file is None and not body_text:
            raise CustomException(msg="上传失败，录音文件与文字内容至少提供一项")
        if file is not None and body_text:
            # 二选一，别让其中一份被静默丢弃（前端不会同时传，但 API 是公开的）
            raise CustomException(msg="上传失败，录音文件与文字内容只能提供其中一项")

        # ③ 落库前的材料准备
        if file is not None:
            mime_type = resolve_audio_mime(file.content_type, file.filename)
            max_size: int = coach_settings.RECORDING_MAX_SIZE
            check_upload_size(file, max_size=max_size)
            content: bytes = await file.read()
            await file.close()
            if not content:
                raise CustomException(msg="上传失败，文件为空")
            if not _signature_matches(content, mime_type):
                raise CustomException(msg=f"文件内容与声明的类型不符（{mime_type}），请确认文件后再上传")
            ensure_size_within_limit(len(content), max_size=max_size)
            kind = KIND_AUDIO
            file_name: str = file.filename or "recording"
            file_size: int = len(content)
        else:
            mime_type = None
            content = b""
            kind = KIND_TEXT
            file_name = "文字沟通"
            file_size = len(body_text.encode("utf-8"))

        # ④ 语音：落存储适配器 + 转写（文字：直接用原文当转写）
        transcript: str | None = None
        duration_seconds: int | None = None
        speakers: list[dict[str, object]] = []
        asr_error: str | None = None
        storage_path: str = ""

        if kind == KIND_AUDIO:
            tmp_path = await write_recording_temp_file(content, suffix=suffix_of(file_name))
            try:
                storage_path = await upload_local_file(tmp_path, build_remote_path(case_id, file_name))
                transcript, duration_seconds, speakers, asr_error = await self._transcribe(tmp_path)
            finally:
                await remove_temp_file(tmp_path)
        else:
            transcript = body_text

        # ⑤ 落库（先落库再抽草稿 —— 抽取失败时材料仍在）
        status = STATUS_FAILED if asr_error else STATUS_TRANSCRIBED
        obj = await CoachRecordingCRUD(self.auth, self.db).create(
            data=RecordingCreateSchema(
                case_id=case_id,
                round_id=round_id,
                kind=kind,
                file_name=file_name,
                storage_path=storage_path,
                file_size=file_size,
                mime_type=mime_type,
                duration_seconds=duration_seconds,
                transcript=transcript,
                speakers_json=json.dumps(speakers, ensure_ascii=False) if speakers else None,
                status=status,
                error=asr_error,
            )
        )

        # ⑥ 转写失败 → 就停在这儿（材料已落库，可重试）
        if asr_error or not transcript:
            reason = asr_error or "转写结果为空"
            await self._update(obj.id, status=STATUS_FAILED, error=reason)
            return await self.detail(obj.id)

        # ⑦ 抽取草稿（失败不丢材料 —— 只改状态与原因）
        try:
            draft = CommunicationDraft.model_validate(await extract_communication_draft(transcript))
        except Exception as exc:  # noqa: BLE001 - 抽取失败要落成可读原因，而不是 500
            logger.warning(f"沟通草稿抽取失败（recording_id={obj.id}）：{type(exc).__name__}")
            await self._update(obj.id, status=STATUS_FAILED, error=_safe_error_text(exc))
            return await self.detail(obj.id)

        await self._update(obj.id, status=STATUS_EXTRACTED, extracted_json=draft.model_dump_json())
        return await self.detail(obj.id)

    async def confirm(
        self,
        recording_id: int,
        case_id: int,
        round_id: int | None = None,
    ) -> CommunicationOutSchema:
        """确认草稿 → 落沟通记录（``kind=1`` AI 产出）。

        **幂等**：同一份材料重复确认**不会**落两条沟通记录 —— 第二次直接返回
        第一次落下的那条（顾问手滑点两次是常态）。

        **并发下也幂等**：先给材料行加 ``SELECT ... FOR UPDATE`` 行锁
        （与 ``case/round_service.py`` 取轮次序号时锁案件行**同款**），
        把「读已确认标记 → 落沟通记录 → 写标记」串行化 ——
        否则两个并发确认（两个标签页 / 超时重试）都可能读到「未确认」→
        各落一条沟通记录（正是这条设计要防的「事实数据被重复写入」）。

        ⚠️ **顺序不能反**：**先读后锁 = 锁形同虚设** —— 第二个请求会在锁外读到
        「未确认」，等拿到锁后仍沿用旧值 → 再落一条。故拿锁后**必须在锁内重读**。

        参数:
        - recording_id (int): 材料 ID。
        - case_id (int): 档案（案件）ID。
        - round_id (int | None): 归属轮次 ID（可空）。

        返回:
        - CommunicationOutSchema: 落下的沟通记录。

        异常:
        - CustomException: 材料不存在或无权查看、材料与案件不匹配、
          还没有可确认的草稿时抛出（4xx）。
        """
        recording = await self.detail(recording_id)
        if recording.case_id != case_id:
            raise CustomException(msg="材料与案件不匹配")

        # **锁 + 锁内重读**（顺序不能反：先读后锁 = 锁形同虚设）
        #   两个并发确认都读到「未确认」→ 第一个拿到锁落库并提交 → 第二个拿到锁后
        #   若沿用锁外读到的旧值，仍会再落一条（正是本设计要防的重复写入）。
        #   故：拿锁后**重新读一遍**，以锁内看到的行（已含第一个请求的写入）为准。
        #
        # **只取需要的列**：ORM 实体带 `created_by` / `updated_by` 关系，
        # 在异步上下文里访问会触发懒加载 → `MissingGreenlet`（实测踩过）。
        locked = (
            await self.db.execute(
                select(
                    CoachRecordingModel.status,
                    CoachRecordingModel.error,
                    CoachRecordingModel.extracted_json,
                    CoachRecordingModel.confirmed_communication_id,
                    CoachRecordingModel.round_id,
                    CoachRecordingModel.is_deleted,
                )
                .where(CoachRecordingModel.id == recording_id)
                .with_for_update()
            )
        ).one_or_none()
        if locked is None or locked.is_deleted:
            raise CustomException(msg="该聊天记录材料不存在或无权查看")

        # 幂等：已确认过 → 返回既有沟通记录
        if locked.confirmed_communication_id:
            existing = await CoachCommunicationCRUD(self.auth, self.db).get(id=locked.confirmed_communication_id)
            if existing:
                return CommunicationOutSchema.model_validate(existing)

        draft = _parse_draft(locked.extracted_json)
        if locked.status != STATUS_EXTRACTED or draft is None:
            reason = locked.error or "还没有可确认的抽取结果"
            raise CustomException(msg=f"该材料暂无可确认的草稿：{reason}")

        communication = await CommunicationService(self.auth, self.db).create(
            case_id=case_id,
            round_id=round_id if round_id is not None else locked.round_id,
            kind=1,
            goal=draft.goal,
            discussed=draft.discussed,
            concerns=draft.concerns,
            outcome=draft.outcome,
            next_action=draft.next_action,
        )
        await self._update(recording_id, confirmed_communication_id=communication.id)
        return CommunicationOutSchema.model_validate(communication)

    async def _update(self, recording_id: int, **data: object) -> None:
        """把处理结果写回材料行。

        参数:
        - recording_id (int): 材料 ID。
        - **data (object): 要更新的字段。

        返回:
        - None。
        """
        await CoachRecordingCRUD(self.auth, self.db).update(id=recording_id, data=RecordingUpdateSchema(**data))

    async def _transcribe(
        self,
        path: Path,
    ) -> tuple[str | None, int | None, list[dict[str, object]], str | None]:
        """转写音频（失败不抛错，落成可读原因）。

        参数:
        - path (Path): 音频临时文件路径。

        返回:
        - tuple[str | None, int | None, list[dict[str, object]], str | None]:
          （转写文本, 时长, 分说话人, 失败原因）；成功时失败原因为 None。
        """
        try:
            adapter = build_asr_adapter()
            result = await adapter.transcribe(path)
        except Exception as exc:  # noqa: BLE001 - ASR 失败要落成可读原因，而不是 500
            logger.warning(f"语音转写失败（{path.name}）：{type(exc).__name__}")
            return None, None, [], _safe_error_text(exc)
        text = str(getattr(result, "text", "") or "")
        duration = getattr(result, "duration_seconds", None)
        speakers = list(getattr(result, "speakers", []) or [])
        return text, duration, speakers, None

    async def _ensure_round_in_case(self, round_id: int, case_id: int) -> None:
        """校验轮次存在、可见，且属于该案件。

        参数:
        - round_id (int): 轮次 ID。
        - case_id (int): 案件 ID。

        异常:
        - CustomException: 轮次不存在 / 无权查看，或轮次与案件不匹配时抛出（4xx）。
        """
        round_row = await CoachCaseRoundCRUD(self.auth, self.db).get(id=round_id)
        if not round_row:
            raise CustomException(msg="该沟通轮次不存在或无权操作")
        if round_row.case_id != case_id:
            raise CustomException(msg="沟通轮次与案件不匹配")

    # ============================================================
    # 读
    # ============================================================

    async def detail(self, id: int) -> RecordingOutSchema:
        """获取材料详情。

        参数:
        - id (int): 材料 ID。

        返回:
        - RecordingOutSchema: 材料响应模型。

        异常:
        - CustomException: 材料不存在或当前用户无权查看时抛出（4xx）。
        """
        obj = await (await self.scoped_crud()).get(id=id)
        if not obj:
            raise CustomException(msg="该聊天记录材料不存在或无权查看")
        return RecordingOutSchema.model_validate(obj)

    async def list_by_case(self, case_id: int) -> list[RecordingOutSchema]:
        """列出某个案件的聊天记录材料（按写入顺序）。

        参数:
        - case_id (int): 案件 ID。

        返回:
        - list[RecordingOutSchema]: 材料列表。

        异常:
        - CustomException: 案件不存在或无权查看时抛出（4xx）。
        """
        await ensure_case_visible(
            case_id=case_id,
            auth=self.auth,
            db=self.db,
            action="无法查看该案件的聊天记录材料",
        )
        objs = await (await self.scoped_crud()).get_list(
            search={"case_id": case_id},
            order_by=[{"id": "asc"}],
        )
        return [RecordingOutSchema.model_validate(obj) for obj in objs]
