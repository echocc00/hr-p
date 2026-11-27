from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.utils.common_util import search_to_dict

from ..case.crud import CoachCaseCRUD
from ..case.service import CaseService
from ..setting import coach_settings
from .crud import CoachResumeCRUD
from .model import CoachResumeModel
from .parser import ALLOWED_MIME, MIME_DOC, MIME_DOCX, MIME_PDF, extract_text
from .schema import (
    STRUCTURE_STATUS_EXTRACTED,
    STRUCTURE_STATUS_FAILED,
    STRUCTURE_STATUS_NOT_EXTRACTED,
    ResumeCreateSchema,
    ResumeOutSchema,
    ResumeQueryParam,
    ResumeUpdateSchema,
)
from .scope import build_resume_scope_condition
from .storage import build_remote_path, remove_temp_file, suffix_of, upload_local_file, write_temp_file
from .structure import extract_resume_structure

# 各格式的文件头（magic bytes）：客户端上报的 content_type 可以伪造，
# 文件头不会 —— 用来挡住「改名成 .pdf 的任意文件」被存进存储适配器。
FILE_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    MIME_PDF: (b"%PDF",),
    MIME_DOCX: (b"PK",),  # DOCX 是 ZIP 容器
    MIME_DOC: (b"\xd0\xcf\x11\xe0",),  # 旧版 DOC 是 OLE 复合文档
}


def _size_error(max_size: int) -> str:
    """生成大小超限的报错文案。

    参数:
    - max_size (int): 上限字节数。

    返回:
    - str: 报错文案（如「上传失败，文件超过 20MB 限制」）。
    """
    if max_size >= 1024 * 1024:
        limit = f"{max_size / (1024 * 1024):g}MB"
    else:
        limit = f"{max_size}B"
    return f"上传失败，文件超过 {limit} 限制"


def check_upload_size(file: UploadFile, max_size: int) -> None:
    """上传前大小预检 —— 在读进内存之前拦住超限文件。

    ``UploadFile.size`` 由 multipart 的 content-length 推断（Starlette），
    不可用时为 None；此时预检放行，由 ``ensure_size_within_limit`` 在读完后兜底。

    参数:
    - file (UploadFile): 上传的文件。
    - max_size (int): 上限字节数。

    异常:
    - CustomException: 文件超限时抛出（此时文件内容尚未读入内存）。
    """
    size = getattr(file, "size", None)
    if size is not None and size > max_size:
        raise CustomException(msg=_size_error(max_size))


def ensure_size_within_limit(actual_size: int, max_size: int) -> None:
    """读入内容后的兜底大小校验。

    参数:
    - actual_size (int): 实际字节数。
    - max_size (int): 上限字节数。

    异常:
    - CustomException: 内容超限时抛出。
    """
    if actual_size > max_size:
        raise CustomException(msg=_size_error(max_size))


def ensure_signature_matches(content: bytes, mime_type: str) -> None:
    """校验文件头与声明的文件类型是否一致。

    参数:
    - content (bytes): 文件内容。
    - mime_type (str): 声明的 MIME 类型。

    异常:
    - CustomException: 文件头与类型不符时抛出。
    """
    signatures = FILE_SIGNATURES.get(mime_type)
    if not signatures:
        return
    if not any(content.startswith(signature) for signature in signatures):
        raise CustomException(msg=f"文件内容与声明的类型不符（{mime_type}），请确认文件后再上传")


