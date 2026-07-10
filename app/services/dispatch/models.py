"""中枢消息与状态契约 —— MQ 上流转的工作项及其处理结果。

dispatch 是共享契约层：connectors 产出 WorkItem，worker 消费并产出 WorkResult，
api 层对外暴露两者。这里只定义"什么活/干成什么样"，不含任何执行逻辑。
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class WorkItemType(str, Enum):
    FIX_BUG = "fix_bug"
    # 后续迭代：IMPLEMENT_FEATURE = "implement_feature"


class WorkSource(str, Enum):
    LINEAR = "linear"
    BUG_TRACKER = "bug_tracker"
    MANUAL = "manual"


class WorkItem(BaseModel):
    """一件待办的活：从哪来、干什么、原始上下文是什么。"""

    id: str = Field(default_factory=lambda: uuid4().hex)
    type: WorkItemType = WorkItemType.FIX_BUG
    source: WorkSource = WorkSource.MANUAL
    title: str
    description: str = ""
    external_id: str | None = None  # Linear issue ID / Bug 单号，回写外部系统时用
    payload: dict[str, Any] = Field(default_factory=dict)  # 原始事件上下文，pipeline 按需取
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class WorkStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class StageStatus(str, Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class StageResult(BaseModel):
    """流水线单个阶段的执行结果。"""

    name: str
    status: StageStatus
    detail: str = ""

    @classmethod
    def succeeded(cls, name: str, detail: str = "") -> "StageResult":
        return cls(name=name, status=StageStatus.SUCCEEDED, detail=detail)

    @classmethod
    def failed(cls, name: str, detail: str = "") -> "StageResult":
        return cls(name=name, status=StageStatus.FAILED, detail=detail)

    @classmethod
    def skipped(cls, name: str, detail: str = "not implemented yet") -> "StageResult":
        return cls(name=name, status=StageStatus.SKIPPED, detail=detail)


class WorkResult(BaseModel):
    """一件活的整体处理结果（含各阶段明细）。"""

    item_id: str
    status: WorkStatus
    detail: str = ""
    stages: list[StageResult] = Field(default_factory=list)
