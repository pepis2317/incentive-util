import logging
import os
from collections.abc import Iterable, Sequence
from datetime import timedelta
from typing import Any

from pydantic import TypeAdapter
from redis.asyncio.cluster import RedisCluster

REDIS_URL = os.environ["REDIS_URL"]
r = RedisCluster.from_url(REDIS_URL, decode_responses=True)

logger = logging.getLogger(__name__)


async def check_redis() -> None:
    _ = await r.ping()


DEFAULT_TTL = timedelta(minutes=5)
_any_adapter: TypeAdapter[Any] = TypeAdapter(Any)


async def get_async[T](key: str, type_: type[T]) -> T | None:
    try:
        raw = await r.get(key)
        if not raw:
            return None
        return TypeAdapter(type_).validate_json(raw)
    except Exception:
        logger.exception("get_async failed")
        return None


async def get_many_async[T](keys: Sequence[str], type_: type[T]) -> dict[str, T]:
    if not keys:
        return {}
    try:
        values = await r.mget_nonatomic(keys)
        adapter = TypeAdapter(type_)
        return {
            key: adapter.validate_json(raw)
            for key, raw in zip(keys, values)
            if raw and raw not in ("null", b"null")
        }
    except Exception:
        logger.exception("get_many_async failed")
        return {}


async def increment_async(key: str) -> int:
    return await r.incr(key)


async def set_async(key: str, value: object, expiry: timedelta | None = None) -> None:
    try:
        _ = await r.set(
            key,
            _any_adapter.dump_json(value),
            ex=DEFAULT_TTL if expiry is None else expiry,
        )
    except Exception:
        logger.exception("set_async failed")


async def set_many_async[T](
    items: Iterable[tuple[str, T]], expiry: timedelta | None = None
) -> None:
    ttl = DEFAULT_TTL if expiry is None else expiry
    try:
        async with r.pipeline(transaction=False) as pipe:
            for key, value in items:
                _ = pipe.set(key, _any_adapter.dump_json(value), ex=ttl)
            _ = await pipe.execute()
    except Exception:
        logger.exception("set_many_async failed")
