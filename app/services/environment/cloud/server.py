"""MB Server（ambi-server）编排器。

职责（待实现）：
- 基于 repos.server_path 仓库拉起 / 停止一个 ambi-server 实例（本地进程或云端）
- 探活其健康检查接口（默认 :8110）
"""

from app.core.config import get_settings
from app.services.environment.base import ServiceProvisioner, ServiceStatus


class ServerProvisioner(ServiceProvisioner):
    name = "ambi-server"

    def __init__(self) -> None:
        self._repo_path = get_settings().repos.server_path

    async def start(self) -> None:
        raise NotImplementedError("ambi-server 启动编排待实现")

    async def stop(self) -> None:
        raise NotImplementedError("ambi-server 停止编排待实现")

    async def status(self) -> ServiceStatus:
        return ServiceStatus.STOPPED
