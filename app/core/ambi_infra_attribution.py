"""ambi-infra 成本归因 helpers（迁自 ambi-agent，按本仓库模块标签精简）。"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from app.core.llm.base import ToolSpec

_current_tool_agent_id: ContextVar[str | None] = ContextVar(
    "ambi_infra_current_tool_agent_id",
    default=None,
)


def attribution_payload(
    agent_id: str,
    *,
    skill_id: str = "",
    session_id: str | int | None = None,
) -> dict[str, Any]:
    """ambi-infra 请求 schema 接受的模块级成本归因字段。"""
    payload: dict[str, Any] = {
        "agent_id": agent_id,
        "skill_id": skill_id,
    }
    if session_id is not None and str(session_id):
        payload["session_id"] = str(session_id)
    return payload


def current_tool_agent_id(default: str) -> str:
    return _current_tool_agent_id.get() or default


def attributed_tool(spec: ToolSpec, agent_id: str) -> ToolSpec:
    """包一层共享 ToolSpec，让工具内部发起的 infra 调用归因到调用方模块。"""

    async def _handler(args: dict[str, Any]) -> dict[str, Any]:
        token = _current_tool_agent_id.set(agent_id)
        try:
            return await spec.handler(args)
        finally:
            _current_tool_agent_id.reset(token)

    return ToolSpec(
        name=spec.name,
        description=spec.description,
        input_schema=spec.input_schema,
        handler=_handler,
        stream_as=spec.stream_as,
    )


def attribution_env(
    agent_id: str,
    *,
    skill_id: str = "",
    session_id: str | int | None = None,
) -> dict[str, str]:
    """暴露给 Claude SDK 子进程的归因 env（proxy 侧按 user agent 统计）。"""
    env = {
        "AMBI_INFRA_AGENT_ID": agent_id,
        "AMBI_INFRA_SKILL_ID": skill_id,
        "CLAUDE_AGENT_SDK_CLIENT_APP": f"{agent_id}/{skill_id}" if skill_id else agent_id,
    }
    if session_id is not None and str(session_id):
        env["AMBI_INFRA_SESSION_ID"] = str(session_id)
    return env


def sdk_agent_id_for_session_suffix(session_suffix: str) -> str:
    """SDK session suffix → 稳定的 ambi-infra 模块标签。
    本仓库按流水线阶段起 suffix（如 "fix" / "verify"），直接映射成 self_working_<suffix>。"""
    suffix = session_suffix or ""
    return f"self_working_{suffix}" if suffix else "self_working"
