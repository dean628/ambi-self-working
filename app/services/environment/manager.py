"""整环境编排 —— 组装一套可跑测试的完整环境。

云端三件套（infra → server → agent）+ 移动端（phone → watch），
按依赖顺序启动、逆序回收。pipeline 的 prepare_environment 阶段调这里，
不直接触碰任何单个 provisioner。
"""


from app.services.environment.base import ServiceProvisioner, ServiceStatus
from app.services.environment.cloud import AgentProvisioner, InfraProvisioner, ServerProvisioner
from app.services.environment.mobile import PhoneProvisioner, WatchProvisioner
from app.utils.logger import get_logger

logger = get_logger(__name__)


class EnvironmentManager:
    def __init__(self) -> None:
        # 顺序即启动依赖顺序：infra 是最底层出口，mobile 依赖云端就绪
        self._provisioners: list[ServiceProvisioner] = [
            InfraProvisioner(),
            ServerProvisioner(),
            AgentProvisioner(),
            PhoneProvisioner(),
            WatchProvisioner(),
        ]

    async def provision(self) -> None:
        """按依赖顺序拉起整套环境。"""
        for provisioner in self._provisioners:
            logger.info(f"Provisioning: {provisioner.name}")
            await provisioner.start()

    async def teardown(self) -> None:
        """逆序回收整套环境。"""
        for provisioner in reversed(self._provisioners):
            logger.info(f"Tearing down: {provisioner.name}")
            await provisioner.stop()

    async def status(self) -> dict[str, ServiceStatus]:
        """各服务当前状态一览。"""
        return {p.name: await p.status() for p in self._provisioners}


_manager: EnvironmentManager | None = None


def get_environment_manager() -> EnvironmentManager:
    global _manager
    if _manager is None:
        _manager = EnvironmentManager()
    return _manager
