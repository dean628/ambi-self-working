"""MB Mobile 手表端编排器。

职责（待实现）：
- 基于 repos.mobile_path 仓库构建 watchOS companion，装进手表模拟器 / 真机并启动
- 依赖手机端先就绪（配对关系），manager 会在 phone 之后拉起它
"""

from app.core.config import get_settings
from app.services.environment.base import ServiceProvisioner, ServiceStatus


class WatchProvisioner(ServiceProvisioner):
    name = "mobile-watch"

    def __init__(self) -> None:
        self._repo_path = get_settings().repos.mobile_path

    async def start(self) -> None:
        raise NotImplementedError("手表端构建与启动编排待实现")

    async def stop(self) -> None:
        raise NotImplementedError("手表端停止编排待实现")

    async def status(self) -> ServiceStatus:
        return ServiceStatus.STOPPED
