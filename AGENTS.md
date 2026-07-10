# Ambi Self-working — Agent 指南

本仓库是 Ambi 的**自动化编排服务**（Python / FastAPI）：接 Linear / Bug 系统的工单，经中枢 MQ 分发给 worker，自动备环境（云端 server/agent/infra + 移动端 phone/watch）、复现、修复、验证、回写。动手前先认清你在动哪一层：API 路由（`app/api`）/ 服务域（`app/services/<domain>`）/ 核心设施（`app/core`）。

## 一、核心铁律

1. **改代码前读 `docs/architecture.html`**——模块边界、消息流转、迭代路线都在那里。
2. **分层边界**：api 只做路由/协议，dispatch 只做消息契约与投递，environment 只做环境生命周期，connectors 只做外部系统双向转换，worker 只做消费与流水线编排。跨域调用一律走对方的公开门面（`get_broker` / `get_runner` / `get_environment_manager`）。
3. **日志经 `app/utils/logger.py` 的 `get_logger(__name__)`**，禁 `logging.getLogger` 直调。
4. **API 返回信封**：所有接口返回 `{code, message, data}`；成功用 `ok(data)`，失败抛 `BusinessException` 子类（`app/core/exceptions.py`）。
5. **配置只走 `.env` / 环境变量**（`app/core/config.py`），新配置项同步登记 `.env.example`。

## 二、完工自检（Definition of Done）

任何改动完成前必须跑并全绿：

```bash
make check   # = lint + test
```

## 三、模块地图（当前状态：骨架，stub 待实现）

| 模块 | 职责 | 状态 |
| :-- | :-- | :-- |
| `app/core/llm/` | 跨 SDK LLM 抽象 + Claude Agent SDK 封装（迁自 ambi-agent，chat_id→session_key、支持按 job 覆盖 cwd） | ✅ 可用；fix 阶段接入待做 |
| `app/services/dispatch/` | 消息契约（WorkItem/WorkResult）+ MQ 抽象 | ✅ in-memory 实现可用；真实 MQ 待选型 |
| `app/services/environment/` | 整环境编排（云端三件套 + 移动端） | 🚧 契约就绪，各 provisioner 的 start/stop 待实现 |
| `app/services/connectors/` | Linear / Bug 系统双向接入 | 🚧 webhook 最小解析可用；轮询、签名校验、结果回写待实现 |
| `app/services/worker/` | 消费循环 + fix_bug 流水线 | ✅ 循环可用；五个流水线阶段全为 stub |
| `app/api/` | jobs / webhooks / environment / health | ✅ 可用 |

## 四、调试与验证速查

```bash
python3 -m venv .venv && source .venv/bin/activate && make dev-install   # 首次
cp .env.example .env
make run                                   # dev server（uvicorn --reload，默认 :8120）
tail -f logs/info.log logs/error.log       # 本地日志

# 端到端演练（stub 流水线）：
curl -s -X POST localhost:8120/jobs -H 'content-type: application/json' -d '{"title":"demo bug"}'
curl -s localhost:8120/jobs
```

## 五、文档维护规则

- 本文件 ≤120 行；新细则写入 `docs/` 对应文档，不回填本文件。
- `docs/` 下文档一律用 HTML；新建文档必须在 `docs/index.html` 登记一行。
- 本文件与根 README.md / CLAUDE.md 是 agent 与 GitHub 的功能性入口，保持 markdown。
