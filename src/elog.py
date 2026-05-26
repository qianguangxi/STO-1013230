"""
简化的日志模块 - 替代elog库
"""

import logging
import sys


class ELogger:
    """简化的日志类"""

    _loggers = {}

    @staticmethod
    def get_logger(name: str):
        if name not in ELogger._loggers:
            logger = logging.getLogger(name)
            logger.setLevel(logging.DEBUG)

            # 创建控制台处理器
            handler = logging.StreamHandler(sys.stdout)
            handler.setLevel(logging.DEBUG)

            # 创建格式器
            formatter = logging.Formatter('[%(asctime)s] %(name)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)

            logger.addHandler(handler)
            ELogger._loggers[name] = logger

        return ELogger._loggers[name]


class ELoggerObject:
    """带日志功能的基类"""

    def __init__(self):
        self._logger = ELogger.get_logger(self.__class__.__name__)

    def debug(self, msg: str):
        self._logger.debug(msg)

    def info(self, msg: str):
        self._logger.info(msg)

    def warning(self, msg: str):
        self._logger.warning(msg)

    def error(self, msg: str):
        self._logger.error(msg)