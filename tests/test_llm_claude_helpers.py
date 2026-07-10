"""Claude SDK 封装的纯函数 helper 测试：session-id 派生、session_key 注入、工具注册表。"""

from __future__ import annotations

import pytest

from app.core.llm.base import ToolSpec, get_registered_tools, register_tool, resolve_ambi_tool_names
from app.core.llm.claude import session as sess


@pytest.fixture
def tmp_workspace(tmp_path, monkeypatch):
    """临时 workspace + 重置 settings cache（每个测试独占，不碰真实 ~/.claude）。"""
    from app.core import config as cfg

    cfg.get_settings.cache_clear()
    monkeypatch.setenv("WORKSPACE_BASE_PATH", str(tmp_path))
    monkeypatch.setenv("AGENT_CLAUDE_CLI_PATH", "")
    yield tmp_path
    cfg.get_settings.cache_clear()


def test_session_id_deterministic_and_isolated():
    """同 (key, suffix, generation) → 同 UUID；suffix / generation 任一变 → 不同 session。"""
    base = sess._session_id("job-1")
    assert base == sess._session_id("job-1")
    assert base != sess._session_id("job-2")
    assert base != sess._session_id("job-1", suffix="fix")
    assert base != sess._session_id("job-1", generation=1)
    assert sess._session_id("job-1", suffix="fix") != sess._session_id("job-1", suffix="verify")


def test_session_jsonl_exists_false_on_fresh_workspace(tmp_workspace):
    assert sess._session_jsonl_exists("job-1") is False


def test_sdk_cwd_honors_override(tmp_workspace, tmp_path):
    repo = tmp_path / "target-repo"
    assert sess._sdk_cwd() == tmp_path.resolve()
    assert sess._sdk_cwd(str(repo)) == repo.resolve()


async def test_bind_session_key_injects_into_args():
    """SDK 装载缝把真 session_key 闭包注入每次调用的 args._bound_session_key，并透传原 handler 返回。"""
    from app.core.llm.claude.options import _bind_session_key

    seen: dict = {}

    async def _handler(args):
        seen.update(args)
        return {"ok": True}

    wrapped = _bind_session_key(_handler, "job-42")
    res = await wrapped({"action": "create"})
    assert res == {"ok": True}
    assert seen["_bound_session_key"] == "job-42"


async def test_register_tool_overwrites_same_name():
    """同 name 重复注册覆盖旧 spec（service init 可重跑）。"""

    async def _h(args):
        return {}

    register_tool(ToolSpec(name="demo_tool", description="v1", input_schema={}, handler=_h))
    register_tool(ToolSpec(name="demo_tool", description="v2", input_schema={}, handler=_h))

    matches = [t for t in get_registered_tools() if t.name == "demo_tool"]
    assert len(matches) == 1
    assert matches[0].description == "v2"
    assert "demo_tool" in resolve_ambi_tool_names(None)
    assert resolve_ambi_tool_names(["demo_tool", "other"]) == {"demo_tool"}
