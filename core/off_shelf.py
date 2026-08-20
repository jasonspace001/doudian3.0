#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
下架模块
批量下架未匹配的商品
"""

import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from playwright.async_api import Page
from config.manager import config
from core.browser import BrowserManager
from utils.logger import logger, NotificationManager


OFF_SHELF_URL = "https://fxg.jinritemai.com/ffa/g/list?btm_ppre=a0.b0.c0.d0&btm_pre=a2427.b76571.c902327.d871297&btm_show_id=2d1641ad-6ffd-42ec-ba04-62132e773e09"


class OffShelfManager:
    """下架管理器"""

    def __init__(self, browser: BrowserManager = None):
        self.browser = browser or BrowserManager()
        self.notifier = NotificationManager(config.bark_enabled, config.bark_url)
        self.test_mode = False

    def set_test_mode(self, enabled: bool):
        """设置测试模式"""
        self.test_mode = enabled

    async def off_shelf(self, shops_data: dict):
        """批量下架"""
        if not shops_data:
            logger.error("缺少店铺数据")
            return

        logger.info(f"开始下架商品，共 {len(shops_data)} 家店铺")
        if self.test_mode:
            logger.warning("测试模式：不会实际下架")

        await self.browser.start()

        try:
            # 阶段1：并发选店
            logger.info("阶段1：并发选店")
            contexts = {}
            pages = {}

            tasks = []
            task_shops = []
            for i, (shop_name, ids) in enumerate(shops_data.items(), 1):
                context = await self.browser.create_context()
                task = self.browser.select_shop(context, shop_name, i)
                tasks.append(task)
                task_shops.append(shop_name)

            results = await asyncio.gather(*tasks, return_exceptions=True)

            for shop_name, page in zip(task_shops, results):
                if isinstance(page, Page) and page:
                    contexts[shop_name] = contexts.get(shop_name)
                    pages[shop_name] = page

            logger.info(f"选店成功: {len(pages)}/{len(shops_data)}")

            # 阶段2：下架
            logger.info("阶段2：下架")
            tasks = []
            for i, (shop_name, page) in enumerate(pages.items(), 1):
                ids = shops_data[shop_name]
                task = self._off_shelf_shop(page, shop_name, ids, i)
                tasks.append(task)

            results = await asyncio.gather(*tasks, return_exceptions=True)

            success_count = sum(1 for r in results if r is True)
            logger.info("=" * 60)
            logger.info(f"下架完成！成功: {success_count}/{len(results)}")
            logger.info("=" * 60)

            self.notifier.send("下架完成", f"成功: {success_count}/{len(results)}")

            for ctx in contexts.values():
                if ctx:
                    await ctx.close()

        finally:
            await self.browser.close()

    async def _set_page_size(self, page: Page, size: int = 100) -> bool:
        """设置每页条数"""
        try:
            page_size_btn = await page.query_selector("text=20 条/页")
            if page_size_btn:
                await page_size_btn.click()
                await asyncio.sleep(1)
                option = await page.query_selector(f"text={size} 条/页")
                if option:
                    await option.click()
                    await asyncio.sleep(2)
                    return True
        except Exception:
            pass
        return False

    async def _off_shelf_shop(self, page: Page, shop_name: str, product_ids: list, shop_index: int) -> bool:
        """下架单个店铺的商品"""
        try:
            logger.info(f"[店铺{shop_index}] 开始下架: {shop_name}")

            await self._set_page_size(page, 100)

            search_input = await page.query_selector("input[placeholder*='商品ID']")
            if not search_input:
                logger.error(f"[店铺{shop_index}] 未找到搜索框")
                return False

            ids_str = ",".join(product_ids)
            await search_input.fill(ids_str)
            await search_input.press("Enter")
            await asyncio.sleep(5)
            logger.info(f"[店铺{shop_index}] 已搜索 {len(product_ids)} 个商品")

            page_num = 1
            while True:
                logger.info(f"[店铺{shop_index}] 处理第 {page_num} 页...")

                await self.browser.close_popup(page, shop_index)

                body = await page.inner_text("body")
                if "暂无数据" in body:
                    break

                checkboxes = await page.query_selector_all("input[type='checkbox']")
                clicked = False
                for cb in checkboxes:
                    try:
                        await cb.click()
                        clicked = True
                        await asyncio.sleep(2)
                        break
                    except Exception:
                        continue

                if not clicked:
                    break

                off_btn = await page.query_selector("button:has-text('批量下架')")
                if not off_btn:
                    break

                if self.test_mode:
                    logger.warning(f"[店铺{shop_index}] 测试模式：不实际下架")
                    return True

                await off_btn.click()
                await asyncio.sleep(3)

                confirm_btn = await page.query_selector("button:has-text('仍要下架')")
                if confirm_btn:
                    await confirm_btn.click()
                    await asyncio.sleep(3)

                body = await page.inner_text("body")
                if "下架失败" in body or "暂不可下架" in body:
                    if "奖品已绑定" in body:
                        logger.warning(f"[店铺{shop_index}] 奖品已绑定，跳过")
                    know_btn = await page.query_selector("button:has-text('我知道了')")
                    if know_btn:
                        await know_btn.click()
                        await asyncio.sleep(2)

                await self.browser.close_popup(page, shop_index)

                next_btn = await page.query_selector("[class*='next']:not([class*='disabled'])")
                if next_btn:
                    await next_btn.click()
                    await asyncio.sleep(3)
                    page_num += 1
                else:
                    break

            # 二次检查
            logger.info(f"[店铺{shop_index}] 二次检查...")
            await search_input.fill(ids_str)
            await search_input.press("Enter")
            await asyncio.sleep(3)

            body = await page.inner_text("body")
            match = re.search(r"共\s*(\d+)\s*件商品", body)
            if match:
                remaining = int(match.group(1))
                if remaining > 0:
                    if "奖品商品" in body or ("奖品" in body and "￥0.00" in body):
                        logger.info(f"[店铺{shop_index}] 剩余 {remaining} 件为奖品，正常")
                    else:
                        logger.warning(f"[店铺{shop_index}] 有 {remaining} 件非奖品未下架！")
                else:
                    logger.success(f"[店铺{shop_index}] 全部下架完成")

            return True

        except Exception as e:
            logger.error(f"[店铺{shop_index}] 下架失败: {e}")
            return False

if __name__ == "__main__":
    import json
    import sys

    shops_data = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}

    async def run():
        off_shelf = OffShelfManager()
        await off_shelf.off_shelf(shops_data)

    asyncio.run(run())
