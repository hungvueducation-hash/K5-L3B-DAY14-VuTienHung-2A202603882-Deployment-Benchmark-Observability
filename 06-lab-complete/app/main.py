"""
Production AI Agent — Part 6 Final Project.

Chạy: uvicorn app.main:app --workers 2
"""
import json
import logging
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import redis_healthy
from utils.mock_llm import ask as llm_ask


# ── Structured logging (tiêu chí 10): mỗi dòng log là 1 JSON object ──────────
class JsonFormatter(logging.Formatter):
    _RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "lvl": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        # Các field truyền qua logger.info(..., extra={...}) được đưa lên cùng cấp.
        entry.update({k: v for k, v in record.__dict__.items() if k not in self._RESERVED})
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def _setup_logging() -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(settings.log_level)
    return logging.getLogger("agent")


logger = _setup_logging()
START_TIME = time.time()
_shutting_down = False


# ── Graceful shutdown (tiêu chí 11) ──────────────────────────────────────────
# uvicorn tự xử lý SIGTERM: ngừng nhận kết nối mới, chờ request đang chạy xong rồi thoát exit 0.
# Không tự đăng ký signal handler (sẽ đè handler của uvicorn); chỉ ghi log qua lifespan.
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup", extra={"environment": settings.environment, "port": settings.port})
    yield
    global _shutting_down
    _shutting_down = True
    logger.info("shutdown", extra={"reason": "SIGTERM/stop - in-flight requests finished"})


app = FastAPI(title="Production AI Agent", lifespan=lifespan)


@app.middleware("http")
async def access_log(request: Request, call_next):
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        logger.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": status,
                "ms": round((time.perf_counter() - start) * 1000, 1),
            },
        )


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = None


# ── Health / Readiness (tiêu chí 4, 5) ───────────────────────────────────────
@app.get("/health")
def health():
    """Liveness: luôn 200 khi process còn chạy, KHÔNG phụ thuộc Redis."""
    return {
        "status": "ok",
        "uptime_seconds": round(time.time() - START_TIME, 1),
        "environment": settings.environment,
    }


@app.get("/ready")
def ready():
    """Readiness: 503 khi Redis không kết nối được hoặc đang tắt."""
    if _shutting_down or not redis_healthy():
        raise HTTPException(status_code=503, detail="Not ready")
    return {"ready": True}


# ── /ask: auth → rate limit → cost guard → LLM → ghi chi phí ─────────────────
@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    check_rate_limit(api_key)  # 429 khi vượt RATE_LIMIT_PER_MINUTE / 60s
    check_budget()             # 402 khi hết budget — kiểm tra TRƯỚC khi tốn tiền gọi LLM

    answer = llm_ask(body.question)

    # Mock LLM không trả số token thật → ước lượng (~2 token / từ), như Part 4.
    cost = record_cost(len(body.question.split()) * 2, len(answer.split()) * 2)
    logger.info("llm_call", extra={"cost_usd": round(cost, 8), "user_id": body.user_id})
    return {"question": body.question, "answer": answer}
