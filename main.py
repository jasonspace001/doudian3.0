#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖店自动化工具 3.0
程序入口
"""

import sys
import threading
import subprocess
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from PyQt5.QtWidgets import QApplication

from ui.main_window import MainWindow


def auto_restart():
    """检测项目代码更新自动重启"""
    import time

    base_dir = Path(__file__).parent
    file_mtimes = {}

    for py_file in base_dir.rglob("*.py"):
        try:
            file_mtimes[str(py_file)] = py_file.stat().st_mtime
        except Exception:
            pass

    while True:
        time.sleep(2)
        try:
            changed = False
            for py_file in base_dir.rglob("*.py"):
                try:
                    current_mtime = py_file.stat().st_mtime
                    if str(py_file) not in file_mtimes:
                        file_mtimes[str(py_file)] = current_mtime
                    elif current_mtime != file_mtimes[str(py_file)]:
                        print(f"[提示] 检测到代码更新: {py_file.name}")
                        changed = True
                        break
                except Exception:
                    pass

            if changed:
                print("[提示] 自动重启...")
                subprocess.Popen([sys.executable, str(base_dir / "main.py")])
                os._exit(0)
        except Exception:
            pass


if __name__ == "__main__":
    # 启动自动重启检测线程
    restart_thread = threading.Thread(target=auto_restart, daemon=True)
    restart_thread.start()

    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec_())
