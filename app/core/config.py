"""配置管理 —— 单一来源：.env / 环境变量。

所有配置（含外部系统凭证）均通过 .env 文件或环境变量注入，不依赖 yaml 配置文件。
"""

from functools import lru_cache

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# 每个子 Settings 都需要单独配 env_file —— 父 Settings 的 env_file 不会传递到
# default_factory 起的子实例里（pydantic-settings v2 限制），不配就只读 os.environ
# 拿不到 .env 的值，所有非 top-level 字段全用默认值。
_ENV_FILE = ".env"


class ServerSettings(BaseSettings):
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8120)
    log_level: str = Field(default="info")

    model_config = SettingsConfigDict(env_prefix="SERVER_", env_file=_ENV_FILE, extra="ignore")


class MQSettings(BaseSettings):
    """中枢消息队列。当前仅 in-memory 实现；接入真实 MQ 后在 broker 层按 backend 切换。"""

    backend: str = Field(default="memory")

    model_config = SettingsConfigDict(env_prefix="MQ_", env_file=_ENV_FILE, extra="ignore")


class WorkerSettings(BaseSettings):
    enabled: bool = Field(default=True)

    model_config = SettingsConfigDict(env_prefix="WORKER_", env_file=_ENV_FILE, extra="ignore")


class LLMProxySettings(BaseSettings):
    """LLM 出口（ambi-infra LLM Proxy）。"""

    url: str = Field(default="http://localhost:8109")

    model_config = SettingsConfigDict(env_prefix="LLM_PROXY_", env_file=_ENV_FILE, extra="ignore")


class WorkspaceSettings(BaseSettings):
    """coding agent 的默认工作区（SDK cwd / session jsonl 落盘处）。"""

    base_path: str = Field(default="./workspace")

    model_config = SettingsConfigDict(env_prefix="WORKSPACE_", env_file=_ENV_FILE, extra="ignore")


class AgentSettings(BaseSettings):
    """Coding agent（Claude Agent SDK）配置，字段语义与 ambi-agent 对齐。"""

    default_model: str = Field(default="claude-opus-4-7")
    max_turns: int = Field(default=20)
    default_tools: str = Field(default="Read,Write,Edit,Bash,Glob,Grep")
    # 留空 → 用 SDK bundled CLI；填路径 → 用本机 claude CLI（走 Claude 订阅 OAuth）
    claude_cli_path: str = Field(default="")
    # 源码读保护：PreToolUse hook 拒绝 agent 读部署源码 / 密钥（/app、.env、~/.lark-cli），
    # 防 prompt 注入外泄。默认开；dev 排障可临时关。见 llm/claude/hooks.py:block_source_reads。
    source_guard_enabled: bool = Field(default=True)
    # Agent 专用 LLM 入口。留空时 fallback 到顶层 LLM_PROXY_URL / LLM_API_KEY。
    # 想绕开 LLM Proxy 直连 Anthropic 官方：
    #   AGENT_LLM_PROXY_URL=https://api.anthropic.com
    #   AGENT_LLM_API_KEY=sk-ant-api03-...
    llm_proxy_url: str = Field(default="")
    llm_api_key: str = Field(default="")

    @property
    def tools_list(self) -> list[str]:
        return [tool.strip() for tool in self.default_tools.split(",")]

    model_config = SettingsConfigDict(env_prefix="AGENT_", env_file=_ENV_FILE, extra="ignore")


class ReposSettings(BaseSettings):
    """被编排的兄弟仓库路径（环境编排用）。"""

    server_path: str = Field(default="../ambi-server")
    agent_path: str = Field(default="../ambi-agent")
    infra_path: str = Field(default="../ambi-infra")
    mobile_path: str = Field(default="../ambi-mobile")

    model_config = SettingsConfigDict(env_prefix="REPOS_", env_file=_ENV_FILE, extra="ignore")


class LinearSettings(BaseSettings):
    api_key: str = Field(default="")
    webhook_secret: str = Field(default="")

    model_config = SettingsConfigDict(env_prefix="LINEAR_", env_file=_ENV_FILE, extra="ignore")


class BugTrackerSettings(BaseSettings):
    base_url: str = Field(default="")
    api_key: str = Field(default="")

    model_config = SettingsConfigDict(env_prefix="BUG_TRACKER_", env_file=_ENV_FILE, extra="ignore")


class Settings(BaseSettings):
    server: ServerSettings = Field(default_factory=ServerSettings)
    mq: MQSettings = Field(default_factory=MQSettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)
    llm_proxy: LLMProxySettings = Field(default_factory=LLMProxySettings)
    workspace: WorkspaceSettings = Field(default_factory=WorkspaceSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)
    repos: ReposSettings = Field(default_factory=ReposSettings)
    linear: LinearSettings = Field(default_factory=LinearSettings)
    bug_tracker: BugTrackerSettings = Field(default_factory=BugTrackerSettings)
    llm_api_key: str = Field(default="")

    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")


@lru_cache
def get_settings() -> Settings:
    # .env 同步 export 进程 env（override=False：真实环境变量优先，语义同 pydantic）。
    # SDK Bash 子进程只继承进程 env、不读 .env 文件，不 export 的话部署环境
    # （配置全在 .env）里子进程拿不到 LLM_PROXY_URL 等。
    load_dotenv(_ENV_FILE, override=False)
    return Settings()
