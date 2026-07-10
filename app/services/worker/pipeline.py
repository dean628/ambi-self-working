"""Self-working 流水线 —— 一个 WorkItem 的完整处理过程。

fix_bug 五阶段：备环境 → 复现 → 修复 → 验证 → 回写。
当前全部为 stub（返回 SKIPPED），先跑通骨架；逐阶段实现时替换对应 _stage 方法。
阶段实现原则：每阶段只做一件事，任一阶段 FAILED 即终止后续阶段。
"""

from app.services.dispatch.models import StageResult, StageStatus, WorkItem, WorkResult, WorkStatus
from app.services.environment.manager import EnvironmentManager, get_environment_manager
from app.utils.logger import get_logger

logger = get_logger(__name__)


class FixBugPipeline:
    STAGES = ("prepare_environment", "reproduce", "fix", "verify", "report")

    def __init__(self, environment: EnvironmentManager | None = None):
        self._environment = environment or get_environment_manager()

    async def run(self, item: WorkItem) -> WorkResult:
        logger.info(f"Pipeline start: {item.id} [{item.type.value}] {item.title}")

        stages: list[StageResult] = []
        for name in self.STAGES:
            stage: StageResult = await getattr(self, f"_{name}")(item)
            stages.append(stage)
            logger.info(f"Pipeline stage {name}: {stage.status.value} {stage.detail}".rstrip())
            if stage.status is StageStatus.FAILED:
                return WorkResult(
                    item_id=item.id, status=WorkStatus.FAILED, detail=f"stage failed: {name}", stages=stages
                )

        detail = ""
        if all(s.status is StageStatus.SKIPPED for s in stages):
            detail = "skeleton run: all stages are stubs"
        return WorkResult(item_id=item.id, status=WorkStatus.SUCCEEDED, detail=detail, stages=stages)

    async def _prepare_environment(self, item: WorkItem) -> StageResult:
        """拉起完整测试环境（cloud + mobile）。待实现：调 self._environment.provision()。"""
        return StageResult.skipped("prepare_environment")

    async def _reproduce(self, item: WorkItem) -> StageResult:
        """在环境里复现 bug（跑对应测试 / 复现脚本），拿到失败证据。"""
        return StageResult.skipped("reproduce")

    async def _fix(self, item: WorkItem) -> StageResult:
        """调 coding agent 在目标仓库产出修复（分支 + 提交）。"""
        return StageResult.skipped("fix")

    async def _verify(self, item: WorkItem) -> StageResult:
        """重跑复现用例与回归测试，确认修复有效且无新增失败。"""
        return StageResult.skipped("verify")

    async def _report(self, item: WorkItem) -> StageResult:
        """经 connectors 把结果回写外部系统（Linear 评论 / Bug 单状态流转）。"""
        return StageResult.skipped("report")
