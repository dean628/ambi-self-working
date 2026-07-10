"""消息中枢 —— Broker 抽象与内存实现。

边界：broker 只负责 WorkItem 的投递与消费，不理解业务。
生产方是 api / connectors（经 worker.submit），消费方是 worker.runner。
接入真实 MQ（Redis / Kafka / Pub-Sub）时只需新增 MessageBroker 实现，
并在 get_broker 里按 MQ_BACKEND 配置切换。
"""

import asyncio
from abc import ABC, abstractmethod

from app.core.config import get_settings
from app.services.dispatch.models import WorkItem
from app.utils.logger import get_logger

logger = get_logger(__name__)


class MessageBroker(ABC):
    @abstractmethod
    async def publish(self, item: WorkItem) -> None:
        """投递一个工作项。"""

    @abstractmethod
    async def get(self) -> WorkItem:
        """取出一个工作项；队列为空时挂起等待。"""

    @abstractmethod
    def size(self) -> int:
        """当前积压的工作项数量。"""


class InMemoryBroker(MessageBroker):
    """进程内队列实现：单实例部署 / 本地开发 / 测试用。"""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[WorkItem] = asyncio.Queue()

    async def publish(self, item: WorkItem) -> None:
        await self._queue.put(item)
        logger.info(f"WorkItem published: {item.id} [{item.type.value}] from {item.source.value}")

    async def get(self) -> WorkItem:
        return await self._queue.get()

    def size(self) -> int:
        return self._queue.qsize()


_broker: MessageBroker | None = None


def get_broker() -> MessageBroker:
    global _broker
    if _broker is None:
        backend = get_settings().mq.backend
        if backend != "memory":
            raise ValueError(f"Unsupported MQ backend: {backend}")
        _broker = InMemoryBroker()
    return _broker


def reset_broker() -> None:
    """仅测试用：清掉单例，让下个用例拿到干净队列。"""
    global _broker
    _broker = None
