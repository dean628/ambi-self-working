"""Ambi Self-working - FastAPI Application Entry Point"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import register_routers
from app.core.config import get_settings
from app.core.exceptions import (
    BusinessException,
    business_exception_handler,
    global_exception_handler,
    validation_exception_handler,
)
from app.services.worker.runner import get_runner
from app.utils.logger import get_logger, setup_logging

setup_logging(level="INFO", log_dir="logs")
logger = get_logger(__name__)


class UTF8JSONResponse(JSONResponse):
    """默认 JSON 响应 —— 强制 Content-Type 带 charset=utf-8。

    Starlette 只给 text/* 自动补 charset，application/json 不补；部分前端 HTTP
    客户端在缺 charset 时会按非 UTF-8 解码 → 中文乱码。显式声明修掉。
    """

    media_type = "application/json; charset=utf-8"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    logger.info("=" * 60)
    logger.info("Ambi Self-working Starting...")
    logger.info(f"Configuration loaded: {settings.server.host}:{settings.server.port}")
    logger.info("=" * 60)

    runner = get_runner()
    if settings.worker.enabled:
        runner.start()
    else:
        logger.info("Worker disabled by config (WORKER_ENABLED=false)")

    yield

    await runner.stop()
    logger.info("Ambi Self-working stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Ambi Self-working",
        description="自动化编排服务：接工单、备环境、跑测试、修 Bug",
        version="0.1.0",
        lifespan=lifespan,
        default_response_class=UTF8JSONResponse,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_exception_handler(BusinessException, business_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, global_exception_handler)

    register_routers(app)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    server = get_settings().server
    uvicorn.run("app.main:app", host=server.host, port=server.port, log_level=server.log_level, reload=True)
