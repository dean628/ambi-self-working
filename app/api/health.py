"""健康检查。"""

from typing import Any

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.exceptions import ok
from app.services.dispatch.broker import get_broker
from app.services.worker.runner import get_runner

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, Any]:
    return ok(
        {
            "service": "ambi-self-working",
            "status": "healthy",
            "worker_running": get_runner().running,
            "mq_backend": get_settings().mq.backend,
            "queue_size": get_broker().size(),
        }
    )
