"""
串口通信模块 - BLE协议版本
负责串口通信和BLE协议帧的收发
使用 handle_protocol.py 处理协议层的数据
"""
import serial
import sys
import time
import threading
import queue
from PyQt5.QtCore import QObject, pyqtSignal
from logger_config import setup_logger
from log_manager import log_manager

# 导入BLE协议处理器
from handle_protocol import BLEProtocolHandler

# 创建模块日志记录器
logger = setup_logger(__name__)


class SerialCommunicator(QObject):
    """串口通信类 - 适配BLE协议"""

    # 定义信号
    connection_lost = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.serial_port = None
        self.is_connected = False
        self.read_thread = None
        self.stop_reading = False

        # 响应数据队列 - 用于线程间通信（存储原始字节数据）
        self.response_queue = queue.Queue()

        # BLE协议处理器
        self.protocol = BLEProtocolHandler()

        # 响应超时时间（秒）- BLE协议不需要等待"OK"，可以缩短
        self.timeout = 2  # 2秒超时

    def connect(self, port, baudrate=115200, timeout=1):
        """连接串口"""
        try:
            self.serial_port = serial.Serial(
                port=port,
                baudrate=baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=timeout
            )

            # 清空缓冲区
            self.serial_port.flushInput()
            self.serial_port.flushOutput()

            self.is_connected = True
            self.stop_reading = False
            

            # 启动读取线程
            self.read_thread = threading.Thread(target=self._read_thread)
            self.read_thread.daemon = True
            self.read_thread.start()

            return True

        except Exception as e:
            logger.error(f"串口连接失败: {e}")
            return False

    def disconnect(self):
        """断开串口连接"""
        self.is_connected = False
        self.stop_reading = True

        if self.read_thread and self.read_thread.is_alive():
            self.read_thread.join(timeout=2)

        if self.serial_port and self.serial_port.is_open:
            self.serial_port.close()

        self.serial_port = None

    def _read_thread(self):
        """
        统一的后台读取线程 - BLE协议版本
        读取原始字节数据，放入队列供解析
        """
        buffer = bytearray()  # 字节缓冲区，用于处理不完整的帧

        while not self.stop_reading and self.is_connected:
            try:
                if self.serial_port and self.serial_port.in_waiting:
                    # 一次性读取所有可用数据
                    chunk = self.serial_port.read(self.serial_port.in_waiting)
                    buffer.extend(chunk)

                    logger.debug(f"读取 {len(chunk)} 字节, 缓冲区共 {len(buffer)} 字节")
                    log_manager.write_run_log(f"读取 {len(chunk)} 字节, 缓冲区共 {len(buffer)} 字节", 'DEBUG')
                    logger.debug(f"缓冲区内容: {self.protocol.format_frame_hex(buffer)}")
                    log_manager.write_run_log(f"缓冲区内容: {self.protocol.format_frame_hex(buffer)}", 'DEBUG')

                    # 尝试从缓冲区中提取完整的帧
                    while True:
                        frame_data, remaining_buffer = self.protocol.find_frame_in_buffer(bytes(buffer))

                        if frame_data is None:
                            # 没有找到完整帧，等待更多数据
                            buffer = bytearray(remaining_buffer)
                            break

                        # 找到完整帧，放入队列
                        self.response_queue.put(frame_data)
                        logger.debug(f"提取完整帧: {self.protocol.format_frame_hex(frame_data)}")
                        log_manager.write_run_log(f"提取完整帧: {self.protocol.format_frame_hex(frame_data)}", 'DEBUG')

                        # 更新缓冲区
                        buffer = bytearray(remaining_buffer)

                # 短暂休眠，避免CPU占用过高
                time.sleep(0.01)

            except Exception as e:
                logger.error(f"读取数据错误: {e}")
                # 发出连接丢失信号
                self.connection_lost.emit()
                break

    def send_frame(self, frame_bytes, wait_response=True, timeout=None):
        """
        发送BLE协议帧

        Args:
            frame_bytes: 完整的BLE协议帧 (bytes)
            wait_response: 是否等待响应，默认True
            timeout: 超时时间（秒），如果为None则使用默认值

        Returns:
            dict: 解析后的响应帧字典，或 None（无响应/超时）
        """
        if not self.is_connected or not self.serial_port:
            logger.error("串口未连接，无法发送帧")
            return None

        try:
            # 打印发送的帧（调试用）
            logger.debug(f"发送帧: {self.protocol.format_frame_hex(frame_bytes)}")
            log_manager.write_run_log(f"发送帧: {self.protocol.format_frame_hex(frame_bytes)}", 'DEBUG')

            # 发送帧
            self.serial_port.write(frame_bytes)
            self.serial_port.flush()

            if not wait_response:
                return True

            # 等待响应（传递timeout参数）
            response_frame = self._wait_for_response(timeout=timeout)

            if response_frame:
                # 解析响应帧
                parsed = self.protocol.parse_frame(response_frame)
                return parsed
            else:
                logger.warning("未收到响应")
                return None

        except Exception as e:
            logger.error(f"发送帧失败: {e}")
            return None

    def _wait_for_response(self, timeout=None):
        """
        等待响应帧 - BLE协议版本

        BLE协议特点:
        - 不需要等待"OK"标志
        - 通过帧头和Length字段判断完整性
        - 收到一个完整帧即可返回

        Args:
            timeout: 超时时间（秒），如果为None则使用self.timeout

        Returns:
            bytes: 完整的响应帧，或 None（超时）
        """
        # 使用传入的timeout，如果没有则使用默认值
        actual_timeout = timeout if timeout is not None else self.timeout

        start_time = time.time()

        # 清空队列中的旧数据（发送新命令前的残留数据）
        cleared_count = 0
        while not self.response_queue.empty():
            try:
                old_data = self.response_queue.get_nowait()
                logger.debug(f"清空旧帧: {self.protocol.format_frame_hex(old_data)}")
                cleared_count += 1
            except queue.Empty:
                break

        if cleared_count > 0:
            logger.debug(f"已清空 {cleared_count} 个旧帧")

        logger.debug(f"开始等待响应，超时时间: {actual_timeout}秒")

        # 等待响应帧
        while time.time() - start_time < actual_timeout:
            try:
                # 从队列读取完整的帧数据，设置100ms超时
                frame_data = self.response_queue.get(timeout=0.1)

                logger.debug(f"收到响应帧: {self.protocol.format_frame_hex(frame_data)}")
                log_manager.write_run_log(f"收到响应帧: {self.protocol.format_frame_hex(frame_data)}", 'DEBUG')

                # 验证帧的有效性
                parsed = self.protocol.parse_frame(frame_data)

                if parsed and parsed['valid']:
                    # 收到有效帧，立即返回
                    return frame_data
                else:
                    # 无效帧，继续等待
                    logger.warning("收到无效帧，继续等待")
                    continue

            except queue.Empty:
                # 队列暂时为空，继续等待
                continue

        # 超时
        logger.warning(f"等待响应超时 ({actual_timeout}秒)")
        return None

    # ==================== 业务接口层 ====================
    # 提供与原来相同的业务接口，保证向上兼容

    def enter_production_test_mode(self, timeout=None):
        """
        进入产测模式（所有测试前必须先执行）

        发送: 5A A5 00 01 02 00 05
        接收: 5A A5 00 03 03 00 05 00

        Args:
            timeout: 超时时间（秒），如果为None则使用默认值

        Returns:
            bool: True（进入成功）或 False（进入失败）
        """
        logger.debug("========== 进入产测模式 ==========")
        log_manager.write_run_log("========== 进入产测模式 ==========", 'DEBUG')

        # 构建SET请求帧（无参数）
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_PRODUCTION_TEST_MODE,
            b''  # 无参数
        )

        # 发送并等待响应（传递timeout）
        response = self.send_frame(frame, timeout=timeout)

        if response and response['valid']:
            # 检查操作码是否为STS（状态响应）
            if response['opcode'] == self.protocol.OPCODE_STS:
                # 检查属性类型是否匹配
                if response['attr_type'] == self.protocol.ATTR_PRODUCTION_TEST_MODE:
                    # 检查参数是否为 0x00（成功标志）
                    if len(response['attr_param']) >= 1 and response['attr_param'][0] == 0x00:
                        logger.debug(f"进入产测模式成功")
                        log_manager.write_run_log("进入产测模式成功", 'DEBUG')
                        logger.debug(f"=====================================")
                        log_manager.write_run_log("=====================================", 'DEBUG')
                        return True
                    else:
                        logger.warning(f"响应参数不是0x00: {response['attr_param'].hex()}")
                else:
                    logger.warning(f"响应的属性类型不匹配: {response['attr_type_name']}")
            else:
                logger.warning(f"响应的操作码不是STS: {response['opcode_name']}")

        logger.error(f"进入产测模式失败")
        log_manager.write_run_log("进入产测模式失败", 'ERROR')
        logger.error(f"=====================================")
        log_manager.write_run_log("=====================================", 'ERROR')
        return False

    def get_mac_address(self, timeout=None):
        """
        获取MAC地址（自定义扩展）

        Args:
            timeout: 超时时间（秒），如果为None则使用默认值

        Returns:
            str: MAC地址字符串，如 "A8:71:16:C0:07:E0"，或 None
        """
        logger.debug(f"查询MAC地址...")
        log_manager.write_run_log("查询MAC地址...", 'DEBUG')

        # 构建GET请求帧
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_GET,
            self.protocol.ATTR_MAC_ADDRESS
        )

        # 发送并等待响应（传递timeout）
        response = self.send_frame(frame, timeout=timeout)

        if response and response['valid']:
            # 检查操作码是否为STS（状态响应）
            if response['opcode'] == self.protocol.OPCODE_STS:
                # 检查属性类型是否匹配
                if response['attr_type'] == self.protocol.ATTR_MAC_ADDRESS:
                    # 解析MAC地址
                    mac = self.protocol.parse_mac_address(response['attr_param'])
                    logger.debug(f"MAC地址: {mac}")
                    log_manager.write_run_log(f"MAC地址: {mac}", 'DEBUG')
                    return mac
                else:
                    logger.warning(f"响应的属性类型不匹配: {response['attr_type_name']}")
            else:
                logger.warning(f"响应的操作码不是STS: {response['opcode_name']}")

        logger.warning(f"获取MAC地址失败")
        return None

    def get_firmware_version(self, timeout=None):
        """
        获取固件版本

        Args:
            timeout: 超时时间（秒），如果为None则使用默认值

        Returns:
            str: 固件版本字符串，如 "SFW-1007500_V0.0.0.1b1"，或 None
        """
        logger.debug(f"查询固件版本...")
        log_manager.write_run_log("查询固件版本...", 'DEBUG')

        # 构建GET请求帧
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_GET,
            self.protocol.ATTR_FIRMWARE_VERSION
        )

        # 发送并等待响应（传递timeout）
        response = self.send_frame(frame, timeout=timeout)

        if response and response['valid']:
            if response['opcode'] == self.protocol.OPCODE_STS:
                if response['attr_type'] == self.protocol.ATTR_FIRMWARE_VERSION:
                    # 解析固件版本
                    version = self.protocol.parse_firmware_version(response['attr_param'])
                    logger.debug(f"固件版本: {version}")
                    log_manager.write_run_log(f"固件版本: {version}", 'DEBUG')
                    return version
                else:
                    logger.warning(f"响应的属性类型不匹配: {response['attr_type_name']}")
            else:
                logger.warning(f"响应的操作码不是STS: {response['opcode_name']}")

        logger.warning(f"获取固件版本失败")
        return None

    def get_gyro_calibration(self, timeout=None):
        """
        启动陀螺仪校准流程

        流程:
        1. 发送校准启动指令: 5A A5 00 01 02 0F 16
           (使用 ATTR_GYRO_CALIBRATION 0x0F16 通知设备开始陀螺仪校准)
        2. 等待设备确认响应: 5A A5 00 03 03 0F 16 00
           (设备回复确认，使用 ATTR_GYRO_CALIBRATION 0x0F16)
        3. 等待设备主动上报校准结果: 5A A5 00 04 0E 70 08 01 02 03 04 05 06 07 08 09 0A 0B 0C
           (设备使用 ATTR_6AXIS_DATA 0x7008 上报校准结果)
           (12字节数据: X轴加速度2字节 + X轴角速度2字节 + Y轴加速度2字节 + Y轴角速度2字节 + Z轴加速度2字节 + Z轴角速度2字节)

        Args:
            timeout: 超时时间（秒），如果为None则使用默认值30秒

        Returns:
            dict: 校准数据字典，包含6个值，或 None (失败)
            格式: {
                'x_accel': int,  # X轴加速度
                'x_gyro': int,   # X轴角速度
                'y_accel': int,  # Y轴加速度
                'y_gyro': int,   # Y轴角速度
                'z_accel': int,  # Z轴加速度
                'z_gyro': int    # Z轴角速度
            }
        """
        # 使用较长的默认超时时间,因为设备需要时间进行校准
        if timeout is None:
            timeout = 30  # 默认30秒

        logger.debug("========== 启动陀螺仪校准 ==========")
        log_manager.write_run_log("启动陀螺仪校准", 'DEBUG')

        # ===== 步骤1: 发送校准启动指令 =====
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,           # 操作码: SET (0x01)
            self.protocol.ATTR_GYRO_CALIBRATION, # 属性类型: 0x0F16
            b''                                  # 无参数
        )

        logger.debug(f"发送陀螺仪校准启动指令...")
        log_manager.write_run_log("发送陀螺仪校准启动指令", 'DEBUG')

        # 发送帧
        if not self.is_connected or not self.serial_port:
            logger.error("串口未连接，无法发送帧")
            return None

        try:
            self.serial_port.write(frame)
            self.serial_port.flush()
            logger.debug(f"发送帧: {self.protocol.format_frame_hex(frame)}")
            log_manager.write_run_log(f"发送帧: {self.protocol.format_frame_hex(frame)}", 'DEBUG')
        except Exception as e:
            logger.error(f"发送帧失败: {e}")
            return None

        # ===== 步骤2: 等待设备确认响应 (STS) =====
        logger.debug("等待设备确认响应 (STS)...")
        log_manager.write_run_log("等待设备确认响应 (STS)", 'DEBUG')

        start_time = time.time()
        confirmation_timeout = 5  # 确认响应超时5秒

        while time.time() - start_time < confirmation_timeout:
            try:
                # 从队列读取帧
                frame_data = self.response_queue.get(timeout=0.1)
                parsed = self.protocol.parse_frame(frame_data)

                if parsed and parsed['valid']:
                    # 检查是否为STS响应
                    if (parsed['opcode'] == self.protocol.OPCODE_STS and
                        parsed['attr_type'] == self.protocol.ATTR_GYRO_CALIBRATION):

                        # 检查参数是否为 0x00 (成功确认)
                        if len(parsed['attr_param']) >= 1 and parsed['attr_param'][0] == 0x00:
                            logger.debug("设备已确认接收校准指令")
                            log_manager.write_run_log("设备已确认接收校准指令", 'DEBUG')
                            break
                        else:
                            logger.warning(f"设备响应参数异常: {parsed['attr_param'].hex()}")
                            return None
                    else:
                        # 不是目标响应,继续等待
                        logger.debug(f"收到非目标响应: {parsed['opcode_name']}/{parsed['attr_type_name']}")

            except queue.Empty:
                # 队列为空,继续等待
                continue
        else:
            # 超时未收到确认响应
            logger.error(f"等待设备确认响应超时 ({confirmation_timeout}秒)")
            log_manager.write_run_log(f"等待设备确认响应超时 ({confirmation_timeout}秒)", 'ERROR')
            return None

        # ===== 步骤3: 等待设备主动上报校准结果 (INDICA) =====
        logger.debug("等待设备主动上报校准结果 (INDICA)...")
        log_manager.write_run_log("等待设备主动上报校准结果", 'DEBUG')

        remaining_time = timeout - (time.time() - start_time)
        if remaining_time <= 0:
            logger.error("总超时时间已用尽")
            return None

        while time.time() - start_time < timeout:
            try:
                # 从队列读取帧
                frame_data = self.response_queue.get(timeout=0.1)
                parsed = self.protocol.parse_frame(frame_data)

                if parsed and parsed['valid']:
                    # 检查是否为INDICA主动上报，使用6AXIS_DATA (0x7008)
                    if (parsed['opcode'] == self.protocol.OPCODE_INDICA and
                        parsed['attr_type'] == self.protocol.ATTR_6AXIS_DATA):

                        logger.debug("收到陀螺仪校准结果主动上报 (6AXIS_DATA)")
                        log_manager.write_run_log("收到陀螺仪校准结果 (6AXIS_DATA)", 'DEBUG')

                        # 解析校准数据
                        calibration_data = self.protocol.parse_gyro_calibration_data(parsed['attr_param'])

                        if calibration_data:
                            logger.debug(f"陀螺仪校准数据: {calibration_data}")
                            log_manager.write_run_log(f"陀螺仪校准数据: {calibration_data}", 'DEBUG')
                            logger.debug("=====================================")
                            return calibration_data
                        else:
                            logger.error("解析陀螺仪校准数据失败")
                            return None
                    else:
                        # 不是目标响应,继续等待
                        logger.debug(f"收到非目标响应: {parsed['opcode_name']}/{parsed['attr_type_name']}")

            except queue.Empty:
                # 队列为空,继续等待
                continue

        # 超时未收到校准结果
        logger.error(f"等待陀螺仪校准结果超时 ({timeout}秒)")
        log_manager.write_run_log(f"等待陀螺仪校准结果超时", 'ERROR')
        logger.error("=====================================")
        return None

    def test_microphone(self, timeout=None):
        """
        测试麦克风 - 采集音频数据并保存到文件

        完整流程:
        1. 发送音频采集启动指令: SET AUDIO_MODE 0x01 (实时采集上报)
        2. 等待设备确认响应: STS AUDIO_MODE
        3. 持续接收音频数据: 在 MIC_VOICE_COLLECT 配置的时间内接收 INDICA AUDIO_DATA
        4. 发送停止采集指令: SET AUDIO_MODE 0x00 (停止采集)
        5. 等待设备停止确认: STS AUDIO_MODE
        6. 接收剩余数据: 直到收到 INDICA AUDIO_REALTIME_NOTIFY 0x00 (传输结束标志)
        7. 保存音频数据: 将所有接收到的数据保存到 ./voice/caiji.opus

        Args:
            timeout: 总超时时间（秒），如果为None则使用默认值

        Returns:
            str: 'PASS' 或 'FAIL'
        """
        from config_manager import config_manager

        # 获取音频采集持续时间
        collect_duration = config_manager.get_mic_voice_collect_time()

        # 使用较长的默认超时时间
        if timeout is None:
            timeout = collect_duration + 1  # 总超时 = 采集时间 + 1秒缓冲

        logger.debug("========== 开始麦克风测试（音频采集） ==========")
        log_manager.write_run_log("开始麦克风测试（音频采集）", 'DEBUG')
        logger.debug(f"音频采集持续时间: {collect_duration}秒")
        log_manager.write_run_log(f"音频采集持续时间: {collect_duration}秒", 'DEBUG')

        # 音频数据缓冲区
        audio_data_buffer = bytearray()
        audio_frames_received = 0

        # ===== 步骤1: 发送音频采集启动指令 =====
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_AUDIO_MODE,
            bytes([0x01])  # 1 = 实时采集上报
        )

        logger.debug("发送音频采集启动指令 (AUDIO_MODE = 0x01)...")
        log_manager.write_run_log("发送音频采集启动指令", 'DEBUG')

        if not self.is_connected or not self.serial_port:
            logger.error("串口未连接，无法发送帧")
            return 'FAIL'

        try:
            self.serial_port.write(frame)
            self.serial_port.flush()
            logger.debug(f"发送帧: {self.protocol.format_frame_hex(frame)}")
            log_manager.write_run_log(f"发送帧: {self.protocol.format_frame_hex(frame)}", 'DEBUG')
        except Exception as e:
            logger.error(f"发送帧失败: {e}")
            return 'FAIL'

        # ===== 步骤2: 等待设备确认响应 (STS) =====
        logger.debug("等待设备确认响应 (STS AUDIO_MODE)...")
        log_manager.write_run_log("等待设备确认响应", 'DEBUG')

        start_time = time.time()
        confirmation_timeout = 3  # 确认响应超时3秒

        confirmed = False
        while time.time() - start_time < confirmation_timeout:
            try:
                frame_data = self.response_queue.get(timeout=0.1)
                parsed = self.protocol.parse_frame(frame_data)

                if parsed and parsed['valid']:
                    if (parsed['opcode'] == self.protocol.OPCODE_STS and
                        parsed['attr_type'] == self.protocol.ATTR_AUDIO_MODE):
                        logger.debug("设备已确认接收音频采集指令")
                        log_manager.write_run_log("设备已确认接收音频采集指令", 'DEBUG')
                        confirmed = True
                        break
                    else:
                        logger.debug(f"收到非目标响应: {parsed['opcode_name']}/{parsed['attr_type_name']}")

            except queue.Empty:
                continue

        if not confirmed:
            logger.error(f"等待设备确认响应超时 ({confirmation_timeout}秒)")
            log_manager.write_run_log(f"等待设备确认响应超时", 'ERROR')
            return 'FAIL'

        # ===== 步骤3: 持续接收音频数据 =====
        logger.debug(f"开始接收音频数据，持续时间: {collect_duration}秒...")
        log_manager.write_run_log(f"开始接收音频数据，持续 {collect_duration} 秒", 'DEBUG')

        collect_start_time = time.time()
        collect_end_time = collect_start_time + collect_duration

        while time.time() < collect_end_time:
            try:
                frame_data = self.response_queue.get(timeout=0.1)
                parsed = self.protocol.parse_frame(frame_data)

                if parsed and parsed['valid']:
                    if (parsed['opcode'] == self.protocol.OPCODE_INDICA and
                        parsed['attr_type'] == self.protocol.ATTR_AUDIO_DATA):

                        audio_data_buffer.extend(parsed['attr_param'])
                        audio_frames_received += 1
                        logger.debug(f"收到音频数据帧 #{audio_frames_received}, 本帧: {len(parsed['attr_param'])} 字节, 累计: {len(audio_data_buffer)} 字节")
                    else:
                        logger.debug(f"收到非音频数据响应: {parsed['opcode_name']}/{parsed['attr_type_name']}")

            except queue.Empty:
                continue

        logger.debug(f"音频采集时间结束，共接收 {audio_frames_received} 帧，累计 {len(audio_data_buffer)} 字节")
        log_manager.write_run_log(f"音频采集完成: {audio_frames_received} 帧, {len(audio_data_buffer)} 字节", 'DEBUG')

        # ===== 步骤4: 发送停止采集指令 =====
        logger.debug("发送停止音频采集指令 (AUDIO_MODE = 0x00)...")
        log_manager.write_run_log("发送停止音频采集指令", 'DEBUG')

        stop_frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_AUDIO_MODE,
            bytes([0x00])  # 0 = 停止采集
        )

        try:
            self.serial_port.write(stop_frame)
            self.serial_port.flush()
            logger.debug(f"发送帧: {self.protocol.format_frame_hex(stop_frame)}")
            log_manager.write_run_log(f"发送帧: {self.protocol.format_frame_hex(stop_frame)}", 'DEBUG')
        except Exception as e:
            logger.error(f"发送停止指令失败: {e}")

        # ===== 步骤5: 等待设备停止确认 (STS) =====
        logger.debug("等待设备停止确认响应 (STS AUDIO_MODE)...")
        log_manager.write_run_log("等待设备停止确认响应", 'DEBUG')

        stop_confirm_timeout = 3
        stop_start_time = time.time()
        stop_confirmed = False

        while time.time() - stop_start_time < stop_confirm_timeout:
            try:
                frame_data = self.response_queue.get(timeout=0.1)
                parsed = self.protocol.parse_frame(frame_data)

                if parsed and parsed['valid']:
                    if (parsed['opcode'] == self.protocol.OPCODE_STS and
                        parsed['attr_type'] == self.protocol.ATTR_AUDIO_MODE):
                        logger.debug("设备已确认停止音频采集")
                        log_manager.write_run_log("设备已确认停止音频采集", 'DEBUG')
                        stop_confirmed = True
                        break
                    elif (parsed['opcode'] == self.protocol.OPCODE_INDICA and
                          parsed['attr_type'] == self.protocol.ATTR_AUDIO_DATA):
                        # 继续接收剩余的音频数据
                        audio_data_buffer.extend(parsed['attr_param'])
                        audio_frames_received += 1
                        logger.debug(f"收到剩余音频数据帧 #{audio_frames_received}, 累计: {len(audio_data_buffer)} 字节")

            except queue.Empty:
                continue

        if not stop_confirmed:
            logger.warning(f"等待停止确认超时，继续处理")

        # ===== 步骤6: 接收剩余数据，直到收到传输结束标志 =====
        logger.debug("等待传输结束标志 (AUDIO_REALTIME_NOTIFY 0x00)...")
        log_manager.write_run_log("等待传输结束标志", 'DEBUG')

        remaining_timeout = 1  # 最多再等1秒
        remaining_start_time = time.time()
        transfer_ended = False

        while time.time() - remaining_start_time < remaining_timeout:
            try:
                frame_data = self.response_queue.get(timeout=0.1)
                parsed = self.protocol.parse_frame(frame_data)

                if parsed and parsed['valid']:
                    if (parsed['opcode'] == self.protocol.OPCODE_INDICA and
                        parsed['attr_type'] == self.protocol.ATTR_AUDIO_REALTIME_NOTIFY):

                        # 检查参数值
                        if len(parsed['attr_param']) >= 1:
                            notify_value = parsed['attr_param'][0]
                            if notify_value == 0x00:
                                logger.debug("收到传输结束标志 (AUDIO_REALTIME_NOTIFY = 0x00)")
                                log_manager.write_run_log("收到传输结束标志", 'DEBUG')
                                transfer_ended = True
                                break
                            elif notify_value == 0x01:
                                logger.debug("收到传输开始标志 (AUDIO_REALTIME_NOTIFY = 0x01)")

                    elif (parsed['opcode'] == self.protocol.OPCODE_INDICA and
                          parsed['attr_type'] == self.protocol.ATTR_AUDIO_DATA):
                        # 继续接收剩余的音频数据
                        audio_data_buffer.extend(parsed['attr_param'])
                        audio_frames_received += 1
                        logger.debug(f"收到剩余音频数据帧 #{audio_frames_received}, 累计: {len(audio_data_buffer)} 字节")

            except queue.Empty:
                continue

        if not transfer_ended:
            logger.warning(f"未收到传输结束标志，但继续处理已接收数据")

        logger.debug(f"最终接收到 {audio_frames_received} 帧音频数据，总计 {len(audio_data_buffer)} 字节")
        log_manager.write_run_log(f"最终接收: {audio_frames_received} 帧, {len(audio_data_buffer)} 字节", 'INFO')

        # ===== 步骤7: 保存音频数据并进行相似度对比 =====
        if len(audio_data_buffer) > 0:
            try:
                import os
                from pathlib import Path
                from opus_decoder import OpusDecoder, pcm_to_wav
                from audio_similarity import compare_audio_files

                # 确保voice目录存在
                voice_dir = (Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent) / "voice"
                voice_dir.mkdir(exist_ok=True)

                # 保存Opus原始数据（备份）
                opus_file = voice_dir / "caiji.opus"
                with open(opus_file, 'wb') as f:
                    f.write(audio_data_buffer)
                logger.debug(f"Opus数据已保存: {opus_file}, 大小: {len(audio_data_buffer)} 字节")

                # 解码Opus为PCM并保存为WAV
                logger.debug("开始解码采集的音频...")
                log_manager.write_run_log("开始解码采集的音频", 'DEBUG')

                decoder = OpusDecoder(sample_rate=16000, channels=1)
                pcm_data = decoder.decode_file(str(opus_file), fixed_frame_size=120)

                if not pcm_data or len(pcm_data) == 0:
                    logger.error("解码采集音频失败")
                    log_manager.write_run_log("解码采集音频失败", 'ERROR')
                    return 'FAIL'

                # 保存为WAV文件
                wav_file = voice_dir / "caiji.wav"
                pcm_to_wav(pcm_data, 16000, 1, str(wav_file))
                logger.debug(f"WAV文件已保存: {wav_file}")
                log_manager.write_run_log(f"采集音频已解码为WAV: {wav_file}", 'INFO')

                # 对比音频相似度
                logger.debug("开始音频相似度对比...")
                log_manager.write_run_log("开始音频相似度对比", 'INFO')

                ref_wav = voice_dir / "yuanshi.wav"
                if not ref_wav.exists():
                    logger.error(f"参考音频不存在: {ref_wav}")
                    log_manager.write_run_log(f"参考音频不存在: {ref_wav}", 'ERROR')
                    return 'FAIL'

                # 从配置中获取相似度阈值
                similarity_threshold = config_manager.get_mic_threshold()
                logger.debug(f"使用配置的相似度阈值: {similarity_threshold}")
                log_manager.write_run_log(f"相似度阈值: {similarity_threshold}", 'DEBUG')

                is_similar, score, details = compare_audio_files(
                    str(ref_wav),
                    str(wav_file),
                    threshold=similarity_threshold,
                    max_shift=16000  # 允许1秒偏移
                )

                similarity_score = score

                logger.debug(f"音频相似度评分: {score:.2f}")
                log_manager.write_run_log(f"音频相似度评分: {score:.2f}", 'INFO')

                if is_similar:
                    logger.debug("麦克风测试通过：音频相似度达标")
                    log_manager.write_run_log("麦克风测试通过：音频相似度达标", 'INFO')
                    logger.debug("=====================================")
                    return 'PASS', score
                else:
                    logger.warning(f"麦克风测试失败：音频相似度不足 ({score:.2f} < {similarity_threshold})")
                    log_manager.write_run_log(f"麦克风测试失败：音频相似度 {score:.2f}", 'ERROR')
                    logger.error("=====================================")
                    return 'FAIL', score

            except Exception as e:
                logger.error(f"音频处理失败: {e}")
                log_manager.write_run_log(f"音频处理失败: {e}", 'ERROR')
                logger.error("=====================================")
                return 'FAIL', 0.0
        else:
            logger.error(f"未接收到任何音频数据")
            log_manager.write_run_log(f"未接收到任何音频数据", 'ERROR')
            logger.error("=====================================")
            return 'FAIL', 0.0

    def get_current_values(self, timeout=None):
        """
        获取电流值

        注意: BLE协议中没有直接的电流查询，这里使用电池状态查询作为替代

        Args:
            timeout: 超时时间（秒），如果为None则使用默认值

        Returns:
            dict: 电流数据字典（模拟），或 None
        """
        logger.debug(f"查询电池状态...")

        # 构建GET请求帧
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_GET,
            self.protocol.ATTR_BATTERY_STATUS
        )

        # 发送并等待响应（传递timeout）
        response = self.send_frame(frame, timeout=timeout)

        if response and response['valid']:
            if response['opcode'] == self.protocol.OPCODE_STS:
                if response['attr_type'] == self.protocol.ATTR_BATTERY_STATUS:
                    # 解析电池状态
                    battery_status = self.protocol.parse_battery_status(response['attr_param'])
                    logger.debug(f"电池状态: {battery_status}")

                    # 将电池状态转换为电流数据格式（向下兼容）
                    if battery_status:
                        current_data = {
                            'charge': 100.0 if battery_status['charging'] else 0.0,  # 模拟充电电流
                            'sleep': 5.0,  # 模拟睡眠电流
                            'work': 50.0  # 模拟工作电流
                        }
                        return current_data
                else:
                    logger.warning(f"响应的属性类型不匹配: {response['attr_type_name']}")
            else:
                logger.warning(f"响应的操作码不是STS: {response['opcode_name']}")

        logger.warning(f"获取电池状态失败")
        return None

    def test_rgb_led(self, timeout=None):
        """
        测试RGB LED

        Args:
            timeout: 超时时间（秒），如果为None则使用默认值

        Returns:
            dict: {'red': bool, 'green': bool, 'blue': bool}，或 None
        """
        logger.debug(f"开始RGB LED测试")

        rgb_results = False

        # 测试红灯
        logger.debug(f"测试红灯...")
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_RGB_COLOR,
            self.protocol.build_rgb_param(255, 0, 0)  # 红色
        )
        response = self.send_frame(frame, timeout=2)
        #rgb_results['red'] = (response and response['valid'] and response['opcode'] == self.protocol.OPCODE_STS)
        time.sleep(0.5)

        # 测试绿灯
        logger.debug(f"测试绿灯...")
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_RGB_COLOR,
            self.protocol.build_rgb_param(0, 255, 0)  # 绿色
        )
        response = self.send_frame(frame, timeout=2)
        # rgb_results['green'] = (response and response['valid'] and response['opcode'] == self.protocol.OPCODE_STS)
        time.sleep(0.5)

        # 测试蓝灯
        logger.debug(f"测试蓝灯...")
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_RGB_COLOR,
            self.protocol.build_rgb_param(0, 0, 255)  # 蓝色
        )
        response = self.send_frame(frame, timeout=2)
        # rgb_results['blue'] = (response and response['valid'] and response['opcode'] == self.protocol.OPCODE_STS)
        time.sleep(0.5)

        #常亮红绿蓝灯
        logger.debug(f"常亮彩灯...")
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_RGB_COLOR,
            self.protocol.build_rgb_param(255, 255, 255)
        )
        response = self.send_frame(frame, timeout=2)

        #弹窗，让测试人员自己选择该RGB灯是否正常，记录返回的结果


        # 关闭RGB灯
        logger.debug(f"关闭RGB灯...")
        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_RGB_COLOR,
            self.protocol.build_rgb_param(0, 0, 0)  # 关闭
        )
        self.send_frame(frame, timeout=timeout)

        logger.debug(f"RGB测试结果: {rgb_results}")
        return rgb_results

    def set_rgb_color(self, red, green, blue, timeout=None):
        """
        设置RGB灯颜色

        Args:
            red: 红色值 (0-255)
            green: 绿色值 (0-255)
            blue: 蓝色值 (0-255)
            timeout: 超时时间（秒），如果为None则使用默认值

        Returns:
            bool: True（设置成功）或 False（设置失败）
        """
        logger.debug(f"设置RGB颜色: R={red}, G={green}, B={blue}")

        frame = self.protocol.build_frame(
            self.protocol.OPCODE_SET,
            self.protocol.ATTR_RGB_COLOR,
            self.protocol.build_rgb_param(red, green, blue)
        )

        response = self.send_frame(frame, timeout=timeout)

        if response and response['valid'] and response['opcode'] == self.protocol.OPCODE_STS:
            logger.debug(f"设置RGB颜色成功")
            return True
        else:
            logger.warning(f"设置RGB颜色失败")
            return False

    def test_device_connectivity(self, timeout=None):
        """
        测试设备连通性
        只检查是否能成功进入产测模式

        注意：MAC验证、固件版本验证等是独立的测试步骤，由配置文件控制

        Args:
            timeout: 超时时间（秒），如果为None则使用默认值

        Returns:
            bool: True（连接成功）或 False（连接失败）
        """
        logger.debug(f"开始设备连通性测试...")

        # 设备连通性 = 能否成功进入产测模式
        return self.enter_production_test_mode(timeout=timeout)

    def send_custom_command(self, command):
        """
        发送自定义命令（向下兼容接口）

        注意: 这是为了兼容旧代码而保留的接口
        在BLE协议中，建议直接使用 send_frame() 方法

        Args:
            command: 命令字符串（会被忽略）

        Returns:
            None
        """
        logger.warning(f"send_custom_command 在BLE协议中不支持，请使用 send_frame()")
        return None

    def is_connected_status(self):
        """
        检查连接状态

        Returns:
            bool: True（已连接）或 False（未连接）
        """
        return self.is_connected and self.serial_port and self.serial_port.is_open
