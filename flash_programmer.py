"""
Realtek 8720C 烧录功能模块
使用 AmebaZ2_PGTool.exe 进行固件烧录
"""

import subprocess
import os
from pathlib import Path
from config_manager import config_manager
from csv_logger import log_manager
import time
import threading
import queue
class FlashProgrammer:
    """Realtek 8720C 烧录器"""

    # Flash 地址定义（根据 UM0503 文档）
    PARTITION_ADDR = "0x00000000"
    BOOTLOADER_ADDR = "0x00001000"
    FIRMWARE_ADDR = "0x00010000"

    def __init__(self):
        """初始化烧录器"""
        self.flash_tool_path = config_manager.get_flash_tool_path()
        self.com_port = config_manager.get_com_port()
        self.baudrate = config_manager.get_baudrate()
        self.firmware_image = config_manager.get_firmware_image()
        self.download_time = float(config_manager.get_download_time())

        # 初始化烧录配置文件
        self.init_flash_config()

    def init_flash_config(self):
        """初始化烧录配置文件（程序启动时调用一次，分步执行）"""
        try:
            log_manager.write_run_log("=" * 60, 'INFO')
            log_manager.write_run_log("[初始化烧录配置]", 'INFO')

            # 配置命令列表（每条命令单独执行）
            config_commands = [
                [self.flash_tool_path, "-add", "device", self.com_port],
                [self.flash_tool_path, "-set", "image", self.firmware_image],
                [self.flash_tool_path, "-set", "baudrate", str(self.baudrate)],
                [self.flash_tool_path, "-set", "flash_offset", "0x00000000"],
                [self.flash_tool_path, "-set", "chip_erase", "1"],
                [self.flash_tool_path, "-set", "hash_verify", "1"],
                [self.flash_tool_path, "-set", "flash_pin", "1"]
            ]

            # 逐条执行配置命令
            tool_dir = os.path.dirname(self.flash_tool_path)
            for cmd in config_commands:
                cmd_str = ' '.join(cmd)  # 不包含exe路径，只记录参数
                log_manager.write_run_log(f"配置: {cmd_str}", 'DEBUG')

                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=5,
                    cwd=tool_dir,
                    creationflags=subprocess.CREATE_NO_WINDOW

                )

                if result.returncode != 0:
                    log_manager.write_run_log(f"配置警告: {cmd_str} -> {result.stderr.strip()}", 'WARNING')
                time.sleep(0.1)

            log_manager.write_run_log("[配置初始化完成] CMD_download_setting.txt", 'INFO')
            log_manager.write_run_log("=" * 60, 'INFO')
            print("烧录配置初始化完成")

        except Exception as e:
            log_manager.write_run_log(f"[配置初始化失败] {e}", 'ERROR')
            print(f"配置初始化失败: {e}")

    def validate_files(self):
        """
        验证烧录工具和固件文件是否存在
        返回: (是否有效, 错误消息)
        """
        errors = []

        # 检查烧录工具
        if not os.path.exists(self.flash_tool_path):
            errors.append(f"烧录工具不存在: {self.flash_tool_path}")


        if not os.path.exists(self.firmware_image):
            errors.append(f"固件镜像不存在: {self.firmware_image}")

        if errors:
            return False, "\n".join(errors)

        return True, None

    def build_flash_command(self):
        """
        构建烧录命令 - 直接下载（使用配置文件）
        返回: 命令列表
        """
        return [self.flash_tool_path, "-download"]

    def _read_output_thread(self, process, output_queue, output_callback, progress_callback):
        """
        在单独线程中读取输出（防止主线程阻塞）
        """
        try:
            for line in process.stdout:
                line = line.strip()
                if line:
                    #放入队列供主线程处理
                    output_queue.put(('line', line))

                    #实时回调显示
                    if output_callback:
                        output_callback(line + "\n")

                    log_manager.write_run_log(f"[工具输出]{line}", 'DEBUG')
        except Exception as e:
            output_queue.put(('error', str(e)))
        finally:
            output_queue.put(('end', None))



    def flash(self, progress_callback=None, output_callback=None):
        """
        执行烧录操作

        参数:
            progress_callback: 进度回调函数 (progress_percent)
            output_callback: 输出回调函数 (output_line)

        返回:
            (success, message)
        """
        # 验证文件
        valid, error_msg = self.validate_files()
        if not valid:
            log_manager.write_run_log(f"[验证失败] {error_msg}", 'ERROR')
            return False, error_msg

        # 构建命令
        cmd = self.build_flash_command()
        log_manager.write_run_log("[开始烧录]", 'INFO')
        log_manager.write_run_log(f"执行命令: {' '.join(cmd)}", 'INFO')
        tool_dir = os.path.dirname(self.flash_tool_path)
        try:
            # 执行烧录命令
            if output_callback:
                output_callback(f"执行命令: {' '.join(cmd)}\n")

            # 使用 subprocess.Popen 以便实时读取输出
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True,
                cwd=tool_dir,
                creationflags=subprocess.CREATE_NO_WINDOW

            )
            timeout_seconds = self.download_time
            start_time = time.time()

            # 读取输出
            output_lines = []
            for line in process.stdout:
                #检查是否超时
                elapsed_time = time.time() - start_time
                if elapsed_time > timeout_seconds:
                    process.kill()  # 终止进程
                    log_manager.write_run_log(f"[烧录超时] 超过{timeout_seconds}秒未完成", 'ERROR')
                    log_manager.write_run_log("=" * 60, 'ERROR')
                    error_msg = f"烧录超时，超过{timeout_seconds}秒未完成"
                    if output_callback:
                        output_callback(f"\n{error_msg}\n")
                    return False, error_msg

                line = line.strip()
                if line:
                    output_lines.append(line)
                    log_manager.write_run_log(f"[工具输出] {line}", 'DEBUG')
                    if output_callback:
                        output_callback(line + "\n")


            # 等待进程结束（带超时检查）
            remaining_time = timeout_seconds - (time.time() - start_time)

            if remaining_time > 0:
                try:
                    return_code = process.wait(timeout=remaining_time)
                except subprocess.TimeoutExpired:
                    process.kill()
                    log_manager.write_run_log(f"[烧录超时] 超过{timeout_seconds}秒未完成", 'ERROR')
                    log_manager.write_run_log("=" * 60, 'ERROR')
                    return False, f"烧录超时，超过{timeout_seconds}秒未完成"
            else:
                process.kill()
                log_manager.write_run_log(f"[烧录超时] 超过{timeout_seconds}秒未完成", 'ERROR')
                log_manager.write_run_log("=" * 60, 'ERROR')
                return False, f"烧录超时，超过{timeout_seconds}秒未完成"

            log_manager.write_run_log(f"[进程退出] 返回码: {return_code}", 'INFO')

            # 检查返回码
            # 根据输出内容判断成功/失败（不依赖返回码）
            output_text = '\n'.join(output_lines)

            has_fail = False
            fail_reason = ""

            # 检查失败关键字
            # 优先检查具体错误（从最具体到最通用）
            if "WDT Config: 操作已超时" in output_text:
                has_fail = True
                fail_reason = "WDT配置超时，设备未进入下载模式"
            elif "info_floader.exists == false" in output_text:
                has_fail = True
                fail_reason = "找不到flashloader文件"
            elif "Err:" in output_text:
                has_fail = True
                # 提取 Err: 那一行
                for line in output_lines:
                    if "Err:" in line:
                        fail_reason = line.strip()
                        break
                if not fail_reason:
                    fail_reason = "发生错误"
            elif "connection_start" in output_text:
                has_fail = True
                fail_reason = "无法建立连接，设备可能未进入下载模式"
            elif "failed" in output_text.lower():
                has_fail = True
                # 尝试找包含 failed 的那一行
                for line in output_lines:
                    if "failed" in line.lower():
                        fail_reason = line.strip()
                        break
                if not fail_reason:
                    fail_reason = "操作失败"
            elif "Fail" in output_text:
                # 最后才检查通用的 Fail（尝试提取上下文）
                has_fail = True
                # 尝试找 Fail 前面的几行，可能有错误信息
                for i, line in enumerate(output_lines):
                    if "Fail" in line:
                        # 取前一行作为错误原因（如果有）
                        if i > 0:
                            fail_reason = output_lines[i - 1].strip()
                        else:
                            fail_reason = "烧录失败"
                        break

            # 判断结果
            if has_fail or "%100" not in output_text:
                log_manager.write_run_log(f"[烧录失败] {fail_reason}", 'ERROR')
                log_manager.write_run_log("=" * 60, 'ERROR')
                error_msg = f"{fail_reason}"
                return False, error_msg
            else:
                log_manager.write_run_log("[烧录成功] ", 'INFO')
                log_manager.write_run_log("=" * 60, 'INFO')
                success_msg = "烧录成功！"
                return True, success_msg


        except FileNotFoundError:
            error_msg = f"找不到烧录工具: {self.flash_tool_path}"
            log_manager.write_run_log(f"[异常] {error_msg}", 'ERROR')
            return False, error_msg
        except Exception as e:
            error_msg = f"烧录过程出错: {str(e)}"
            log_manager.write_run_log(f"[异常] {error_msg}", 'ERROR')
            return False, error_msg

    def _parse_progress(self, output_line):
        """
        解析烧录进度

        参数:
            output_line: 输出行

        返回:
            进度百分比 (0-100) 或 None
        """


        try:
            if "%" in output_line:
                # 提取百分比
                import re
                match = re.search(r'(\d+)%', output_line)
                if match:
                    return int(match.group(1))

            # 可以添加更多进度解析逻辑

        except Exception:
            pass

        return None

    def get_flash_info(self):
        """
        获取烧录配置信息

        返回:
            配置信息字典
        """
        return {
            "串口": self.com_port,
            "波特率": self.baudrate,
            "烧录工具": self.flash_tool_path,
            "固件": self.firmware_image,
            "Flash偏移": "0x00000000",
            "擦除模式": "全片擦除",
            "Hash验证": "启用",
            "Flash Pin": "1"
        }


# 创建全局烧录器实例
try:
    flash_programmer = FlashProgrammer()
except Exception as e:
    print(f"烧录器初始化失败: {e}")
    flash_programmer = None
