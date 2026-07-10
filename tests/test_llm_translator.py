"""translator 回归（迁自 ambi-agent tests/test_translator_dedup.py）——
stream 路径跟 AssistantMessage 兜底不能重复 yield；文本兜底只补缺的尾巴。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import pytest

from app.core.llm.base import (
    CardEnd,
    CardStart,
    RunFinished,
    TextDelta,
    TextEnd,
    TextStart,
    ThinkingDelta,
    ThinkingEnd,
    ThinkingStart,
    ToolArgs,
    ToolEnd,
    ToolStart,
)
from app.core.llm.claude.translator import translate_messages

# ──────────────────────────────────────────────────────────────────
# Fake SDK message types（简化版，够 translator 取字段就行）
# ──────────────────────────────────────────────────────────────────


@dataclass
class FakeStreamEvent:
    """模拟 claude_agent_sdk.types.StreamEvent 的 .event dict。"""

    event: dict


@dataclass
class FakeToolUseBlock:
    """模拟 ToolUseBlock(id, name, input)。"""

    id: str
    name: str
    input: dict


class FakeAssistantMessage:
    """模拟 AssistantMessage(content)。translator 用 isinstance 检查类型，
    我们 monkeypatch sdk types 让它当 AssistantMessage 看待。"""

    def __init__(self, content: list[Any]):
        self.content = content


@dataclass
class FakeResultMessage:
    subtype: str = "success"
    duration_ms: int = 0
    duration_api_ms: int = 0
    is_error: bool = False
    num_turns: int = 1
    session_id: str = "session_test"
    stop_reason: str | None = None
    total_cost_usd: float | None = None
    usage: dict[str, Any] | None = None
    result: str | None = None
    structured_output: Any = None
    model_usage: dict[str, Any] | None = None
    permission_denials: list[Any] | None = None
    deferred_tool_use: Any = None
    errors: list[str] | None = None
    api_error_status: int | None = None
    uuid: str | None = None


@pytest.fixture(autouse=True)
def _patch_sdk_types(monkeypatch):
    """把 translator import 的 SDK 类替换成 fake，这样 isinstance 检查能命中。"""
    from app.core.llm.claude import translator as tr

    monkeypatch.setattr(tr, "StreamEvent", FakeStreamEvent)
    monkeypatch.setattr(tr, "AssistantMessage", FakeAssistantMessage)
    monkeypatch.setattr(tr, "ToolUseBlock", FakeToolUseBlock)
    monkeypatch.setattr(tr, "ResultMessage", FakeResultMessage)
    yield


def _text_block_start(idx: int = 0) -> FakeStreamEvent:
    return FakeStreamEvent({"type": "content_block_start", "index": idx, "content_block": {"type": "text"}})


def _text_delta(text: str, idx: int = 0) -> FakeStreamEvent:
    return FakeStreamEvent(
        {"type": "content_block_delta", "index": idx, "delta": {"type": "text_delta", "text": text}}
    )


def _joined_text(events: list) -> str:
    return "".join(e.delta for e in events if isinstance(e, TextDelta))


async def _drain(msgs: list[Any]) -> list:
    async def gen() -> AsyncIterator[Any]:
        for m in msgs:
            yield m

    return [ev async for ev in translate_messages(gen(), msg_id=1)]


# ──────────────────────────────────────────────────────────────────
# tool 去重
# ──────────────────────────────────────────────────────────────────


@pytest.mark.unit
async def test_result_message_usage_is_preserved_on_run_finished():
    events = await _drain(
        [
            FakeResultMessage(
                duration_ms=1234,
                duration_api_ms=1000,
                total_cost_usd=0.0123,
                usage={
                    "input_tokens": 100,
                    "output_tokens": 20,
                    "cache_creation_input_tokens": 5,
                    "cache_read_input_tokens": 50,
                },
                model_usage={"claude-test": {"input_tokens": 100, "output_tokens": 20}},
            )
        ]
    )

    assert len(events) == 1
    assert isinstance(events[0], RunFinished)
    assert events[0].usage["input_tokens"] == 100
    assert events[0].model_usage["claude-test"]["output_tokens"] == 20
    assert events[0].total_cost_usd == 0.0123
    assert events[0].duration_ms == 1234
    assert events[0].num_turns == 1
    assert events[0].session_id == "session_test"


@pytest.mark.unit
async def test_tool_call_not_duplicated_when_both_stream_and_assistant_message():
    """stream 跟 AssistantMessage 同时来同一个 tool_use_id → 只 yield 一组事件。"""
    msgs = [
        FakeStreamEvent(
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "tool_use", "id": "toolu_01ABC", "name": "Write"},
            }
        ),
        FakeStreamEvent(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": '{"file":'},
            }
        ),
        FakeStreamEvent(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": '"x.md"}'},
            }
        ),
        FakeStreamEvent({"type": "content_block_stop", "index": 0}),
        # 兜底 AssistantMessage 也含同一个 tool_use（id 相同）→ 应被跳过
        FakeAssistantMessage(
            content=[
                FakeToolUseBlock(id="toolu_01ABC", name="Write", input={"file": "x.md"}),
            ]
        ),
    ]
    events = await _drain(msgs)
    starts = [e for e in events if isinstance(e, ToolStart)]
    ends = [e for e in events if isinstance(e, ToolEnd)]
    assert len(starts) == 1, f"expected 1 ToolStart, got {len(starts)}: {events}"
    assert len(ends) == 1, f"expected 1 ToolEnd, got {len(ends)}: {events}"
    assert starts[0].tool_name == "Write"


@pytest.mark.unit
async def test_tool_call_fallback_fires_when_stream_missing():
    """SDK 漏发 stream content_block_start，只有 AssistantMessage 兜底带 tool block，
    去重表里没该 id → 应正常 yield Start/Args/End。"""
    msgs = [
        FakeAssistantMessage(
            content=[
                FakeToolUseBlock(id="toolu_01XYZ", name="Read", input={"file_path": "/tmp/x"}),
            ]
        ),
    ]
    events = await _drain(msgs)
    starts = [e for e in events if isinstance(e, ToolStart)]
    args = [e for e in events if isinstance(e, ToolArgs)]
    ends = [e for e in events if isinstance(e, ToolEnd)]
    assert len(starts) == 1
    assert len(args) == 1
    assert len(ends) == 1
    assert starts[0].tool_name == "Read"
    assert "/tmp/x" in args[0].delta


@pytest.mark.unit
async def test_dedup_survives_multiple_assistant_messages():
    """多条 AssistantMessage 顺序到达，后到的不能重发旧 block（emitted_block_ids 永不清空）。"""
    msgs = [
        FakeStreamEvent(
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "tool_use", "id": "toolu_X", "name": "Bash"},
            }
        ),
        FakeStreamEvent({"type": "content_block_stop", "index": 0}),
        FakeAssistantMessage(content=[FakeToolUseBlock(id="toolu_X", name="Bash", input={"cmd": "ls"})]),
        FakeAssistantMessage(content=[FakeToolUseBlock(id="toolu_X", name="Bash", input={"cmd": "ls"})]),
    ]
    events = await _drain(msgs)
    ends = [e for e in events if isinstance(e, ToolEnd)]
    assert len(ends) == 1, f"expected dedup, got {len(ends)} ToolEnd events"


@pytest.mark.unit
async def test_thinking_not_duplicated_when_both_stream_and_assistant_message():
    """ThinkingBlock 没 block.id 可去重 → 兜底跳过 ThinkingBlock，跟 TextBlock 同模式。"""
    from claude_agent_sdk.types import ThinkingBlock

    msgs = [
        FakeStreamEvent({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking"}}),
        FakeStreamEvent(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "thinking_delta", "thinking": "Let me think about this..."},
            }
        ),
        FakeStreamEvent({"type": "content_block_stop", "index": 0}),
        FakeAssistantMessage(content=[ThinkingBlock(thinking="Let me think about this...", signature="")]),
    ]
    events = await _drain(msgs)
    assert sum(isinstance(e, ThinkingStart) for e in events) == 1
    assert sum(isinstance(e, ThinkingDelta) for e in events) == 1
    assert sum(isinstance(e, ThinkingEnd) for e in events) == 1


@pytest.mark.unit
async def test_card_block_also_deduped():
    """stream_as=card 类型工具，stream + AssistantMessage 同 id 也应去重。"""
    msgs = [
        FakeStreamEvent(
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "tool_use", "id": "toolu_card1", "name": "emit_card"},
            }
        ),
        FakeStreamEvent(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {
                    "type": "input_json_delta",
                    "partial_json": '{"type":"TaskCard","dataSource":{"id_str":"a1b2c3d4e5"}}',
                },
            }
        ),
        FakeStreamEvent({"type": "content_block_stop", "index": 0}),
        FakeAssistantMessage(
            content=[
                FakeToolUseBlock(
                    id="toolu_card1", name="emit_card", input={"type": "TaskCard", "dataSource": {"id_str": "a1b2c3d4e5"}}
                ),
            ]
        ),
    ]

    async def gen():
        for m in msgs:
            yield m

    events = [ev async for ev in translate_messages(gen(), msg_id=1, stream_as_map={"emit_card": "card"})]
    starts = [e for e in events if isinstance(e, CardStart)]
    ends = [e for e in events if isinstance(e, CardEnd)]
    assert len(starts) == 1
    assert len(ends) == 1
    assert starts[0].card_type == "TaskCard"


# ──────────────────────────────────────────────────────────────────
# 文本兜底：比"已流式文本"和最终全文，只补缺的尾巴
# ──────────────────────────────────────────────────────────────────


@pytest.mark.unit
async def test_text_partial_stream_then_full_message_emits_tail():
    """**核心回归**：长输出 + prompt cache 半命中 → 流式只吐前缀，完整全文在最终
    AssistantMessage。应补出缺的尾巴，拼回全文。"""
    from claude_agent_sdk.types import TextBlock

    full = '{"title":"会议","summary":"分工对齐","insights":"很长的内容……尾巴在这"}'
    streamed = full[:30]  # 只流式了前 30 字符，JSON 还没收尾
    msgs = [
        _text_block_start(),
        _text_delta(streamed),
        FakeStreamEvent({"type": "content_block_stop", "index": 0}),
        FakeAssistantMessage(content=[TextBlock(text=full)]),
    ]
    events = await _drain(msgs)
    assert _joined_text(events) == full, "流一半时应补出尾巴拼回完整 JSON"


@pytest.mark.unit
async def test_text_full_stream_no_duplicate():
    """全程流式 + 最终消息文本一致 → 不重复补发（零重复）。"""
    from claude_agent_sdk.types import TextBlock

    full = "完整的一段流式文本，全都走了 delta。"
    msgs = [
        _text_block_start(),
        _text_delta(full),
        FakeStreamEvent({"type": "content_block_stop", "index": 0}),
        FakeAssistantMessage(content=[TextBlock(text=full)]),
    ]
    events = await _drain(msgs)
    assert _joined_text(events) == full, "全流式不该把文本发两遍"
    assert sum(isinstance(e, TextStart) for e in events) == 1
    assert sum(isinstance(e, TextEnd) for e in events) == 1


@pytest.mark.unit
async def test_text_no_stream_full_fallback():
    """完全没流式（重度命中 prompt cache，整段当一条 AssistantMessage）→ 补整段。"""
    from claude_agent_sdk.types import TextBlock

    full = "整段没走 stream，只在 AssistantMessage 里。"
    msgs = [FakeAssistantMessage(content=[TextBlock(text=full)])]
    events = await _drain(msgs)
    assert _joined_text(events) == full, "没流式时应整段兜底补发"


@pytest.mark.unit
async def test_text_fallback_emits_when_only_message_level_stream():
    """SDK 发了 message 级 stream event（message_start/stop），但文本内容完全没走
    stream → 必须按"文本有没有流式过"判定补发，不能被 message 级 event 挡住。"""
    from claude_agent_sdk.types import TextBlock

    msgs = [
        FakeStreamEvent({"type": "message_start"}),
        FakeStreamEvent({"type": "message_stop"}),
        FakeAssistantMessage(content=[TextBlock(text='{"summary":"real recap"}')]),
    ]
    events = await _drain(msgs)
    assert sum(isinstance(e, TextStart) for e in events) == 1
    assert _joined_text(events) == '{"summary":"real recap"}'
