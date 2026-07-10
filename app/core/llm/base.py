"""LLM 事件类型 + 客户端 Protocol + 跨 SDK 工具描述（迁自 ambi-agent app/core/llm/base.py）。

PersistentLLMClient（streaming input 模式）：每 session 一个常驻进程，
- reconnect(system_prompt, tools) 建立/重建连接（skill 装入 / system_prompt 变化 / tools 变化时调）
- submit_turn(msg_id, user_message) 推一条 user message，按 LLMEvent 翻译完整 turn 输出
- interrupt() / disconnect()

ToolSpec 是跨 SDK 中立的自定义工具描述：业务层只定义 ToolSpec，各 SDK
实现（claude / 未来 codex）各自把它转成自己的注册形式（Claude → in-process MCP）。

LLMEvent 是中立中间表示：Text / Tool / Thinking / Card / RunFinished。Card 沿自
ambi-agent 的 A2UI 卡片体系（translator 按 stream_as 识别），本仓库暂无卡片消费方，
保留机制以保持 translator 逻辑与 ambi-agent 一致。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

# ─────────────────────────────────────────────────────────────────────────────
# 工具描述（跨 SDK 中立）
# ─────────────────────────────────────────────────────────────────────────────


ToolHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class ToolSpec:
    """LLM 自定义工具的中立描述。

    业务层产此对象，SDK 实现层负责把它转成自己的工具注册形式：
    - Claude SDK：转成 in-process MCP server（`create_sdk_mcp_server` + `@tool`）

    `name` 是 LLM 视角的"业务名"。注：Claude SDK 实际暴露给 LLM 时会加 `mcp__<server>__`
    前缀，只是底层的命名空间，业务侧都看 `name`。
    """

    name: str
    description: str
    input_schema: dict[str, type] | dict[str, Any]
    handler: ToolHandler
    # 流式转译标记：None=常规 ToolStart/Args/End 事件；"card"=转成 CardStart/Args/End
    # SDK translator 据此决定如何翻译该 tool 调用的消息流。
    stream_as: str | None = None


# ─────────────────────────────────────────────────────────────────────────────
# 中央 tool 注册表
#
# 各 service 在自己的 init() 里调 register_tool(SPEC)，把 ToolSpec 加进来。
# 调用方在 reconnect 时用 get_registered_tools() 统一拿出来传给 client，client 再按
# 当前 SDK 的注册口消化。这样运行时不感知"哪些 service 提供了什么 tool"，service 自治。
# ─────────────────────────────────────────────────────────────────────────────


_REGISTERED_TOOLS: list[ToolSpec] = []


def register_tool(spec: ToolSpec) -> None:
    """注册一个 ToolSpec 到全局工具表。在 service 的 init() 里调。
    幂等：同 name 重复注册时**覆盖**旧的（让 service init 可重跑，例如测试 fixture
    多次 setup 不抛）。"""
    for i, s in enumerate(_REGISTERED_TOOLS):
        if s.name == spec.name:
            _REGISTERED_TOOLS[i] = spec
            return
    _REGISTERED_TOOLS.append(spec)


def get_registered_tools() -> list[ToolSpec]:
    """reconnect 时拿当前所有已注册 tools。返回 list 拷贝，调用方不要直接改。"""
    return list(_REGISTERED_TOOLS)


def resolve_ambi_tool_names(allowed: set[str] | list[str] | None) -> set[str]:
    """给定 allow-list（None=不限），返回某 agent 真正可用的 ambi 工具名集合
    = 已注册工具名 ∩ allowed。供 prompt 注入按"这个 agent 真挂了哪些工具"过滤。"""
    names = {t.name for t in _REGISTERED_TOOLS}
    if allowed is None:
        return names
    return names & set(allowed)


# ─────────────────────────────────────────────────────────────────────────────
# LLM 事件类型（中立中间表示）
# ─────────────────────────────────────────────────────────────────────────────


class LLMEvent:
    pass


class TextStart(LLMEvent):
    def __init__(self, message_id: str):
        self.message_id = message_id


class TextDelta(LLMEvent):
    def __init__(self, message_id: str, delta: str):
        self.message_id = message_id
        self.delta = delta


class TextEnd(LLMEvent):
    def __init__(self, message_id: str):
        self.message_id = message_id


class ToolStart(LLMEvent):
    def __init__(self, tool_call_id: str, tool_name: str):
        self.tool_call_id = tool_call_id
        self.tool_name = tool_name


class ToolArgs(LLMEvent):
    def __init__(self, tool_call_id: str, delta: str):
        self.tool_call_id = tool_call_id
        self.delta = delta


class ToolEnd(LLMEvent):
    def __init__(self, tool_call_id: str):
        self.tool_call_id = tool_call_id


class ThinkingStart(LLMEvent):
    def __init__(self, message_id: str):
        self.message_id = message_id


class ThinkingDelta(LLMEvent):
    def __init__(self, message_id: str, delta: str):
        self.message_id = message_id
        self.delta = delta


class ThinkingEnd(LLMEvent):
    def __init__(self, message_id: str):
        self.message_id = message_id


class CardStart(LLMEvent):
    """卡片开始流式输出。card_id 跟 text/tool 共享同一个 msg_index 计数。

    card_type 由 SDK 翻译层从 partial input_json 里 extract（LLM 通常把 type 字段
    放在最前面）；拿不到时为空字符串。"""

    def __init__(self, card_id: str, card_type: str = ""):
        self.card_id = card_id
        self.card_type = card_type


class CardArgs(LLMEvent):
    """卡片完整 JSON 的 partial 字符串 delta。消费方在 CardEnd 时整段 parse。"""

    def __init__(self, card_id: str, delta: str):
        self.card_id = card_id
        self.delta = delta


class CardEnd(LLMEvent):
    def __init__(self, card_id: str):
        self.card_id = card_id


class RunFinished(LLMEvent):
    def __init__(
        self,
        outcome: str = "success",
        message: str = "",
        *,
        usage: dict[str, Any] | None = None,
        last_call_usage: dict[str, Any] | None = None,
        model_usage: dict[str, Any] | None = None,
        total_cost_usd: float | None = None,
        duration_ms: int | None = None,
        duration_api_ms: int | None = None,
        num_turns: int | None = None,
        session_id: str | None = None,
    ):
        self.outcome = outcome  # "success" | "error"
        self.message = message  # outcome=error 时填错误描述
        self.usage = usage  # SDK 聚合：turn 内多次 API call 的 sum（计费口径）
        # turn 内**最后一次** API call 的 usage = session 当前真实 context 大小。
        # 带工具的 turn 有 2-N 次 call，sum 会把 context 高估 N 倍 —— 容量判断用这个。
        self.last_call_usage = last_call_usage
        self.model_usage = model_usage
        self.total_cost_usd = total_cost_usd
        self.duration_ms = duration_ms
        self.duration_api_ms = duration_api_ms
        self.num_turns = num_turns
        self.session_id = session_id


# ─────────────────────────────────────────────────────────────────────────────
# 客户端 Protocol
# ─────────────────────────────────────────────────────────────────────────────


class PersistentLLMClient(Protocol):
    """每 session 一实例的常驻客户端。调用方内串行调用。"""

    async def reconnect(
        self,
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        session_generation: int = 0,
        attribution_agent_id: str | None = None,
    ) -> None: ...
    def submit_turn(self, msg_id: int, user_message: str | list[dict]) -> AsyncIterator[LLMEvent]: ...
    # `user_message` 可以是纯文本 str，也可以是 Anthropic content blocks list
    # （含 image block 时走多模态），交给 LLM 客户端解释。
    async def interrupt(self) -> None: ...
    async def disconnect(self) -> None: ...
    def is_connected(self) -> bool: ...
