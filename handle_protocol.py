# -*- coding: utf-8 -*-
"""
BLE Protocol Handler Module
"""

import struct
import re
from logger_config import setup_logger

# 创建模块日志记录器
logger = setup_logger(__name__)


class BLEProtocolHandler:
    """BLE Protocol Handler"""

    FRAME_HEAD = bytes([0x5A, 0xA5])
    FRAME_RSV = 0x00


    IDX_HEAD = 0
    IDX_RSV = 2
    IDX_OPCODE = 3
    IDX_LENGTH = 4
    IDX_ATTR_TYPE = 5
    IDX_ATTR_PARAM = 7

    MIN_FRAME_LENGTH = 7

    # 操作码
    OPCODE_GET = 0x00      # 查询
    OPCODE_SET = 0x01         # 设置(需应答)
    OPCODE_SET_NACK = 0x02   # 设置(无需应答)
    OPCODE_STS = 0x03     #状态响应
    OPCODE_INDICA = 0x04  #主动上报

    OPCODE_NAMES = {
        0x00: "GET",
        0x01: "SET",
        0x02: "SET_NACK",
        0x03: "STS",
        0x04: "INDICA",
    }

    #通用属性
    ATTR_FIRMWARE_VERSION = 0x0001
    ATTR_FACTORY_RESET = 0x0002
    ATTR_SYNC_TIME = 0x0003
    ATTR_FIND_DEVICE = 0x0004
    ATTR_PRODUCTION_TEST_MODE = 0x0005  # 产测模式（必须先进入此模式才能执行其他测试）
    ATTR_MAC_ADDRESS = 0x0010

    #音频属性
    ATTR_AUDIO_MODE = 0x7000  #音频工作模式
    ATTR_AUDIO_SAMPLE_RATE = 0x7001  #音频采样率
    ATTR_AUDIO_VAD_THRESHOLD = 0x7002
    ATTR_AUDIO_DATA = 0x7003
    ATTR_AUDIO_TIMESTAMP = 0x7004
    ATTR_AUDIO_6AXIS_THRESHOLD = 0x700D
    ATTR_AUDIO_ADC_GAIN = 0x700E
    ATTR_AUDIO_VAD_WAIT_TIME = 0x700F
    ATTR_AUDIO_TIMER_PERIOD = 0x7010
    ATTR_AUDIO_REALTIME_NOTIFY = 0x7011

    #陀螺仪姿态属性
    ATTR_6AXIS_MODE = 0x7005
    ATTR_6AXIS_SAMPLE_RATE = 0x7006
    ATTR_6AXIS_THRESHOLD = 0x7007
    ATTR_6AXIS_DATA = 0x7008
    ATTR_6AXIS_TIMESTAMP = 0x7009
    ATTR_GYRO_RANGE = 0x7012
    ATTR_ACCEL_RANGE = 0x7013
    ATTR_6AXIS_REALTIME_NOTIFY = 0x7014
    ATTR_GYRO_CALIBRATION = 0x0F16  # 陀螺仪校准

    #电池属性
    ATTR_BATTERY_STATUS = 0x700A
    ATTR_LOW_POWER_STRATEGY = 0x700B
    ATTR_EMOTION_STATUS = 0x700C

    #RGB属性
    ATTR_RGB_COLOR = 0x7015

    ATTR_TYPE_NAMES = {
        0x0001: "FIRMWARE_VERSION",
        0x0002: "FACTORY_RESET",
        0x0003: "SYNC_TIME",
        0x0004: "FIND_DEVICE",
        0x0005: "PRODUCTION_TEST_MODE",
        0x0010: "MAC_ADDRESS",
        0x7000: "AUDIO_MODE",
        0x7001: "AUDIO_SAMPLE_RATE",
        0x7002: "AUDIO_VAD_THRESHOLD",
        0x7003: "AUDIO_DATA",
        0x7004: "AUDIO_TIMESTAMP",
        0x700A: "BATTERY_STATUS",
        0x700B: "LOW_POWER_STRATEGY",
        0x700C: "EMOTION_STATUS",
        0x700D: "AUDIO_6AXIS_THRESHOLD",
        0x700E: "AUDIO_ADC_GAIN",
        0x700F: "AUDIO_VAD_WAIT_TIME",
        0x7010: "AUDIO_TIMER_PERIOD",
        0x7011: "AUDIO_REALTIME_NOTIFY",
        0x7005: "6AXIS_MODE",
        0x7006: "6AXIS_SAMPLE_RATE",
        0x7007: "6AXIS_THRESHOLD",
        0x7008: "6AXIS_DATA",
        0x7009: "6AXIS_TIMESTAMP",
        0x7012: "GYRO_RANGE",
        0x7013: "ACCEL_RANGE",
        0x7014: "6AXIS_REALTIME_NOTIFY",
        0x7015: "RGB_COLOR",
        0x0F16: "GYRO_CALIBRATION",
    }

    def __init__(self):
        pass

    def build_frame(self, opcode, attr_type, attr_param=b""):
        if not isinstance(opcode, int) or opcode < 0 or opcode > 255:
            raise ValueError(f"非法操作码: {opcode}")
        if not isinstance(attr_type, int) or attr_type < 0 or attr_type > 0xFFFF:
            raise ValueError(f"非法属性类型: {attr_type}")
        if not isinstance(attr_param, bytes):
            raise TypeError(f"属性参数必须是字节")

        length = 2 + len(attr_param)
        if length > 255:
            raise ValueError(f"帧长: {length}")

        frame = bytearray()
        frame.extend(self.FRAME_HEAD)
        frame.append(self.FRAME_RSV)
        frame.append(opcode)
        frame.append(length)
        frame.extend(struct.pack(">H", attr_type))
        frame.extend(attr_param)

        return bytes(frame)

    def parse_frame(self, data):
        if not isinstance(data, (bytes, bytearray)):
            logger.error("parse_frame 接收到非字节数据")
            return None

        if len(data) < self.MIN_FRAME_LENGTH:
            logger.debug(f"帧太短: {len(data)} 字节")
            return None

        if data[self.IDX_HEAD : self.IDX_HEAD + 2] != self.FRAME_HEAD:
            logger.error("无效的帧头")
            return None

        if data[self.IDX_RSV] != self.FRAME_RSV:
            logger.warning("保留字段不匹配")

        opcode = data[self.IDX_OPCODE]
        length = data[self.IDX_LENGTH]
        expected_frame_size = self.IDX_ATTR_TYPE + length

        if len(data) < expected_frame_size:
            logger.debug("帧不完整")
            return None

        attr_type = struct.unpack(">H", data[self.IDX_ATTR_TYPE : self.IDX_ATTR_TYPE + 2])[0]
        attr_param = data[self.IDX_ATTR_PARAM : expected_frame_size]

        result = {
            "valid": True,
            "opcode": opcode,
            "opcode_name": self.OPCODE_NAMES.get(opcode, f"UNKNOWN(0x{opcode:02X})"),
            "attr_type": attr_type,
            "attr_type_name": self.ATTR_TYPE_NAMES.get(attr_type, f"UNKNOWN(0x{attr_type:04X})"),
            "attr_param": attr_param,
            "length": length,
            "frame_size": expected_frame_size,
        }

        logger.debug(f"解析完成: {result['opcode_name']} {result['attr_type_name']}")
        return result

    def find_frame_in_buffer(self, buffer):
        # 打印缓冲区前20字节（用于调试）
        logger.debug(f"查找帧头，缓冲区前20字节: {self.format_frame_hex(buffer[:20]) if len(buffer) >= 20 else self.format_frame_hex(buffer)}")
        logger.debug(f"查找帧头: {self.format_frame_hex(self.FRAME_HEAD)}")

        head_pos = buffer.find(self.FRAME_HEAD)

        if head_pos == -1:
            logger.debug("未找到帧头，保留缓冲区等待更多数据")
            # 如果没找到帧头，保留缓冲区（可能数据还没接收完）
            return None, buffer

        if head_pos > 0:
            logger.warning(f"跳过了 {head_pos} 字节")
            buffer = buffer[head_pos:]

        if len(buffer) < self.MIN_FRAME_LENGTH:
            return None, buffer

        length = buffer[self.IDX_LENGTH]
        expected_frame_size = self.IDX_ATTR_TYPE + length

        if len(buffer) < expected_frame_size:
            logger.debug(f"帧不完整: 已有 {len(buffer)} 字节, 需要 {expected_frame_size} 字节")
            return None, buffer

        frame_data = buffer[:expected_frame_size]
        remaining_buffer = buffer[expected_frame_size:]

        logger.debug(f"找到完整帧: {expected_frame_size} 字节")
        return frame_data, remaining_buffer

    def parse_firmware_version(self, attr_param):
        try:
            version = attr_param.decode("utf-8", errors="replace").strip()
            version = version.strip("\x00\r\n ")
            return version if version else None
        except Exception as e:
            logger.error(f"解析固件版本失败: {e}")
            return None

    def parse_mac_address(self, attr_param):
        try:
            if len(attr_param) == 6:
                # 6字节二进制格式，直接转换为大写十六进制字符串（不加冒号）
                mac = "".join([f"{b:02X}" for b in attr_param])
                return mac
            elif len(attr_param) == 12:
                # 12字节ASCII格式，去掉可能的冒号
                mac_str = attr_param.decode("ascii").upper()
                if re.match(r"^[0-9A-F]{12}$", mac_str):
                    return mac_str
                # 如果包含冒号，去掉冒号
                mac_str = mac_str.replace(":", "").replace("-", "")
                return mac_str
            elif len(attr_param) == 17:
                # 17字节ASCII格式（带冒号），去掉冒号
                mac = attr_param.decode("ascii").upper()
                mac = mac.replace(":", "").replace("-", "")
                return mac
            else:
                logger.error(f"无效的MAC地址长度: {len(attr_param)}")
                return None
        except Exception as e:
            logger.error(f"解析MAC地址失败: {e}")
            return None

    def parse_battery_status(self, attr_param):
        try:
            if len(attr_param) != 2:
                logger.error("无效的电池状态长度")
                return None

            charging = attr_param[0] == 1
            battery_level = attr_param[1]

            if battery_level < 0 or battery_level > 100:
                logger.warning(f"电池电量超出范围: {battery_level}%")

            return {"charging": charging, "battery_level": battery_level}
        except Exception as e:
            logger.error(f"解析电池状态失败: {e}")
            return None

    def parse_gyro_range(self, attr_param):
        try:
            if len(attr_param) != 1:
                logger.error("无效的陀螺仪量程长度")
                return None

            range_code = attr_param[0]
            range_map = {0: 16, 1: 32, 2: 64, 3: 128, 4: 256, 5: 512, 6: 1024, 7: 2048}

            if range_code not in range_map:
                logger.error(f"无效的陀螺仪量程代码: {range_code}")
                return None

            return {"range_code": range_code, "range_dps": range_map[range_code]}
        except Exception as e:
            logger.error(f"解析陀螺仪量程失败: {e}")
            return None

    def parse_accel_range(self, attr_param):
        try:
            if len(attr_param) != 1:
                logger.error("无效的加速度计量程长度")
                return None

            range_code = attr_param[0]
            range_map = {0: 2, 1: 4, 2: 8, 3: 16}

            if range_code not in range_map:
                logger.error(f"无效的加速度计量程代码: {range_code}")
                return None

            return {"range_code": range_code, "range_g": range_map[range_code]}
        except Exception as e:
            logger.error(f"解析加速度计量程失败: {e}")
            return None

    def parse_gyro_calibration_data(self, attr_param):
        """
        解析陀螺仪校准数据 (主动上报数据)

        数据格式: 12个字节 (6个16位有符号整数，大端序)
        - attr_param[0:2]: X轴加速度值 (2字节，有符号16位整数，大端序)
        - attr_param[2:4]: X轴角速度值 (2字节，有符号16位整数，大端序)
        - attr_param[4:6]: Y轴加速度值 (2字节，有符号16位整数，大端序)
        - attr_param[6:8]: Y轴角速度值 (2字节，有符号16位整数，大端序)
        - attr_param[8:10]: Z轴加速度值 (2字节，有符号16位整数，大端序)
        - attr_param[10:12]: Z轴角速度值 (2字节，有符号16位整数，大端序)

        Returns:
            dict: 包含6个校准值的字典, 或 None (失败)
        """
        try:
            if len(attr_param) != 12:
                logger.error(f"无效的陀螺仪校准数据长度: {len(attr_param)}, 期望12字节")
                return None

            # 大端序解析16位有符号整数 ('>h' 表示大端有符号short)
            x_accel = struct.unpack('>h', attr_param[0:2])[0]   # X轴加速度
            x_gyro = struct.unpack('>h', attr_param[2:4])[0]    # X轴角速度
            y_accel = struct.unpack('>h', attr_param[4:6])[0]   # Y轴加速度
            y_gyro = struct.unpack('>h', attr_param[6:8])[0]    # Y轴角速度
            z_accel = struct.unpack('>h', attr_param[8:10])[0]  # Z轴加速度
            z_gyro = struct.unpack('>h', attr_param[10:12])[0]  # Z轴角速度

            result = {
                'x_accel': x_accel,      # X轴加速度 (-32768 到 32767)
                'x_gyro': x_gyro,        # X轴角速度 (-32768 到 32767)
                'y_accel': y_accel,      # Y轴加速度 (-32768 到 32767)
                'y_gyro': y_gyro,        # Y轴角速度 (-32768 到 32767)
                'z_accel': z_accel,      # Z轴加速度 (-32768 到 32767)
                'z_gyro': z_gyro         # Z轴角速度 (-32768 到 32767)
            }

            logger.debug(f"陀螺仪校准数据: {result}")
            return result

        except Exception as e:
            logger.error(f"解析陀螺仪校准数据失败: {e}")
            return None

    def build_mac_address_param(self, mac_str):
        try:
            mac_str = mac_str.replace(":", "").replace("-", "").upper()
            if len(mac_str) != 12:
                raise ValueError(f"无效的MAC地址长度")
            mac_bytes = bytes.fromhex(mac_str)
            return mac_bytes
        except Exception as e:
            logger.error(f"构建MAC地址参数失败: {e}")
            return None

    def build_rgb_param(self, red, green, blue):
        if not (0 <= red <= 255 and 0 <= green <= 255 and 0 <= blue <= 255):
            raise ValueError(f"RGB值必须在0-255之间")
        return bytes([red, green, blue])

    def format_frame_hex(self, frame):
        return " ".join([f"{b:02X}" for b in frame])

    def validate_frame_checksum(self, frame):
        return True
