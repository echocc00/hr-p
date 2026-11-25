from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.utils.common_util import search_to_dict

from ..case.crud import CoachCaseCRUD
from ..case.service import CaseService
from ..setting import coach_settings
from .crud import CoachResumeCRUD
from .model import CoachResumeModel
from .parser import ALLOWED_MIME, extract_text
from .schema import ResumeCreateSchema, ResumeOutSchema, ResumeQueryParam
from .scope import build_resume_scope_condition
from .storage import build_remote_path, remove_temp_file, suffix_of, upload_local_file, write_temp_file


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

    async def upload(self, case_id: int, file: UploadFile) -> ResumeOutSchema:
        """上传简历文件：落存储适配器 + 抽取纯文本 + 落库。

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

        # ③ 内容与大小校验
        content: bytes = await file.read()
        await file.close()
        if not content:
            raise CustomException(msg="上传失败，文件为空")
        max_size: int = coach_settings.RESUME_MAX_SIZE
        if len(content) > max_size:
            raise CustomException(msg=f"上传失败，文件超过 {max_size // (1024 * 1024)}MB 限制")

        # ④ 先落临时文件 → 适配器上传 → 删除临时文件（G6：不写死磁盘路径）
        remote_path = build_remote_path(case_id=case_id, file_name=file.filename)
        tmp_path = await write_temp_file(content, suffix=suffix_of(file.filename))
        try:
            stored_path = await upload_local_file(tmp_path, remote_path)
        finally:
            await remove_temp_file(tmp_path)

        # ⑤ 抽取纯文本（失败不影响记录落库，失败原因写入 parse_error）
        raw_text, parse_error = await extract_text(content, mime_type)

        # ⑥ 落库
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
        return ResumeOutSchema.model_validate(obj)

