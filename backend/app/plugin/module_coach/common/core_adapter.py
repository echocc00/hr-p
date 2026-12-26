"""module_coach 的 FastapiAdmin 底座适配层（唯一允许 import 底座的位置）。

业务代码只从本模块取底座能力。更换/重构底座时，修改本文件即可，
业务模块无需跟着改。禁改守卫见 ``backend/tests/test_coach_core_isolation.py``。
"""

from app.common.enums import RET
from app.common.response import ResponseSchema, SuccessResponse
from app.config.path_conf import BASE_DIR, ENV_DIR
from app.config.setting import settings
from app.core.base_crud import CRUDBase
from app.core.base_model import JSONType, ModelMixin, UserMixin
from app.core.base_schema import (
    AuthSchema,
    BaseQueryParam,
    BaseSchema,
    PageResultSchema,
    PaginationQueryParam,
    UserByQueryParam,
    UserBySchema,
)
from app.core.dependencies import AuthPermission, db_getter
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.permission import Permission
from app.core.router_class import OperationLogRoute
from app.core.validator import DateTimeStr
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserRolesModel
from app.modules.task.storage.core.base import (
    DEFAULT_PORTS,
    BaseStorageAdapter,
    StorageAdapterConfig,
    StorageProtocol,
)
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.utils.common_util import search_to_dict, uuid4_str

__all__ = [
    "BASE_DIR",
    "DEFAULT_PORTS",
    "ENV_DIR",
    "RET",
    "AuthPermission",
    "AuthSchema",
    "BaseQueryParam",
    "BaseSchema",
    "BaseStorageAdapter",
    "CRUDBase",
    "CustomException",
    "DateTimeStr",
    "JSONType",
    "ModelMixin",
    "OperationLogRoute",
    "PageResultSchema",
    "PaginationQueryParam",
    "Permission",
    "ResponseSchema",
    "RoleModel",
    "StorageAdapterConfig",
    "StorageAdapterFactory",
    "StorageProtocol",
    "SuccessResponse",
    "UserByQueryParam",
    "UserBySchema",
    "UserMixin",
    "UserRolesModel",
    "db_getter",
    "logger",
    "search_to_dict",
    "settings",
    "uuid4_str",
]
