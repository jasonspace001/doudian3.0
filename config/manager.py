#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
配置管理模块
所有配置读取、保存、路径管理都通过这里
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional


class ConfigManager:
    """配置管理器（单例模式）"""

    _instance = None
    _config: Dict[str, Any] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True

        self.base_dir = Path(__file__).parent.parent
        self.config_file = self.base_dir / "config.json"
        self.cookies_path = self.base_dir / "cookies.json"
        self.shops_result_path = self.base_dir / "shops_result.json"
        self.selected_shops_path = self.base_dir / "selected_shops.json"
        self.logs_dir = self.base_dir / "logs"

        self.logs_dir.mkdir(exist_ok=True)
        self._load()

    def _get_default_config(self) -> Dict[str, Any]:
        desktop = Path.home() / "Desktop"
        base_path = desktop / "调价"

        return {
            "base_path": str(base_path),
            "order_file": str(base_path / "折单.xlsx"),
            "email": "",
            "password": "",
            "phone": "",
            "login_type": "email",
            "shops": [],
            "activities": [],
            "queue_tasks": [],
            "browser": {
                "headless": False,
                "max_concurrent": 3,
            },
            "concurrency": {
                "select_shop": 6,
                "download": 6,
                "upload_price": 3,
                "upload_cancel_template": 2,
                "off_shelf": 3,
            },
            "retry": {
                "max_retries": 3,
                "retry_delay": 5,
            },
            "notification": {
                "bark_enabled": False,
                "bark_url": "",
            },
        }

    def _load(self):
        if self.config_file.exists():
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)

                default = self._get_default_config()
                for key, value in default.items():
                    if key not in loaded:
                        loaded[key] = value

                self._config = loaded
            except Exception:
                self._config = self._get_default_config()
        else:
            self._config = self._get_default_config()
            self.save()

    def save(self):
        try:
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(self._config, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[配置] 保存失败: {e}")

    def get(self, key: str, default: Any = None) -> Any:
        keys = key.split(".")
        value = self._config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return value

    def set(self, key: str, value: Any):
        keys = key.split(".")
        config = self._config
        for k in keys[:-1]:
            if k not in config or not isinstance(config[k], dict):
                config[k] = {}
            config = config[k]
        config[keys[-1]] = value
        self.save()

    @property
    def base_path(self) -> str:
        return self.get("base_path", "")

    @property
    def order_file(self) -> str:
        return self.get("order_file", "")

    @property
    def email(self) -> str:
        return self.get("email", "")

    @property
    def password(self) -> str:
        return self.get("password", "")

    @property
    def phone(self) -> str:
        return self.get("phone", "")

    @property
    def login_type(self) -> str:
        return self.get("login_type", "email")

    @property
    def shops(self) -> List[str]:
        return self.get("shops", [])

    @property
    def activities(self) -> List[Dict[str, str]]:
        return self.get("activities", [])

    @property
    def queue_tasks(self) -> List[Dict]:
        return self.get("queue_tasks", [])

    @property
    def headless(self) -> bool:
        return self.get("browser.headless", False)

    @property
    def max_concurrent(self) -> int:
        return self.get("browser.max_concurrent", 3)

    @property
    def bark_enabled(self) -> bool:
        return self.get("notification.bark_enabled", False)

    @property
    def bark_url(self) -> str:
        return self.get("notification.bark_url", "")

    def get_selected_shops(self, env_shops: Optional[str] = None) -> List[str]:
        if env_shops:
            try:
                shops = json.loads(env_shops)
                if shops:
                    return shops
            except Exception:
                pass

        if self.selected_shops_path.exists():
            try:
                with open(self.selected_shops_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    shops = data.get("shops", [])
                    if shops:
                        return shops
            except Exception:
                pass

        return self.shops

    def save_selected_shops(self, shops: List[str]):
        try:
            with open(self.selected_shops_path, "w", encoding="utf-8") as f:
                json.dump({"shops": shops}, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[配置] 保存选中店铺失败: {e}")

    def ensure_shop_folders(self):
        base = Path(self.base_path)
        base.mkdir(parents=True, exist_ok=True)

        for shop in self.shops:
            shop_path = base / shop
            shop_path.mkdir(exist_ok=True)
            result_path = shop_path / "处理结果"
            result_path.mkdir(exist_ok=True)

            # 确保取消活动模板存在
            template_path = shop_path / "取消活动模板.xlsx"
            if not template_path.exists():
                try:
                    from openpyxl import Workbook
                    wb = Workbook()
                    ws = wb.active
                    ws.cell(1, 1).value = "商品ID（必填）"
                    wb.save(template_path)
                except Exception:
                    pass

    def get_shop_path(self, shop_name: str) -> Path:
        return Path(self.base_path) / shop_name

    def get_shop_result_path(self, shop_name: str) -> Path:
        return self.get_shop_path(shop_name) / "处理结果"


config = ConfigManager()
