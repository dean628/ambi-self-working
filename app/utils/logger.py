"""Logger Utility —— 统一日志配置。

约定（与 ambi-agent 对齐）：
- 业务代码一律 `get_logger(__name__)`，禁止直调 logging.getLogger
- 日志落 logs/：info.log（INFO/WARNING）+ error.log（ERROR/CRITICAL），按日切割
- console 输出级别由 setup_logging(level=) 控制

公开接口：
- setup_logging(...)      入口处一次性配置
- get_logger(name)        业务 logger
"""

import logging
import logging.handlers
import sys
from pathlib import Path


def _make_file_handler(
    log_dir: Path, filename: str, level: int, formatter: logging.Formatter, backup_count: int
) -> logging.Handler:
    """按日切的文件 handler；滚动文件后缀 `.YYYYMMDD`。"""
    handler = logging.handlers.TimedRotatingFileHandler(
        filename=str(log_dir / filename),
        when="midnight",
        backupCount=backup_count,
        encoding="utf-8",
        utc=False,
    )
    handler.suffix = "%Y%m%d"
    handler.setLevel(level)
    handler.setFormatter(formatter)
    return handler


def setup_logging(level: str = "INFO", log_dir: str | None = "logs", backup_count: int = 30) -> None:
    """配置全局日志：console + info/error 文件。

    - console：root logger 上挂；level 由 `level` 参数控制
    - 文件：log_dir 非空时建 info / error 两个按日切 handler
    """
    valid_levels = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
    level_upper = level.upper() if level.upper() in valid_levels else "INFO"
    level_int = getattr(logging, level_upper)

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level_int)
    root_logger.handlers.clear()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(level_int)
    root_logger.addHandler(console_handler)

    if not log_dir:
        return
    try:
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Warning: Failed to create log directory: {e}", file=sys.stderr)
        return

    # info.log: INFO/WARNING（不含 ERROR/CRITICAL，避免跟 error.log 重复）
    info_handler = _make_file_handler(log_path, "info.log", logging.INFO, formatter, backup_count)
    info_handler.addFilter(lambda r: r.levelno < logging.ERROR)
    root_logger.addHandler(info_handler)

    # error.log: ERROR/CRITICAL
    error_handler = _make_file_handler(log_path, "error.log", logging.ERROR, formatter, backup_count)
    root_logger.addHandler(error_handler)


def get_logger(name: str) -> logging.Logger:
    """业务 logger。"""
    return logging.getLogger(name)
