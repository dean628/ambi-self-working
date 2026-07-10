"""环境编排基础契约。

每个被编排的服务（云端 server/agent/infra、客户端 phone/watch）都实现
ServiceProvisioner。manager 只依赖此接口做整环境编排，不关心各服务的启动细节。
"""

from abc import ABC, abstractmethod
from enum import Enum


class ServiceStatus(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    FAILED = "failed"


class ServiceProvisioner(ABC):
    """单个服务的生命周期管理：拉起、停止、探活。"""

    name: str = ""

    @abstractmethod
    async def start(self) -> None:
        """拉起服务；返回时服务应处于可用状态（内部完成健康检查等待）。"""

    @abstractmethod
    async def stop(self) -> None:
        """停止服务并清理资源。"""

    @abstractmethod
    async def status(self) -> ServiceStatus:
        """探活：返回服务当前状态。"""
