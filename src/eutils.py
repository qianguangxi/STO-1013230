"""
简化的工具模块 - 替代eutils库
"""

import uuid
import hashlib
import os
import pathlib

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False


class IfNetInfo:
    """网络接口信息"""

    def __init__(self, name, mac, ipv4_address):
        self.name = name
        self.mac = mac
        self.ipv4_address = ipv4_address


def sys_get_ifnet_info_list():
    """获取网络接口信息列表"""
    interfaces = {}

    try:
        if PSUTIL_AVAILABLE:
            # 使用psutil获取网络接口信息
            addrs = psutil.net_if_addrs()
            for interface_name, addr_list in addrs.items():
                mac_addr = None
                ipv4_addr = None

                for addr in addr_list:
                    if hasattr(addr.family, 'name'):
                        family_name = addr.family.name
                    else:
                        family_name = str(addr.family)

                    if 'AF_LINK' in family_name or getattr(psutil, 'AF_LINK', None) == addr.family:
                        # MAC地址
                        mac_addr = addr.address.replace('-', '').replace(':', '').upper()
                    elif 'AF_INET' in family_name or addr.family == 2:
                        # IPv4地址
                        if not addr.address.startswith('127.') and not addr.address.startswith('169.254.'):
                            ipv4_addr = addr.address

                if mac_addr and ipv4_addr and not mac_addr.startswith('00000000'):
                    interfaces[interface_name] = IfNetInfo(interface_name, mac_addr, ipv4_addr)

        # 如果没有找到合适的接口或psutil不可用，使用默认值
        if not interfaces:
            # 生成一个基于UUID的MAC地址
            fake_mac = uuid.getnode()
            fake_mac_str = '{:012X}'.format(fake_mac)
            interfaces['default'] = IfNetInfo('default', fake_mac_str, '192.168.1.100')

    except Exception as e:
        print(f"获取网络接口信息失败: {e}")
        # 使用默认值
        fake_mac = uuid.getnode()
        fake_mac_str = '{:012X}'.format(fake_mac)
        interfaces['default'] = IfNetInfo('default', fake_mac_str, '192.168.1.100')

    return interfaces


def file_is_exist(filepath: str) -> bool:
    """检查文件是否存在"""
    return os.path.exists(filepath)


def file_get_md5(filepath: str) -> str:
    """获取文件MD5值"""
    hash_md5 = hashlib.md5()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest().upper()


def file_get_size(filepath: str) -> int:
    """获取文件大小"""
    return os.path.getsize(filepath)


def dir_touch(dirpath: str):
    """创建目录（如果不存在）"""
    pathlib.Path(dirpath).mkdir(parents=True, exist_ok=True)


# 文件分隔符
Sep = os.sep