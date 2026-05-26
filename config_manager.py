"""
配置管理器 - 读取CONFIG文件夹中的配置文件
"""

import configparser
import os
from pathlib import Path
import re
import sys
def validate_batch_name(batch_name):
    if not batch_name:
        return False, "批次名称不能为空"

    illegal_chars = r'[<>:"/\\|?*^]'
    if re.search(illegal_chars, batch_name):
        found_chars = re.findall(illegal_chars, batch_name)
        unique_chars = list(set(found_chars))
        return False, f"批次名称包含非法字符: {', '.join(unique_chars)}"
    return True,""

class ConfigManager:
    """配置管理器"""

    def __init__(self):
        if getattr(sys, 'frozen', False):
            base_dir = Path(sys.executable).parent
        else:
            base_dir = Path(__file__).parent
        self.config_dir = base_dir / "CONFIG"
        self.main_config = configparser.ConfigParser()
        self.module_config = configparser.ConfigParser()
        self.load_configs()

    def load_configs(self):
        """加载配置文件"""
        try:
            # 加载主配置文件
            main_config_path = self.config_dir / "config.ini"
            module_path = self.config_dir / "module.ini"
            if main_config_path.exists():
                self.main_config.read(main_config_path, encoding='utf-8-sig')  # 使用utf-8-sig处理BOM
            else:
                raise FileNotFoundError(f"主配置文件不存在: {main_config_path}")

            if module_path.exists():
                self.module_config.optionxform = str  # 保持key大小写
                self.module_config.read(module_path, encoding='utf-8-sig')  # 使用utf-8-sig处理BOM
                # 启动时根据当前型号同步固件版本号
                product_name = self.module_config.get('PRODUCT', 'CURRENT_PRODUCT_NAME', fallback='')
                # 如果当前型号不在配置型号列表内，把其设为型号列表的的第一个型号
                model_list = list(self.module_config.options('MODEL')) if self.module_config.has_section('MODEL') else []
                if model_list and (not product_name or not self.module_config.has_option('MODEL', product_name)):
                    product_name = model_list[0]
                    self.module_config.set('PRODUCT', 'CURRENT_PRODUCT_NAME', product_name)
                if product_name and self.module_config.has_option('MODEL', product_name):
                    firmware_ver = self.module_config.get('MODEL', product_name)
                    if self.module_config.has_section('VERSION'):
                        self.module_config.set('VERSION', 'CURRENT_FIRMWARE_VER', firmware_ver)
                    with open(module_path, 'w', encoding='utf-8') as f:
                        self.module_config.write(f)
            else:
                raise FileNotFoundError(f"主配置文件不存在: {module_path}")

        except Exception as e:
            print(f"配置文件加载错误: {e}")
            # 如果配置文件有问题，使用默认值
            self._load_default_configs()

    def get_window_title(self):
        """获取窗口标题"""
        return self.main_config.get('UI', 'WINDOW_TITLE', fallback='Realtek 8720C 烧录软件')

    def get_batch_name(self):
        """获取批次名称"""
        return self.main_config.get('UI', 'BATCH_NUMBER', fallback='DEFAULT_BATCH')

    def get_product_name(self):
        return self.module_config.get('PRODUCT', 'CURRENT_PRODUCT_NAME', fallback='')

    def get_model_list(self):
        """获取所有型号列表，返回 [(型号名, 版本号), ...]"""
        if self.module_config.has_section('MODEL'):
            return list(self.module_config.items('MODEL'))
        return []

    def set_current_product(self, product_name):
        """设置当前产品型号，同时更新 module.ini 和 VERSION/FIRMWARE_VER"""
        self.module_config.set('PRODUCT', 'CURRENT_PRODUCT_NAME', product_name)
        # 同步更新 VERSION 节的 FIRMWARE_VER
        firmware_ver = self.module_config.get('MODEL', product_name, fallback='')
        if firmware_ver and self.module_config.has_section('VERSION'):
            self.module_config.set('VERSION', 'CURRENT_FIRMWARE_VER', firmware_ver)
        # 写回文件
        module_path = self.config_dir / "module.ini"
        with open(module_path, 'w', encoding='utf-8') as f:
            self.module_config.write(f)

    def get_test_firmware_ver(self):
        return self.module_config.get('VERSION', 'CURRENT_FIRMWARE_VER', fallback='')

    def get_download_time(self):
        return self.main_config.get('FLASH', 'DOWNLOAD_TIMEOUT', fallback='20')

    def get_com_port(self):
        """获取串口号"""
        #return self.main_config.get('SERIAL', 'COMMUNICATION_COM', fallback='COM13')
        return 'COM13'

    def get_baudrate(self):
        """获取波特率"""
        return self.main_config.getint('SERIAL', 'COMMUNICATION_BAUDRATE', fallback=1000000)

    def get_flash_tool_path(self):
        """获取烧录工具路径"""
        return self.main_config.get('FLASH', 'FLASH_TOOL_PATH', fallback='./TOOLS/AmebaZII_PGTool_v1.2.47.exe')


    def get_firmware_image(self):
        """获取固件镜像路径"""
        #测试固件路径
        if self.get_download_product_firmware() == '0':
            return self.main_config.get('FLASH', 'TEST_FIRMWARE_IMAGE', fallback='')
        #客户固件路径
        elif self.get_download_product_firmware() == '1':
            return self.main_config.get('FLASH', 'PRODUCT_FIRMWARE_IMAGE', fallback='')
        else:
            return None

    def get_download_product_firmware(self):
        return self.main_config.get('FLASH', 'DOWNLOAD_PRODUCT_FIRMWARE', fallback='0')

    def get_map_file_path(self):
        """获取MAP文件路径"""
        return self.main_config.get('FLASH', 'MAP_FILE_PATH', fallback='./MAP/8720CFN1BA.map')

    def get_download_product_firmware_label(self):
        download_mode = self.main_config.get('FLASH', 'DOWNLOAD_PRODUCT_FIRMWARE', fallback='0')
        if download_mode == '0':
            label_mode = '测试固件烧录'
        elif download_mode == '1':
            label_mode = '应用固件烧录'
        else:
            label_mode = '默认测试固件烧录'
        return label_mode

    def reload_configs(self):
        """重新加载配置文件"""
        self.load_configs()

    def validate_config(self):
        """验证配置文件是否完整"""
        missing_configs = []

        # 检查必需的配置项
        if not self.get_window_title():
            missing_configs.append("窗口标题 (WINDOW_TITLE)")

        batch_name = self.get_batch_name()
        if not batch_name:
            missing_configs.append("批次号 (BATCH_NUMBER)")
        else:
            is_valid, error_msg = validate_batch_name(batch_name)
            if not is_valid:
                missing_configs.append(f"批次号：{error_msg}")

        if not self.get_com_port():
            missing_configs.append("串口号 (COMMUNICATION_COM)")

        baudrate_str = self.main_config.get('SERIAL', 'COMMUNICATION_BAUDRATE', fallback='')
        if not baudrate_str or not baudrate_str.strip().isdigit() or int(baudrate_str.strip()) <= 0:
            missing_configs.append("波特率无效 (COMMUNICATION_BAUDRATE)，请填写正整数")

        timeout_str = self.main_config.get('FLASH', 'DOWNLOAD_TIMEOUT', fallback='')
        if not timeout_str or not timeout_str.strip().isdigit() or int(timeout_str.strip()) <= 0:
            missing_configs.append("烧录超时时间无效 (DOWNLOAD_TIMEOUT)，请填写正整数")

        download_mode = self.main_config.get('FLASH', 'DOWNLOAD_PRODUCT_FIRMWARE', fallback='')
        if download_mode not in ('0', '1'):
            missing_configs.append("烧录模式无效 (DOWNLOAD_PRODUCT_FIRMWARE)，必须为 0（测试固件）或 1（应用固件）")

        # 检查烧录工具路径
        flash_tool = self.get_flash_tool_path()
        if not flash_tool:
            missing_configs.append("烧录工具路径 (FLASH_TOOL_PATH)")
        elif not os.path.exists(flash_tool):
            missing_configs.append(f"烧录工具不存在: {flash_tool}")

        # 检查固件镜像文件
        firmware_path = self.get_firmware_image()
        if not firmware_path:
            missing_configs.append("固件路径未配置，请检查所需烧录的固件路径是否配置正确！")
        elif not os.path.exists(firmware_path):
            missing_configs.append(f"固件文件不存在: {firmware_path}，请检查所需烧录的固件是否存在！")

        # 应用固件模式额外校验
        if download_mode == '1':
            map_path = self.get_map_file_path()
            if not map_path:
                missing_configs.append("MAP文件路径未配置 (MAP_FILE_PATH)")
            elif not os.path.exists(map_path):
                missing_configs.append(f"MAP文件不存在: {map_path}")

            firmware_ver = self.get_test_firmware_ver()
            if not firmware_ver or not firmware_ver.strip():
                missing_configs.append("期望测试固件版本号未配置 (module.ini → CURRENT_FIRMWARE_VER)")

        return missing_configs

    def _load_default_configs(self):
        """加载默认配置"""
        print("使用默认配置...")

        # 设置默认UI配置
        self.main_config.add_section('UI')
        self.main_config.set('UI', 'WINDOW_TITLE', 'STO-1013230 EWN-8720CFN1BA生产烧录工具软件 V1.0.0')
        self.main_config.set('UI', 'BATCH_NUMBER', 'DEFAULT_BATCH')

        # 设置默认串口配置
        self.main_config.add_section('SERIAL')
        self.main_config.set('SERIAL', 'COMMUNICATION_COM', 'COM13')
        self.main_config.set('SERIAL', 'COMMUNICATION_BAUDRATE', '1000000')

        # 设置默认烧录配置
        self.main_config.add_section('FLASH')
        self.main_config.set('FLASH', 'FLASH_TOOL_PATH', './TOOLS/AmebaZII_PGTool_v1.2.47.exe')
        self.main_config.set('FLASH', 'PARTITION_IMAGE', 'firmware/partition.bin')
        self.main_config.set('FLASH', 'BOOTLOADER_IMAGE', 'firmware/bootloader.bin')
        self.main_config.set('FLASH', 'FIRMWARE_IMAGE', '')
        self.main_config.set('FLASH', 'KEEP_WIFI_DATA', '1')
        self.main_config.set('FLASH', 'HASH_VERIFY', '1')

# 创建全局配置管理器实例
try:
    config_manager = ConfigManager()
except Exception as e:
    print(f"配置管理器初始化失败: {e}")
    # 仍然创建一个实例，但会使用默认配置
    config_manager = ConfigManager()