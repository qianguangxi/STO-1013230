"""
应用固件烧录前的预校验模块
负责在烧录应用固件前验证模块的测试固件版本号和efuse值
"""
import serial
import time
import re
import os
import sys

from csv_logger import csv_logger
import csv_logger
from logger_config import setup_logger
from config_manager import config_manager
from pathlib import Path
from datetime import datetime

def _base_dir():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent
# 创建模块日志记录器
logger = setup_logger(__name__)


class ProductFirmwareValidator:
    """应用固件烧录前的预校验器"""

    def __init__(self):
        self.port = config_manager.get_com_port()
        self.validation_baudrate = 115200  # 校验时使用的波特率
        self.serial_conn = None

    def validate(self, log_callback=None):
        """
        执行完整的预校验流程

        Args:
            log_callback: 日志回调函数，用于向UI显示日志

        Returns:
            tuple: (success: bool, message: str)
        """
        try:
            # 步骤1：打开串口（115200波特率）

            csv_logger.log_manager.write_run_log("开始应用固件烧录预校验...", 'INFO')
            csv_logger.log_manager.write_run_log(f"切换波特率到 {self.validation_baudrate}...", 'INFO')


            if not self._open_serial():
                return False, "预校验失败: 打开串口失败",{}

            #步骤1
            self._log("1. 发送关闭日志命令.", log_callback)
            try:
                if product_firmware_validator.send_close_log_command():
                    self._log("日志已关闭\n", log_callback)
                else:
                    self._log("关闭日志失败\n", log_callback)
            except Exception as e:
                self._log(f"关闭日志异常: {str(e)}\n", log_callback)


            # 步骤2：读取固件版本号
            self._log("2. 读取模块固件版本号.", log_callback)
            firmware_version = self._read_firmware_version()
            if not firmware_version:
                self._close_serial()
                self._log("Test Result: FAIL\n", log_callback)
                return False, "预校验失败: 读取固件版本号失败",{}
            self._log(f"   Receive version:  {firmware_version}", log_callback)

            # 步骤3：校验固件版本号
            expected_version = config_manager.get_test_firmware_ver()
            self._log(f"   Expected version: {expected_version}", log_callback)

            if not self._validate_firmware_version(firmware_version, expected_version):
                self._close_serial()
                self._log("Test Result: FAIL\n", log_callback)
                return False, f"预校验失败: 固件版本不一致，读取到 {firmware_version}, 期望 {expected_version}",{'firmware_version': firmware_version,'wifi_mac': '','bt_mac': ''}

            self._log("Test Result: PASS\n", log_callback)

            # 步骤3.1：读取模块MAC地址
            self._log("\n3. 模块MAC地址.", log_callback)
            wifi_mac = self._read_wifi_mac()
            bt_mac = self._read_bt_mac()
            # wifi_mac = 'A87116123455'
            # bt_mac = 'A87116123456'
            if not wifi_mac or not bt_mac:
                self._close_serial()
                return False, "预校验失败: 读取模块MAC地址有误",{'firmware_version': firmware_version,
                'wifi_mac': '',
                'bt_mac': ''}
            self._log(f"   Receive wifi_mac:  {wifi_mac}", log_callback)
            self._log(f"   Receive bt_mac:    {bt_mac}", log_callback)
            mac_valid, mac_error = self._validate_mac(wifi_mac, bt_mac)
            if not mac_valid:
                self._close_serial()
                error_message = "BT MAC地址不为WIFI MAC地址加1"
                self._log("Test Result: FAIL\n", log_callback)
                return False, f"预校验失败: {error_message}", {'firmware_version': firmware_version, 'wifi_mac': wifi_mac,'bt_mac': bt_mac}
            else:
                self._log("Test Result: PASS\n", log_callback)

            # 步骤4：读取efuse值
            self._log("\n4. 校验模块efuse值.", log_callback)
            efuse_data = self._read_efuse()
            if not efuse_data:
                self._close_serial()
                self._log("Test Result: FAIL\n", log_callback)
                return False, "预校验失败: 读取efuse值失败",{'firmware_version': firmware_version,'wifi_mac': wifi_mac,'bt_mac': bt_mac}
            csv_logger.log_manager.write_run_log(f"读取到efuse数据（{len(efuse_data)} 字节）", 'INFO')

            # 步骤5：校验efuse值
            self._log("   校验efuse值...", log_callback)
            map_file_path = config_manager.get_map_file_path()
            efuse_valid, efuse_error = self._validate_efuse(efuse_data, map_file_path)
            if not efuse_valid:
                self._close_serial()
                self._log("Test Result: FAIL\n", log_callback)
                error_message = f"预校验失败: efuse值校验失败 - {efuse_error}"
                return False, error_message, {'firmware_version': firmware_version,'wifi_mac': wifi_mac,'bt_mac': bt_mac}

            self._log("Test Result: PASS\n", log_callback)

            try:
                self._save_efuse_to_module_log(efuse_data, wifi_mac, bt_mac)
                csv_logger.log_manager.write_run_log("EFUSE数据已保存到MODULE_LOG", 'INFO')
            except Exception as e:
                logger.warning(f"保存EFUSE日志失败: {e}")

            # 步骤6：关闭串口
            self._close_serial()
            self._log("校验全部通过\n", log_callback)
            return True, "预校验成功",{
                'firmware_version': firmware_version,
                'wifi_mac': wifi_mac,
                'bt_mac': bt_mac
            }

        except Exception as e:
            error_msg = f"预校验失败: 校验过程异常: {str(e)}\n"
            logger.error(error_msg)
            self._log(error_msg, log_callback)
            self._close_serial()
            return False, error_msg,{}

    def _open_serial(self):
        """打开串口（115200波特率）"""
        try:
            self.serial_conn = serial.Serial(
                port=self.port,
                baudrate=self.validation_baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=2
            )
            self.serial_conn.setDTR(1)
            self.serial_conn.setRTS(0)

            # 清空缓冲区
            self.serial_conn.flushInput()
            self.serial_conn.flushOutput()

            time.sleep(0.2)  # 等待串口稳定

            logger.debug(f"串口已打开: {self.port} @ {self.validation_baudrate}")
            return True

        except Exception as e:
            logger.error(f"打开串口失败: {e}")
            return False

    def _close_serial(self):
        """关闭串口"""
        if self.serial_conn:
            try:
                if self.serial_conn.is_open:
                    self.serial_conn.reset_input_buffer()
                    self.serial_conn.reset_output_buffer()
                    self.serial_conn.close()
                    logger.debug("串口已关闭")
                #显示删除串口对象
                del self.serial_conn
                self.serial_conn = None

                import gc
                gc.collect()

                logger.debug("串口资源已释放")
                time.sleep(0.3)
            except Exception as e:
                logger.error(f"关闭串口失败：{e}")



    def _send_command(self, command):
        """
        发送文本命令到串口

        Args:
            command: 命令字符串（不包含换行符）

        Returns:
            str: 接收到的响应文本，或 None（失败）
        """
        if not self.serial_conn or not self.serial_conn.is_open:
            logger.error("串口未打开")
            return None

        try:
            # 发送命令（添加换行符）
            cmd_bytes = (command + '\n').encode('utf-8')
            self.serial_conn.write(cmd_bytes)
            self.serial_conn.flush()

            logger.debug(f"发送命令: {command}")

            # 等待并接收响应
            time.sleep(0.3)  # 等待设备处理命令

            response = ""
            start_time = time.time()
            timeout = 3  # 3秒超时

            while time.time() - start_time < timeout:
                if self.serial_conn.in_waiting > 0:
                    chunk = self.serial_conn.read(self.serial_conn.in_waiting)
                    response += chunk.decode('utf-8', errors='ignore')

                    # 检查是否收到完整响应（包含"[MEM] After do cmd"标志）
                    if "[MEM] After do cmd" in response:
                        break

                time.sleep(0.05)

            logger.debug(f"收到响应（{len(response)} 字符）")
            return response

        except Exception as e:
            logger.error(f"发送命令失败: {e}")
            return None

    def _read_firmware_version(self):
        """
        读取固件版本号

        Returns:
            str: 固件版本号，如 "SFW-1013240 V1.0.0"，或 None（失败）
        """
        response = self._send_command("ATFV\r\n")
        csv_logger.log_manager.write_run_log(f"版本号原始字符串：{response}", 'INFO')

        if not response:
            return None

        # 解析版本号
        # 期望格式：
        # iwpriv config_get ver
        # #
        # Private Message: SFW-1013240 V0.0.0.1a2
        # [MEM] After do cmd, available heap 266512

        try:
            # 使用正则表达式提取版本号
            match = re.search(r'Firmware Version:\s*(.+)', response)
            if match:
                version = match.group(1).strip()
                logger.debug(f"解析到版本号: {version}")
                return version
            else:
                logger.warning("未能从响应中解析版本号")
                logger.debug(f"响应内容: {response}")
                return None

        except Exception as e:
            logger.error(f"解析版本号失败: {e}")
            return None

    def _read_wifi_mac(self):
        """
        读取wifi_mac

        Returns:
            str: wifimac，如 "A87116010203"，或 None（失败）
        """
        response = self._send_command("iwpriv config_get rmap,11a,6\r\n")
        csv_logger.log_manager.write_run_log(f"WiFi MAC原始字符串：{response}", 'INFO')

        if not response:
            return None

        # 解析MAC地址
        # 期望格式：
        # iwpriv config_get rmap,11a,6
        # Private Message: 0xA8 0x71 0x16 0x01 0x02 0x03
        # [MEM] After do cmd, available heap 266448

        try:
            # 使用正则表达式提取版本号
            match = re.search(r'Private Message:\s*((?:0x[0-9a-fA-F]{2}\s*)+)', response)
            if match:
                hex_data = match.group(1)
                #提取所有的十六进制字符串（去掉0x前缀）
                hex_bytes = re.findall(r'0x([0-9a-fA-Z]{2})',hex_data)
                #拼接成完整的MAC地址字符串
                mac_address = ''.join(hex_bytes).upper()
                csv_logger.log_manager.write_run_log(f"解析到WiFi MAC地址：{mac_address}", 'DEBUG')
                return mac_address
            else:
                logger.warning("未能从响应中解析WiFi MAC地址")
                logger.debug(f"响应内容: {response}")
                return None

        except Exception as e:
            logger.error(f"解析WiFi MAC失败: {e}")
            return None

    def _read_bt_mac(self):
        """
        读取bt_mac

        Returns:
            str: btmac，如 "A87116010203"，或 None（失败）
        """
        response = self._send_command("iwpriv config_get rmap,190,6\r\n")
        csv_logger.log_manager.write_run_log(f"BT MAC原始字符串：{response}", 'INFO')

        if not response:
            return None

        # 解析MAC地址
        # 期望格式：
        # iwpriv config_get rmap,190,6
        # Private Message: 0xA8 0x71 0x16 0x01 0x02 0x03
        # [MEM] After do cmd, available heap 266448

        try:
            # 使用正则表达式提取版本号
            match = re.search(r'Private Message:\s*((?:0x[0-9a-fA-F]{2}\s*)+)', response)
            if match:
                hex_data = match.group(1)
                # 提取所有的十六进制字符串（去掉0x前缀）
                hex_bytes = re.findall(r'0x([0-9a-fA-Z]{2})', hex_data)
                # 拼接成完整的MAC地址字符串
                mac_address = ''.join(hex_bytes).upper()
                csv_logger.log_manager.write_run_log(f"解析到BT MAC地址：{mac_address}", 'DEBUG')
                return mac_address
            else:
                logger.warning("未能从响应中解析BT MAC地址")
                logger.debug(f"响应内容: {response}")
                return None

        except Exception as e:
            logger.error(f"解析WBT MAC失败: {e}")
            return None


    def _read_efuse(self):
        """
        读取efuse值

        Returns:
            str: efuse的十六进制字符串，或 None（失败）
        """
        response = self._send_command("iwpriv config_get realmap\r\n")
        csv_logger.log_manager.write_run_log(f"接收到原始efuse数据{response}", 'INFO')
        if not response:
            return None

        # 解析efuse数据
        # 期望格式：
        # iwpriv config_get realmap
        # #
        # Private Message:
        # 0x000    FF FF 10 87 FF FF 56 78     FF FF FF FF FF FF FF FF
        # 0x010    FF FF FF FF FF FF FF FF     20 00 10 00 FF FF FF FF
        # ...

        try:
            # 提取所有包含地址的数据行
            # 格式：0x000    FF FF 10 87 FF FF 56 78     FF FF FF FF FF FF FF FF
            # 只提取地址（0x开头）后面的十六进制数据
            hex_lines = re.findall(r'0x[0-9a-fA-F]+\s+(.*?)(?:\n|$)', response)

            if not hex_lines:
                logger.warning("未能从响应中解析efuse数据")
                logger.debug(f"响应内容: {response}")
                return None

            # 拼接所有十六进制数据
            efuse_hex = ""
            for line in hex_lines:
                # 提取该行中所有的十六进制字节（忽略所有空格和其他字符）
                hex_bytes = re.findall(r'[0-9a-fA-F]{2}', line)
                # 只取前16个字节（每行应该是16个字节）
                if len(hex_bytes) > 16:
                    hex_bytes = hex_bytes[:16]
                efuse_hex += ''.join(hex_bytes)

            logger.debug(f"解析到efuse数据: {len(efuse_hex) // 2} 字节，共 {len(hex_lines)} 行")
            return efuse_hex

        except Exception as e:
            logger.error(f"解析efuse数据失败: {e}")
            return None

    def _validate_firmware_version(self, actual_version, expected_version):
        """
        校验固件版本号

        Args:
            actual_version: 实际读取的版本号
            expected_version: 期望的版本号

        Returns:
            bool: True（版本号匹配）或 False（版本号不匹配）
        """
        # 简单的字符串比较
        # 你可以根据实际需求修改比较逻辑
        return actual_version == expected_version

    def _validate_mac(self, wifi_mac, bt_mac):
        """
        校验固件版本号

        Args:
            wifi_mac: 实际读取wifimac
            bt_mac: 实际读取的btmac

        Returns:
            bool: True（btmac = wifimac+1）或 False（btmac != wifimac+1）
        """
        try:
            wifi_int = int(wifi_mac,16)
            bt_int = int(bt_mac,16)
            return bt_int == wifi_int + 1, ""
        except ValueError:
            return False, "BT MAC地址不为WIFI MAC地址加1"


    def _validate_efuse(self, efuse_data, map_file_path):
        """
        校验efuse值（与MAP文件对比）

        校验规则：
        1. 第1-3行：完全相等
        2. 这里不做校验了，，，第3行：前11个字节在0x00-0x7F范围，第12个字节在0x00-0x02范围，其余相等
        3. 第4-17行：完全相等
        4. 第18行：第11-16个字节不校验，其余相等
        5. 第19-25行：完全相等
        6. 第26行：前6个字节不校验（BT MAC地址），其余相等
        7. 第27-32行：完全相等

        Args:
            efuse_data: efuse的十六进制字符串（无空格）
            map_file_path: MAP文件路径

        Returns:
            bool: True（校验通过）或 False（校验失败）
        """
        try:
            logger.debug(f"开始efuse校验: MAP文件={map_file_path}")

            # 1. 读取MAP文件
            if not os.path.exists(map_file_path):
                error_msg = f"MAP文件不存在: {map_file_path}"
                logger.error(error_msg)
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                return False,error_msg

            map_data = self._read_map_file(map_file_path)
            if not map_data:
                error_msg = "读取MAP文件失败"
                logger.error(error_msg)
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                return False, error_msg

            # 2. 将efuse_data转换为字节数组列表（32行，每行16字节）
            efuse_rows = self._parse_efuse_data(efuse_data)
            if not efuse_rows:
                error_msg = "解析efuse数据失败"
                logger.error(error_msg)
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                return False, error_msg

            # 3. 检查行数是否匹配
            if len(map_data) != 32:
                error_msg = f"MAP文件行数不正确: {len(map_data)}，期望32行"
                logger.error(error_msg)
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                return False, error_msg

            if len(efuse_rows) != 32:
                error_msg = f"efuse数据行数不正确: {len(efuse_rows)}，期望32行"
                logger.error(error_msg)
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                return False, error_msg

            # 4. 按规则逐行校验
            # 规则1：第1-2行完全相等（行索引0-1）
            for row_idx in range(0, 2):
                result, error_msg = self._compare_row_exact(efuse_rows[row_idx], map_data[row_idx], row_idx + 1)
                if not result:
                    return False,error_msg

            # 规则2：第3行特殊校验（行索引2）
            result , error_msg = self._validate_row3(efuse_rows[2], map_data[2])
            if not result:
                return False, error_msg

            # 规则3：第4-12行完全相等（行索引3-11）
            for row_idx in range(3, 12):
                result, error_msg = self._compare_row_exact(efuse_rows[row_idx], map_data[row_idx], row_idx + 1)
                if not result:
                    return False, error_msg

            # 规则2：第13行特殊校验（行索引12）
            result , error_msg = self._validate_row13(efuse_rows[12], map_data[12])
            if not result:
                return False, error_msg

            # 规则3：第14-17行完全相等（行索引13-16）
            for row_idx in range(13, 17):
                result, error_msg = self._compare_row_exact(efuse_rows[row_idx], map_data[row_idx], row_idx + 1)
                if not result:
                    return False, error_msg

            # 规则4：第18行特殊校验（行索引17）
            result, error_msg = self._validate_row18(efuse_rows[17], map_data[17])
            if not result:
                return False, error_msg

            # 规则5：第19-25行完全相等（行索引18-24）
            for row_idx in range(18, 25):
                result, error_msg = self._compare_row_exact(efuse_rows[row_idx], map_data[row_idx], row_idx + 1)
                if not result:
                    return False, error_msg

            # 规则6：第26行特殊校验（行索引25，前6字节不校验）
            result, error_msg = self._validate_row26(efuse_rows[25], map_data[25])
            if not result:
                return False, error_msg

            # 规则7：第27-32行完全相等（行索引26-31）
            for row_idx in range(26, 32):
                result, error_msg = self._compare_row_exact(efuse_rows[row_idx], map_data[row_idx], row_idx + 1)
                if not result:
                    return False, error_msg

            logger.debug("efuse校验通过")
            csv_logger.log_manager.write_run_log("efuse校验通过",'INFO')
            return True, ""

        except Exception as e:
            error_msg = f"efuse校验异常: {e}"
            logger.error(error_msg)
            return False, error_msg

    def _read_map_file(self, map_file_path):
        """
        读取MAP文件，解析为字节数组列表

        Args:
            map_file_path: MAP文件路径

        Returns:
            list: 32行，每行是16个整数的列表，或None（失败）
        """
        try:
            with open(map_file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            map_data = []
            for line in lines:
                line = line.strip()
                if not line:  # 跳过空行
                    continue

                # 解析十六进制数据（空格分隔）
                hex_bytes = line.split()
                if len(hex_bytes) != 16:
                    logger.warning(f"MAP文件行格式不正确（不是16个字节）: {line}")
                    csv_logger.log_manager.write_run_log(f"MAP文件行格式不正确（不是16个字节）: {line}",'WARNING')
                    continue

                # 转换为整数列表
                row_data = [int(b, 16) for b in hex_bytes]
                map_data.append(row_data)

            logger.debug(f"读取MAP文件成功: {len(map_data)} 行")
            csv_logger.log_manager.write_run_log(f"读取MAP文件成功: {len(map_data)} 行",'INFO')
            return map_data

        except Exception as e:
            logger.error(f"读取MAP文件失败: {e}")
            return None

    def _parse_efuse_data(self, efuse_hex):
        """
        将efuse十六进制字符串解析为字节数组列表

        Args:
            efuse_hex: 十六进制字符串（无空格），如 "FFFF1087FFFF5678..."

        Returns:
            list: 32行，每行是16个整数的列表，或None（失败）
        """
        try:
            # 移除所有空格
            efuse_hex = efuse_hex.replace(" ", "")

            # 检查长度（32行 * 16字节 * 2字符 = 1024字符）
            expected_length = 32 * 16 * 2
            if len(efuse_hex) < expected_length:
                logger.warning(f"efuse数据长度不足: {len(efuse_hex)}，期望至少{expected_length}")
                csv_logger.log_manager.write_run_log(f"efuse数据长度不足: {len(efuse_hex)}，期望至少{expected_length}", 'WARNING')
                # 补齐FF
                efuse_hex = efuse_hex.ljust(expected_length, 'F')

            # 每2个字符转换为一个字节
            efuse_rows = []
            for row_idx in range(32):
                row_data = []
                for byte_idx in range(16):
                    pos = (row_idx * 16 + byte_idx) * 2
                    hex_str = efuse_hex[pos:pos + 2]
                    byte_value = int(hex_str, 16)
                    row_data.append(byte_value)
                efuse_rows.append(row_data)

            logger.debug(f"解析efuse数据成功: {len(efuse_rows)} 行")
            csv_logger.log_manager.write_run_log(f"解析efuse数据成功: {len(efuse_rows)} 行",'INFO')
            return efuse_rows

        except Exception as e:
            logger.error(f"解析efuse数据失败: {e}")
            return None

    def _compare_row_exact(self, efuse_row, map_row, row_number):
        """
        比较两行是否完全相等

        Args:
            efuse_row: efuse数据行（16个字节）
            map_row: MAP数据行（16个字节）
            row_number: 行号（用于日志，从1开始）

        Returns:
            tuple: (is_valid: bool, error_msg: str)
        """
        for byte_idx in range(16):
            if efuse_row[byte_idx] != map_row[byte_idx]:
                error_msg = (
                    f"第{row_number}行第{byte_idx + 1}个字节不匹配: "
                    f"efuse=0x{efuse_row[byte_idx]:02X}, map=0x{map_row[byte_idx]:02X}"
                )
                csv_logger.log_manager.write_run_log(error_msg,'ERROR')
                logger.error(error_msg)
                return False, error_msg
        return True, ""

    def _validate_row3(self, efuse_row, map_row):
        """
        校验第3行（特殊规则）

        - 字节1-12（索引0-11）：范围检查 不为0xFF
        - 字节13-16（索引12-15）：完全相等

        Args:
            efuse_row: efuse数据行
            map_row: MAP数据行

        Returns:
            tuple: (is_valid: bool, error_msg: str)
        """
        # 检查前12个字节（索引0-11）
        for byte_idx in range(12):
            if not (efuse_row[byte_idx] != 0xFF):
                error_msg = (
                    f"第3行第{byte_idx + 1}个字节数值有误: "
                    f"efuse=0x{efuse_row[byte_idx]:02X}, 要求范围不为0xFF"
                )
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                logger.error(error_msg)
                return False, error_msg

        # 检查第12个字节（索引11）
        # if not (0x00 <= efuse_row[11] <= 0x02):
        #     error_msg = (
        #         f"第3行第12个字节超出范围: "
        #         f"efuse=0x{efuse_row[11]:02X}, 要求范围0x00-0x02"
        #     )
        #     csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
        #     logger.error(error_msg)
        #     return False, error_msg

        # 检查字节13-16（索引12-15）完全相等
        for byte_idx in range(12, 16):
            if efuse_row[byte_idx] != map_row[byte_idx]:
                error_msg = (
                    f"第3行第{byte_idx + 1}个字节不匹配: "
                    f"efuse=0x{efuse_row[byte_idx]:02X}, map=0x{map_row[byte_idx]:02X}"
                )
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                logger.error(error_msg)
                return False, error_msg

        return True, ""

    def _validate_row18(self, efuse_row, map_row):
        """
        校验第18行（特殊规则）

        - 字节1-10（索引0-9）：完全相等
        - 字节11-16（索引10-15）：不校验

        Args:
            efuse_row: efuse数据行
            map_row: MAP数据行

        Returns:
            tuple: (is_valid: bool, error_msg: str)
        """
        # 只检查前10个字节（索引0-9）
        for byte_idx in range(10):
            if efuse_row[byte_idx] != map_row[byte_idx]:
                error_msg = (
                    f"第18行第{byte_idx + 1}个字节不匹配: "
                    f"efuse=0x{efuse_row[byte_idx]:02X}, map=0x{map_row[byte_idx]:02X}"
                )
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                logger.error(error_msg)
                return False, error_msg

        # 字节11-16不校验
        logger.debug("第18行第11-16个字节跳过校验")
        return True, ""

    def _validate_row13(self, efuse_row, map_row):
        """
        校验第13行（特殊规则）

        - 字节1-9（索引0-8）：完全相等
        - 字节10（索引9）：不为0xFF
        - 字节11-16（索引0-15）：完全相等

        Args:
            efuse_row: efuse数据行
            map_row: MAP数据行

        Returns:
            tuple: (is_valid: bool, error_msg: str)
        """
        # 检查前1-9个字节（索引0-8）
        for byte_idx in range(9):
            if efuse_row[byte_idx] != map_row[byte_idx]:
                error_msg = (
                    f"第13行第{byte_idx + 1}个字节不匹配: "
                    f"efuse=0x{efuse_row[byte_idx]:02X}, map=0x{map_row[byte_idx]:02X}"
                )
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                logger.error(error_msg)
                return False, error_msg

        # 检查第10个字节（索引9）
        if not (efuse_row[9] != 0xFF):
            error_msg = (
                f"第13行第10个字节有误: "
                f"efuse=0x{efuse_row[9]:02X}, 要求范围不为0xFF！"
            )
            csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
            logger.error(error_msg)
            return False, error_msg

        # 检查第11-16个字节（索引10-15）
        for byte_idx in range(10, 16):
            if efuse_row[byte_idx] != map_row[byte_idx]:
                error_msg = (
                    f"第13行第{byte_idx + 1}个字节不匹配: "
                    f"efuse=0x{efuse_row[byte_idx]:02X}, map=0x{map_row[byte_idx]:02X}"
                )
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                logger.error(error_msg)
                return False, error_msg

        logger.debug("第13行第10个字节做非FF校验")
        return True, ""

    def _validate_row26(self, efuse_row, map_row):
        """
        校验第26行（特殊规则）

        - 字节1-6（索引0-5）：不校验（BT MAC地址）
        - 字节7（索引6）：完全相等
        - 字节8（索引7）：不为0xFF
        - 字节9-16（索引8-15）：完全相等

        Args:
            efuse_row: efuse数据行
            map_row: MAP数据行

        Returns:
            tuple: (is_valid: bool, error_msg: str)
        """
        # 前6个字节不校验（BT MAC地址）
        logger.debug("第26行第1-6个字节跳过校验（BT MAC地址）,第8个字节不为0xFF")

        # 检查第7个字节（索引6）
        if not ( efuse_row[6] == map_row[6]):
            error_msg = (
                f"第26行第7个字节不匹配: "
                f"efuse=0x{efuse_row[6]:02X}, map=0x{map_row[6]:02X} "
            )
            csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
            logger.error(error_msg)
            return False, error_msg

        # 检查第8个字节（索引7）
        if not (efuse_row[7] != 0xFF):
            error_msg = (
                f"第26行第8个字节不匹配: "
                f"efuse=0x{efuse_row[7]:02X}, 要求范围不为0xFF"
            )
            csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
            logger.error(error_msg)
            return False, error_msg

        # 检查字节9-16（索引8-15）
        for byte_idx in range(8, 16):
            if efuse_row[byte_idx] != map_row[byte_idx]:
                error_msg = (
                    f"第26行第{byte_idx + 1}个字节不匹配: "
                    f"efuse=0x{efuse_row[byte_idx]:02X}, map=0x{map_row[byte_idx]:02X}"
                )
                csv_logger.log_manager.write_run_log(error_msg, 'ERROR')
                logger.error(error_msg)
                return False, error_msg

        return True, ""

    def _log(self, message, log_callback=None):
        """
        输出日志（同时写入logger和回调函数）

        Args:
            message: 日志消息
            log_callback: 日志回调函数
        """
        logger.info(message)
        if log_callback:
            log_callback(message)

    def _save_efuse_to_module_log(self, efuse_data, wifi_mac, bt_mac):
        try:
            batch_name = config_manager.get_batch_name()
            module_log_dir = _base_dir() / "LOG" / "MODULE_LOG" / batch_name
            timestap = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"{wifi_mac}_{bt_mac}_{timestap}.log"
            log_file = module_log_dir / filename

            #格式化efuse数据
            efuse_rows = self._parse_efuse_data(efuse_data)
            if not efuse_rows:
                logger.error("解析efuse数据失败，无法保存日志")
                csv_logger.log_manager.write_run_log("解析efuse数据失败，无法保存日志", 'ERROR')
                return
            with open(log_file, 'w', encoding='utf-8') as f:
                # 写入头部信息
                f.write("=" * 80 + "\n")
                f.write(f"模块EFUSE数据记录\n")
                f.write("=" * 80 + "\n")
                f.write(f"批次号: {batch_name}\n")
                f.write(f"产品型号: {config_manager.get_product_name()}\n")
                f.write(f"固件版本号: {config_manager.get_test_firmware_ver()}\n")
                f.write(f"WiFi MAC: {wifi_mac}\n")
                f.write(f"BT MAC: {bt_mac}\n")
                f.write(f"记录时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write("=" * 80 + "\n\n")

                # 写入efuse数据（32行，每行16字节）
                f.write("EFUSE数据 (32行 x 16字节):\n")
                f.write("-" * 80 + "\n")

                for row_idx, row_data in enumerate(efuse_rows):
                    # 格式：0x000    FF FF 10 87 FF FF 56 78     FF FF FF FF FF FF FF FF
                    address = f"0x{row_idx * 16:03X}"

                    # 前8个字节
                    hex_part1 = ' '.join([f"{byte:02X}" for byte in row_data[:8]])
                    # 后8个字节
                    hex_part2 = ' '.join([f"{byte:02X}" for byte in row_data[8:]])

                    # 写入一行
                    f.write(f"{address}    {hex_part1}     {hex_part2}\n")

                f.write("-" * 80 + "\n")

            logger.info(f"EFUSE数据已保存到: {log_file}")
            csv_logger.log_manager.write_run_log(f"EFUSE数据已保存到: {log_file}", 'INFO')

            #创建MODULE_LOG
        except Exception as e:
            pass

    def send_close_log_command(self):
        """
        发送关闭日志命令（用于测试固件烧录成功后）

        Returns:
            bool: True（成功）或 False（失败）
        """
        try:
            logger.info("发送关闭日志命令...")
            csv_logger.log_manager.write_run_log("发送关闭日志命令...", 'INFO')

            # 步骤3：发送关闭日志命令 ATOL
            logger.info("发送关闭日志命令 ATOL...")
            csv_logger.log_manager.write_run_log("发送关闭日志命令 ATOL...", 'INFO')
            if not self._send_command_no_response("ATOL"):
                self._close_serial()
                return False
            time.sleep(0.3)  # 等待命令执行
            return True

        except Exception as e:
            logger.error(f"发送关闭日志命令异常: {e}")
            csv_logger.log_manager.write_run_log(f"发送关闭日志命令异常: {e}", 'ERROR')
            # 确保串口关闭
            self._close_serial()
            return False

    def _wait_for_wifi_initialized(self, timeout=15):
        """
        等待设备重启完成（检测 "WIFI initialized" 字符串）

        Args:
            timeout: 超时时间（秒）

        Returns:
            bool: True（检测到）或 False（超时）
        """
        try:
            start_time = time.time()
            buffer = ""

            logger.debug("开始监听设备重启输出...")

            while time.time() - start_time < timeout:
                if self.serial_conn.in_waiting > 0:
                    # 读取数据
                    chunk = self.serial_conn.read(self.serial_conn.in_waiting)
                    text = chunk.decode('utf-8', errors='ignore')
                    buffer += text

                    # 打印接收到的数据（调试用）
                    if text.strip():
                        logger.debug(f"接收: {text.strip()}")

                    # 检查是否包含 "WIFI initialized"
                    if "WIFI initialized" in buffer:
                        logger.info("检测到 WIFI initialized，设备重启完成")
                        return True

                time.sleep(0.05)  # 短暂休眠，避免CPU占用过高

            # 超时
            logger.warning(f"等待 WIFI initialized 超时（{timeout}秒）")
            return False

        except Exception as e:
            logger.error(f"等待设备重启异常: {e}")
            return False

    def _send_command_no_response(self, command):
        """
        发送命令但不等待特定响应标志

        Args:
            command: 命令字符串（会自动添加\r\n）

        Returns:
            bool: True（发送成功）或 False（失败）
        """
        if not self.serial_conn or not self.serial_conn.is_open:
            logger.error("串口未打开")
            csv_logger.log_manager.write_run_log("串口未打开")
            return False

        try:
            # 发送命令
            cmd_bytes = (command + '\r\n').encode('utf-8')
            self.serial_conn.write(cmd_bytes)
            self.serial_conn.flush()

            logger.debug(f"发送命令: {command}")
            csv_logger.log_manager.write_run_log(f"发送命令: {command}",'DEBUG')
            return True

        except Exception as e:
            logger.error(f"发送命令失败: {e}")
            csv_logger.log_manager.write_run_log(f"发送命令失败: {e}", 'ERROR')
            return False

        # 创建全局验证器实例
product_firmware_validator = ProductFirmwareValidator()
