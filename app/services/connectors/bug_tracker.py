"""Bug 系统接入。

Bug 系统选型未定，先按通用字段（title / id / description）解析；
选型落定后补：鉴权（BUG_TRACKER_API_KEY）、事件过滤、轮询拉取、结果回写。
"""

from typing import Any

from app.core.config import get_settings
from app.services.connectors.base import IssueConnector
from app.services.dispatch.models import WorkItem, WorkItemType, WorkResult, WorkSource


class BugTrackerConnector(IssueConnector):
    source = WorkSource.BUG_TRACKER

    def __init__(self) -> None:
        self._settings = get_settings().bug_tracker

    def parse_webhook(self, payload: dict[str, Any]) -> WorkItem | None:
        """最小可用解析：按通用字段取 title / id / description。"""
        title = payload.get("title")
        if not title:
            return None
        return WorkItem(
            type=WorkItemType.FIX_BUG,
            source=self.source,
            title=title,
            description=payload.get("description", "") or "",
            external_id=payload.get("id"),
            payload=payload,
        )

    async def fetch_work_items(self) -> list[WorkItem]:
        raise NotImplementedError("Bug 系统轮询拉取待实现")

    async def report_result(self, item: WorkItem, result: WorkResult) -> None:
        raise NotImplementedError("Bug 系统结果回写待实现")
