"""外部事项源契约（Linear / Bug 系统）。

connector 负责双向：
- 入方向：webhook 事件 / 主动轮询 → 转成 WorkItem（只做转换，投递由调用方走 worker.submit）
- 出方向：处理结果回写外部系统（评论、状态流转）
"""

from abc import ABC, abstractmethod
from typing import Any

from app.services.dispatch.models import WorkItem, WorkResult, WorkSource


class IssueConnector(ABC):
    source: WorkSource

    @abstractmethod
    def parse_webhook(self, payload: dict[str, Any]) -> WorkItem | None:
        """解析 webhook 事件；不是本系统关心的事项时返回 None。"""

    @abstractmethod
    async def fetch_work_items(self) -> list[WorkItem]:
        """主动拉取待处理事项（轮询模式，webhook 之外的兜底）。"""

    @abstractmethod
    async def report_result(self, item: WorkItem, result: WorkResult) -> None:
        """把处理结果回写外部系统（评论 / 状态流转）。"""
