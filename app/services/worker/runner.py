"""Worker —— 任务执行域的门面：投递入口 + 消费循环 + 状态登记。

边界：runner 只管 submit / 消费 / 异常兜底 / 结果登记，具体怎么干活在 pipeline。
状态登记当前是单进程内存态；多 worker / 分布式部署时需挪到共享存储。
"""

import asyncio
import contextlib

from app.services.dispatch.broker import MessageBroker, get_broker
from app.services.dispatch.models import WorkItem, WorkItemType, WorkResult, WorkStatus
from app.services.worker.pipeline import FixBugPipeline
from app.utils.logger import get_logger

logger = get_logger(__name__)


class WorkerRunner:
    def __init__(self, broker: MessageBroker | None = None):
        self._broker = broker or get_broker()
        self._pipelines = {WorkItemType.FIX_BUG: FixBugPipeline()}
        self._results: dict[str, WorkResult] = {}
        self._task: asyncio.Task | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.running:
            return
        self._task = asyncio.create_task(self._consume_loop(), name="worker-consume-loop")
        logger.info("Worker started")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None
        logger.info("Worker stopped")

    async def submit(self, item: WorkItem) -> None:
        """统一投递入口：先登记 QUEUED（投递后立刻可查），再进中枢队列。"""
        self._results[item.id] = WorkResult(item_id=item.id, status=WorkStatus.QUEUED)
        await self._broker.publish(item)

    def get_result(self, item_id: str) -> WorkResult | None:
        return self._results.get(item_id)

    def list_results(self) -> list[WorkResult]:
        return list(self._results.values())

    async def _consume_loop(self) -> None:
        while True:
            item = await self._broker.get()
            self._results[item.id] = WorkResult(item_id=item.id, status=WorkStatus.RUNNING)
            try:
                result = await self._execute(item)
            except Exception as e:
                logger.error(f"WorkItem execution crashed: {item.id}", exc_info=True)
                result = WorkResult(item_id=item.id, status=WorkStatus.FAILED, detail=f"{type(e).__name__}: {e}")
            self._results[item.id] = result
            logger.info(f"WorkItem finished: {item.id} -> {result.status.value}")

    async def _execute(self, item: WorkItem) -> WorkResult:
        pipeline = self._pipelines.get(item.type)
        if pipeline is None:
            return WorkResult(
                item_id=item.id, status=WorkStatus.FAILED, detail=f"no pipeline for type: {item.type.value}"
            )
        return await pipeline.run(item)


_runner: WorkerRunner | None = None


def get_runner() -> WorkerRunner:
    global _runner
    if _runner is None:
        _runner = WorkerRunner()
    return _runner


def reset_runner() -> None:
    """仅测试用：清掉单例。调用方需先 await stop() 再 reset。"""
    global _runner
    _runner = None
