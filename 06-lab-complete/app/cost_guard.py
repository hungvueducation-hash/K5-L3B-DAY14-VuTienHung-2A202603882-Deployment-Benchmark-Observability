"""
Cost guard (tiêu chí 8).

Cộng dồn chi phí LLM (tính theo token) vào Redis theo ngày (UTC).
Tổng chi phí >= DAILY_BUDGET_USD → HTTP 402.
"""
import time

import redis
from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006


def _key() -> str:
    # Khoá theo ngày UTC → tự "reset" mỗi ngày, không cần job dọn dẹp.
    return "cost:" + time.strftime("%Y-%m-%d", time.gmtime())


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget → raise HTTPException(status_code=402)."""
    try:
        spent = float(r.get(_key()) or 0)
    except redis.RedisError:
        raise HTTPException(status_code=503, detail="Cost guard unavailable (Redis)")
    if spent >= settings.daily_budget_usd:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "Daily budget exceeded",
                "spent_usd": round(spent, 6),
                "budget_usd": settings.daily_budget_usd,
            },
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí của request vào tổng, trả về chi phí request."""
    cost = input_tokens / 1000 * PRICE_INPUT_PER_1K + output_tokens / 1000 * PRICE_OUTPUT_PER_1K
    try:
        key = _key()
        pipe = r.pipeline(transaction=True)
        pipe.incrbyfloat(key, cost)  # nguyên tử → nhiều worker cộng đồng thời không mất số liệu
        pipe.expire(key, 3 * 24 * 3600)
        pipe.execute()
    except redis.RedisError:
        pass  # request đã phục vụ xong, không làm hỏng response vì lỗi ghi sổ
    return cost
