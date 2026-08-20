#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
主窗口模块
GUI界面
"""

import asyncio
import json
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QTextEdit, QComboBox, QSpinBox, QCheckBox,
    QProgressBar, QFrame, QDialog, QGridLayout, QLineEdit,
    QFileDialog, QListWidget, QListWidgetItem, QScrollArea, QMessageBox,
    QRadioButton, QButtonGroup
)
from PyQt5.QtCore import QTimer, QThread, pyqtSignal, Qt
from PyQt5.QtGui import QColor

from config.manager import config
from utils.logger import logger, get_color, NotificationManager
from core.get_shops import get_shops
from core.queue_runner import QueueRunner


class WorkerThread(QThread):
    """后台工作线程"""
    output = pyqtSignal(str)
    finished = pyqtSignal(bool, dict)

    def __init__(self, func, *args, **kwargs):
        super().__init__()
        self.func = func
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            if asyncio.iscoroutinefunction(self.func):
                result = asyncio.run(self.func(*self.args, **self.kwargs))
            else:
                result = self.func(*self.args, **self.kwargs)
            # 如果结果包含shops列表，包装成字典
            if isinstance(result, list):
                self.finished.emit(True, {"shops": result})
            else:
                self.finished.emit(True, result if isinstance(result, dict) else {})
        except Exception as e:
            self.output.emit(f"错误: {e}")
            self.finished.emit(False, {})


class ShopSelectDialog(QDialog):
    """店铺选择对话框"""
    def __init__(self, parent=None, all_shops: list = None, selected_shops: list = None):
        super().__init__(parent)
        self.setWindowTitle("选择店铺")
        self.resize(500, 450)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("选择要操作的店铺:"))

        self.shop_list = QListWidget()
        self.shop_list.setSelectionMode(QListWidget.MultiSelection)

        if all_shops is None:
            all_shops = config.shops
        if selected_shops is None:
            selected_shops = all_shops

        for shop in all_shops:
            item = QListWidgetItem(shop)
            item.setSelected(shop in selected_shops)
            self.shop_list.addItem(item)

        layout.addWidget(self.shop_list)

        quick = QHBoxLayout()
        btn_all = QPushButton("全选")
        btn_all.clicked.connect(lambda: self._set_all(True))
        quick.addWidget(btn_all)
        btn_none = QPushButton("全不选")
        btn_none.clicked.connect(lambda: self._set_all(False))
        quick.addWidget(btn_none)
        quick.addStretch()
        layout.addLayout(quick)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)
        btn_ok = QPushButton("确认")
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_ok)
        layout.addLayout(btns)

    def _set_all(self, selected: bool):
        for i in range(self.shop_list.count()):
            self.shop_list.item(i).setSelected(selected)

    def get_selected_shops(self) -> list:
        return [
            self.shop_list.item(i).text()
            for i in range(self.shop_list.count())
            if self.shop_list.item(i).isSelected()
        ]


class TaskQueueDialog(QDialog):
    """自动队列配置对话框"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("自动队列")
        self.resize(650, 600)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("勾选要执行的任务:"))

        self.tasks = ["生成商品", "生成价格", "下载商品", "下载价格", "处理表格", "下架未匹配", "上传取消模板", "上传调价文件", "检查价格"]
        self.task_list = QListWidget()

        for task in self.tasks:
            item = QListWidgetItem(task)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.task_list.addItem(item)

        layout.addWidget(self.task_list)

        layout.addWidget(QLabel("每个任务执行后的等待时间(秒):"))
        self.interval_spins = {}

        for task in self.tasks:
            row = QHBoxLayout()
            row.addWidget(QLabel(f"{task}:"))
            spin = QSpinBox()
            spin.setRange(0, 600)
            spin.setValue(60 if task == "下载商品" else 1)
            spin.setSuffix(" 秒")
            row.addWidget(spin)
            row.addStretch()
            layout.addLayout(row)
            self.interval_spins[task] = spin

        quick = QHBoxLayout()
        btn_all = QPushButton("全选")
        btn_all.clicked.connect(lambda: self._set_all(Qt.Checked))
        quick.addWidget(btn_all)
        btn_none = QPushButton("全不选")
        btn_none.clicked.connect(lambda: self._set_all(Qt.Unchecked))
        quick.addWidget(btn_none)
        quick.addStretch()
        layout.addLayout(quick)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)
        btn_ok = QPushButton("开始执行")
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_ok)
        layout.addLayout(btns)

    def _set_all(self, state):
        for i in range(self.task_list.count()):
            self.task_list.item(i).setCheckState(state)

    def get_tasks(self) -> list:
        return [
            {
                "name": self.task_list.item(i).text(),
                "interval": self.interval_spins[self.task_list.item(i).text()].value(),
            }
            for i in range(self.task_list.count())
            if self.task_list.item(i).checkState() == Qt.Checked
        ]


