#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成模块
生成商品导出任务和价格模板
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from playwright.async_api import Page
from config.manager import config
from core.browser import BrowserManager, WORKSPACE_URL
from utils.logger import logger


class Exporter:
    """生成管理器"""

    def __init__(self, browser: BrowserManager = None):
        self.browser = browser or BrowserManager()

    async def export_products(self, shops: list):
        """生成商品导出任务"""
        logger.info("=" * 60)
        logger.info("批量生成商品")
        logger.info("=" * 60)
        await self._export(shops, "商品")

    async def export_prices(self, shops: list):
        """生成价格模板"""
        logger.info("=" * 60)
        logger.info("批量生成价格")
        logger.info("=" * 60)
        await self._export(shops, "价格")

    async def _export(self, shops: list, export_type: str):
        """统一生成流程"""
        if not shops:
            logger.error("无选中店铺")
            return

        logger.info(f"本次处理 {len(shops)} 家店铺")

        await self.browser.start()

        try:
            # 阶段1：并发选店
            logger.info("阶段1：并发选店")
            contexts = {}
            pages = {}
            pending = shops.copy()
            max_retries = config.get("retry.max_retries", 3)

            retry_count = 0
            while pending and retry_count < max_retries:
                tasks = []
                task_shops = []
                for shop in pending:
                    context = await self.browser.create_context()
                    task = self.browser.select_shop(context, shop, len(task_shops) + 1)
                    tasks.append(task)
                    task_shops.append(shop)

                results = await asyncio.gather(*tasks, return_exceptions=True)

                new_pending = []
                for shop, page in zip(task_shops, results):
                    if isinstance(page, Page) and page:
                        contexts[shop] = context
                        pages[shop] = page
                    else:
                        new_pending.append(shop)

                pending = new_pending
                if pending and retry_count < max_retries - 1:
                    retry_count += 1
                    logger.warning(f"{len(pending)} 家失败，3秒后重试...")
                    await asyncio.sleep(3)
                else:
                    break

            successful = [s for s in shops if s in pages]
            logger.info(f"选店成功: {len(successful)}/{len(shops)}")

            if not successful:
                return

            # 阶段2：关闭弹窗
            logger.info("阶段2：关闭弹窗")
            close_tasks = [self.browser.close_popup(page, i) for i, page in enumerate(pages.values(), 1)]
            await asyncio.gather(*close_tasks)
            await asyncio.sleep(3)

            close_tasks = [self.browser.close_popup(page, i) for i, page in enumerate(pages.values(), 1)]
            await asyncio.gather(*close_tasks)
            await asyncio.sleep(3)

            # 启动弹窗监控
            monitor_task = await self.browser.start_popup_monitor(list(pages.values()))
            logger.info("弹窗监控已启动")

            # 阶段3：执行生成
            logger.info(f"阶段3：生成{export_type}")

            if export_type == "商品":
                tasks = [self._export_product(page, i) for i, page in enumerate(pages.values(), 1)]
            else:
                tasks = [self._export_price(page, i) for i, page in enumerate(pages.values(), 1)]

            results = await asyncio.gather(*tasks, return_exceptions=True)

            failed_shops = []
            for i, success in enumerate(results, 1):
                if not success:
                    failed_shops.append((i, list(pages.values())[i - 1]))

            # 重试
            if failed_shops:
                logger.warning(f"{len(failed_shops)} 家失败，开始重试")
                still_failed = []

                for shop_index, page in failed_shops:
                    await page.reload()
                    await asyncio.sleep(8)
                    await self.browser.close_popup(page, shop_index)

                    if export_type == "商品":
                        success = await self._export_product(page, shop_index)
                    else:
                        success = await self._export_price(page, shop_index)

                    if not success:
                        still_failed.append((shop_index, page))

                if still_failed:
                    logger.error(f"最终失败: {[shops[i-1] for i, _ in still_failed]}")
                else:
                    logger.success("所有店铺重试成功！")

            monitor_task.cancel()
            logger.info("弹窗监控已停止")

            for ctx in contexts.values():
                if ctx:
                    await ctx.close()

            logger.info(f"{export_type}生成全部完成！")

        finally:
            await self.browser.close()

    async def _export_product(self, page: Page, shop_index: int) -> bool:
        """生成商品导出任务"""
        await page.bring_to_front()
        await asyncio.sleep(1)

        await self.browser.close_popup(page, shop_index)

        # 点击"售卖中"
        selling = await page.query_selector("text=售卖中")
        if selling and await selling.is_visible():
            await selling.click()
            logger.info(f"[店铺{shop_index}] 点击售卖中")
            await asyncio.sleep(3)
        else:
            logger.info(f"[店铺{shop_index}] 未找到售卖中按钮，继续执行")

        await self.browser.close_popup(page, shop_index)

        # 点击"导出查询商品"
        export_btn = await page.query_selector("button:has-text('导出查询商品')")
        if not export_btn:
            logger.error(f"[店铺{shop_index}] 未找到导出查询商品按钮")
            return False

        await export_btn.click()
        logger.info(f"[店铺{shop_index}] 点击导出查询商品")
        await asyncio.sleep(3)

        await self.browser.close_popup(page, shop_index)
        await asyncio.sleep(2)

        # 点击"导出"按钮
        buttons = await page.query_selector_all("button")
        export_success = False
        for btn in buttons:
            try:
                text = (await btn.inner_text()).strip()
                if text == "导出" and await btn.is_visible():
                    await btn.click()
                    logger.success(f"[店铺{shop_index}] 已导出")
                    export_success = True
                    break
            except Exception:
                continue

        if not export_success:
            logger.error(f"[店铺{shop_index}] 未找到导出按钮")
            return False

        await asyncio.sleep(5)
        return True

    async def _export_price(self, page: Page, shop_index: int) -> bool:
        """生成价格模板"""
        await page.bring_to_front()
        await asyncio.sleep(1)

        await self.browser.close_popup(page, shop_index)

        # 点击"更多操作"
        more_btn = await page.query_selector("button:has-text('更多操作')")
        if not more_btn:
            logger.error(f"[店铺{shop_index}] 未找到更多操作按钮")
            return False

        await more_btn.click()
        await asyncio.sleep(2)

        # 等待"Excel导入"
        excel = []
        for _ in range(20):
            excel = await page.query_selector_all("text=Excel导入")
            if excel:
                break
            await asyncio.sleep(1)

        if not excel:
            logger.error(f"[店铺{shop_index}] 等20秒后仍未找到Excel导入")
            return False

        await self.browser.close_popup(page, shop_index)
        await asyncio.sleep(1)

        excel_found = False
        if excel:
            try:
                await excel[0].click(timeout=10000)
                excel_found = True
                logger.success(f"[店铺{shop_index}] 点击Excel导入成功")
            except Exception:
                logger.warning(f"[店铺{shop_index}] 点击失败")

        if not excel_found:
            excel_elements = await page.query_selector_all(
                "[class*='dropdown'] li, [class*='menu'] li, [class*='item']"
            )
            for elem in excel_elements:
                try:
                    text = await elem.inner_text()
                    if "Excel" in text:
                        await elem.click(timeout=3000)
                        excel_found = True
                        logger.success(f"[店铺{shop_index}] 通过菜单项点击Excel导入")
                        break
                except Exception:
                    continue

        if not excel_found:
            logger.error(f"[店铺{shop_index}] 未找到Excel导入")
            return False

        await asyncio.sleep(3)
        await self.browser.close_popup(page, shop_index)

        # 选择"价格"
        title_select = await page.query_selector("[class*='select']:has-text('标题')")
        if title_select:
            await title_select.click()
            await asyncio.sleep(2)

            all_price = await page.query_selector_all("text=价格")
            if all_price:
                try:
                    await all_price[-1].click(timeout=3000)
                    logger.success(f"[店铺{shop_index}] 已选价格")
                    await asyncio.sleep(2)
                except Exception:
                    logger.error(f"[店铺{shop_index}] 选择价格失败")
                    return False
            else:
                logger.error(f"[店铺{shop_index}] 未找到价格选项")
                return False
        else:
            logger.error(f"[店铺{shop_index}] 未找到标题选择器")
            return False

        # 点击下载模版
        download = await page.query_selector("button:has-text('下载模版')")
        if download:
            await download.click()
            logger.success(f"[店铺{shop_index}] 已下载模版")
            await asyncio.sleep(3)
            return True
        else:
            logger.error(f"[店铺{shop_index}] 未找到下载按钮")
            return False

if __name__ == "__main__":
    import json
    import sys

    shops = json.loads(sys.argv[1]) if len(sys.argv) > 1 else []
    export_type = sys.argv[2] if len(sys.argv) > 2 else "商品"

    if not shops:
        from config.manager import config as cfg
        shops = cfg.shops

    async def run():
        exporter = Exporter()
        if export_type == "价格":
            await exporter.export_prices(shops)
        else:
            await exporter.export_products(shops)

    asyncio.run(run())
