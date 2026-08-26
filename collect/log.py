"""轻量日志：collect 包统一 logger 与 CLI 配置入口。

各模块用 get_logger('xxx') 取名，默认不配置 handler（由调用方决定）；
CLI（collector.main）调用 configure_logging() 打开 INFO 输出。
"""
from __future__ import annotations

import logging

LOGGER_NAME = 'collect'


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f'{LOGGER_NAME}.{name}')


def configure_logging(level: int = logging.INFO) -> None:
    """CLI 入口调用；被 skill 作为模块导入时不调用，避免干扰宿主日志配置。"""
    logging.basicConfig(
        level=level,
        format='%(asctime)s %(levelname)s [%(name)s] %(message)s',
        datefmt='%H:%M:%S',
    )
