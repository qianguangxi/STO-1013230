"""
UI适配器 - Realtek 8720C 烧录软件界面适配器
"""

from PyQt5.QtWidgets import QMainWindow
from mainwindow import Ui_MainWindow


class SelfCheckUI(QMainWindow):
    """烧录软件UI类"""

    def __init__(self):
        super().__init__()

        # 创建UI对象并设置界面
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        # 初始化界面设置
        self.init_ui_settings()

    def init_ui_settings(self):
        """初始化界面设置"""
        # 设置默认的波特率为2000000（根据Realtek烧录要求）

        self.setStyleSheet("""
              QMainWindow, QWidget {
                  background-color: #E3F2FD;
              }
            QPushButton
            {
                background - color: white; / *按钮保持白色 * /
            }

              QTextEdit, QPlainTextEdit {
                  background-color: white;  /* 文本框保持白色 */
              }
          """)


        self.ui.baudrate_combo.setCurrentText("1000000")

        # 设置分割器比例
        self.ui.splitter.setSizes([350, 800])

        self.ui.product_model_value.setStyleSheet("background-color: #E3F2FD; color: blue; font-weight: bold;")

        # 移除测试项显示页面，只保留日志打印栏
        self.ui.tab_widget.removeTab(0)

        self.ui.progress_group.setVisible(False)  # 注释掉进度条区域块

    # 属性访问器 - 串口控制
    @property
    def port_combo(self):
        return self.ui.port_combo

    @property
    def baudrate_combo(self):
        return self.ui.baudrate_combo

    @property
    def connect_btn(self):
        return self.ui.connect_btn

    @property
    def disconnect_btn(self):
        return self.ui.disconnect_btn

    @property
    def lock_unlock_btn(self):
        return self.ui.lock_unlock_btn

    # 属性访问器 - 烧录控制
    @property
    def start_all_btn(self):
        return self.ui.start_all_btn

    @property
    def stop_btn(self):
        return self.ui.stop_btn

    # 属性访问器 - 显示元素
    @property
    def progress_bar(self):
        return self.ui.progress_bar

    @property
    def status_label(self):
        return self.ui.status_label

    @property
    def log_text(self):
        return self.ui.log_text

    @property
    def tab_widget(self):
        return self.ui.tab_widget

    @property
    def overall_result_label(self):
        return self.ui.overall_result_label

    # 批次信息显示
    @property
    def batch_name_value(self):
        return self.ui.batch_name_value

    @property
    def product_name_value(self):
        return self.ui.product_model_value

    @property
    def download_mode(self):
        return  self.ui.work_mode_value

    # 统计信息显示（可选，如果UI有这些组件）
    @property
    def pass_count_value(self):
        return getattr(self.ui, 'pass_count_value', None)

    @property
    def fail_count_value(self):
        return getattr(self.ui, 'fail_count_value', None)

    @property
    def total_count_value(self):
        return getattr(self.ui, 'total_count_value', None)

    @property
    def pass_rate_value(self):
        return getattr(self.ui, 'pass_rate_value', None)