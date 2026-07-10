"""MB Agent（ambi-agent）编排器。

职责（待实现）：
- 基于 repos.agent_path 仓库拉起 / 停止一个 ambi-agent 实例（本地进程或云端 Pod）
- 探活其健康检查接口（默认 :8000）
"""

from app.core.config import get_settings
from app.services.environment.base import ServiceProvisioner, ServiceStatus


class AgentProvisioner(ServiceProvisioner):
    name = "ambi-agent"

    def __init__(self) -> None:
        self._repo_path = get_settings().repos.agent_path

    async def start(self) -> None:
        raise NotImplementedError("ambi-agent 启动编排待实现")

    async def stop(self) -> None:
        raise NotImplementedError("ambi-agent 停止编排待实现")

    async def status(self) -> ServiceStatus:
        return ServiceStatus.STOPPED
