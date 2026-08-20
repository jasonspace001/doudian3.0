#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
下载模块
下载商品列表和价格模板
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from playwright.async_api import Page
from config.manager import config
from core.browser import BrowserManager, WORKSPACE_URL
from utils.logger import logger


RECORD_URL = "https://fxg.jinritemai.com/ffa/g/batch-edit-record"


class Downloader:
    """下载管理器"""

    def __init__(self, browser: BrowserManager = None):
        self.browser = browser or BrowserManager()

    async def download_products(self, shops: list):
        """下载所有店铺的商品列表"""
        logger.info("=" * 60)
        logger.info("批量下载商品")
        logger.info("=" * 60)
        await self._download(shops, "商品")

    async def download_prices(self, shops: list):
        """下载所有店铺的价格模板"""
        logger.info("=" * 60)
        logger.info("批量下载价格模板")
        logger.info("=" * 60)
        await self._download(shops, "价格")

    async def _download(self, shops: list, file_type: str):
        """统一下载流程"""
        if not shops:
            logger.error("无选中店铺")
            return

        logger.info(f"本次处理 {len(shops)} 家店铺")

        async with await self.browser.start() as browser:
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
                        context = await self.browser.create_context(accept_downloads=True)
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

                # 阶段2：跳转批量记录页
                logger.info("阶段2：跳转批量记录页面")
                pending_goto = successful.copy()
                retry_count = 0

                while pending_goto and retry_count < max_retries:
                    tasks = []
                    for shop in pending_goto:
                        task = self._goto_record(pages[shop])
                        tasks.append(task)

                    results = await asyncio.gather(*tasks, return_exceptions=True)

                    new_pending = []
                    for shop, success in zip(pending_goto, results):
                        if not success:
                            new_pending.append(shop)

                    pending_goto = new_pending
                    if pending_goto and retry_count < max_retries - 1:
                        retry_count += 1
                        await asyncio.sleep(3)
                    else:
                        break

                goto_success = [s for s in successful if s not in pending_goto]
                logger.info(f"跳转成功: {len(goto_success)}/{len(successful)}")

                # 阶段3：下载
                logger.info(f"阶段3：下载{file_type}")
                download_success = {}

                for shop in goto_success:
                    success = await self._try_download(pages[shop], shop, file_type)
                    if success:
                        download_success[shop] = True

                # 最终结果
                logger.info("=" * 60)
                logger.info("最终结果")
                logger.info("=" * 60)
                success_count = 0
                for shop in shops:
                    if shop in download_success:
                        success_count += 1
                        logger.success(f"  {shop}")
                    else:
                        logger.error(f"  {shop}")

                logger.info(f"成功: {success_count}/{len(shops)}")

                # 关闭上下文
                for ctx in contexts.values():
                    await ctx.close()

            finally:
                await self.browser.close()

    async def _goto_record(self, page: Page) -> bool:
        """跳转批量记录页面"""
        try:
            await page.goto(RECORD_URL, wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(5)
            return True
        except Exception as e:
            logger.error(f"跳转失败: {e}")
            return False

    async def _try_download(self, page: Page, shop_name: str, file_type: str) -> bool:
        """下载文件"""
        try:
            rows = await page.query_selector_all(
                "tr, [class*='row'], [class*='item'], [class*='record']"
            )

            target_btn = None
            for row in rows:
                try:
                    row_text = await row.inner_text()

                    if file_type == "商品":
                        # 匹配"商品导出"，排除"商品价格模版导出"
                        if "商品导出" in row_text and "商品价格模版导出" not in row_text and "商品价格模板导出" not in row_text:
                            download_btn = await row.query_selector(
                                "button:has-text('下载'), a:has-text('下载')"
                            )
                            if download_btn:
                                target_btn = download_btn
                                break
                    else:
                        # 匹配"商品价格模版导出"，排除"商品导出"
                        if ("商品价格模版导出" in row_text or "商品价格模板导出" in row_text) and "商品导出" not in row_text.replace("商品价格模版导出", "").replace("商品价格模板导出", ""):
                            download_btn = await row.query_selector(
                                "button:has-text('下载'), a:has-text('下载')"
                            )
                            if download_btn:
                                target_btn = download_btn
                                break
                except Exception:
                    continue

            if not target_btn:
                logger.error(f"{shop_name}: 未找到下载记录")
                return False

            async with page.expect_download(timeout=30000) as download_info:
                await target_btn.click()

            download = await download_info.value
            shop_path = Path(config.base_path) / shop_name
            shop_path.mkdir(parents=True, exist_ok=True)
            target_path = shop_path / f"{file_type}.xlsx"
            await download.save_as(str(target_path))

            logger.success(f"{shop_name}: 已下载 {file_type}.xlsx")
            return True

        except Exception as e:
            logger.error(f"{shop_name}: 下载失败: {e}")
            return False

if __name__ == "__main__":
    import json
    import sys

    shops = json.loads(sys.argv[1]) if len(sys.argv) > 1 else []
    download_type = sys.argv[2] if len(sys.argv) > 2 else "商品"

    if not shops:
        from config.manager import config as cfg
        shops = cfg.shops

    async def run():
        downloader = Downloader()
        if download_type == "价格":
            await downloader.download_prices(shops)
        else:
            await downloader.download_products(shops)

    asyncio.run(run())
