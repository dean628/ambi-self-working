"""Claude Agent SDK 实现包（迁自 ambi-agent app/core/llm/claude/）。

对外只暴露 PersistentClaudeClient。内部模块（hooks / translator / options / session）
不外露——未来加 codex / 其它 agent sdk，新开 app/core/llm/<vendor>/ 平级包即可。
"""

from app.core.llm.claude.client import PersistentClaudeClient

__all__ = ["PersistentClaudeClient"]
