import asyncio

from app.services.dispatch.broker import InMemoryBroker
from app.services.dispatch.models import StageStatus, WorkItem, WorkStatus
from app.services.worker.pipeline import FixBugPipeline
from app.services.worker.runner import WorkerRunner


async def test_fix_bug_pipeline_runs_all_stages():
    result = await FixBugPipeline().run(WorkItem(title="demo bug"))

    assert result.status is WorkStatus.SUCCEEDED
    assert [s.name for s in result.stages] == list(FixBugPipeline.STAGES)
    # 骨架阶段：全部 stage 都是 stub
    assert all(s.status is StageStatus.SKIPPED for s in result.stages)


async def test_runner_consumes_submitted_item():
    runner = WorkerRunner(broker=InMemoryBroker())
    runner.start()
    try:
        item = WorkItem(title="demo bug")
        await runner.submit(item)

        result = None
        for _ in range(100):
            result = runner.get_result(item.id)
            if result and result.status in (WorkStatus.SUCCEEDED, WorkStatus.FAILED):
                break
            await asyncio.sleep(0.01)
    finally:
        await runner.stop()

    assert result is not None
    assert result.status is WorkStatus.SUCCEEDED
    assert len(result.stages) == len(FixBugPipeline.STAGES)


async def test_submit_registers_queued_result_immediately():
    runner = WorkerRunner(broker=InMemoryBroker())
    item = WorkItem(title="demo bug")

    await runner.submit(item)

    result = runner.get_result(item.id)
    assert result is not None
    assert result.status is WorkStatus.QUEUED
