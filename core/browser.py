#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
浏览器操作模块
登录、选店、关弹窗、弹窗监控
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from config.manager import config
from utils.logger import logger


WORKSPACE_URL = "https://fxg.jinritemai.com/ffa/g/list?btm_ppre=a0.b0.c0.d0&btm_pre=a2427.b76571.c902327.d871297&btm_show_id=680e9650-10f2-4eac-81fb-6a59d2c78817"


class BrowserManager:
    """浏览器管理器"""

    def __init__(self):
        self.playwright = None
        self.browser: Browser = None
        self.cookies = None

    async def start(self):
        """启动浏览器"""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(headless=config.headless)

        if config.cookies_path.exists():
            try:
                with open(config.cookies_path, "r", encoding="utf-8") as f:
                    self.cookies = json.load(f)
                logger.info("cookies已加载")
            except Exception:
                self.cookies = None

        return self.browser

    async def close(self):
        """关闭浏览器"""
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def create_context(self, accept_downloads: bool = False) -> BrowserContext:
        """创建浏览器上下文"""
        context = await self.browser.new_context(accept_downloads=accept_downloads)
        if self.cookies:
            await context.add_cookies(self.cookies)
        return context

    # ==================== 登录 ====================

    async def login_email(self, page: Page, email: str, password: str) -> bool:
        """邮箱登录"""
        logger.info("使用邮箱登录...")

        email_login = await page.query_selector("text=邮箱登录")
        if email_login:
            try:
                await email_login.click(timeout=5000)
                await asyncio.sleep(2)
            except Exception:
                pass

        email_input = await page.query_selector("input[placeholder='请输入邮箱']")
        if email_input:
            await email_input.fill(email)
        else:
            logger.error("未找到邮箱输入框")
            return False

        password_input = await page.query_selector("input[placeholder='密码']")
        if password_input:
            await password_input.fill(password)
        else:
            logger.error("未找到密码输入框")
            return False

        checkbox = await page.query_selector("input[type='checkbox']")
        if checkbox:
            try:
                if not await checkbox.is_checked():
                    await checkbox.click(timeout=3000)
            except Exception:
                pass

        login_btn = await page.query_selector("button:has-text('登录')")
        if login_btn:
            try:
                await login_btn.click(timeout=10000)
                logger.success("已点击登录")
                await asyncio.sleep(15)
                return True
            except Exception:
                return False
        return False

    async def login_phone(self, page: Page, phone: str) -> bool:
        """手机号登录"""
        logger.info(f"使用手机号登录: {phone}")

        phone_login = await page.query_selector("div.switch-switch.mobile")
        if not phone_login:
            phone_login = await page.query_selector("text=手机登录")
        if phone_login:
            try:
                await phone_login.click(timeout=5000)
                await asyncio.sleep(2)
                logger.info("已点击手机号登录选项卡")
            except Exception:
                pass

        phone_input = await page.query_selector("input[placeholder='手机号码']")
        if not phone_input:
            phone_input = await page.query_selector("input[name='mobile']")
        if phone_input:
            await phone_input.fill(phone)
            logger.info(f"已填写手机号: {phone}")
            await asyncio.sleep(1)
        else:
            logger.error("未找到手机号输入框")
            return False

        send_btn = await page.query_selector("div.account-center-code-captcha")
        if not send_btn:
            send_btn = await page.query_selector("div[class*='code-captcha']")

        if not send_btn:
            logger.error("未找到发送验证码按钮")
            return False

        try:
            await send_btn.click(timeout=5000)
            logger.success(f"验证码已发送到 {phone}")
        except Exception as e:
            logger.error(f"点击发送验证码失败: {e}")
            return False

        logger.info("=" * 50)
        logger.info("[重要] 手机号已自动填写，请勿重新输入！")
        logger.info("       请在浏览器中输入验证码并点击登录")
        logger.info("=" * 50)

        for wait_i in range(36):
            remaining = 180 - wait_i * 5
            await asyncio.sleep(5)
            body = await page.inner_text("body")
            current_url = page.url

            logger.info(f"请等待... 剩余{remaining}秒")

            if "抖店工作台" in body or "请选择店铺" in body:
                logger.success("登录成功！")
                return True

            if "login" not in current_url and "passport" not in current_url:
                logger.success("登录成功！")
                return True

        logger.error("等待登录超时")
        return False

    async def save_cookies(self, context: BrowserContext):
        """保存cookies"""
        cookies = await context.cookies()
        with open(config.cookies_path, "w", encoding="utf-8") as f:
            json.dump(cookies, f, ensure_ascii=False, indent=2)
        logger.success("cookies已保存")

    # ==================== 选店 ====================

    async def select_shop(self, context: BrowserContext, shop_name: str, shop_index: int = 0):
        """选择店铺，返回Page或None"""
        page = await context.new_page()
        await page.goto(WORKSPACE_URL, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(5)

        body = await page.inner_text("body")
        in_shop_main = ("商品管理" in body or "抖店工作台" in body) and "请选择店铺" not in body

        if in_shop_main:
            logger.info(f"[店铺{shop_index}] 已在店铺主界面")
            await asyncio.sleep(5)
            await self.close_popup(page, shop_index)
            return page

        # 等待店铺名出现
        shop_el = None
        for _ in range(10):
            shop_el = await page.query_selector(f"text={shop_name}")
            if shop_el:
                break
            await asyncio.sleep(1)

        if not shop_el:
            logger.error(f"[店铺{shop_index}] 未找到店铺: {shop_name}")
            await context.close()
            return None

        await shop_el.click()
        await asyncio.sleep(8)

        # 验证是否选对店
        body_after = await page.inner_text("body")
        if "请选择店铺" in body_after:
            logger.warning(f"[店铺{shop_index}] 选店可能失败，重试一次")
            shop_el2 = await page.query_selector(f"text={shop_name}")
            if shop_el2:
                await shop_el2.click()
                await asyncio.sleep(8)

        logger.success(f"[店铺{shop_index}] 已选店: {shop_name}")

        await self.close_popup(page, shop_index)

        return page

    # ==================== 关弹窗 ====================

    async def close_popup(self, page: Page, shop_index: int = 0):
        """关闭弹窗"""
        for _ in range(10):
            try:
                mask = await page.query_selector(".auxo-modal-mask")
                if not mask:
                    return

                buttons = await page.query_selector_all(
                    "[class*='auxo-modal'] button, [class*='modal'] button"
                )
                for btn in buttons:
                    try:
                        text = (await btn.inner_text()).strip()
                        if text and await btn.is_visible():
                            await btn.click()
                            logger.info(f"[店铺{shop_index}] 关闭弹窗: '{text}'")
                            await asyncio.sleep(2)
                            break
                    except Exception:
                        continue
            except Exception:
                pass
            await asyncio.sleep(1)

    async def start_popup_monitor(self, pages: list):
        """启动弹窗监控"""
        async def monitor():
            while True:
                for i, page in enumerate(pages, 1):
                    try:
                        await self.close_popup(page, i)
                    except Exception:
                        pass
                await asyncio.sleep(2)

        task = asyncio.create_task(monitor())
        return task

    # ==================== 获取店铺列表 ====================

    async def extract_shops_from_page(self, page: Page) -> list:
        """从页面提取店铺名"""
        logger.info("正在捕捉店铺信息...")
        shops = []

        body_text = await page.inner_text("body")

        if "请选择店铺" in body_text:
            logger.info("检测到店铺选择页，精准提取...")
            lines = body_text.split("\n")
            is_after_workspace = False

            for line in lines:
                line = line.strip()
                if line == "抖店工作台":
                    is_after_workspace = True
                    continue
                if is_after_workspace and line:
                    if line not in shops:
                        shops.append(line)
                        logger.info(f"  {line}")
                    is_after_workspace = False
                    continue
                is_after_workspace = False

        if not shops:
            logger.info("尝试从右上角读取店铺名...")
            shop_selectors = [
                "span.index_shopName__218N9",
                "div.headerShopName",
                "[class*='shopName']",
                "[class*='headerShopName']",
            ]

            for selector in shop_selectors:
                try:
                    await page.wait_for_selector(selector, timeout=3000)
                    shop_el = await page.query_selector(selector)
                    if shop_el:
                        shop_name = (await shop_el.inner_text()).strip()
                        if shop_name and shop_name not in shops:
                            shops.append(shop_name)
                            logger.info(f"  找到店铺: {shop_name}")
                except Exception:
                    continue

        if not shops:
            shops = config.shops
            if shops:
                logger.info(f"使用config中的店铺: {len(shops)}家")

        return shops