class ResumeService:
    """简历服务层 —— 上传落存储适配器 + 抽取纯文本。

    数据权限（data_scope）在本层显式处理（G8）：简历的可见性随所属案件，
    所有读取操作都先经「带可见性条件的案件 CRUD」确认案件在当前用户可见范围内。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def scoped_case_crud(self) -> CoachCaseCRUD:
        """构造带数据权限条件的案件 CRUD（用于校验案件可见性）。

        复用 ``CaseService.scoped_crud`` —— 可见性规则只有一份实现，
        简历的可见性直接继承所属案件的可见性。

        返回:
        - CoachCaseCRUD: 已带可见性条件的案件 CRUD。
        """
        return await CaseService(self.auth, self.db).scoped_crud()

    async def scoped_crud(self) -> CoachResumeCRUD:
        """构造带数据权限条件的简历 CRUD。

        规则见 ``resume/scope.py``：简历可见性 = 所属案件可见性。

        返回:
        - CoachResumeCRUD: 已带可见性条件的简历 CRUD。
        """
        condition = await build_resume_scope_condition(CoachResumeModel, self.auth, self.db)
        return CoachResumeCRUD(self.auth, self.db, scope_condition=condition)

    async def detail(self, id: int) -> ResumeOutSchema:
        """获取简历详情。

        参数:
        - id (int): 简历 ID。

        返回:
        - ResumeOutSchema: 简历响应模型。

        异常:
        - CustomException: 简历不存在或当前用户无权查看时抛出。
        """
        obj: CoachResumeModel | None = await (await self.scoped_crud()).get(id=id)
        if not obj:
            raise CustomException(msg="该简历不存在或无权查看")
        # 简历可见性随案件：再显式确认一次案件在当前用户的可见范围内
        # （不依赖 CRUD 内部是否记得过滤 —— G8：数据权限由 Service 层负责）
        case = await (await self.scoped_case_crud()).get(id=obj.case_id)
        if not case:
            raise CustomException(msg="该简历不存在或无权查看")
        return ResumeOutSchema.model_validate(obj)

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: ResumeQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[ResumeOutSchema]:
        """分页查询简历。

        参数:
        - page_no (int): 当前页码。
        - page_size (int): 每页条数。
        - search (ResumeQueryParam | None): 查询参数。
        - order_by (list[dict[str, str]] | None): 排序规则。

        返回:
        - PageResultSchema[ResumeOutSchema]: 分页结果。
        """
        offset = (page_no - 1) * page_size
        return await (await self.scoped_crud()).page(
            offset=offset,
            limit=page_size,
            order_by=order_by or [{"id": "desc"}],
            search=search_to_dict(search, {}),
            out_schema=ResumeOutSchema,
        )

    async def get_text(self, id: int) -> str:
        """获取简历解析出的纯文本。

        参数:
        - id (int): 简历 ID。

        返回:
        - str: 简历纯文本。

        异常:
        - CustomException: 简历不存在，或尚未解析成功时抛出。
        """
        resume = await self.detail(id)
        if resume.status != 1 or not resume.raw_text:
            reason = resume.parse_error or "简历尚未解析完成"
            raise CustomException(msg=f"简历文本尚不可用：{reason}")
        return resume.raw_text

    async def extract_structure(self, id: int) -> ResumeOutSchema:
        """抽取（或重抽）简历的结构化信息并落库。

        **抽取失败不抛错**：失败原因写进 ``structure_status=2`` + ``structure_error``，
        简历本身仍在库里、顾问仍可查看原文 —— AI 挂了不该让简历「消失」。

        参数:
        - id (int): 简历 ID。

        返回:
        - ResumeOutSchema: 简历响应模型（含结构化结果与状态）。

        异常:
        - CustomException: 简历不存在或当前用户无权查看时抛出。
        """
        resume = await self.detail(id)

        # ① 文本没解析出来 → 没有可抽取的原料，直接给出可读原因
        if not resume.raw_text:
            reason = resume.parse_error or "简历尚未解析出文本"
            await self._save_structure(id, status=STRUCTURE_STATUS_FAILED, structure_json=None, error=f"没有可抽取的文本：{reason}")
            return await self.detail(id)

        # ② 调模型抽取；失败 → 记失败原因，**不抛错**（上传/重试都不该被 AI 的故障打断）
        try:
            structure = await extract_resume_structure(resume.raw_text)
        except Exception as exc:  # noqa: BLE001 - 抽取失败要落成可读原因，而不是 500
            logger.warning(f"简历结构化抽取失败（resume_id={id}）：{exc!s}")
            await self._save_structure(id, status=STRUCTURE_STATUS_FAILED, structure_json=None, error=str(exc)[:500])
            return await self.detail(id)

        await self._save_structure(
            id,
            status=STRUCTURE_STATUS_EXTRACTED,
            structure_json=structure.model_dump_json(),
            error=None,
        )
        return await self.detail(id)

    async def _save_structure(self, id: int, status: int, structure_json: str | None, error: str | None) -> None:
        """把抽取结果与状态写回简历行。

        参数:
        - id (int): 简历 ID。
        - status (int): 抽取状态。
        - structure_json (str | None): 结构化结果 JSON。
        - error (str | None): 失败原因。

        返回:
        - None。
        """
        await CoachResumeCRUD(self.auth, self.db).update(
            id=id,
            data=ResumeUpdateSchema(
                structure_json=structure_json,
                structure_status=status,
                structure_error=error,
            ),
        )

    async def upload(self, case_id: int, file: UploadFile) -> ResumeOutSchema:
        """上传简历文件：落存储适配器 + 抽取纯文本 + 落库。

        **上传成功后顺带做一次结构化抽取**（用户决策②：上传即 AI 抽取）：
        顾问上传完就能看到「这份简历里读到了什么」，不用再点一次。
        抽取失败**不阻塞上传** —— 失败原因写进 ``structure_error``，可手动重试。

        参数:
        - case_id (int): 所属案件 ID。
        - file (UploadFile): 上传的文件。

        返回:
        - ResumeOutSchema: 简历响应模型。

        异常:
        - CustomException: 案件不存在/无权访问、格式不支持、文件为空或超限时抛出。
        """
        # ① 案件必须存在且在当前用户可见范围内（数据权限）
        case = await (await self.scoped_case_crud()).get(id=case_id)
        if not case:
            raise CustomException(msg="上传失败，案件不存在或无权访问")

        # ② 格式校验
        mime_type: str = file.content_type or ""
        if mime_type not in ALLOWED_MIME:
            raise CustomException(msg=f"不支持的文件格式：{mime_type}，仅支持 PDF/DOC/DOCX")

        # ③ 大小预检（读进内存之前拦；file.size 不可用时退回读后校验）
        max_size: int = coach_settings.RESUME_MAX_SIZE
        check_upload_size(file, max_size=max_size)

        # ④ 内容校验：空文件 / 文件头与声明类型是否一致 / 读后兜底大小校验
        content: bytes = await file.read()
        await file.close()
        if not content:
            raise CustomException(msg="上传失败，文件为空")
        ensure_signature_matches(content, mime_type)
        ensure_size_within_limit(len(content), max_size=max_size)

        # ⑤ 先落临时文件 → 适配器上传 → 删除临时文件（G6：不写死磁盘路径）
        remote_path = build_remote_path(case_id=case_id, file_name=file.filename)
        tmp_path = await write_temp_file(content, suffix=suffix_of(file.filename))
        try:
            stored_path = await upload_local_file(tmp_path, remote_path)
        finally:
            await remove_temp_file(tmp_path)

        # ⑥ 抽取纯文本（失败不影响记录落库，失败原因写入 parse_error）
        raw_text, parse_error = await extract_text(content, mime_type)

        # ⑦ 落库
        obj = await CoachResumeCRUD(self.auth, self.db).create(
            data=ResumeCreateSchema(
                case_id=case_id,
                file_name=file.filename or "resume",
                storage_path=stored_path,
                file_size=len(content),
                mime_type=mime_type,
                raw_text=raw_text,
                status=1 if raw_text else 2,
                parse_error=parse_error,
            )
        )

        # ⑧ 上传即抽取（用户决策②）：顾问传完就能看到「这份简历里读到了什么」。
        #     抽取失败**不阻塞上传** —— 失败原因写进 structure_error，可手动重试。
        if raw_text:
            obj = await self.extract_structure(obj.id)
        return obj

