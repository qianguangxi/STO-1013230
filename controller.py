"""
烧录控制器 - Realtek 8720C Flash Controller
"""
import sys
import datetime
import time

from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot, QTimer, Qt
from PyQt5.QtWidgets import QMessageBox, QInputDialog, QLineEdit
from PyQt5.QtGui import QTextCharFormat
from PyQt5.QtSerialPort import QSerialPortInfo

from flash_programmer import flash_programmer
from config_manager import config_manager
from csv_logger import csv_logger
from logger_config import setup_logger
from product_firmware_validator import product_firmware_validator
import threading

# 创建模块日志记录器
logger = setup_logger(__name__)


class SelfCheckController(QObject):
    """烧录控制器"""

    # 定义信号
    log_signal = pyqtSignal(str)
    status_signal = pyqtSignal(str)
    progress_signal = pyqtSignal(int)
    flash_result_signal = pyqtSignal(bool, str)  # 烧录结果信号 (success, message)
    display_state_signal = pyqtSignal(str)  # 显示状态信号 (validating/flashing/success/fail)

    def __init__(self, ui, main_logic):
        super().__init__()
        self.ui = ui
        self.main_logic = main_logic

        # F12按键等待状态
        self.waiting_for_f12 = False

        # 连续烧录模式状态
        self.continuous_flash_mode = False

        # 串口设置锁定状态（默认锁定）
        self.serial_settings_locked = True

        # 烧录进行中标志
        self.flashing_in_progress = False

        # 烧录开始时间（用于计算用时）
        self.flash_start_time = None

        self.setup_connections()
        self.setup_timers()
        self.init_serial_ports()
        self.setup_keyboard_monitoring()
        self.init_batch_info()
        self.update_lock_state()
        self.update_statistics()

        # 自动连接串口（从配置文件读取）
        self.auto_connect_serial()

    def setup_connections(self):
        """设置信号槽连接"""
        # 串口控制
        self.ui.connect_btn.clicked.connect(self.connect_serial)
        self.ui.disconnect_btn.clicked.connect(self.disconnect_serial)
        self.ui.lock_unlock_btn.clicked.connect(self.toggle_serial_lock)

        # 烧录控制
        self.ui.start_all_btn.clicked.connect(self.start_flash_mode)
        self.ui.stop_btn.clicked.connect(self.stop_flash_mode)

        # 连接内部信号到UI更新
        self.setup_ui_update_connections()

    def setup_ui_update_connections(self):
        """设置UI更新信号连接"""
        self.log_signal.connect(self._append_log_text)
        self.status_signal.connect(self.ui.status_label.setText)
        self.progress_signal.connect(self.ui.progress_bar.setValue)
        self.flash_result_signal.connect(self.on_flash_result)
        self.display_state_signal.connect(self.on_display_state_change)

    def setup_timers(self):
        """设置定时器"""
        # 串口扫描定时器
        self.port_scan_timer = QTimer()
        self.port_scan_timer.timeout.connect(self.scan_serial_ports)
        self.port_scan_timer.start(3000)  # 每3秒扫描一次

        # 统计信息更新定时器
        self.statistics_timer = QTimer()
        self.statistics_timer.timeout.connect(self.update_statistics)
        self.statistics_timer.start(5000)  # 每5秒更新一次统计信息

    def init_serial_ports(self):
        """初始化串口列表"""
        self.scan_serial_ports()

    def init_batch_info(self):
        """初始化批次信息显示"""
        # 设置批次号
        batch_name = config_manager.get_batch_name()
        self.ui.batch_name_value.setText(batch_name)

        # 填充产品型号下拉框
        model_list = config_manager.get_model_list()
        combo = self.ui.product_name_value
        combo.blockSignals(True)
        combo.clear()
        for model_name, _ in model_list:
            combo.addItem(model_name)
        # 设置当前选中项
        current = config_manager.get_product_name()
        idx = combo.findText(current)
        if idx >= 0:
            combo.setCurrentIndex(idx)
        combo.blockSignals(False)
        combo.currentTextChanged.connect(self.on_product_changed)

        download_mode_label = config_manager.get_download_product_firmware_label()
        self.ui.download_mode.setText(download_mode_label)

    def on_product_changed(self, product_name):
        """产品型号切换时验证密码"""
        password, ok = QInputDialog.getText(
            self.ui, "管理员", "请输入密码:", QLineEdit.Normal
        )
        if ok and password == "admin123":
            config_manager.set_current_product(product_name)
        else:
            if ok:  # 输入了但密码错误
                QMessageBox.warning(self.ui, "密码错误", "密码不正确，型号切换已取消！")
            # 还原到上一个选中项
            combo = self.ui.product_name_value
            combo.blockSignals(True)
            combo.setCurrentText(config_manager.get_product_name())
            combo.blockSignals(False)


    def update_lock_state(self):
        """更新串口锁定状态"""
        is_connected = self.is_serial_connected()

        if self.serial_settings_locked:
            # 锁定状态：禁用所有串口相关控件
            self.ui.port_combo.setEnabled(False)
            self.ui.baudrate_combo.setEnabled(False)
            self.ui.connect_btn.setEnabled(False)
            self.ui.disconnect_btn.setEnabled(False)
            self.ui.lock_unlock_btn.setText("解锁串口设置")
            self.ui.lock_unlock_btn.setStyleSheet("background-color:#3B82F6; color: white; font-weight: bold;")
        else:
            # 解锁状态
            self.ui.port_combo.setEnabled(not is_connected)
            self.ui.baudrate_combo.setEnabled(not is_connected)
            self.ui.connect_btn.setEnabled(not is_connected)
            self.ui.disconnect_btn.setEnabled(is_connected)
            self.ui.lock_unlock_btn.setText("锁定串口设置")
            self.ui.lock_unlock_btn.setStyleSheet("background-color: #2B6296; color: white; font-weight: bold;")

        # 更新烧录按钮状态：只有串口连接成功且已锁定时，才能开始烧录
        can_start_flash = is_connected and self.serial_settings_locked and not self.flashing_in_progress
        self.ui.start_all_btn.setEnabled(can_start_flash)

        # 如果状态不满足开始烧录的条件，同时禁用停止按钮
        if not can_start_flash and not self.continuous_flash_mode:
            self.ui.stop_btn.setEnabled(False)

    def is_serial_connected(self):
        """检查串口是否已连接"""
        # 简化版本：检查串口组件状态
        return self.ui.disconnect_btn.isEnabled() or self.serial_settings_locked

    @pyqtSlot()
    def toggle_serial_lock(self):
        """切换串口锁定状态"""
        try:
            if self.serial_settings_locked:
                # 当前是锁定状态，要解锁需要验证密码
                if self.verify_unlock_password():
                    self.serial_settings_locked = False
                    self.update_lock_state()
                    self.add_log("串口设置已解锁")
                else:
                    self.add_log("密码错误，串口设置保持锁定")
            else:
                # 当前是解锁状态，直接锁定
                self.serial_settings_locked = True
                self.update_lock_state()
                self.add_log("串口设置已锁定")

        except Exception as e:
            QMessageBox.critical(self.ui, "错误", f"解锁操作失败: {str(e)}")

    def verify_unlock_password(self):
        """验证解锁密码"""
        try:
            password, ok = QInputDialog.getText(
                self.ui,
                "串口解锁验证",
                "请输入解锁密码:",
                QLineEdit.Password
            )

            if ok:
                correct_password = "admin123"
                if password == correct_password:
                    return True
                else:
                    QMessageBox.warning(
                        self.ui,
                        "密码错误",
                        "密码不正确，无法解锁串口设置！"
                    )
                    return False
            return False

        except Exception as e:
            QMessageBox.critical(self.ui, "错误", f"密码验证过程中出现错误: {str(e)}")
            return False

    def setup_keyboard_monitoring(self):
        """设置键盘监听"""
        self.ui.installEventFilter(self)

    def eventFilter(self, obj, event):
        """事件过滤器，用于捕获F12按键"""
        if event.type() == event.KeyPress:
            if event.key() == Qt.Key_F12:
                if self.waiting_for_f12:
                    self.on_f12_pressed()
                return True
        return super().eventFilter(obj, event)

    def on_f12_pressed(self):
        """处理F12按键按下事件 - 开始烧录"""
        if self.waiting_for_f12 and not self.flashing_in_progress:
            self.waiting_for_f12 = False
            self.flashing_in_progress = True

            # 记录开始时间
            self.flash_start_time = datetime.datetime.now()

            self.clear_log()
            self.add_log("检测到F12按键...")

            #加延时是为了确保上电稳定后，再开始烧录
            # time.sleep(0.1)

            # 根据烧录模式更新初始状态显示
            download_mode = config_manager.get_download_product_firmware()
            if download_mode == '1':
                # 应用固件模式：先显示"校验中"
                self.status_signal.emit("状态: 预校验中...")
                self.set_validating_display()
            else:
                # 测试固件模式：直接显示"烧录中"
                self.status_signal.emit("状态: 烧录进行中...")
                self.set_flashing_display()

            # 禁用开始按钮
            self.ui.start_all_btn.setEnabled(False)

            # 延迟300ms后再显示配置信息和开始烧录（让清空效果更明显）
            QTimer.singleShot(300, self.start_flash_process)



    @pyqtSlot()
    def scan_serial_ports(self):
        """扫描可用串口"""
        required_port = config_manager.get_com_port()
        # 获取当前可用串口列表
        ports = QSerialPortInfo.availablePorts()
        port_names = [port.portName() for port in ports]

        if self.serial_settings_locked and required_port not in port_names:
            self.add_log(f"警告：{required_port} 串口已丢失！")

            # 停止定时器，避免重复弹窗
            self.port_scan_timer.stop()

            # 停止烧录模式
            if self.continuous_flash_mode:
                self.stop_flash_mode()


            # COM13丢失了！
            QMessageBox.critical(
                self.ui,
                "串口丢失",
                f"{required_port} 串口已断开！请重新连接设备后重启软件。"
            )

            sys.exit(1)



        # 原有的更新下拉框逻辑（只在解锁状态更新）
        if not self.is_serial_connected() or not self.serial_settings_locked:
            current_text = self.ui.port_combo.currentText()
            self.ui.port_combo.clear()
            self.ui.port_combo.addItems(port_names)

            # 恢复之前选择的串口
            if current_text in port_names:
                self.ui.port_combo.setCurrentText(current_text)

            self.update_lock_state()



    @pyqtSlot()
    def connect_serial(self):
        """连接串口"""
        if self.serial_settings_locked:
            QMessageBox.warning(
                self.ui,
                "操作被锁定",
                "串口设置已锁定！\n请先点击解锁按钮并输入正确密码才能连接串口。"
            )
            return

        port = self.ui.port_combo.currentText()
        baudrate = int(self.ui.baudrate_combo.currentText())

        if not port:
            QMessageBox.warning(self.ui, "警告", "请选择串口")
            return

        # 简单记录连接信息
        # self.add_log(f"串口已连接: {port} @ {baudrate}")
        # self.add_log("请点击'锁定串口设置'按钮后才能开始烧录")
        self.update_lock_state()

    @pyqtSlot()
    def disconnect_serial(self):
        """断开串口"""
        self.add_log("串口已断开")
        self.update_lock_state()

    def auto_connect_serial(self):
        """自动连接串口（从配置文件读取端口和波特率）"""
        port = config_manager.get_com_port()
        baudrate = config_manager.get_baudrate()

        ports = QSerialPortInfo.availablePorts()
        port_names = [p.portName() for p in ports]

        if port not in port_names:
            QMessageBox.critical(
                self.ui,
                "串口错误",
                f"未检测到COM13端口号，请设置当前夹具烧录端口号为COM13！！"
            )
            self.add_log(f"未检测到COM13端口号，请设置当前夹具烧录端口号为COM13！！")
            sys.exit(1)
            # 禁用开始按钮
            # self.ui.start_all_btn.setEnabled(False)
            # return


        # 设置UI显示
        index = self.ui.port_combo.findText(port)
        if index >= 0:
            self.ui.port_combo.setCurrentIndex(index)

        index = self.ui.baudrate_combo.findText(str(baudrate))
        if index >= 0:
            self.ui.baudrate_combo.setCurrentIndex(index)

        # 连接成功后自动锁定串口设置
        self.serial_settings_locked = True
        self.update_lock_state()
        # self.add_log("串口设置已自动锁定，可以开始烧录")

    @pyqtSlot()
    def start_flash_mode(self):
        """开始烧录模式 - 进入连续烧录模式"""
        self.continuous_flash_mode = True

        # 禁用开始按钮，启用停止按钮
        self.ui.start_all_btn.setEnabled(False)
        self.ui.stop_btn.setEnabled(True)
        self.ui.product_name_value.setEnabled(False)

        # 设置等待F12状态
        self.waiting_for_f12 = True
        # self.add_log("进入连续烧录模式")
        # self.add_log("请按F12键开始烧录！")

        # 更新状态显示为等待F12
        self.status_signal.emit("状态: 等待F12触发...")
        self.set_waiting_display()

    @pyqtSlot()
    def stop_flash_mode(self):
        """停止烧录模式 - 退出连续烧录模式"""
        self.continuous_flash_mode = False
        self.waiting_for_f12 = False
        self.flashing_in_progress = False

        # 更新按钮状态
        is_connected = self.is_serial_connected()
        can_start_flash = is_connected and self.serial_settings_locked
        self.ui.start_all_btn.setEnabled(can_start_flash)
        self.ui.stop_btn.setEnabled(False)
        self.ui.product_name_value.setEnabled(True)

        # 重置显示
        self.reset_to_waiting_state()
        self.add_log("退出烧录模式")

    def start_flash_process(self):
        """开始烧录流程"""
        try:
            # 显示烧录配置信息
            flash_info = flash_programmer.get_flash_info()
            for key, value in flash_info.items():
                self.add_log(f"{key}: {value}")

            #在后台线程中执行烧录
            flash_thread = threading.Thread(target=self._flash_thread_worker)
            flash_thread.daemon = True
            flash_thread.start()

            # # 开始烧录
            # success, message = flash_programmer.flash(
            #     progress_callback=self.on_flash_progress,
            #     output_callback=self.on_flash_output
            # )
            #
            # # 发送烧录结果信号
            # self.flash_result_signal.emit(success, message)

        except Exception as e:
            error_msg = f"烧录过程异常: {str(e)}"
            self.add_log(error_msg)
            self.flash_result_signal.emit(False, error_msg)

    def _flash_thread_worker(self):
        """烧录线程工作函数"""
        try:
            # 检查烧录模式
            download_mode = config_manager.get_download_product_firmware()

            # 如果是应用固件烧录模式（mode=1），需要进行预校验
            if download_mode == '1':
                # 显示"校验中"状态
                self.display_state_signal.emit("validating")
                msg = "================应用固件烧录模式-开始校验 ==============="
                self.log_signal.emit(msg)
                csv_logger.write_run_log(msg, 'INFO')

                def log_callback(msg):
                    if 'Test Result: PASS' in msg:
                        self.log_signal.emit(f'<span style="color:green">{msg}</span>')
                    elif 'Test Result: FAIL' in msg:
                        self.log_signal.emit(f'<span style="color:red">{msg}</span>')
                    else:
                        self.log_signal.emit(msg)

                # 执行预校验
                validation_success, validation_message, validation_data = product_firmware_validator.validate(
                    log_callback=log_callback
                )
                # 保存校验数据
                self.validation_data = validation_data

                if not validation_success:
                    # 预校验失败，显示"校验失败"
                    error_msg = f"{validation_message}"
                    self.log_signal.emit(f"{error_msg}\n")
                    self.display_state_signal.emit("validation_failed")
                    self.flash_result_signal.emit(False, error_msg)
                    return


                self.log_signal.emit("============== 校验通过，开始烧录 ==============")
                csv_logger.write_run_log("============== 校验通过，开始烧录 ==============", 'INFO')

                # 预校验成功后，需要恢复波特率到配置值
                # 注意：预校验模块会自动关闭串口，烧录工具会使用自己的串口连接
                time.sleep(0.2)  # 等待串口稳定

            # 显示"烧录中"状态
            self.display_state_signal.emit("flashing")

            #如果是测试固件，则直接到这里，如果前面烧录应用固件前校验成功后，则也进入到烧录流程
            # 开始烧录（在后台线程中执行）
            success, message = flash_programmer.flash(
                progress_callback=self.on_flash_progress,
                output_callback=self.on_flash_output
            )

            #第一次失败后，不管测试固件还是应用固件，都自动再重试一次
            if not success:
                self.log_signal.emit("===== 第一次进入下载模式失败，正在重试 ====")
                csv_logger.write_run_log("============== 第一次进入下载模式失败，正在重试==============", 'INFO')
                time.sleep(0.5)
                success, message = flash_programmer.flash(
                    progress_callback=self.on_flash_progress,
                    output_callback=self.on_flash_output
                )

                if success:
                    self.log_signal.emit("============== 重试烧录成功 ==============")
                    csv_logger.write_run_log("============== 重试烧录成功 ==============", 'INFO')
                else:
                    self.log_signal.emit("==============  重试烧录仍然失败 ==============")
                    csv_logger.write_run_log("============== 重试烧录仍然失败 ==============", 'INFO')


            # 发送烧录结果信号（信号是线程安全的）
            self.flash_result_signal.emit(success, message)

        except Exception as e:
            error_msg = f"烧录过程异常: {str(e)}"
            # 通过信号发送错误，确保线程安全
            self.flash_result_signal.emit(False, error_msg)

    def on_flash_progress(self, progress):
        """烧录进度回调"""
        # self.progress_signal.emit(progress)
        pass

    def on_flash_output(self, output):
        """烧录输出回调"""
        self.add_log(output.strip())

    @pyqtSlot(str)
    def on_display_state_change(self, state):
        """处理显示状态变化"""
        if state == "validating":
            self.set_validating_display()
            self.status_signal.emit("状态: 预校验中...")
        elif state == "flashing":
            self.set_flashing_display()
            self.status_signal.emit("状态: 烧录进行中...")
        elif state == "validation_failed":
            self.update_result_display("校验失败", False)
            self.status_signal.emit("状态: 校验失败")

    @pyqtSlot(bool, str)
    def on_flash_result(self, success, message):
        """处理烧录结果"""
        self.flashing_in_progress = False

        # 计算用时
        duration_seconds = 0
        if self.flash_start_time:
            end_time = datetime.datetime.now()
            duration = end_time - self.flash_start_time
            duration_seconds = duration.total_seconds()
            self.add_log(f"总用时: {duration_seconds:.2f} 秒")

        # 判断是预校验失败还是烧录失败
        is_validation_failure = "预校验失败" in message

        #烧录成功
        if success:
            self.add_log(f"烧录成功：{message}")
            self.update_result_display("烧录成功", True)

        # 失败
        else:
            if is_validation_failure:
                # 预校验失败：已经通过 display_state_signal 显示了"校验失败"，不再覆盖
                self.add_log(f"校验失败：{message}")
                # 不调用 update_result_display，保持"校验失败"的显示
            else:
                # 烧录失败
                self.add_log(f"烧录失败：{message}")
                self.update_result_display("烧录失败", False)

        # 记录到CSV
        if csv_logger:
            error_msg = "" if success else message

            # 获取额外信息（应用固件模式才有）
            firmware_version = getattr(self, 'validation_data', {}).get('firmware_version', '')
            wifi_mac = getattr(self, 'validation_data', {}).get('wifi_mac', '')
            bt_mac = getattr(self, 'validation_data', {}).get('bt_mac', '')

            csv_result = csv_logger.log_flash_result(
                success,
                duration_seconds,
                error_msg,
                firmware_version=firmware_version,
                wifi_mac=wifi_mac,
                bt_mac=bt_mac,
                product_name=config_manager.get_product_name(),
                expected_firmware_ver=config_manager.get_test_firmware_ver()
            )

            if csv_result:
                self.add_log("烧录结果已记录到CSV")
            else:
                self.add_log("警告：CSV记录失败！请检查磁盘空间和文件权限！可能导致统计数据不准确!")
                csv_logger.write_run_log("CSV记录失败，可能导致统计数据不准确")

            # 清空校验数据
            self.validation_data = {}

        # 更新统计信息
        self.update_statistics()

        # 如果在连续烧录模式，自动回到等待状态
        if self.continuous_flash_mode:
            QTimer.singleShot(1000, self.prepare_next_flash)
        else:
            # 单次烧录模式，恢复开始按钮
            is_connected = self.is_serial_connected()
            can_start_flash = is_connected and self.serial_settings_locked
            self.ui.start_all_btn.setEnabled(can_start_flash)

    def prepare_next_flash(self):
        """准备下一次烧录"""
        if self.continuous_flash_mode:
            self.waiting_for_f12 = True
            #self.clear_log()
            #self.add_log("=== 等待下一次烧录 ===")
            #self.add_log("请按F12键开始烧录！")
            self.status_signal.emit("状态: 等待F12触发...")
            #self.set_waiting_display()
            #self.progress_signal.emit(0)

    @pyqtSlot()
    def update_statistics(self):
        """更新统计信息显示"""
        try:
            if csv_logger:
                stats = csv_logger.get_today_statistics()

                # 更新UI显示统计信息（如果UI有这些组件）
                if hasattr(self.ui, 'pass_count_value'):
                    self.ui.pass_count_value.setText(str(stats['pass_count']))
                if hasattr(self.ui, 'fail_count_value'):
                    self.ui.fail_count_value.setText(str(stats['fail_count']))
                if hasattr(self.ui, 'total_count_value'):
                    self.ui.total_count_value.setText(str(stats['total_count']))
                if hasattr(self.ui, 'pass_rate_value'):
                    self.ui.pass_rate_value.setText(f"{stats['pass_rate']}%")

        except Exception as e:
            logger.debug(f"更新统计信息失败: {e}")

    @pyqtSlot()
    def clear_log(self):
        """清除日志"""
        self.ui.log_text.clear()

    def _append_log_text(self, message):
        """追加日志文本，追加后重置字符格式，防止HTML颜色渗漏到后续普通文本"""
        self.ui.log_text.append(message)
        self.ui.log_text.setCurrentCharFormat(QTextCharFormat())

    @pyqtSlot(str)
    def add_log(self, message):
        """添加日志"""
        timestamp = datetime.datetime.now().strftime('%H:%M:%S')
        log_message = f"[{timestamp}] {message}"
        self.log_signal.emit(log_message)

    def update_result_display(self, result_text, success):
        """更新烧录结果显示"""
        if success:
            # 成功 - 绿底黑字
            style = """QLabel {
    background-color: #4CAF50;
    border: 2px solid #2E7D32;
    border-radius: 8px;
    padding: 10px;
    font-size: 60px;
    font-weight: bold;
    color: black;
}"""
        else:
            # 失败 - 红底黑字
            style = """QLabel {
    background-color: #F44336;
    border: 2px solid #C62828;
    border-radius: 8px;
    padding: 10px;
    font-size: 60px;
    font-weight: bold;
    color: black;
}"""

        self.ui.overall_result_label.setText(result_text)
        self.ui.overall_result_label.setStyleSheet(style)

    def set_validating_display(self):
        """设置预校验中的显示状态"""
        style = """QLabel {
    background-color: #FF9800;
    border: 2px solid #E65100;
    border-radius: 8px;
    padding: 10px;
    font-size: 50px;
    font-weight: bold;
    color: black;
}"""
        self.ui.overall_result_label.setText("校验中...")
        self.ui.overall_result_label.setStyleSheet(style)

    def set_flashing_display(self):
        """设置烧录中的显示状态"""
        style = """QLabel {
    background-color: #FFC107;
    border: 2px solid #F57C00;
    border-radius: 8px;
    padding: 10px;
    font-size: 50px;
    font-weight: bold;
    color: black;
}"""
        self.ui.overall_result_label.setText("烧录中...")
        self.ui.overall_result_label.setStyleSheet(style)

    def set_waiting_display(self):
        """设置等待F12的显示状态"""
        style = """QLabel {
    background-color: #17A2B8;
    border: 2px solid #117A8B;
    border-radius: 8px;
    padding: 10px;
    font-size: 30px;
    font-weight: bold;
    color: white;
}"""
        self.ui.overall_result_label.setText("等待F12触发...")
        self.ui.overall_result_label.setStyleSheet(style)

    def reset_to_waiting_state(self):
        """重置到等待状态"""
        if self.continuous_flash_mode:
            self.set_waiting_display()
        else:
            style = """QLabel {
    background-color: #f0f0f0;
    border: 2px solid #cccccc;
    border-radius: 8px;
    padding: 10px;
    font-size: 30px;
    font-weight: bold;
    color: #666666;
}"""
            self.ui.overall_result_label.setText("等待烧录...")
            self.ui.overall_result_label.setStyleSheet(style)

        self.ui.progress_bar.setValue(0)
