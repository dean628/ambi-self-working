# Ambi Self-working

Ambi 的自动化编排服务：接 Linear / Bug 系统的工单，经中枢 MQ 分发，自动备环境、复现、修复、验证、回写。

## 快速开始

```bash
python3 -m venv .venv && source .venv/bin/activate
make dev-install
cp .env.example .env
make run          # dev server，默认 :8120
make check        # Definition of Done: lint + test
```

## 模块一览

- `app/api/` —— 控制面 API：jobs（手动投递/查询）、webhooks（Linear/Bug 事件入口）、environment、health
- `app/services/dispatch/` —— 中枢消息契约（WorkItem/WorkResult）+ MQ 抽象（当前 in-memory）
- `app/services/environment/` —— 环境编排：云端三件套（infra/server/agent）+ 移动端（phone/watch）
- `app/services/connectors/` —— 外部系统接入：Linear、Bug 系统
- `app/services/worker/` —— 消费循环 + self-working 流水线（备环境 → 复现 → 修复 → 验证 → 回写）

架构与迭代路线见 `docs/architecture.html`（docs 下文档一律 HTML，索引在 `docs/index.html`）；Agent 指南见 `AGENTS.md`。
