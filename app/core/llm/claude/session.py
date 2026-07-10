"""Claude SDK 的路径 / session-id / config-dir 工具（迁自 ambi-agent，chat_id → session_key）。

session-id 由 (session_key, suffix, generation) 确定性派生：同 key → 同 UUID，SDK 在该
session 内自动维护历史。suffix 隔离同 key 下的多条 session（如流水线的 fix / verify 两个
agent）；generation 是上下文滚动的代际。
"""

from __future__ import annotations

import uuid
from pathlib import Path

from claude_agent_sdk._internal.sessions import _sanitize_path as _sdk_sanitize_path

from app.core.config import get_settings


def _session_id(session_key: str, suffix: str = "", generation: int = 0) -> str:
    """同 (session_key, suffix, generation) 映射到同一个 UUID，SDK 在该 session 内自动维护历史。
    `suffix` 用于在同 key 下开多条独立 session，让 conversation history 互不污染。
    `generation` 是上下文滚动代际：bump 后得到全新空 session（session_key 不变）。"""
    key = f"self-working-{session_key}" if not suffix else f"self-working-{session_key}-{suffix}"
    if generation:
        key = f"{key}-g{generation}"
    return str(uuid.uuid5(uuid.NAMESPACE_OID, key))


def _sdk_cwd(cwd_override: str | None = None) -> Path:
    """SDK 子进程的 cwd —— 默认指向 workspace/；修 bug 时按 job 传目标仓库路径覆盖。"""
    path = Path(cwd_override or get_settings().workspace.base_path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _claude_config_dir() -> Path:
    """SDK session JSONL 的存储目录。CLI 模式必须用 ~/.claude（OAuth 路径绑定）；
    SDK 模式隔离到 <workspace>/.claude。"""
    settings = get_settings()
    if settings.agent.claude_cli_path:
        return Path.home() / ".claude"
    path = Path(settings.workspace.base_path).resolve() / ".claude"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _session_jsonl_exists(
    session_key: str, suffix: str = "", generation: int = 0, cwd_override: str | None = None
) -> bool:
    """SDK 实际写入路径：{CLAUDE_CONFIG_DIR}/projects/{sanitize(cwd)}/{session_id}.jsonl"""
    project_dir_name = _sdk_sanitize_path(str(_sdk_cwd(cwd_override)))
    jsonl = _claude_config_dir() / "projects" / project_dir_name / f"{_session_id(session_key, suffix, generation)}.jsonl"
    return jsonl.exists()
