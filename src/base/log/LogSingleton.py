"""
简化的日志单例模块
"""

import logging
import sys


class LogSingleton:
    """日志单例类"""

    _instance = None
    _logger = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(LogSingleton, cls).__new__(cls)
            cls._instance._initialize_logger()
        return cls._instance

    def _initialize_logger(self):
        """初始化日志器"""
        if self._logger is None:
            self._logger = logging.getLogger('MES_Logger')
            self._logger.setLevel(logging.DEBUG)

            # 创建控制台处理器
            handler = logging.StreamHandler(sys.stdout)
            handler.setLevel(logging.DEBUG)

            # 创建格式器
            formatter = logging.Formatter('[%(asctime)s] MES - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)

            self._logger.addHandler(handler)

    def debug(self, msg: str):
        self._logger.debug(msg)

    def info(self, msg: str):
        self._logger.info(msg)

    def warning(self, msg: str):
        self._logger.warning(msg)

    def error(self, msg: str):
        self._logger.error(msg)