"""外部系统事件入口（Linear / Bug 系统）。

只做：接收 → connector 解析 → 投递中枢。签名校验待实现（LINEAR_WEBHOOK_SECRET）。
"""

from typing import Any

from fastapi import APIRouter

from app.core.exceptions import ok
from app.services.connectors.base import IssueConnector
from app.services.connectors.bug_tracker import BugTrackerConnector
from app.services.connectors.linear import LinearConnector
from app.services.worker.runner import get_runner
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter()

_linear = LinearConnector()
_bug_tracker = BugTrackerConnector()


async def _accept(connector: IssueConnector, payload: dict[str, Any]) -> dict[str, Any]:
    item = connector.parse_webhook(payload)
    if item is None:
        logger.info(f"Webhook ignored: {connector.source.value} event not actionable")
        return ok({"accepted": False})
    await get_runner().submit(item)
    return ok({"accepted": True, "item_id": item.id})


@router.post("/webhooks/linear")
async def linear_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    return await _accept(_linear, payload)


@router.post("/webhooks/bug-tracker")
async def bug_tracker_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    return await _accept(_bug_tracker, payload)
