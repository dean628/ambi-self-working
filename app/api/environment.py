"""环境编排 API —— 查看被编排服务的状态。

拉起 / 回收整环境的接口等 provisioner 实现后再开（现在开出来只会 500）。
"""

from typing import Any

from fastapi import APIRouter

from app.core.exceptions import ok
from app.services.environment.manager import get_environment_manager

router = APIRouter()


@router.get("/environment/status")
async def environment_status() -> dict[str, Any]:
    status = await get_environment_manager().status()
    return ok({"services": {name: value.value for name, value in status.items()}})
