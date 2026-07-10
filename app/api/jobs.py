"""Self-working 任务 API —— 手动投递与状态查询。"""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.exceptions import NotFoundException, ok
from app.services.dispatch.models import WorkItem, WorkItemType, WorkSource
from app.services.worker.runner import get_runner

router = APIRouter()


class CreateJobRequest(BaseModel):
    title: str
    description: str = ""
    type: WorkItemType = WorkItemType.FIX_BUG


@router.post("/jobs")
async def create_job(req: CreateJobRequest) -> dict[str, Any]:
    """手动投递一件活（调试 / 演练用；生产流量走 webhooks）。"""
    item = WorkItem(type=req.type, source=WorkSource.MANUAL, title=req.title, description=req.description)
    await get_runner().submit(item)
    return ok({"item_id": item.id})


@router.get("/jobs")
async def list_jobs() -> dict[str, Any]:
    results = get_runner().list_results()
    return ok({"jobs": [r.model_dump(mode="json") for r in results]})


@router.get("/jobs/{item_id}")
async def get_job(item_id: str) -> dict[str, Any]:
    result = get_runner().get_result(item_id)
    if result is None:
        raise NotFoundException(f"job not found: {item_id}")
    return ok(result.model_dump(mode="json"))
