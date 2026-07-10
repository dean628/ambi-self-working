"""Linear 接入。

待实现：
- webhook 签名校验（LINEAR_WEBHOOK_SECRET）与事件过滤（只关注 Bug 标签 / 特定状态）
- GraphQL API 轮询拉取（LINEAR_API_KEY）
- 结果回写：issue 评论 + 状态流转
"""

from typing import Any

from app.core.config import get_settings
from app.services.connectors.base import IssueConnector
from app.services.dispatch.models import WorkItem, WorkItemType, WorkResult, WorkSource


class LinearConnector(IssueConnector):
    source = WorkSource.LINEAR

    def __init__(self) -> None:
        self._settings = get_settings().linear

    def parse_webhook(self, payload: dict[str, Any]) -> WorkItem | None:
        """最小可用解析：取 Linear webhook 的 data.title / data.id / data.description。"""
        data = payload.get("data") or {}
        title = data.get("title")
        if not title:
            return None
        return WorkItem(
            type=WorkItemType.FIX_BUG,
            source=self.source,
            title=title,
            description=data.get("description", "") or "",
            external_id=data.get("id"),
            payload=payload,
        )

    async def fetch_work_items(self) -> list[WorkItem]:
        raise NotImplementedError("Linear 轮询拉取待实现")

    async def report_result(self, item: WorkItem, result: WorkResult) -> None:
        raise NotImplementedError("Linear 结果回写待实现")
