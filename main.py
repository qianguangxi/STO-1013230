"""
Realtek 8720C 烧录软件 - 主程序入口
"""
import sys
import os
import threading
import time
from PyQt5.QtWidgets import QApplication, QMessageBox
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon

# 设置Qt插件路径（解决"无法初始化任何Qt平台插件"的问题）
if hasattr(sys, '_MEIPASS'):
    # PyInstaller打包后的路径
    plugin_path = os.path.join(sys._MEIPASS, 'PyQt5', 'Qt5', 'plugins')
else:
    # 开发环境路径
    import PyQt5
    plugin_path = os.path.join(os.path.dirname(PyQt5.__file__), 'Qt5', 'plugins')

# 设置Qt插件搜索路径
os.environ['QT_PLUGIN_PATH'] = plugin_path
QApplication.addLibraryPath(plugin_path)

# 导入自定义模块
from ui_adapter import SelfCheckUI
from controller import SelfCheckController
from config_manager import config_manager



class SelfCheckApplication:
    """主应用程序类"""

    def __init__(self):
        # 创建QApplication实例
        self.app = QApplication(sys.argv)
        self.app.setApplicationName(config_manager.get_window_title())
        #self.app.setApplicationVersion("1.0.0")

        # 设置应用程序属性
        self.setup_application()

        # 创建主要组件
        self.ui = None
        self.logic = None
        self.controller = None

        # 初始化组件
        self.init_components()

    def setup_application(self):
        """设置应用程序属性"""
        # 设置高DPI缩放
        if hasattr(Qt, 'AA_EnableHighDpiScaling'):
            self.app.setAttribute(Qt.AA_EnableHighDpiScaling, True)

        if hasattr(Qt, 'AA_UseHighDpiPixmaps'):
            self.app.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

        # 设置应用程序图标（如果存在）
        icon_path = 'icon.ico'
        if os.path.exists(icon_path):
            self.app.setWindowIcon(QIcon(icon_path))

    def setup_window_title(self):
        """设置窗口标题"""
        title = config_manager.get_window_title()
        self.ui.setWindowTitle(title)


    def init_components(self):
        """初始化应用程序组件"""
        try:
            # 创建UI界面
            self.ui = SelfCheckUI()

            # 设置窗口标题
            self.setup_window_title()

            # 创建控制器（连接UI和串口通信）
            self.controller = SelfCheckController(self.ui, self.logic)

            # 显示主窗口
            self.ui.show()

            #显示烧录模式弹窗，告知用户不要选错了烧录方式,主窗口显示后延时300ms
            QTimer.singleShot(300,self.show_flash_mode_notification)


        except Exception as e:
            error_msg = f"应用程序初始化失败: {str(e)}"
            print(error_msg)
            QMessageBox.critical(None, "错误", error_msg)
            sys.exit(1)

    def run(self):
        """运行应用程序"""
        try:
            #程序进入Qt事件循环，等待用户操作
            return self.app.exec_()
        except KeyboardInterrupt:
            print("用户中断程序")
            return 0
        except Exception as e:
            error_msg = f"应用程序运行异常: {str(e)}"
            print(error_msg)
            QMessageBox.critical(None, "错误", error_msg)
            return 1

    def show_flash_mode_notification(self):
        try:
            download_mode = config_manager.get_download_product_firmware()
            mode_label = config_manager.get_download_product_firmware_label()

            #创建消息框
            msg_box = QMessageBox(self.ui)
            msg_box.setWindowTitle("烧录模式提示")

            if download_mode == '0':
                #测试固件
                msg_box.setIcon(QMessageBox.Information)
                message = f"当前烧录模式：【{mode_label}】\n"
                message += "启动烧录模式后，按下F12后直接进行烧录操作！"

            elif download_mode == '1':
                #应用固件
                msg_box.setIcon(QMessageBox.Information)
                message = f"当前烧录模式：【{mode_label}】\n"
                message += "启动烧录模式后，按下F12后将执行以下操作！\n"
                message += "1. 发送关闭日志指令并读取MAC地址；\n"
                message += "2. 校验固件版本号和efuse值；\n"
                message += "3. 以上校验均通过后，进行客户固件的烧录；\n"
                message += "4. 校验失败则不进行固件烧录！"

            else:
                msg_box.setIcon(QMessageBox.Question)
                message = f"当前烧录模式：未知【{download_mode}】\n"
                message += "请检查配置文件中的 DOWNLOAD_PRODUCT_FIRMWARE 参数。"

            msg_box.setText(message)
            msg_box.setStandardButtons(QMessageBox.Ok)

            font = msg_box.font()
            font.setPointSizeF(10)
            msg_box.setFont(font)

            #显示对话框
            msg_box.exec_()
        except Exception as e:
            print(f"显示烧录模式提示失败：{e}")



    def cleanup(self):
        """清理资源"""
        if self.logic:
            try:
                self.logic.disconnect_serial()
            except:
                pass


def validate_configuration():
    """验证配置文件完整性"""
    try:
        missing_configs = config_manager.validate_config()
        if missing_configs:
            # 构建详细的错误信息
            error_title = "配置文件验证失败"
            error_message = "以下配置项为空或缺失，软件无法正常运行：\n"

            for i, config in enumerate(missing_configs, 1):
                error_message += f"{i}. {config}\n"

            # error_message += "\n请检查以下配置文件并填写相应的参数：\n"
            # error_message += ".CONFIG/config.ini - 主配置文件\n"
            error_message += "配置完成后请重新启动软件。"

            # 显示错误对话框
            app = QApplication(sys.argv)
            msg_box = QMessageBox()
            msg_box.setIcon(QMessageBox.Critical)
            msg_box.setWindowTitle(error_title)
            msg_box.setText(error_message)
            msg_box.setStandardButtons(QMessageBox.Ok)
            msg_box.exec_()
            return False
        return True

    except Exception as e:
        error_msg = f"配置验证过程中发生错误: {str(e)}"
        print(error_msg)
        try:
            app = QApplication(sys.argv)
            QMessageBox.critical(None, "配置验证错误", error_msg)
        except:
            pass
        return False

def main():
    """主函数"""
    # 检查依赖库
    try:
        import serial
    except ImportError as e:
        missing_lib = str(e).split("'")[1]
        error_msg = f"缺少必要的依赖库: {missing_lib}\n请使用以下命令安装:\npip install {missing_lib}"
        print(error_msg)

        # 如果PyQt5可用，显示图形化错误信息
        try:
            app = QApplication(sys.argv)
            QMessageBox.critical(None, "依赖库缺失", error_msg)
        except:
            pass
        return 1

    # 验证配置文件
    print("正在验证配置文件...")
    if not validate_configuration():
        print("配置验证失败，程序退出。")
        return 1

    print("配置验证通过，启动应用程序...")
    # 创建并运行应用程序
    app = SelfCheckApplication()

    try:
        exit_code = app.run()
    finally:
        app.cleanup()
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
