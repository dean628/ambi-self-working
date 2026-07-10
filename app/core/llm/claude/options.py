"""ClaudeAgentOptions 构造（迁自 ambi-agent，去掉 composio/braintrust，加 cwd 覆盖）。

把 (system_prompt, tools, session 配置) 组装成 SDK options。
env / 凭据 / thinking / skill / tool 白名单 / hook 都在这里固化；变更任一项都得重连
（见 client.py:PersistentClaudeClient.reconnect）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from claude_agent_sdk import create_sdk_mcp_server, tool
from claude_agent_sdk.types import ClaudeAgentOptions, HookMatcher

from app.core.ambi_infra_attribution import attribution_env, sdk_agent_id_for_session_suffix
from app.core.config import get_settings
from app.core.llm.base import ToolHandler, ToolSpec
from app.core.llm.claude.hooks import block_ambi_writes, block_source_reads
from app.core.llm.claude.session import _claude_config_dir, _sdk_cwd, _session_id, _session_jsonl_exists
from app.utils.logger import get_logger

logger = get_logger(__name__)


def _log_sdk_stderr(line: str) -> None:
    logger.warning(f"[claude_sdk_stderr] {line.rstrip()}")


def _bind_session_key(handler: ToolHandler, session_key: str) -> ToolHandler:
    """把当前 session_key 闭包绑进 handler。

    in-process MCP handler 跑在 SDK 自己的 reader task 里 —— 那个 task 在
    `submit_turn` 调用栈之外创建，拿不到 turn-local ContextVar（ContextVar 只在创建
    子 task 时拷贝）。这里在 SDK 装载 tool 时把**服务端真值** session_key 注入每次
    调用的 args（保留键 `_bound_session_key`）：需要来源上下文的 handler 直接读，
    不靠模型自报、也不依赖 ContextVar 传播。session_key 对单个 client 恒定，装载时绑死即正确。
    """

    async def _wrapped(args: dict[str, Any]) -> dict[str, Any]:
        if isinstance(args, dict):
            args["_bound_session_key"] = session_key
        return await handler(args)

    return _wrapped


def _build_mcp_server_from_specs(tool_specs: list[ToolSpec], session_key: str):
    """把跨 SDK 中立的 ToolSpec[] 转成 Claude SDK 的 in-process MCP server。

    LLM 看到的 tool 名形如 `mcp__ambi__<name>`（SDK 加 `mcp__<server>__` 前缀）。
    每个 handler 闭包绑当前 session_key（见 `_bind_session_key`）。
    """
    if not tool_specs:
        return None

    sdk_tools = []
    for spec in tool_specs:
        # claude_agent_sdk 的 @tool 装饰器要在原函数上加，这里手动构造等价 SdkMcpTool
        decorator = tool(spec.name, spec.description, spec.input_schema)
        sdk_tools.append(decorator(_bind_session_key(spec.handler, session_key)))

    return create_sdk_mcp_server(name="ambi", version="1.0.0", tools=sdk_tools)


def _build_options(
    session_key: str,
    system_prompt: str,
    tool_specs: list[ToolSpec] | None = None,
    session_suffix: str = "",
    allowed_skills: list[str] | None = None,
    allowed_tools_override: list[str] | None = None,
    session_generation: int = 0,
    model: str | None = None,
    builtin_tools: list[str] | None = None,
    system_prompt_preset: bool = True,
    thinking: str = "disabled",
    thinking_budget: int = 0,
    attribution_agent_id: str | None = None,
    cwd: str | None = None,
) -> ClaudeAgentOptions:
    settings = get_settings()
    sid = _session_id(session_key, session_suffix, session_generation)

    if _session_jsonl_exists(session_key, session_suffix, session_generation, cwd_override=cwd):
        session_kwargs: dict = {"resume": sid}
    else:
        session_kwargs = {"session_id": sid}

    env_vars: dict = {
        "IS_SANDBOX": "1",
        # 如果不设置 CLAUDE_CODE_ATTRIBUTION_HEADER=0，由于 system prompt 第一行包含一个随用户输入变化的 hash，
        # 会导致 prompt cache 完全失效，每次请求都是缓存未命中，白白浪费 token 费用
        "CLAUDE_CODE_ATTRIBUTION_HEADER": "0",
    }
    env_vars.update(
        attribution_env(
            attribution_agent_id or sdk_agent_id_for_session_suffix(session_suffix),
            session_id=sid,
        )
    )
    if settings.agent.claude_cli_path:
        # 走宿主 claude code（Claude Pro/Max 订阅 OAuth）。SDK 把路径当字面量喂给
        # subprocess，所以这里必须 expand `~`。凭据需在 `$HOME/.claude/.credentials.json`
        # 已就位（本机 `claude` 登录过即有）。
        cli_path = str(Path(settings.agent.claude_cli_path).expanduser())
    else:
        # Agent 专用入口优先（可指 Anthropic 直连）；留空 fallback 到顶层 LLM_PROXY
        api_key = settings.agent.llm_api_key or settings.llm_api_key
        base_url = settings.agent.llm_proxy_url or settings.llm_proxy.url
        env_vars["ANTHROPIC_API_KEY"] = api_key
        env_vars["ANTHROPIC_BASE_URL"] = base_url
        env_vars["CLAUDE_CONFIG_DIR"] = str(_claude_config_dir())
        cli_path = None

    # thinking 由调用方按 agent 自己定（无全局开关）："disabled"（默认，关）/ "adaptive" /
    # "enabled"（配 thinking_budget）。必须显式下发 {"type":"disabled"} 才真关 —— 省略时 SDK 不
    # 下发 --thinking，claude-code CLI 会用自己的默认（新模型默认开），即"省略 ≠ 关闭"。
    if thinking == "adaptive":
        thinking_kwargs: dict = {"thinking": {"type": "adaptive"}}
    elif thinking == "enabled" and thinking_budget > 0:
        thinking_kwargs = {"thinking": {"type": "enabled", "budget_tokens": thinking_budget}}
    else:
        thinking_kwargs = {"thinking": {"type": "disabled"}}

    # 自定义工具：跨 SDK 中立的 ToolSpec[] → in-process MCP server
    mcp_kwargs: dict = {}
    # 调用方给了 allowed_tools_override 就完全替换基础列表（调用方自负；包括需要的
    # 基础 tool 如 Read/Edit/Write）；否则走默认 settings.agent.tools_list
    allowed = list(allowed_tools_override) if allowed_tools_override is not None else list(settings.agent.tools_list)
    if tool_specs:
        mcp_server = _build_mcp_server_from_specs(tool_specs, session_key)
        if mcp_server is not None:
            mcp_kwargs["mcp_servers"] = {"ambi": mcp_server}
            # override 模式下也自动加 MCP tool 名（tool_specs 是全局注册的，
            # 调用方不该担心 mcp 名）；只追加 override 列表里没的
            for s in tool_specs:
                mcp_name = f"mcp__ambi__{s.name}"
                if mcp_name not in allowed:
                    allowed.append(mcp_name)

    # builtin_tools 控制 SDK 内置工具（Read/Bash 等）的装载范围：None=SDK 默认全套，
    # []=全部不装（schema 不进 prompt）。判断型后台 agent 配合 system_prompt_preset=
    # False（纯字符串 system prompt，不带 claude_code preset）可把 prompt 前缀降到最小。
    builtin_kwargs: dict = {}
    if builtin_tools is not None:
        builtin_kwargs["tools"] = list(builtin_tools)
    system_prompt_config: object = (
        {"type": "preset", "preset": "claude_code", "append": system_prompt}
        if system_prompt_preset
        else system_prompt
    )

    return ClaudeAgentOptions(
        model=model or settings.agent.default_model,
        max_turns=settings.agent.max_turns,
        permission_mode="bypassPermissions",
        system_prompt=system_prompt_config,
        cwd=str(_sdk_cwd(cwd)),
        env=env_vars,
        allowed_tools=allowed,
        # skill 装载：调用方给了具体列表就只挂这些，否则 "all" 兜底（扫 cwd/.claude/skills/ 全部）
        skills=allowed_skills if allowed_skills is not None else "all",
        setting_sources=["project"],
        include_partial_messages=True,
        cli_path=cli_path,
        stderr=_log_sdk_stderr,
        # 拦 Write/Edit/NotebookEdit 写 .ambi/，以及 Bash 重定向 / rm / mv 之类指向 .ambi/ 的命令
        hooks={
            "PreToolUse": [
                HookMatcher(matcher="Write|Edit|NotebookEdit|Bash", hooks=[block_ambi_writes]),
                # 源码读保护：拒绝读部署源码 / 密钥（/app、.env、~/.lark-cli）。
                HookMatcher(matcher="Read|Grep|Glob|Bash", hooks=[block_source_reads]),
            ],
        },
        **builtin_kwargs,
        **mcp_kwargs,
        **thinking_kwargs,
        **session_kwargs,
    )
