"""统一异常处理 + API 返回信封。

对外契约（与 ambi-agent 对齐）：所有接口都返回 {code, message, data}。
- 成功：handler 用 `ok(data)` 包一层；code=0、message=""。
- 失败：handler 抛 BusinessException，异常处理器自动转成对应 code 的信封。
"""

from typing import Any

from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.utils.logger import get_logger

logger = get_logger(__name__)

# 错误响应也带 charset=utf-8（中文 message 不致在缺 charset 时被前端按非 UTF-8 解码乱码）。
# Starlette 默认只给 text/* 补 charset，application/json 不补，故显式声明。
_JSON_UTF8 = "application/json; charset=utf-8"


def ok(data: Any = None) -> dict[str, Any]:
    """成功响应信封。data 默认 None（接口无返回体时用）。"""
    return {"code": 0, "message": "", "data": data}


class ErrorCode:
    SUCCESS = 0
    UNKNOWN_ERROR = 20000
    INTERNAL_ERROR = 20001
    INVALID_PARAM = 20002
    NOT_FOUND = 20003
    EXTERNAL_ERROR = 20004  # 外部服务（Linear / Bug 系统等）调用失败：非我方 bug、非客户端参数错


ERROR_MESSAGES = {
    ErrorCode.SUCCESS: "Success",
    ErrorCode.UNKNOWN_ERROR: "Unknown error",
    ErrorCode.INTERNAL_ERROR: "Internal server error",
    ErrorCode.INVALID_PARAM: "Invalid parameters",
    ErrorCode.NOT_FOUND: "Not found",
    ErrorCode.EXTERNAL_ERROR: "External service error",
}


def get_error_message(error_code: int) -> str:
    return ERROR_MESSAGES.get(error_code, ERROR_MESSAGES[ErrorCode.UNKNOWN_ERROR])


class BusinessException(Exception):
    def __init__(
        self,
        error_code: int,
        message: str | None = None,
        data: Any | None = None,
        http_status: int = status.HTTP_400_BAD_REQUEST,
    ):
        self.error_code = error_code
        self.message = message or get_error_message(error_code)
        self.data = data
        self.http_status = http_status
        super().__init__(self.message)

    def to_response(self) -> dict[str, Any]:
        return {"code": self.error_code, "message": self.message, "data": self.data}


class ValidationException(BusinessException):
    def __init__(self, message: str | None = None, data: Any | None = None):
        super().__init__(
            error_code=ErrorCode.INVALID_PARAM,
            message=message,
            data=data,
            http_status=status.HTTP_400_BAD_REQUEST,
        )


class NotFoundException(BusinessException):
    def __init__(self, message: str | None = None, data: Any | None = None):
        super().__init__(
            error_code=ErrorCode.NOT_FOUND,
            message=message,
            data=data,
            http_status=status.HTTP_404_NOT_FOUND,
        )


async def business_exception_handler(request: Request, exc: BusinessException) -> JSONResponse:
    # 业务异常都是被显式抛出来的"需要关注的事件"，统一打 error 让监控/排错能立即注意到。
    logger.error(
        f"Business exception: {exc.error_code} - {exc.message}",
        extra={"error_code": exc.error_code, "method": request.method, "path": request.url.path},
    )
    return JSONResponse(status_code=exc.http_status, content=exc.to_response(), media_type=_JSON_UTF8)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    logger.error(f"Validation error: {exc}", extra={"method": request.method, "path": request.url.path})

    # exc.errors() 在 model_validator 抛 ValueError 时，ctx 里会带原始 Exception
    # 对象 → 直接 JSON 序列化崩。走 jsonable_encoder 做安全转换。
    from fastapi.encoders import jsonable_encoder

    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "code": ErrorCode.INVALID_PARAM,
            "message": "Invalid parameters",
            "data": {"details": jsonable_encoder(exc.errors())},
        },
        media_type=_JSON_UTF8,
    )


async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(
        f"Unhandled exception: {type(exc).__name__}: {exc}",
        exc_info=True,
        extra={"method": request.method, "path": request.url.path},
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"code": ErrorCode.INTERNAL_ERROR, "message": "Internal server error", "data": None},
        media_type=_JSON_UTF8,
    )
