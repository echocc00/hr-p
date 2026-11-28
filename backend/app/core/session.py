"""在线会话的主动失效（A14）。

权限 / 身份一变，Redis 会话里那份「登录快照」就成了过期事实 ——
快照里的 ``permissions`` / ``menu_ids`` / ``user_status`` 都不会自动跟着库里的变更走
（请求路径只读快照，不重查库，见 ``app/core/dependencies.py``）。

这里按 ``user_id`` 把在线会话找出来并删除（会话键 + 刷新/访问令牌键），
让受影响用户的下一个请求直接 401 → 前端跳登录 → 重新登录拿到新权限。

**不引入任何新状态**：会话键本来就在 Redis，失效 = 删键 ——
不留索引、不留墓碑、不过期残留，也就没有「索引和会话对不上」的第二种错法。
代价是每次失效要扫一遍会话键（在线会话量级很小，权限变更本身也是低频事件）。
"""

from __future__ import annotations

import json
from collections.abc import Iterable

from redis.asyncio.client import Redis

from app.common.enums import RedisInitKeyConfig
from app.core.logger import logger
from app.core.redis_crud import RedisCURD


class SessionManager:
    """在线会话的主动失效。"""

    @staticmethod
    async def invalidate_user_sessions(redis: Redis, user_ids: Iterable[int], *, reason: str = "") -> int:
        """失效指定用户的全部在线会话。

        参数:
        - redis (Redis): Redis 客户端。
        - user_ids (Iterable[int]): 目标用户 ID 集合。
        - reason (str): 失效原因（只进日志，用于事后追责「为什么被踢」）。

        返回:
        - int: 被失效的**会话**数（一个用户开多个会话就计多个）。
        """
        targets = {int(uid) for uid in user_ids}
        if not targets:
            return 0

        crud = RedisCURD(redis)
        session_ids: list[str] = []
        for key in await crud.scan_keys(f"{RedisInitKeyConfig.USER_SESSION.key}:*"):
            raw = await crud.get(key)
            if not raw:
                continue
            try:
                info = json.loads(raw)
            except (TypeError, ValueError):
                logger.warning(f"会话数据无法解析，跳过该会话：{key}")
                continue
            if not isinstance(info, dict):
                continue
            try:
                owner_id = int(info.get("user_id") or 0)
            except (TypeError, ValueError):
                owner_id = 0
            if owner_id not in targets:
                continue
            session_ids.append(str(info.get("session_id") or key.rsplit(":", 1)[-1]))

        if not session_ids:
            return 0

        keys: list[str] = []
        for session_id in session_ids:
            keys.append(f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}")
            keys.append(f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}")
            keys.append(f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}")
        await crud.delete(*keys)

        logger.warning(
            f"权限/身份变更：已主动失效 {len(session_ids)} 个在线会话"
            f"（涉及 {len(targets)} 个用户，原因：{reason or '未注明'}）"
        )
        return len(session_ids)
