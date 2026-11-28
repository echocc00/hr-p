"""A14：权限变更后主动失效相关用户会话 —— 失效器（SessionManager）单元测试。

背景：权限快照写在 Redis 会话里（``user_session:{session_id}``），请求路径只读快照
不重查库 → 权限一变，存量会话仍持有旧权限。本模块守住「按 user_id 踢掉在线会话」
这条最底层的动作。
"""

from __future__ import annotations

import json

from redis.asyncio import Redis

from app.common.enums import RedisInitKeyConfig
from app.core.session import SessionManager


async def _put_session(redis: Redis, *, user_id: int, session_id: str, permissions: list[str] | None = None) -> None:
    """写入一份登录会话 + 配套的刷新/访问令牌键（与 ``LoginService.create_token`` 同构）。"""
    payload = json.dumps(
        {
            "session_id": session_id,
            "user_id": user_id,
            "user_name": f"u{user_id}",
            "permissions": permissions or [],
        }
    )
    await redis.set(name=f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}", value=payload)
    await redis.set(name=f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}", value="refresh-token")
    await redis.set(name=f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}", value="access-token")


async def test_invalidate_removes_only_target_user_sessions(mock_redis: Redis) -> None:
    """只踢目标用户；别人的会话、别人的令牌键一律不动。"""
    await _put_session(mock_redis, user_id=7, session_id="s7")
    await _put_session(mock_redis, user_id=9, session_id="s9")

    count = await SessionManager.invalidate_user_sessions(mock_redis, [7], reason="角色权限变更")

    assert count == 1
    assert await mock_redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:s7") == 0
    assert await mock_redis.exists(f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:s7") == 0
    assert await mock_redis.exists(f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:s7") == 0
    # 无关用户的会话必须原样留着
    assert await mock_redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:s9") == 1
    assert await mock_redis.exists(f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:s9") == 1


async def test_invalidate_counts_sessions_not_users(mock_redis: Redis) -> None:
    """一个用户开多个会话 → 计数按会话算（每个会话都要断）。"""
    await _put_session(mock_redis, user_id=7, session_id="s7a")
    await _put_session(mock_redis, user_id=7, session_id="s7b")

    count = await SessionManager.invalidate_user_sessions(mock_redis, [7], reason="测试")

    assert count == 2
    assert await mock_redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:s7a") == 0
    assert await mock_redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:s7b") == 0


async def test_invalidate_with_empty_targets_is_a_noop(mock_redis: Redis) -> None:
    """没有目标用户 → 什么都不做，且不能误删任何会话。"""
    await _put_session(mock_redis, user_id=7, session_id="s7")

    count = await SessionManager.invalidate_user_sessions(mock_redis, [], reason="测试")

    assert count == 0
    assert await mock_redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:s7") == 1


async def test_invalidate_returns_zero_when_no_session_matches(mock_redis: Redis) -> None:
    """目标用户当前没有在线会话 → 返回 0，不报错。"""
    await _put_session(mock_redis, user_id=9, session_id="s9")

    count = await SessionManager.invalidate_user_sessions(mock_redis, [7], reason="测试")

    assert count == 0
    assert await mock_redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:s9") == 1


async def test_invalidate_skips_broken_session_payload(mock_redis: Redis) -> None:
    """会话数据损坏（不是合法 JSON）→ 跳过它，不炸、也不误删别人的会话。"""
    await mock_redis.set(name=f"{RedisInitKeyConfig.USER_SESSION.key}:broken", value="not-json")
    await _put_session(mock_redis, user_id=9, session_id="s9")

    count = await SessionManager.invalidate_user_sessions(mock_redis, [7], reason="测试")

    assert count == 0
    assert await mock_redis.exists(f"{RedisInitKeyConfig.USER_SESSION.key}:s9") == 1
