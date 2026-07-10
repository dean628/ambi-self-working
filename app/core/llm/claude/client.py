"""Claude Agent SDK 常驻客户端（迁自 ambi-agent，chat_id → session_key，加 cwd 覆盖）。

一 session 一进程：connect 时拉起 SDK 子进程，保持持久连接；后续每个 turn 通过
`submit_turn()` 把 user message 推进去，receive_response() 自动按 ResultMessage 终止。
好处：prompt cache 持续命中、可以"边做边输入"（队列由上层调用方串行喂入）。

session-id / 路径工具见 session.py；ClaudeAgentOptions 构造见 options.py。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable

from claude_agent_sdk import ClaudeSDKClient

from app.core.llm.base import LLMEvent, RunFinished, ToolSpec
from app.core.llm.claude.options import _build_options
from app.core.llm.claude.translator import translate_messages
from app.utils.logger import get_logger

logger = get_logger(__name__)


async def _content_blocks_to_async_iter(content_blocks: Iterable[dict]):
    """把 content blocks list 包成 SDK.query 期望的 AsyncIterable[message dict]。
    单条 user message，content 是 blocks 列表（支持 text + image 混合）。"""
    yield {
        "type": "user",
        "message": {"role": "user", "content": list(content_blocks)},
        "parent_tool_use_id": None,
    }


class PersistentClaudeClient:
    """一个 (session_key, session_suffix) 一实例。reconnect 建立 SDK 子进程长连，
    submit_turn 推一条 user message。

    `session_suffix` 用来在同 key 下开多条独立 session（如流水线的 fix / verify
    两个 agent），两条 conversation history 物理隔离，SDK jsonl 文件各自独立。"""

    def __init__(self, session_key: str, session_suffix: str = "") -> None:
        self.session_key = session_key
        self.session_suffix = session_suffix
        # 最近一次 reconnect 用的模型（供 cache 命中日志标注；None=default_model）
        self._model: str | None = None
        self._client: ClaudeSDKClient | None = None
        self._current_system_prompt: str = ""
        # 当前连接已注册的工具 spec list。translator 据 stream_as 判定是否截走。
        self._tool_specs: list[ToolSpec] = []

    def is_connected(self) -> bool:
        return self._client is not None

    async def reconnect(
        self,
        system_prompt: str,
        tools: list[ToolSpec] | None = None,
        allowed_skills: list[str] | None = None,
        allowed_tools: list[str] | None = None,
        session_generation: int = 0,
        model: str | None = None,
        builtin_tools: list[str] | None = None,
        system_prompt_preset: bool = True,
        thinking: str = "disabled",
        thinking_budget: int = 0,
        attribution_agent_id: str | None = None,
        cwd: str | None = None,
    ) -> None:
        """先 disconnect 旧连接（如有），再用新 options 连接。
        system_prompt / tools / allowed_skills / allowed_tools 在 SDK options 里固化，
        必须重连才能变更。

        - allowed_skills=None → SDK 默认 "all"（cwd/.claude/skills/ 下全部）
        - allowed_skills=list[str] → 仅这些 skill 挂载
        - allowed_tools=None → 走默认（基础 tool + 自动加 MCP 通配）
        - allowed_tools=list[str] → 完全替换默认列表
        - builtin_tools=None → SDK 默认（claude_code 全套内置工具）
        - builtin_tools=list[str] → 只装这些内置工具（[]=全部不装，工具 schema 不进 prompt）
        - system_prompt_preset=False → system_prompt 作为完整 system prompt（不带
          claude_code preset 前缀）；判断型后台 agent 用它把 prompt 前缀降到最小
        - cwd=None → workspace；修 bug 时传目标仓库路径，agent 直接工作在该仓库
        """
        import time as _time

        t_dc = _time.monotonic()
        await self.disconnect()
        dc_ms = int((_time.monotonic() - t_dc) * 1000)
        tool_specs = list(tools or [])
        options = _build_options(
            self.session_key,
            system_prompt,
            tool_specs,
            session_suffix=self.session_suffix,
            allowed_skills=allowed_skills,
            allowed_tools_override=allowed_tools,
            session_generation=session_generation,
            model=model,
            builtin_tools=builtin_tools,
            system_prompt_preset=system_prompt_preset,
            thinking=thinking,
            thinking_budget=thinking_budget,
            attribution_agent_id=attribution_agent_id,
            cwd=cwd,
        )
        client = ClaudeSDKClient(options=options)
        t_conn = _time.monotonic()
        await client.connect()  # 不传 prompt → streaming input 模式
        conn_ms = int((_time.monotonic() - t_conn) * 1000)
        self._client = client
        self._current_system_prompt = system_prompt
        self._tool_specs = tool_specs
        self._model = model
        # 排查"LLM 完全没遵循 prompt"类问题：确认 sys_prompt 真到了 SDK + tools 真注册
        logger.info(
            f"PersistentClaudeClient(session={self.session_key} gen={session_generation}) connected "
            f"(disconnect={dc_ms}ms, connect={conn_ms}ms, "
            f"sys_prompt len={len(system_prompt)}, head={system_prompt[:200]!r}, "
            f"tools={[s.name for s in tool_specs]})"
        )

    def current_system_prompt(self) -> str:
        return self._current_system_prompt

    def _stream_as_map(self) -> dict[str, str]:
        """SDK 暴露给 LLM 的 tool 名（`mcp__ambi__<name>`）→ spec.stream_as 映射。
        translator 拿这个 map 判定"这个 tool 调用要不要截走转 CardStart/Args/End"。"""
        return {f"mcp__ambi__{s.name}": s.stream_as for s in self._tool_specs if s.stream_as}

    async def submit_turn(self, msg_id: int, user_message: str | list[dict]) -> AsyncIterator[LLMEvent]:
        """user_message:
        - str  → SDK 走纯文本路径（content=string）
        - list[dict] → Anthropic content blocks（混合 text + image），SDK 走多模态路径
          每个 dict 形如 {"type":"text","text":...} 或
          {"type":"image","source":{"type":"base64","media_type":"image/jpeg","data":...}}。
        """
        if self._client is None:
            raise RuntimeError(f"PersistentClaudeClient(session={self.session_key}) not connected")
        if isinstance(user_message, str):
            await self._client.query(user_message)
        else:
            await self._client.query(_content_blocks_to_async_iter(user_message))
        async for ev in translate_messages(
            self._client.receive_response(),
            msg_id,
            stream_as_map=self._stream_as_map(),
        ):
            if isinstance(ev, RunFinished):
                self._log_cache_usage(msg_id, ev.usage)
            yield ev

    def _log_cache_usage(self, msg_id: int, usage: dict | None) -> None:
        """所有 LLM 调用都过 submit_turn —— 在此集中打一处 prompt cache 命中统计，
        无需各 call site 自己埋点。usage 取自 SDK ResultMessage，字段：fresh=未命中新增输入，
        cache_r=命中（读 cache），cache_w=未命中写入。hit% = cache_r / 总输入。"""
        u = usage or {}
        cache_r = int(u.get("cache_read_input_tokens") or 0)
        cache_w = int(u.get("cache_creation_input_tokens") or 0)
        fresh_in = int(u.get("input_tokens") or 0)
        out_tokens = int(u.get("output_tokens") or 0)
        prompt_in = fresh_in + cache_r + cache_w
        hit_pct = (cache_r * 100 // prompt_in) if prompt_in else 0
        label = self.session_suffix or "main"
        logger.info(
            f"llm cache session={self.session_key} suffix={label} model={self._model or 'default'} "
            f"msg={msg_id} in={prompt_in}(fresh={fresh_in} cache_r={cache_r} cache_w={cache_w}) "
            f"out={out_tokens} cache_hit={hit_pct}%"
        )

    async def interrupt(self) -> None:
        if self._client is not None:
            await self._client.interrupt()

    async def disconnect(self) -> None:
        if self._client is None:
            return
        try:
            await self._client.disconnect()
        except Exception as e:
            logger.warning(f"disconnect failed for session {self.session_key}: {e}")
        finally:
            self._client = None
            self._current_system_prompt = ""
