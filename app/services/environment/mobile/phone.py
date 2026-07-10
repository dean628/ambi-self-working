"""MB Mobile 手机端编排器。

职责（待实现）：
- 基于 repos.mobile_path 仓库构建 app，装进 iOS 模拟器 / 真机并启动
- 配置 app 指向本次编排出来的云端环境（server/agent 地址注入）
"""

from app.core.config import get_settings
from app.services.environment.base import ServiceProvisioner, ServiceStatus


class PhoneProvisioner(ServiceProvisioner):
    name = "mobile-phone"

    def __init__(self) -> None:
        self._repo_path = get_settings().repos.mobile_path

    async def start(self) -> None:
        raise NotImplementedError("手机端构建与启动编排待实现")

    async def stop(self) -> None:
        raise NotImplementedError("手机端停止编排待实现")

    async def status(self) -> ServiceStatus:
        return ServiceStatus.STOPPED
