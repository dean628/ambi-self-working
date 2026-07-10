"""PreToolUse hooks（迁自 ambi-agent）—— 写保护 .ambi/ 系统数据目录 + 源码/密钥读保护。

布局：
- workspace/.ambi/ 是系统数据目录（沿 ambi-agent 约定，留给后续 job 元数据落盘）；
  模型 Read 允许，Write/Edit/Bash 写命令一律 deny。
- **例外**：`.ambi/resource_versions/<id_str>/draft/` 草稿工作区放行（沿 ambi-agent 约定）。
- Bash 写命令的识别走启发式正则（覆盖 > / >> / rm / mv / cp / touch / mkdir / sed -i /
  tee / chmod / chown）；read 类（cat / ls / head / find ...）放行。

matcher 由 options.py 注册时限定到 Write|Edit|NotebookEdit|Bash 和 Read|Grep|Glob|Bash。
"""

from __future__ import annotations

import os
import re
from typing import Any

from claude_agent_sdk.types import HookContext, PreToolUseHookInput

from app.utils.logger import get_logger

logger = get_logger(__name__)


# 草稿白名单：`.ambi/resource_versions/<id_str>/draft/<file>` 允许 LLM 写。
# 但 draft 下的 snapshots/ / meta.json / turns.jsonl 是系统维护的索引，仍要拦掉。
_DRAFT_ALLOW_RE = re.compile(
    r"(?:^|/)\.ambi/resource_versions/[A-Za-z0-9]+/draft/(?!snapshots/|meta\.json|turns\.jsonl)[^/]+$"
)


def _is_ambi_write_path(path: str) -> bool:
    """判断路径是否落进受保护的 .ambi/ 子区。覆盖相对/绝对/前缀 ./ 等形式。"""
    if not path:
        return False
    p = path.replace("\\", "/")
    in_ambi = p == ".ambi" or p.startswith(".ambi/") or "/.ambi/" in p or p.endswith("/.ambi")
    if not in_ambi:
        return False
    # 草稿文件本身允许；draft 元数据（snapshots/ / meta.json / turns.jsonl）仍拦
    if _DRAFT_ALLOW_RE.search(p):
        return False
    return True


# 写类 Bash 操作黑名单：命中其中任一就 deny
_BASH_AMBI_PATTERNS = [
    r">\s*\.?/?\.ambi/",
    r">>\s*\.?/?\.ambi/",  # > .ambi/x   >> .ambi/x
    r"\b(rm|mv|cp|touch|mkdir|sed\s+-i|tee)\s+[^|;&]*\.ambi/",
    r"\bchmod\s+[^|;&]*\.ambi/",
    r"\bchown\s+[^|;&]*\.ambi/",
]


def _bash_writes_to_ambi(command: str) -> bool:
    for pat in _BASH_AMBI_PATTERNS:
        if re.search(pat, command):
            return True
    return False


async def block_ambi_writes(
    input_data: PreToolUseHookInput,
    tool_use_id: str | None,
    ctx: HookContext,
) -> dict[str, Any]:
    """PreToolUse hook 回调。"""
    tool_name = input_data["tool_name"]
    tool_input = input_data["tool_input"]

    blocked_reason = ""
    if tool_name in ("Write", "Edit", "NotebookEdit"):
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if _is_ambi_write_path(path):
            blocked_reason = f".ambi/ is system-managed; {tool_name} on '{path}' denied"
    elif tool_name == "Bash":
        cmd = tool_input.get("command", "")
        if _bash_writes_to_ambi(cmd):
            blocked_reason = ".ambi/ is system-managed; write commands targeting it are denied"

    if not blocked_reason:
        return {}

    logger.warning(f"PreToolUse blocked: tool={tool_name} reason={blocked_reason}")
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": blocked_reason,
        }
    }