class MainWindow(QMainWindow):
    """主窗口"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("抖店自动化工具 3.0")
        self.setGeometry(100, 100, 950, 800)

        self.worker = None
        self.all_unmatched = {}
        self.schedule_enabled = False
        self.countdown_seconds = 0
        self.use_countdown = False
        self.selected_shops = []

        self._init_ui()
        self._setup_timers()
        self._check_paths()
        self.log("程序已启动")

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(8)
        layout.setContentsMargins(20, 15, 20, 15)

        # 标题
        title = QLabel("抖店自动化工具 3.0")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        # 登录区
        login_layout = QHBoxLayout()
        login_layout.addWidget(QLabel("登录方式:"))
        self.radio_email = QRadioButton("邮箱登录")
        self.radio_phone = QRadioButton("手机号登录")
        self.login_group = QButtonGroup()
        self.login_group.addButton(self.radio_email)
        self.login_group.addButton(self.radio_phone)

        if config.login_type == "phone":
            self.radio_phone.setChecked(True)
        else:
            self.radio_email.setChecked(True)

        login_layout.addWidget(self.radio_email)
        login_layout.addWidget(self.radio_phone)
        login_layout.addStretch()
        layout.addLayout(login_layout)

        # 账号输入
        account_layout = QHBoxLayout()
        account_layout.addWidget(QLabel("邮箱:"))
        self.email_input = QLineEdit(config.email)
        account_layout.addWidget(self.email_input, 2)
        account_layout.addWidget(QLabel("密码:"))
        self.password_input = QLineEdit(config.password)
        self.password_input.setEchoMode(QLineEdit.Password)
        account_layout.addWidget(self.password_input, 1)
        self.show_pwd = QCheckBox("显示")
        self.show_pwd.stateChanged.connect(
            lambda: self.password_input.setEchoMode(
                QLineEdit.Normal if self.show_pwd.isChecked() else QLineEdit.Password
            )
        )
        account_layout.addWidget(self.show_pwd)
        layout.addLayout(account_layout)

        # 手机号输入
        phone_layout = QHBoxLayout()
        phone_layout.addWidget(QLabel("手机:"))
        self.phone_input = QLineEdit(config.phone)
        phone_layout.addWidget(self.phone_input, 2)
        phone_layout.addStretch()
        layout.addLayout(phone_layout)

        # 获取店铺按钮
        self.btn_get_shops = QPushButton("登录并获取店铺")
        self.btn_get_shops.clicked.connect(self._on_get_shops)
        self.btn_get_shops.setStyleSheet(
            "QPushButton { background-color: #007AFF; color: white; font-weight: bold; padding: 5px 15px; }"
        )
        layout.addWidget(self.btn_get_shops)

        # 设置区
        settings = QHBoxLayout()
        self.headless_check = QCheckBox("无头模式")
        self.headless_check.setChecked(config.headless)
        settings.addWidget(self.headless_check)



        self.test_mode_check = QCheckBox("测试模式")
        self.test_mode_check.setChecked(False)
        settings.addWidget(self.test_mode_check)

        self.bark_check = QCheckBox("Bark通知")
        self.bark_check.setChecked(config.bark_enabled)
        settings.addWidget(self.bark_check)

        self.bark_url_input = QLineEdit(config.bark_url)
        self.bark_url_input.setPlaceholderText("Bark推送URL")
        self.bark_url_input.setMinimumWidth(200)
        settings.addWidget(self.bark_url_input)

        settings.addStretch()

        self.btn_select_shops = QPushButton("选择店铺")
        self.btn_select_shops.clicked.connect(self._show_shop_select)
        settings.addWidget(self.btn_select_shops)

        self.btn_path = QPushButton("设置路径")
        self.btn_path.clicked.connect(self._on_set_path)
        settings.addWidget(self.btn_path)
        layout.addLayout(settings)

        # 分隔线
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        layout.addWidget(line)

        # 活动管理
        activity_header = QHBoxLayout()
        activity_header.addWidget(QLabel("活动管理"))
        activity_header.addStretch()
        layout.addLayout(activity_header)

        activity_input = QHBoxLayout()
        activity_input.addWidget(QLabel("活动名:"))
        self.activity_name = QLineEdit()
        self.activity_name.setPlaceholderText("如：双11大促")
        activity_input.addWidget(self.activity_name, 1)
        activity_input.addWidget(QLabel("链接:"))
        self.activity_url = QLineEdit()
        self.activity_url.setPlaceholderText("https://...")
        activity_input.addWidget(self.activity_url, 2)
        btn_add = QPushButton("添加")
        btn_add.clicked.connect(self._on_add_activity)
        activity_input.addWidget(btn_add)
        layout.addLayout(activity_input)

        self.activity_layout = QVBoxLayout()
        layout.addLayout(self.activity_layout)
        self._load_activities()

        # 分隔线
        line2 = QFrame()
        line2.setFrameShape(QFrame.HLine)
        line2.setFrameShadow(QFrame.Sunken)
        layout.addWidget(line2)

        # 功能按钮
        grid = QGridLayout()
        buttons = [
            ("生成商品", self._on_export_products),
            ("生成价格", self._on_export_prices),
            ("下载商品", self._on_download_products),
            ("下载价格", self._on_download_prices),
            ("处理表格", self._on_process_tables),
            ("下架未匹配", self._on_off_shelf),
            ("上传取消模板", self._on_upload_cancel),
            ("上传调价文件", self._on_upload_prices),
            ("检查价格", self._on_check_prices),
            ("自动队列", self._on_queue),
        ]

        for i, (text, cb) in enumerate(buttons):
            btn = QPushButton(text)
            btn.clicked.connect(cb)
            btn.setMinimumHeight(40)
            grid.addWidget(btn, i // 4, i % 4)

        layout.addLayout(grid)

        # 控制按钮
        control = QHBoxLayout()
        self.btn_stop = QPushButton("停止任务")
        self.btn_stop.clicked.connect(self._on_stop)
        self.btn_stop.setEnabled(False)
        self.btn_stop.setStyleSheet(
            "QPushButton { background-color: #FF3B30; color: white; font-weight: bold; padding: 8px 20px; }"
        )
        control.addWidget(self.btn_stop)
        control.addStretch()
        layout.addLayout(control)

        # 定时
        sched = QHBoxLayout()
        sched.addWidget(QLabel("定时:"))
        self.hour_spin = QSpinBox()
        self.hour_spin.setRange(0, 23)
        self.hour_spin.setSuffix("时")
        sched.addWidget(self.hour_spin)
        self.minute_spin = QSpinBox()
        self.minute_spin.setRange(0, 59)
        self.minute_spin.setSuffix("分")
        sched.addWidget(self.minute_spin)
        self.sched_check = QCheckBox("启用")
        self.sched_check.stateChanged.connect(self._on_toggle_schedule)
        sched.addWidget(self.sched_check)

        sched.addWidget(QLabel("快捷:"))
        for m in [1, 2, 3, 4, 5]:
            btn = QPushButton(f"{m}分")
            btn.clicked.connect(lambda checked, x=m: self._on_quick_timer(x))
            sched.addWidget(btn)
        sched.addStretch()
        layout.addLayout(sched)

        self.next_label = QLabel("")
        self.next_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.next_label)

        # 进度
        self.progress_detail = QLabel("就绪")
        self.progress_detail.setAlignment(Qt.AlignRight)
        layout.addWidget(self.progress_detail)
        self.progress_bar = QProgressBar()
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("就绪")
        self.status_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status_label)

        # 未匹配商品
        unmatched_header = QHBoxLayout()
        unmatched_header.addWidget(QLabel("未匹配商品ID"))
        unmatched_header.addStretch()
        self.btn_off_shelf_all = QPushButton("一键下架")
        self.btn_off_shelf_all.clicked.connect(self._on_off_shelf)
        self.btn_off_shelf_all.setVisible(False)
        unmatched_header.addWidget(self.btn_off_shelf_all)
        layout.addLayout(unmatched_header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(60)
        scroll.setMaximumHeight(120)
        scroll_widget = QWidget()
        self.unmatched_layout = QVBoxLayout(scroll_widget)
        self.unmatched_layout.addStretch()
        scroll.setWidget(scroll_widget)
        layout.addWidget(scroll)

        # 日志
        log_header = QHBoxLayout()
        log_header.addWidget(QLabel("运行日志"))
        log_header.addStretch()
        layout.addLayout(log_header)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMinimumHeight(150)
        self.log_text.setAcceptRichText(True)
        layout.addWidget(self.log_text)

    def _setup_timers(self):
        self.timer = QTimer()
        self.timer.timeout.connect(self._check_schedule)
        self.timer.start(1000)

    def _check_paths(self):
        config.ensure_shop_folders()
        if Path(config.order_file).exists():
            self.log("折单.xlsx 已找到")
        else:
            self.log("[警告] 折单.xlsx 不存在")

    def log(self, msg: str):
        """输出日志到界面"""
        ts = datetime.now().strftime("%H:%M:%S")
        color = get_color(msg)

        from PyQt5.QtGui import QTextCharFormat
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))

        cursor = self.log_text.textCursor()
        cursor.movePosition(cursor.End)
        cursor.insertText(f"[{ts}] {msg}\n", fmt)
        self.log_text.setTextCursor(cursor)
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    def _set_buttons(self, enabled: bool):
        for btn in self.findChildren(QPushButton):
            if btn != self.btn_stop:
                btn.setEnabled(enabled)

    def _set_running(self, running: bool):
        self._set_buttons(not running)
        self.btn_stop.setEnabled(running)
        self.status_label.setText("运行中..." if running else "就绪")

    # ==================== 按钮回调 ====================

    def _on_get_shops(self):
        phone_mode = self.radio_phone.isChecked()
        phone = self.phone_input.text().strip()

        if phone_mode and not phone:
            QMessageBox.warning(self, "提示", "请输入手机号")
            return

        self._save_config_to_memory()
        self._set_running(True)

        self.worker = WorkerThread(get_shops, phone_mode=phone_mode, phone=phone)
        self.worker.finished.connect(self._on_get_shops_done)
        self.worker.start()

    def _on_get_shops_done(self, success: bool, result: dict):
        self._set_running(False)
        if success:
            shops = result.get("shops", [])
            if shops:
                self._show_shop_manager(shops)
        else:
            QMessageBox.warning(self, "错误", "获取店铺失败")

    def _show_shop_manager(self, fetched_shops: list):
        dlg = QDialog(self)
        dlg.setWindowTitle("选择需要调价的店铺")
        dlg.resize(500, 500)

        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(f"账号下共有 {len(fetched_shops)} 家店铺，请勾选:"))

        list_widget = QListWidget()
        list_widget.setSelectionMode(QListWidget.MultiSelection)

        for shop in fetched_shops:
            item = QListWidgetItem(shop)
            item.setSelected(shop in config.shops)
            list_widget.addItem(item)

        lay.addWidget(list_widget)

        quick = QHBoxLayout()
        btn_all = QPushButton("全选")
        btn_all.clicked.connect(
            lambda: [list_widget.item(i).setSelected(True) for i in range(list_widget.count())]
        )
        quick.addWidget(btn_all)
        btn_none = QPushButton("全不选")
        btn_none.clicked.connect(
            lambda: [list_widget.item(i).setSelected(False) for i in range(list_widget.count())]
        )
        quick.addWidget(btn_none)
        quick.addStretch()
        lay.addLayout(quick)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(dlg.reject)
        btns.addWidget(btn_cancel)
        btn_save = QPushButton("保存")

        def save_shops():
            selected = [
                list_widget.item(i).text()
                for i in range(list_widget.count())
                if list_widget.item(i).isSelected()
            ]
            if selected:
                config.set("shops", selected)
                config.ensure_shop_folders()
                self.log(f"已保存 {len(selected)} 家店铺")
                dlg.accept()
            else:
                QMessageBox.warning(dlg, "提示", "请至少选择一家店铺")

        btn_save.clicked.connect(save_shops)
        btns.addWidget(btn_save)
        lay.addLayout(btns)
        dlg.exec_()

    def _on_export_products(self):
        shops = self._get_selected_shops()
        if shops:
            self._run_subprocess("core/exporter.py", shops, ["商品"])

    def _on_export_prices(self):
        shops = self._get_selected_shops()
        if shops:
            self._run_subprocess("core/exporter.py", shops, ["价格"])

    def _on_download_products(self):
        shops = self._get_selected_shops()
        if shops:
            self._run_subprocess("core/downloader.py", shops, ["商品"])

    def _on_download_prices(self):
        shops = self._get_selected_shops()
        if shops:
            self._run_subprocess("core/downloader.py", shops, ["价格"])

    def _on_process_tables(self):
        shops = self._get_selected_shops()
        if shops:
            self._run_subprocess("core/processor.py", shops)

    def _on_off_shelf(self):
        shops_data = self.all_unmatched
        if not shops_data:
            QMessageBox.warning(self, "提示", "没有未匹配商品数据")
            return

        total = sum(len(v) for v in shops_data.values())
        if QMessageBox.question(self, "确认", f"下架 {total} 个商品?") == QMessageBox.Yes:
            off_shelf = OffShelfManager()
            off_shelf.set_test_mode(self.test_mode_check.isChecked())
            self._run_async(off_shelf.off_shelf, shops_data)

    def _on_upload_cancel(self):
        activities = config.activities
        if not activities:
            QMessageBox.warning(self, "提示", "请先添加活动链接")
            return
        shops = self._get_selected_shops()
        if shops:
            self._run_subprocess("core/uploader.py", shops, ["取消"])

    def _on_upload_prices(self):
        shops = self._get_selected_shops()
        if shops:
            self._run_subprocess("core/uploader.py", shops, ["调价"])

    def _on_check_prices(self):
        shops = self._get_selected_shops()
        if shops:
            self._run_subprocess("core/checker.py", shops)

    def _on_queue(self):
        shops = self._get_selected_shops()
        if not shops:
            QMessageBox.warning(self, "提示", "请先选择店铺")
            self._show_shop_select()
            shops = self._get_selected_shops()
            if not shops:
                return

        dlg2 = TaskQueueDialog(self)
        if dlg2.exec_() == QDialog.Accepted:
            tasks = dlg2.get_tasks()
            if tasks:
                config.set("queue_tasks", tasks)
                config.save_selected_shops(shops)
                self._run_async(QueueRunner().run, tasks, shops)

    def _on_add_activity(self):
        name = self.activity_name.text().strip()
        url = self.activity_url.text().strip()

        if not name or not url:
            QMessageBox.warning(self, "提示", "请输入活动名和链接")
            return

        activities = config.activities
        activities.append({"name": name, "url": url})
        config.set("activities", activities)

        self.activity_name.clear()
        self.activity_url.clear()
        self._load_activities()
        self.log(f"已添加活动: {name}")

    def _load_activities(self):
        while self.activity_layout.count():
            item = self.activity_layout.takeAt(0)
            sub_layout = item.layout()
            if sub_layout:
                while sub_layout.count():
                    sub_item = sub_layout.takeAt(0)
                    widget = sub_item.widget()
                    if widget:
                        widget.deleteLater()
            elif item.widget():
                item.widget().deleteLater()

        for act in config.activities:
            row = QHBoxLayout()
            row.addWidget(QLabel(act["name"]))
            url_label = QLabel(act["url"])
            url_label.setStyleSheet("color: #007AFF;")
            row.addWidget(url_label, 1)
            btn_del = QPushButton("删除")
            btn_del.setFixedWidth(50)
            btn_del.clicked.connect(
                lambda checked, n=act["name"]: self._on_delete_activity(n)
            )
            row.addWidget(btn_del)
            self.activity_layout.addLayout(row)

    def _on_delete_activity(self, name: str):
        activities = [a for a in config.activities if a["name"] != name]
        config.set("activities", activities)
        self._load_activities()
        self.log(f"已删除活动: {name}")

    def _on_set_path(self):
        parent = QFileDialog.getExistingDirectory(self, "选择位置")
        if not parent:
            return
        path = Path(parent) / "调价"
        path.mkdir(exist_ok=True)
        config.set("base_path", str(path))
        config.set("order_file", str(path / "折单.xlsx"))
        self._check_paths()
        self.log(f"调价路径: {path}")

    def _on_stop(self):
        """停止所有任务"""
        self.log("正在停止所有任务...")

        # 1. 杀浏览器进程
        from utils.logger import kill_process
        kill_process("playwright")
        kill_process("chromium")
        kill_process("chrome")

        # 2. 杀子进程
        if hasattr(self, 'subprocess_proc') and self.subprocess_proc:
            try:
                if self.subprocess_proc.poll() is None:
                    self.subprocess_proc.kill()
            except Exception:
                pass

        # 3. 终止工作线程，不等待
        if self.worker and self.worker.isRunning():
            self.worker.terminate()

        # 3. 恢复界面
        self._set_running(False)
        self.log("所有任务已停止")

    def _on_toggle_schedule(self):
        self.schedule_enabled = self.sched_check.isChecked()
        if not self.schedule_enabled:
            self.next_label.setText("")

    def _on_quick_timer(self, minutes: int):
        self.countdown_seconds = minutes * 60
        self.use_countdown = True
        self.sched_check.setChecked(True)
        self.log(f"快捷定时: {minutes}分钟")

    def _check_schedule(self):
        if not self.schedule_enabled:
            return

        if self.use_countdown:
            self.countdown_seconds -= 1
            if self.countdown_seconds <= 0:
                self.next_label.setText("")
                self.schedule_enabled = False
                self.sched_check.setChecked(False)
                self.log("定时触发")
            else:
                m, s = divmod(self.countdown_seconds, 60)
                self.next_label.setText(f"倒计时: {m}分{s}秒")
        else:
            now = datetime.now()
            target = now.replace(
                hour=self.hour_spin.value(),
                minute=self.minute_spin.value(),
                second=0,
            )
            if target <= now:
                target += timedelta(days=1)
            diff = target - now
            h = int(diff.total_seconds() // 3600)
            m = int((diff.total_seconds() % 3600) // 60)
            self.next_label.setText(f"倒计时: {h}时{m}分")

    # ==================== 辅助方法 ====================

    def _save_config_to_memory(self):
        config.set("email", self.email_input.text().strip())
        config.set("password", self.password_input.text())
        config.set("phone", self.phone_input.text().strip())
        config.set("login_type", "phone" if self.radio_phone.isChecked() else "email")
        config.set("browser.headless", self.headless_check.isChecked())

        config.set("notification.bark_enabled", self.bark_check.isChecked())
        config.set("notification.bark_url", self.bark_url_input.text().strip())

    def _get_selected_shops(self) -> list:
        """获取当前选中的店铺（不弹窗）"""
        if self.selected_shops:
            return self.selected_shops
        return config.shops

    def _show_shop_select(self):
        """手动选择店铺"""
        dlg = ShopSelectDialog(self)
        if dlg.exec_() == QDialog.Accepted:
            self.selected_shops = dlg.get_selected_shops()
            config.save_selected_shops(self.selected_shops)
            self.log(f"已选择 {len(self.selected_shops)} 家店铺")

    def _run_async(self, func, *args):
        if not args or not args[0]:
            return
        self._save_config_to_memory()
        self._set_running(True)
        self.worker = WorkerThread(func, *args)
        self.worker.output.connect(self.log)
        self.worker.finished.connect(lambda *_: self._set_running(False))
        self.worker.start()

    def _run_subprocess(self, script_name: str, shops: list, extra_args: list = None):
        """用子进程运行脚本"""
        import subprocess
        import json

        self._save_config_to_memory()
        self._set_running(True)
        self.log(f"启动: {script_name}")

        cmd = [sys.executable, "-u", script_name, json.dumps(shops, ensure_ascii=False)]
        if extra_args:
            cmd.extend(extra_args)

        self.subprocess_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            cwd=str(Path(__file__).parent.parent),
        )

        def read_output():
            for line in iter(self.subprocess_proc.stdout.readline, ""):
                line = line.strip()
                if line:
                    self.log(line)
                    QApplication.processEvents()
            self.subprocess_proc.stdout.close()
            self.subprocess_proc.wait()
            self._set_running(False)

        import threading
        threading.Thread(target=read_output, daemon=True).start()

    def _run_sync(self, func, *args):
        self._save_config_to_memory()
        self._set_running(True)

        def run():
            result = func(*args)
            return result

        self.worker = WorkerThread(run)
        self.worker.finished.connect(self._on_sync_done)
        self.worker.start()

    def _on_sync_done(self, success: bool, result: dict):
        self._set_running(False)
        if success and result:
            self.all_unmatched = result
            self._show_unmatched(result)

    def _show_unmatched(self, unmatched_data: dict):
        while self.unmatched_layout.count() > 1:
            item = self.unmatched_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for shop, ids in unmatched_data.items():
            row = QHBoxLayout()
            row.addWidget(QLabel(f"{shop} ({len(ids)}个):"))
            text = QLineEdit(",".join(ids))
            text.setReadOnly(True)
            row.addWidget(text, 1)
            self.unmatched_layout.insertLayout(self.unmatched_layout.count() - 1, row)

        self.btn_off_shelf_all.setVisible(True)

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            if QMessageBox.question(self, "退出", "任务运行中，退出?") == QMessageBox.Yes:
                self.worker.terminate()
                self.worker.wait()
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()
