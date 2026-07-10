"""HTTP routers 集中注册。

api 层只做路由 / 协议 / 参数校验，业务逻辑在 app/services/<name>/。
"""

from fastapi import FastAPI

from app.api import environment, health, jobs, webhooks


def register_routers(app: FastAPI) -> None:
    app.include_router(health.router, tags=["Health"])
    app.include_router(jobs.router, tags=["Jobs"])
    app.include_router(webhooks.router, tags=["Webhooks"])
    app.include_router(environment.router, tags=["Environment"])
