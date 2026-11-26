"""
Rate limiting (tiêu chí 7) — sliding window 60 giây bằng Redis sorted set.

State nằm trong Redis nên mọi worker / instance dùng chung và vẫn còn sau khi restart agent.
"""
import hashlib
import time
import uuid

import redis
from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60


def check_rate_limit(key: str) -> None:
    # Băm key để không lưu API key thật vào Redis.
    redis_key = "rate:" + hashlib.sha256(key.encode()).hexdigest()[:16]
    now = time.time()
    member = f"{now}:{uuid.uuid4().hex[:8]}"  # member duy nhất, tránh 2 request cùng timestamp ghi đè nhau

    try:
        # MULTI/EXEC: thêm request hiện tại trước rồi mới đếm → 2 worker đồng thời không cùng lọt qua.
        pipe = r.pipeline(transaction=True)
        pipe.zremrangebyscore(redis_key, 0, now - WINDOW_SECONDS)  # xoá request cũ
        pipe.zadd(redis_key, {member: now})
        pipe.zcard(redis_key)
        pipe.zrange(redis_key, 0, 0, withscores=True)  # request cũ nhất, để tính Retry-After
        pipe.expire(redis_key, WINDOW_SECONDS + 1)
        _, _, count, oldest, _ = pipe.execute()

        if count > settings.rate_limit_per_minute:
            r.zrem(redis_key, member)  # request bị từ chối không được tính vào cửa sổ
            oldest_ts = oldest[0][1] if oldest else now
            retry_after = max(1, int(oldest_ts + WINDOW_SECONDS - now) + 1)
            raise HTTPException(
                status_code=429,
                detail={
                    "error": "Rate limit exceeded",
                    "limit": settings.rate_limit_per_minute,
                    "window_seconds": WINDOW_SECONDS,
                },
                headers={"Retry-After": str(retry_after)},
            )
    except redis.RedisError:
        # Không đếm được thì không cho qua (fail closed) — tránh mất kiểm soát chi phí.
        raise HTTPException(status_code=503, detail="Rate limiter unavailable (Redis)")
