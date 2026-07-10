"""SDK 消息流 → LLMEvent 流的翻译器（迁自 ambi-agent，逻辑未改）。

输入：claude_agent_sdk 一个 turn 的 message 流（StreamEvent / AssistantMessage / ResultMessage）。
输出：归一化的 LLMEvent 流（Text / Tool / Thinking / Card / RunFinished）。

`stream_as_map` 控制某些 tool 调用如何翻译：
- 名字在 map 里且 value=="card" → 截走，转 CardStart/Args/End
- 否则按常规 tool 调用，转 ToolStart/Args/End
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterable, AsyncIterator

from claude_agent_sdk.types import (
    AssistantMessage,
    ResultMessage,
    StreamEvent,
    TextBlock,
    ThinkingBlock,
    ToolUseBlock,
)

from app.core.llm.base import (
    CardArgs,
    CardEnd,
    CardStart,
    LLMEvent,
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

# 匹配 partial JSON 里完整闭合的 "type":"<value>" 片段（中间允许任意空白）
_TYPE_RE = re.compile(r'"type"\s*:\s*"([^"\\]*)"')


def _extract_card_type(partial_json: str) -> str | None:
    """从累积的 partial input_json 字符串里 try-parse 出 type 字段。
    LLM 通常按字段顺序输出，我们引导它把 type 放第一。
    若 type 在尾部 → 要等到 stop 才能拿到，消费方仍能从 args 流里 parse 出。"""
    m = _TYPE_RE.search(partial_json)
    return m.group(1) if m else None


async def translate_messages(
    messages: AsyncIterable,
    msg_id: int,
    stream_as_map: dict[str, str] | None = None,
) -> AsyncIterator[LLMEvent]:
    """把 SDK 一个 turn 的 message 流翻译成 LLMEvent 流。

    `stream_as_map`：tool_name → stream_as 模式（"card" 等）。命中"card"的 tool 调用
    转成 CardStart/Args/End 而非 ToolStart/Args/End。

    异常会被外层调用方捕获并补 RunFinished("error")，这里不处理。
    """
    stream_as_map = stream_as_map or {}
    msg_index = 0
    text_block_msgids: dict[int, str] = {}
    tool_block_ids: dict[int, str] = {}
    thinking_block_msgids: dict[int, str] = {}
    last_call_usage: dict | None = None  # 最后一次 API call 的 usage（真实 context 口径）
    # 截走转 card 事件的 block: idx → card_id
    card_block_ids: dict[int, str] = {}
    # CardStart 延迟发送状态机：
    #   card_pending[idx] = 累积的 partial input_json，等扫到 "type":"..." 后 flush
    #   一旦发了 CardStart，从 card_pending 里 pop，后续直接走 CardArgs
    card_pending: dict[int, str] = {}
    # 已发送过 Start/End 事件的 Anthropic block id（tool_use_id / 暂时复用同一集合给 card）
    # —— stream 跟 AssistantMessage 兜底两条路径靠这个去重，比按 position idx 稳定：
    # SDK 偶尔多发 AssistantMessage / seen_block_indices.clear() 边界对不齐时，
    # position idx 会误放兜底分支重复 yield ToolStart/Args/End，导致消费方拿到
    # 重复 tool_call event。block id 是 Anthropic 全局唯一（toolu_XXX），稳。
    emitted_block_ids: set[str] = set()
    # 本轮已流式吐出的**文本**累积（每条 text_delta 追加）。用它跟最终 AssistantMessage
    # 全文比长度，补发流式漏掉的尾巴 —— 覆盖三种情况（替代旧的 text_streamed 布尔一刀切）：
    #   全流式     → streamed_text == 全文 → 不补（零重复）
    #   完全没流式 → streamed_text == "" → 补整段（重度命中 prompt cache 的快响应，
    #                SDK 把整段当一条 AssistantMessage 返回、文本不走 stream）
    #   流了一半   → streamed_text 是全文前缀 → 补缺的尾巴（长输出 + 缓存半命中：前缀走
    #                stream、命中部分只在最终 message 给。旧布尔会当"流过"→跳兜底→整段被截断）
    # **不能用"有没有任何 stream event"判**：SDK 的 message_start/stop 等 message 级 event
    # 恒有，会让判据永远成立。
    streamed_text = ""

    async for message in messages:
        if isinstance(message, StreamEvent):
            ev = message.event
            et = ev.get("type")
            if et == "content_block_start":
                idx = ev.get("index")
                cb = ev.get("content_block", {})
                cb_type = cb.get("type")
                block_id = cb.get("id", "")
                if cb_type == "text":
                    message_id = f"{msg_id}-{msg_index}"
                    msg_index += 1
                    text_block_msgids[idx] = message_id
                    yield TextStart(message_id)
                elif cb_type == "tool_use":
                    tool_name = cb.get("name", "")
                    if stream_as_map.get(tool_name) == "card":
                        # 截走转 card 事件流。CardStart 延迟到拿到 type 字段才发，
                        # 此时只占住 card_id 跟 pending buffer。
                        card_id = f"{msg_id}-{msg_index}"
                        msg_index += 1
                        card_block_ids[idx] = card_id
                        card_pending[idx] = ""
                        if block_id:
                            emitted_block_ids.add(block_id)
                    else:
                        tool_call_id = f"{msg_id}-{msg_index}-{block_id}"
                        msg_index += 1
                        tool_block_ids[idx] = tool_call_id
                        if block_id:
                            emitted_block_ids.add(block_id)
                        yield ToolStart(tool_call_id, tool_name)
                elif cb_type == "thinking":
                    message_id = f"{msg_id}-{msg_index}"
                    msg_index += 1
                    thinking_block_msgids[idx] = message_id
                    yield ThinkingStart(message_id)
            elif et == "content_block_delta":
                idx = ev.get("index")
                delta = ev.get("delta", {})
                dt = delta.get("type")
                if dt == "text_delta":
                    mid = text_block_msgids.get(idx)
                    if mid:
                        t = delta.get("text", "")
                        streamed_text += t
                        yield TextDelta(mid, t)
                elif dt == "input_json_delta":
                    partial = delta.get("partial_json", "")
                    if idx in card_block_ids:
                        card_id = card_block_ids[idx]
                        # 还没发 CardStart → 累积，扫到 type 才 flush
                        if idx in card_pending:
                            card_pending[idx] += partial
                            card_type = _extract_card_type(card_pending[idx])
                            if card_type:
                                buffered = card_pending.pop(idx)
                                yield CardStart(card_id, card_type=card_type)
                                if buffered:
                                    yield CardArgs(card_id, buffered)
                        else:
                            yield CardArgs(card_id, partial)
                    else:
                        tcid = tool_block_ids.get(idx)
                        if tcid:
                            yield ToolArgs(tcid, partial)
                elif dt == "thinking_delta":
                    mid = thinking_block_msgids.get(idx)
                    if mid:
                        yield ThinkingDelta(mid, delta.get("thinking", ""))
            elif et == "content_block_stop":
                idx = ev.get("index")
                if idx in text_block_msgids:
                    yield TextEnd(text_block_msgids.pop(idx))
                elif idx in card_block_ids:
                    card_id = card_block_ids.pop(idx)
                    # 兜底：整个 block 跑完了 type 还没被 extract（LLM 把 type 放尾部）
                    # → 此刻整段 buffered 已包含 type，直接 parse + flush
                    if idx in card_pending:
                        buffered = card_pending.pop(idx)
                        card_type = _extract_card_type(buffered) or ""
                        yield CardStart(card_id, card_type=card_type)
                        if buffered:
                            yield CardArgs(card_id, buffered)
                    yield CardEnd(card_id)
                elif idx in tool_block_ids:
                    yield ToolEnd(tool_block_ids.pop(idx))
                elif idx in thinking_block_msgids:
                    yield ThinkingEnd(thinking_block_msgids.pop(idx))

        elif isinstance(message, AssistantMessage):
            if getattr(message, "usage", None):
                last_call_usage = message.usage  # 持续覆盖，留下的是最后一次 call 的
            # 兜底：partial 流没覆盖到的 block（SDK 偶尔不发 stream event）。
            #
            # **文本兜底：比"已流式文本"和最终全文，只补缺的尾巴**（不再用 text_streamed 布尔
            # 一刀切）。这样三种情况都对：全流式→无尾巴不补（零重复）；完全没流式（重度命中
            # prompt cache 的快响应）→整段补；**流了一半**（长输出 + 缓存半命中，前缀走 stream、
            # 命中部分只在最终 message 给）→补缺的那截。旧逻辑在"流了一半"时会当"流过"跳兜底，
            # 导致整段 JSON 被截在中间、parse 失败。
            #
            # **ThinkingBlock 仍不走兜底**（没稳定去重键，且漏发影响小）。
            # **ToolUseBlock 走兜底** —— stream 偶尔会漏（尤其 LLM Proxy 截断时），
            # 靠 block.id（Anthropic 全局唯一 toolu_XXX）跟 emitted_block_ids 去重。
            msg_text = "".join(getattr(b, "text", "") or "" for b in message.content if isinstance(b, TextBlock))
            if msg_text and msg_text != streamed_text:
                if msg_text.startswith(streamed_text):
                    missing = msg_text[len(streamed_text):]  # 漏掉的尾巴（完全没流式时=整段）
                elif not streamed_text:
                    missing = msg_text
                else:
                    missing = ""  # 流式文本不是最终全文的前缀（罕见乱序）→ 不补，避免 garbled 双发
                if missing:
                    mid = f"{msg_id}-{msg_index}"
                    msg_index += 1
                    yield TextStart(mid)
                    yield TextDelta(mid, missing)
                    yield TextEnd(mid)

            for block in message.content:
                if isinstance(block, TextBlock):
                    continue  # 文本已在上面统一兜底（补尾巴），循环里不再处理
                if isinstance(block, ThinkingBlock):
                    # 跳过，见上面注释 —— 跟 TextBlock 同处理：stream 不漏，兜底
                    # 会跟 stream 重复发出两条相同 ThinkingStart/Delta/End。
                    continue
                if isinstance(block, ToolUseBlock):
                    if block.id and block.id in emitted_block_ids:
                        continue  # stream 路径已经发过 Start/Args/End，跳过
                    if stream_as_map.get(block.name) == "card":
                        cid = f"{msg_id}-{msg_index}"
                        msg_index += 1
                        # 兜底分支：block.input 是完整 dict，直接拿 type 字段
                        card_type = str(block.input.get("type", "") or "")
                        yield CardStart(cid, card_type=card_type)
                        yield CardArgs(cid, json.dumps(block.input, ensure_ascii=False))
                        yield CardEnd(cid)
                    else:
                        tcid = f"{msg_id}-{msg_index}-{block.id}"
                        msg_index += 1
                        yield ToolStart(tcid, block.name)
                        yield ToolArgs(tcid, json.dumps(block.input, ensure_ascii=False))
                        yield ToolEnd(tcid)
                    if block.id:
                        emitted_block_ids.add(block.id)

        elif isinstance(message, ResultMessage):
            usage_kwargs = {
                "usage": message.usage,
                "last_call_usage": last_call_usage,
                "model_usage": message.model_usage,
                "total_cost_usd": message.total_cost_usd,
                "duration_ms": message.duration_ms,
                "duration_api_ms": message.duration_api_ms,
                "num_turns": message.num_turns,
                "session_id": message.session_id,
            }
            if message.is_error:
                msg = (message.result or "").strip()
                if not msg and message.errors:
                    msg = "; ".join(str(e) for e in message.errors)
                if not msg:
                    msg = f"upstream returned is_error (api_error_status={message.api_error_status})"
                yield RunFinished("error", msg, **usage_kwargs)
            else:
                yield RunFinished("success", **usage_kwargs)
            return  # receive_response 已经在 ResultMessage 处自终止，这里 return 双保险
