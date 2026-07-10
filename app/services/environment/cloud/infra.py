"""MB Infra（ambi-infra）编排器。

职责（待实现）：
- 基于 repos.infra_path 仓库拉起 / 停止 ambi-infra（LLM/ASR 出口，默认 :8109）
- 环境依赖上是云端三件套的最底层，manager 会最先拉起它
"""

from app.core.config import get_settings
from app.services.environment.base import ServiceProvisioner, ServiceStatus


class InfraProvisioner(ServiceProvisioner):
    name = "ambi-infra"

    def __init__(self) -> None:
        self._repo_path = get_settings().repos.infra_path

    async def start(self) -> None:
        raise NotImplementedError("ambi-infra 启动编排待实现")

    async def stop(self) -> None:
        raise NotImplementedError("ambi-infra 停止编排待实现")

    async def status(self) -> ServiceStatus:
        return ServiceStatus.STOPPED
