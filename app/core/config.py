"""配置管理 —— 单一来源：.env / 环境变量。

所有配置（含外部系统凭证）均通过 .env 文件或环境变量注入，不依赖 yaml 配置文件。
"""

from functools import lru_cache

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
    repos: ReposSettings = Field(default_factory=ReposSettings)
    linear: LinearSettings = Field(default_factory=LinearSettings)
    bug_tracker: BugTrackerSettings = Field(default_factory=BugTrackerSettings)

    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
