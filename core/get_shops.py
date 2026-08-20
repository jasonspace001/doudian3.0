#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
获取店铺模块
登录抖店并获取账号下所有店铺
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.manager import config
from core.browser import BrowserManager, WORKSPACE_URL
from utils.logger import logger


async def get_shops(phone_mode: bool = False, phone: str = ""):
    """获取店铺列表"""
    browser = BrowserManager()
    await browser.start()

    try:
        context = await browser.create_context(accept_downloads=True)
        page = await context.new_page()

        await page.goto(WORKSPACE_URL, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(5)

        body = await page.inner_text("body")

        # 已登录情况
        if "请选择店铺" in body or "抖店工作台" in body:
            logger.success("已登录，直接获取店铺列表")
            shops = await browser.extract_shops_from_page(page)
        else:
            # 需要登录
            logger.info("需要登录...")

            if phone_mode:
                login_success = await browser.login_phone(page, phone)
            else:
                email = config.email
                password = config.password

                if not email or not password:
                    logger.error("账号密码为空")
                    return []

                login_success = await browser.login_email(page, email, password)

            if not login_success:
                logger.error("登录失败")
                return []

            await browser.save_cookies(context)
            logger.info("等待页面加载...")
            await asyncio.sleep(3)
            shops = await browser.extract_shops_from_page(page)

        # 保存结果
        logger.info(f"共找到 {len(shops)} 家店铺")
        with open(config.shops_result_path, "w", encoding="utf-8") as f:
            json.dump({"shops": shops}, f, ensure_ascii=False, indent=2)
        logger.success("已保存到 shops_result.json")

        await context.close()
        return shops

    except Exception as e:
        logger.error(f"脚本出错: {e}")
        return []
    finally:
        await browser.close()
