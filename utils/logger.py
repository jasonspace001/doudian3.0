#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日志工具模块
包含日志颜色规则和通知功能
"""

import logging
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path


# ==================== 颜色规则 ====================

GREEN = "#00B894"
RED = "#FF3B30"
ORANGE = "#FF9500"
BLUE = "#007AFF"
BLACK = "#1d1d1f"

RULES = [
    {
        "color": GREEN,
        "patterns": [
            r"已\S+",
            r"\S+成功\S*",
            r"就绪",
            r"已保存",
            r"全部\S*完成",
            r"处理完成",
            r"下载完成",
            r"导出完成",
        ]
    },
    {
        "color": RED,
        "patterns": [
            r"未找到\S*",
            r"\S*失败\S*",
            r"错误\S*",
            r"\S*出错\S*",
            r"退出码: [1-9]",
            r"退出码: -",
            r"\S*不存在\S*",
            r"无法\S*",
            r"退出程序",
            r"达到最大",
            r"只有 \d+",
        ]
    },
    {
        "color": ORANGE,
        "patterns": [
            r"\S*重试\S*",
            r"等待\S*",
            r"请\S+",
            r"测试模式",
            r"\S*跳过\S*",
            r"待\S+",
        ]
    },
    {
        "color": BLUE,
        "patterns": [
            r"阶段\S*",
            r"批量\S*",
            r"启动\S*",
            r"本次处理\S*",
            r"第 \d+ 批\S*",
            r"最终结果",
            r"开始处理\S*",
        ]
    },
]


def get_color(msg: str) -> str:
    """根据规则判断日志颜色"""
    import re

    if "成功:" in msg or "成功：" in msg:
        return GREEN
    if "失败:" in msg or "失败：" in msg:
        return RED

    for rule in RULES:
        for pattern in rule["patterns"]:
            if re.search(pattern, msg):
                return rule["color"]
    return BLACK


# ==================== 日志管理器 ====================

class Logger:
    """统一日志管理器"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True

        self.logs_dir = Path(__file__).parent.parent / "logs"
        self.logs_dir.mkdir(exist_ok=True)

        log_file = self.logs_dir / f"operation_{datetime.now().strftime('%Y%m%d')}.log"
        logging.basicConfig(
            filename=str(log_file),
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(message)s",
            encoding="utf-8",
        )

    def info(self, msg: str):
        print(msg)
        logging.info(msg)

    def error(self, msg: str):
        print(f"[错误] {msg}")
        logging.error(msg)

    def warning(self, msg: str):
        print(f"[警告] {msg}")
        logging.warning(msg)

    def success(self, msg: str):
        print(f"[成功] {msg}")
        logging.info(msg)


logger = Logger()


# ==================== Bark 通知 ====================

class NotificationManager:
    """Bark 通知管理器"""

    def __init__(self, enabled: bool = False, url: str = ""):
        self.enabled = enabled
        self.url = url

    def send(self, title: str, content: str):
        """发送通知"""
        if not self.enabled or not self.url:
            return
        try:
            full_url = f"{self.url}/{urllib.parse.quote(title)}/{urllib.parse.quote(content)}"
            urllib.request.urlopen(full_url, timeout=5)
            print(f"[通知] {title} - {content[:30]}")
        except Exception as e:
            print(f"[通知] 发送失败: {e}")


# ==================== 跨平台进程管理 ====================

def kill_process(process_name: str):
    """跨平台终止进程（不阻塞）"""
    import platform
    import subprocess

    system = platform.system()
    try:
        if system == "Windows":
            subprocess.Popen(
                ["taskkill", "/F", "/IM", process_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            subprocess.Popen(
                ["pkill", "-9", "-f", process_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except Exception:
        pass
