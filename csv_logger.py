"""
CSV日志记录器 - 记录烧录结果到CSV文件
"""
import csv
import os
import sys
from pathlib import Path
from datetime import datetime
from config_manager import config_manager
import threading

def _base_dir():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent

class CSVLogger:
    """CSV日志记录器"""

    def __init__(self):
        """初始化CSV记录器"""
        # 获取批次号
        self.batch_name = config_manager.get_batch_name()

        # 创建CSV_LOG/批次号目录
        csv_log_dir = _base_dir() /"LOG"/ "CSV_LOG" / self.batch_name
        csv_log_dir.mkdir(parents=True, exist_ok=True)

        # 创建MODULE_LOG/批次号目录
        module_log_dir = _base_dir() / "LOG"/ "MODULE_LOG" / self.batch_name
        module_log_dir.mkdir(parents=True, exist_ok=True)

        # CSV文件路径（PASS/FAIL分开存放）
        self.pass_csv_file = csv_log_dir / f"{self.batch_name}_PASS.csv"
        self.fail_csv_file = csv_log_dir / f"{self.batch_name}_FAIL.csv"

        # CSV列名
        self.fieldnames = [
            '序号',
            '产品型号',
            '批次号',
            '烧录结果',
            '固件版本号',
            '待校验固件版本号',
            'WiFi_MAC',
            'BT_MAC',
            '错误原因',
            '运行日期',
            '运行用时(秒)'
        ]

        # 确保CSV文件存在并有表头
        self._init_csv_file(self.pass_csv_file)
        self._init_csv_file(self.fail_csv_file)

    def _init_csv_file(self, csv_file):
        """初始化CSV文件，如果文件不存在则创建并写入表头"""
        if not csv_file.exists():
            with open(csv_file, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.DictWriter(f, fieldnames=self.fieldnames)
                writer.writeheader()

    def _get_next_serial_number(self, csv_file):
        """获取指定CSV文件的下一个序号"""
        try:
            if not csv_file.exists():
                return 1

            with open(csv_file, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                if rows:
                    last_serial = int(rows[-1]['序号'])
                    return last_serial + 1
                else:
                    return 1
        except Exception as e:
            print(f"获取序号失败: {e}")
            return 1

    def log_flash_result(self, result, duration_seconds, error_message="", firmware_version="", wifi_mac="", bt_mac="", product_name="", expected_firmware_ver=""):
        """
        记录烧录结果到CSV，PASS和FAIL分别写入对应文件
        """
        try:
            batch_name = config_manager.get_batch_name()
            result_text = "PASS" if result else "FAIL"
            target_file = self.pass_csv_file if result else self.fail_csv_file
            serial_number = self._get_next_serial_number(target_file)
            run_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            record = {
                '序号': serial_number,
                '产品型号': product_name,
                '批次号': batch_name,
                '烧录结果': result_text,
                '固件版本号': firmware_version,
                '待校验固件版本号': expected_firmware_ver,
                'WiFi_MAC': wifi_mac,
                'BT_MAC': bt_mac,
                '错误原因': error_message if not result else "",
                '运行日期': run_date,
                '运行用时(秒)': f"{duration_seconds:.2f}"
            }

            with open(target_file, 'a', newline='', encoding='utf-8-sig') as f:
                writer = csv.DictWriter(f, fieldnames=self.fieldnames)
                writer.writerow(record)

            print(f"烧录记录已保存到CSV: {target_file}")
            self.write_run_log(f"烧录记录已保存到CSV: {target_file}", 'INFO')
            return True

        except Exception as e:
            print(f"保存CSV记录失败: {e}")
            self.write_run_log(f"保存CSV记录失败: {e}", 'ERROR')
            return False



    def get_today_statistics(self):
        """
        获取统计信息，分别从PASS和FAIL文件计数

        返回:
            dict: 包含pass_count, fail_count, total_count, pass_rate
        """
        try:
            def count_rows(csv_file):
                if not csv_file.exists():
                    return 0
                with open(csv_file, 'r', encoding='utf-8-sig') as f:
                    return sum(1 for _ in csv.DictReader(f))

            pass_count = count_rows(self.pass_csv_file)
            fail_count = count_rows(self.fail_csv_file)
            total_count = pass_count + fail_count
            pass_rate = (pass_count / total_count * 100) if total_count > 0 else 0.0

            return {
                'pass_count': pass_count,
                'fail_count': fail_count,
                'total_count': total_count,
                'pass_rate': round(pass_rate, 2)
            }

        except Exception as e:
            print(f"获取统计信息失败: {e}")
            return {
                'pass_count': 0,
                'fail_count': 0,
                'total_count': 0,
                'pass_rate': 0.0
            }

    def write_run_log(self, message, level='INFO'):
        """写入运行日志到 LOG/RUN_LOG 文件夹"""
        run_log_dir = _base_dir() / "LOG" / "RUN_LOG"
        run_log_dir.mkdir(parents=True, exist_ok=True)

        today = datetime.now().strftime('%Y%m%d')
        log_file = run_log_dir / f"run_log_{today}.log"

        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        thread_name = threading.current_thread().name
        log_entry = f"[{timestamp}] [{level}][{thread_name}] {message}\n"
        # log_entry = '[%(asctime)s] [%(level)s] [%(threadName)s] [%(name)s] %(message)s'

        with open(log_file, 'a', encoding='utf-8') as f:
            f.write(log_entry)


# 创建全局CSV记录器实例
try:
    csv_logger = CSVLogger()
except Exception as e:
    print(f"CSV记录器初始化失败: {e}")
    csv_logger = None
log_manager = csv_logger
