"""
日志管理器 - 管理LOG文件夹中的CSV_LOG和RUN_LOG
支持基于大小的日志轮转
"""

import os
import csv
import datetime
import threading
from pathlib import Path
from config_manager import config_manager


class LogManager:
    """日志管理器"""

    # 日志文件大小限制（字节）
    MAX_LOG_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
    MAX_CSV_FILE_SIZE = 50 * 1024 * 1024  # 50 MB (CSV文件可以大一些)

    def __init__(self):
        self.log_dir = Path(__file__).parent / "LOG"
        self.csv_log_dir = self.log_dir / "CSV_LOG"
        self.run_log_dir = self.log_dir / "RUN_LOG"

        # 确保目录存在
        self.ensure_directories()

        # 当前批次路径
        self.current_batch_path = None
        self.init_batch_directories()

        # 当前运行日志文件路径（缓存）
        self._current_run_log_path = None

    def ensure_directories(self):
        """确保必要的目录存在"""
        self.log_dir.mkdir(exist_ok=True)
        self.csv_log_dir.mkdir(exist_ok=True)
        self.run_log_dir.mkdir(exist_ok=True)

    def init_batch_directories(self):
        """初始化批次目录结构"""
        batch_name = config_manager.get_batch_name()
        is_rework = config_manager.is_rework()

        # 确定返工/非返工目录
        work_type = "返工" if is_rework else "正常生产"
        work_type_dir = self.csv_log_dir / work_type
        work_type_dir.mkdir(exist_ok=True)

        # 创建批次目录
        batch_dir = work_type_dir / batch_name
        batch_dir.mkdir(exist_ok=True)

        # 创建PASS/FAIL目录
        pass_dir = batch_dir / "PASS"
        fail_dir = batch_dir / "FAIL"
        pass_dir.mkdir(exist_ok=True)
        fail_dir.mkdir(exist_ok=True)

        self.current_batch_path = batch_dir
        return batch_dir

    def get_csv_file_path(self, result_type):
        """
        获取CSV文件路径
        result_type: 'PASS' 或 'FAIL'
        """
        if not self.current_batch_path:
            self.init_batch_directories()

        result_dir = self.current_batch_path / result_type
        filename = f"{result_type}.csv"

        return result_dir / filename

    def get_run_log_file_path(self):
        """
        获取运行日志文件路径（带轮转支持）
        如果当前文件超过大小限制，自动切换到新文件
        """
        timestamp = datetime.datetime.now().strftime('%Y%m%d')
        base_filename = f"run_log_{timestamp}"

        # 查找当前可用的文件（未超过大小限制的）
        index = 0
        while True:
            if index == 0:
                filename = f"{base_filename}.log"
            else:
                filename = f"{base_filename}_{index}.log"

            file_path = self.run_log_dir / filename

            # 如果文件不存在，使用这个文件
            if not file_path.exists():
                return file_path

            # 如果文件存在但未超过大小限制，使用这个文件
            file_size = file_path.stat().st_size
            if file_size < self.MAX_LOG_FILE_SIZE:
                return file_path

            # 文件已满，尝试下一个索引
            index += 1

            # 安全限制：最多999个文件
            if index > 999:
                # 如果超过999个文件，使用最后一个（虽然可能会很大）
                return file_path

    def write_test_result_csv(self, test_results, result_type):
        """
        写入测试结果到CSV文件
        test_results: 测试结果字典
        result_type: 'PASS' 或 'FAIL'
        """
        csv_file_path = self.get_csv_file_path(result_type)

        # 检查文件是否存在，如果不存在则创建并写入表头
        file_exists = csv_file_path.exists()

        # 获取统计数据
        stats = self.get_today_statistics()

        with open(csv_file_path, 'a', newline='', encoding='utf-8-sig') as csvfile:  # 使用utf-8-sig避免乱码
            writer = csv.writer(csvfile)

            # 如果是新文件，写入统计信息和表头
            if not file_exists:
                # 第一行：统计信息
                if result_type == 'PASS':
                    writer.writerow([f'成功次数: {stats["pass_count"]}'])
                else:
                    writer.writerow([f'失败次数: {stats["fail_count"]}'])

                # 第二行：空行
                writer.writerow([])

                # 第三行：数据表头（新增陀螺仪6个参数）
                fieldnames = [
                    '测试时间', 'MAC地址', 'MAC验证', '固件版本', '固件版本验证',
                    'X轴加速度', 'X轴角速度', 'Y轴加速度', 'Y轴角速度', 'Z轴加速度', 'Z轴角速度', '陀螺仪校准分析',
                    '音频相似度评分', '麦克风状态',
                    '充电电流', '低功耗电流', '工作电流',
                    '红灯', '绿灯', '蓝灯', '总体结果','测试用时(s)'
                ]
                writer.writerow(fieldnames)

            # 获取测试项启用配置
            verify_config = config_manager.get_test_item_verify_config()

            # 准备写入的数据（新增陀螺仪6个参数和分析信息）
            row_data = [
                datetime.datetime.now().strftime('%Y-%m-%d-%H:%M:%S'),
                test_results.get('mac', ''),
                '通过' if test_results.get('mac_server_verified', False) else '失败' if verify_config['mac_address'] else '未测试',
                test_results.get('firmware', ''),
                '通过' if test_results.get('firmware_version_matched', False) else '失败' if verify_config['fw_version'] else '未测试',
                test_results.get('gyro_x_accel', '') if verify_config['gyro'] else '',  # X轴加速度
                test_results.get('gyro_x_gyro', '') if verify_config['gyro'] else '',   # X轴角速度
                test_results.get('gyro_y_accel', '') if verify_config['gyro'] else '',  # Y轴加速度
                test_results.get('gyro_y_gyro', '') if verify_config['gyro'] else '',   # Y轴角速度
                test_results.get('gyro_z_accel', '') if verify_config['gyro'] else '',  # Z轴加速度
                test_results.get('gyro_z_gyro', '') if verify_config['gyro'] else '',   # Z轴角速度
                test_results.get('gyro_analysis', '') if verify_config['gyro'] else '未测试',  # 陀螺仪校准分析
                test_results.get('mic_score', '') if verify_config['voice'] else '',  # 音频相似度评分
                test_results.get('mic_status', '') if verify_config['voice'] else '未测试',
                test_results.get('charge_current', '') if verify_config['current'] else '',
                test_results.get('sleep_current', '') if verify_config['current'] else '',
                test_results.get('work_current', '') if verify_config['current'] else '',
                ('正常' if test_results.get('red_led', False) else '异常') if verify_config['rgb'] else '未测试',
                ('正常' if test_results.get('green_led', False) else '异常') if verify_config['rgb'] else '未测试',
                ('正常' if test_results.get('blue_led', False) else '异常') if verify_config['rgb'] else '未测试',
                result_type,
                test_results.get('test_duration', '')  # 测试用时（秒）
            ]

            writer.writerow(row_data)

        # 写入后更新统计信息（重写第一行）
        self._update_statistics_line(csv_file_path, result_type)

    def write_run_log(self, message, level='INFO'):
        """
        写入运行日志 - 包含线程信息
        message: 日志消息
        level: 日志级别 (INFO, WARNING, ERROR, DEBUG)
        自动轮转：当文件超过 MAX_LOG_FILE_SIZE (10MB) 时自动创建新文件
        文件命名：run_log_YYYYMMDD.log -> run_log_YYYYMMDD_1.log -> run_log_YYYYMMDD_2.log ...
        """
        log_file_path = self.get_run_log_file_path()
        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        # 获取当前线程名称
        thread_name = threading.current_thread().name

        # 新格式：[时间] [级别] [线程名] 消息
        log_entry = f"[{timestamp}] [{level}] [{thread_name}] {message}\n"

        # 如果是新文件，添加文件头
        is_new_file = not log_file_path.exists()

        with open(log_file_path, 'a', encoding='utf-8') as logfile:
            logfile.write(log_entry)

    def _update_statistics_line(self, csv_file_path, result_type):
        """更新CSV文件第一行的统计信息"""
        try:
            # 重新计算统计数据
            stats = self.get_today_statistics()

            # 读取现有文件内容
            with open(csv_file_path, 'r', encoding='utf-8-sig') as f:
                lines = f.readlines()

            if lines:
                # 更新第一行统计信息
                if result_type == 'PASS':
                    new_stats_line = f'成功次数: {stats["pass_count"]}\n'
                else:
                    new_stats_line = f'失败次数: {stats["fail_count"]}\n'

                lines[0] = new_stats_line

                # 重写文件
                with open(csv_file_path, 'w', encoding='utf-8-sig') as f:
                    f.writelines(lines)

        except Exception as e:
            self.write_run_log(f"更新统计信息失败: {str(e)}", 'ERROR')

    def get_today_statistics(self):
        """获取今日统计数据"""
        today = datetime.datetime.now().strftime('%Y%m%d')

        pass_file = self.get_csv_file_path('PASS')
        fail_file = self.get_csv_file_path('FAIL')

        pass_count = 0
        fail_count = 0

        # 统计PASS数量（跳过统计行、空行和表头）
        if pass_file.exists():
            with open(pass_file, 'r', encoding='utf-8-sig') as f:
                reader = csv.reader(f)
                lines = list(reader)
                # 跳过第一行（统计）、第二行（空行）、第三行（表头）
                data_lines = lines[3:] if len(lines) > 3 else []
                pass_count = len(data_lines)

        # 统计FAIL数量（跳过统计行、空行和表头）
        if fail_file.exists():
            with open(fail_file, 'r', encoding='utf-8-sig') as f:
                reader = csv.reader(f)
                lines = list(reader)
                # 跳过第一行（统计）、第二行（空行）、第三行（表头）
                data_lines = lines[3:] if len(lines) > 3 else []
                fail_count = len(data_lines)

        total_count = pass_count + fail_count
        pass_rate = (pass_count / total_count * 100) if total_count > 0 else 0

        return {
            'pass_count': pass_count,
            'fail_count': fail_count,
            'total_count': total_count,
            'pass_rate': round(pass_rate, 2)
        }

    def refresh_batch_directories(self):
        """刷新批次目录（当配置更改时调用）"""
        self.init_batch_directories()

    def get_recent_test_results(self, count=10):
        """获取最近的测试结果"""
        results = []

        # 从PASS和FAIL文件中读取最近的结果
        for result_type in ['PASS', 'FAIL']:
            csv_file = self.get_csv_file_path(result_type)
            if csv_file.exists():
                with open(csv_file, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        row['结果'] = result_type
                        results.append(row)

        # 按时间排序，返回最近的count条记录
        results.sort(key=lambda x: x.get('时间', ''), reverse=True)
        return results[:count]

    def cleanup_old_logs(self, days=30):
        """清理旧日志文件"""
        cutoff_date = datetime.datetime.now() - datetime.timedelta(days=days)

        # 清理运行日志
        for log_file in self.run_log_dir.glob('*.log'):
            if log_file.stat().st_mtime < cutoff_date.timestamp():
                log_file.unlink()
                self.write_run_log(f"已清理旧日志文件: {log_file.name}")

    def export_batch_summary(self):
        """导出批次汇总报告"""
        stats = self.get_today_statistics()
        recent_results = self.get_recent_test_results(100)  # 最近100条记录

        summary_file = self.current_batch_path / f"batch_summary_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

        with open(summary_file, 'w', encoding='utf-8') as f:
            f.write(f"批次汇总报告\n")
            f.write(f"生成时间: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"批次号: {config_manager.get_batch_name()}\n")
            f.write(f"产品型号: {config_manager.get_product_model()}\n")
            f.write(f"返工状态: {'是' if config_manager.is_rework() else '否'}\n")
            f.write(f"\n统计数据:\n")
            f.write(f"总测试数: {stats['total_count']}\n")
            f.write(f"通过数: {stats['pass_count']}\n")
            f.write(f"失败数: {stats['fail_count']}\n")
            f.write(f"通过率: {stats['pass_rate']}%\n")

        return summary_file


# 创建全局日志管理器实例
log_manager = LogManager()