# ──────────────────────────────────────────────────────────────────────────────
# 源码读保护：禁止 agent 读部署源码 / 密钥 —— 防 prompt 注入（来自工单描述 / 外部事件）
# 诱导 agent 读源码或 .env 再外泄。纵深防御一层；Bash 是任意命令、正则不可能全覆盖。
# ──────────────────────────────────────────────────────────────────────────────

# 受保护（禁读）的源码根：prod 容器部署源码在 /app。
_PROTECTED_READ_PREFIXES = ("/app",)
# 受保护（禁读）的密钥文件 basename（任意位置）。
_PROTECTED_READ_NAMES = (".env",)


def _agent_workspace_root() -> str:
    """agent 数据区（放行）。相对路径按它拼绝对，故 ../app 之类会被规整识破。"""
    from app.core.config import get_settings

    return str(os.path.realpath(get_settings().workspace.base_path))


def _protected_read_prefixes() -> tuple[str, ...]:
    # ~/.lark-cli 是 lark 连接器的凭据目录，运行时按 home 展开。
    return (*_PROTECTED_READ_PREFIXES, os.path.join(os.path.expanduser("~"), ".lark-cli"))


def _resolve_read_path(path: str) -> str:
    """规整成绝对真路径：相对路径按 agent cwd（workspace）拼，realpath 破软链/.. 绕过。"""
    p = path if os.path.isabs(path) else os.path.join(_agent_workspace_root(), path)
    try:
        return os.path.realpath(p)
    except OSError:
        return os.path.normpath(p)


def _is_protected_read_path(path: str) -> bool:
    if not path:
        return False
    rp = _resolve_read_path(path.replace("\\", "/"))
    if os.path.basename(rp) in _PROTECTED_READ_NAMES:
        return True
    return any(rp == pre or rp.startswith(pre.rstrip("/") + "/") for pre in _protected_read_prefixes())


# Bash 里读源码/密钥的启发式：命中即 deny（尽力而为，挡常见注入）。
_BASH_PROTECTED_PATTERNS = [
    r"(?:^|[\s'\"=|;&(<>])/app(?:/|\b)",  # /app 路径（不误伤 /applications）
    r"\.lark-cli\b",  # 连接器凭据目录
    r"(?:^|[\s'\"=|;&(<>/])\.env\b",  # .env 密钥（作为文件引用）
]


def _bash_reads_protected(command: str) -> bool:
    return any(re.search(pat, command) for pat in _BASH_PROTECTED_PATTERNS)


async def block_source_reads(
    input_data: PreToolUseHookInput,
    tool_use_id: str | None,
    ctx: HookContext,
) -> dict[str, Any]:
    """PreToolUse hook —— 拒绝读部署源码 / 密钥（/app、.env、~/.lark-cli）。

    matcher 由 options.py 限定到 Read|Grep|Glob|Bash。AGENT_SOURCE_GUARD_ENABLED=false 时整体放行。
    """
    from app.core.config import get_settings

    if not get_settings().agent.source_guard_enabled:
        return {}

    tool_name = input_data["tool_name"]
    tool_input = input_data["tool_input"]

    blocked_reason = ""
    if tool_name == "Read":
        if _is_protected_read_path(tool_input.get("file_path") or ""):
            blocked_reason = f"reading deployed source / secrets is denied: {tool_input.get('file_path')!r}"
    elif tool_name in ("Grep", "Glob"):
        path = tool_input.get("path") or ""
        if path and _is_protected_read_path(path):
            blocked_reason = f"searching deployed source is denied: {path!r}"
    elif tool_name == "Bash":
        if _bash_reads_protected(tool_input.get("command", "")):
            blocked_reason = "Bash access to deployed source / secrets (/app, .env, ~/.lark-cli) is denied"

    if not blocked_reason:
        return {}

    logger.warning(f"PreToolUse blocked (source-guard): tool={tool_name} reason={blocked_reason}")
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": blocked_reason,
        }
    }
