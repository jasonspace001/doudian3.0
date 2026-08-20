#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
上传模块
上传调价文件和取消活动模板
"""

import asyncio
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from playwright.async_api import Page
from config.manager import config
from core.browser import BrowserManager, WORKSPACE_URL
from utils.logger import logger


class Uploader:
    """上传管理器"""

    def __init__(self, browser: BrowserManager = None):
        self.browser = browser or BrowserManager()

    async def upload_price_files(self, shops: list):
        """上传调价文件"""
        logger.info("=" * 60)
        logger.info("批量上传调价文件")
        logger.info("=" * 60)

        if not shops:
            logger.error("无选中店铺")
            return

        batch_size = config.get("concurrency.upload_price", 3)

        async with await self.browser.start() as browser:
            try:
                for batch_start in range(0, len(shops), batch_size):
                    batch_shops = shops[batch_start:batch_start + batch_size]
                    logger.info(f"批次: {len(batch_shops)}家店")

                    tasks = []
                    for i, shop in enumerate(batch_shops):
                        task = self._process_price_shop(browser, shop, batch_start + i + 1)
                        tasks.append(task)

                    results = await asyncio.gather(*tasks, return_exceptions=True)

                    for shop, success in zip(batch_shops, results):
                        if success:
                            logger.success(f"{shop}: 上传成功")
                        else:
                            logger.error(f"{shop}: 上传失败")

                logger.info("全部完成")
            finally:
                await self.browser.close()

    async def _process_price_shop(self, browser, shop_name: str, shop_index: int) -> bool:
        """处理单个店铺的调价文件上传"""
        context = await self.browser.create_context()
        page = await context.new_page()

        try:
            await page.goto(WORKSPACE_URL, wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(10)

            # 选店
            if not await self._select_shop(page, shop_name, shop_index):
                await context.close()
                return False

            # 调价文件路径
            price_file = Path(config.base_path) / shop_name / "处理结果" / "调价上传文件.xlsx"
            if not price_file.exists():
                logger.error(f"[店铺{shop_index}] 调价文件不存在: {price_file}")
                await context.close()
                return False

            success = await self._upload_price_file(page, shop_index, str(price_file))

            if not success:
                logger.warning(f"[店铺{shop_index}] 刷新重试...")
                await page.reload()
                await asyncio.sleep(10)
                success = await self._upload_price_file(page, shop_index, str(price_file))

            await context.close()
            return success

        except Exception as e:
            logger.error(f"[店铺{shop_index}] 异常: {e}")
            await context.close()
            return False

    async def _select_shop(self, page: Page, shop_name: str, shop_index: int) -> bool:
        """选店"""
        body = await page.inner_text("body")
        in_shop_main = ("商品管理" in body or "抖店工作台" in body) and "请选择店铺" not in body

        if in_shop_main:
            logger.info(f"[店铺{shop_index}] 已在店铺主界面")
            await asyncio.sleep(5)
            return True

        shop_el = await page.query_selector(f"text={shop_name}")
        if shop_el:
            await shop_el.click()
            await asyncio.sleep(8)
            return True
        return False

    async def _upload_price_file(self, page: Page, shop_index: int, price_file: str) -> bool:
        """上传调价文件"""
        await page.bring_to_front()
        await asyncio.sleep(1)
        await self.browser.close_popup(page, shop_index)

        # 1. 点击"更多操作"
        more_btn = await page.query_selector("button:has-text('更多操作')")
        if not more_btn:
            logger.error(f"[店铺{shop_index}] 未找到更多操作按钮")
            return False
        await more_btn.click()
        await asyncio.sleep(8)

        # 2. 点击"Excel导入"
        excel_import = None
        for _ in range(20):
            excel_import = await page.query_selector("text=Excel导入")
            if excel_import:
                break
            await asyncio.sleep(1)

        if not excel_import:
            logger.error(f"[店铺{shop_index}] 未找到Excel导入")
            return False

        try:
            await excel_import.click(timeout=10000)
            logger.success(f"[店铺{shop_index}] 已点击Excel导入")
            await asyncio.sleep(3)
        except Exception:
            logger.error(f"[店铺{shop_index}] Excel导入点击失败")
            return False

        await self.browser.close_popup(page, shop_index)
        await asyncio.sleep(2)

        # 3. 选择"价格"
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

        # 4. 上传文件
        upload_btn = await page.query_selector("text=上传文件")
        if not upload_btn:
            upload_btn = await page.query_selector("[class*='upload']")

        if upload_btn:
            try:
                async with page.expect_file_chooser(timeout=10000) as fc_info:
                    await upload_btn.click()
                file_chooser = await fc_info.value
                await file_chooser.set_files(price_file)
                logger.success(f"[店铺{shop_index}] 已上传文件")
                await asyncio.sleep(3)
            except Exception as e:
                logger.error(f"[店铺{shop_index}] 上传失败: {e}")
                return False
        else:
            logger.error(f"[店铺{shop_index}] 未找到上传按钮")
            return False

        # 5. 点击确定
        await asyncio.sleep(2)
        confirm_btn = await page.query_selector(
            "button:has-text('确定'), button:has-text('确认'), button:has-text('提交')"
        )
        if confirm_btn:
            await confirm_btn.click()
            logger.success(f"[店铺{shop_index}] 已确认")
            await asyncio.sleep(5)
            return True
        else:
            logger.error(f"[店铺{shop_index}] 未找到确定按钮")
            return False

    # ==================== 取消活动模板上传 ====================

    async def upload_cancel_templates(self, shops: list):
        """上传取消活动模板"""
        logger.info("=" * 60)
        logger.info("批量上传取消活动模板")
        logger.info("=" * 60)

        activities = config.activities
        if not activities:
            logger.error("无活动链接")
            return

        if not shops:
            logger.error("无选中店铺")
            return

        batch_size = config.get("concurrency.upload_cancel_template", 2)

        await self.browser.start()

        try:
            for batch_start in range(0, len(shops), batch_size):
                batch_shops = shops[batch_start:batch_start + batch_size]
                logger.info(f"批次: {len(batch_shops)}家店")

                batch_contexts = {}
                batch_pages = {}

                async def setup_shop(shop_name, shop_index):
                    ctx = await self.browser.create_context()
                    pg = await ctx.new_page()
                    await pg.goto(WORKSPACE_URL, wait_until="domcontentloaded", timeout=60000)

                    # 等页面加载
                    body = ""
                    for _ in range(20):
                        body = await pg.inner_text("body")
                        if "请选择店铺" in body or "商品管理" in body:
                            break
                        await asyncio.sleep(1)

                    # 必须选店
                    if "请选择店铺" in body:
                        shop_el = None
                        for _ in range(10):
                            shop_el = await pg.query_selector(f"text={shop_name}")
                            if shop_el and await shop_el.is_visible():
                                break
                            await asyncio.sleep(1)

                        if shop_el:
                            await shop_el.click()
                            await asyncio.sleep(3)
                            logger.success(f"[店铺{shop_index}] 已选店: {shop_name}")
                        else:
                            logger.error(f"[店铺{shop_index}] 未找到店铺: {shop_name}")
                            await ctx.close()
                            return

                    batch_contexts[shop_index] = ctx
                    batch_pages[shop_index] = pg

                tasks = [setup_shop(shop, batch_start + i + 1) for i, shop in enumerate(batch_shops)]
                await asyncio.gather(*tasks)

                # 检查选店结果
                valid_pages = {k: v for k, v in batch_pages.items() if k in batch_contexts}
                if len(valid_pages) != len(batch_shops):
                    logger.error("选店不完整，跳过本批次")
                    continue

                # 处理每个活动
                for act_idx, act in enumerate(activities):
                    logger.info(f"阶段{act_idx + 1}: {act['name']}")

                    async def process_activity(shop_index):
                        page = batch_pages[shop_index]
                        shop_name = shops[shop_index - 1]
                        template = Path(config.base_path) / shop_name / "取消活动模板.xlsx"

                        try:
                            # 打开活动页面
                            await page.goto(act["url"], wait_until="domcontentloaded", timeout=60000)

                            # 检查登录状态
                            if "login" in page.url or "passport" in page.url:
                                logger.error(f"[店铺{shop_index}] 登录失效")
                                return shop_index, False

                            # 切换已报名
                            if not await self._go_to_applied_tab(page):
                                return shop_index, False

                            # 上传模板
                            if not template.exists():
                                logger.error(f"[店铺{shop_index}] 模板不存在")
                                return shop_index, False

                            return shop_index, await self._upload_template(page, str(template))

                        except Exception as e:
                            logger.error(f"[店铺{shop_index}] 异常: {e}")
                            return shop_index, False

                    tasks = [process_activity(i) for i in range(batch_start + 1, batch_start + len(batch_shops) + 1)]
                    results = await asyncio.gather(*tasks)

                    for shop_index, success in results:
                        if success:
                            logger.success(f"[店铺{shop_index}] 活动取消成功")
                        else:
                            logger.error(f"[店铺{shop_index}] 活动取消失败")

                    if act_idx < len(activities) - 1:
                        logger.info("等待10秒进入下一阶段...")
                        await asyncio.sleep(10)

                # 关闭
                for ctx in batch_contexts.values():
                    await ctx.close()

            logger.info("全部完成")
        finally:
            await self.browser.close()

    async def _go_to_applied_tab(self, page: Page) -> bool:
        """切到'已报名'tab"""
        applied_tab = None

        # 等"已报名"tab出现
        for _ in range(20):
            applied_tab = await page.query_selector(
                "[data-log_element_key='campaign_apply_tab_manage_expose']"
            )
            if applied_tab and await applied_tab.is_visible():
                break
            applied_tab = None
            await asyncio.sleep(1)

        if not applied_tab:
            for _ in range(10):
                applied_tab = await page.query_selector("text=已报名")
                if applied_tab and await applied_tab.is_visible():
                    break
                applied_tab = None
                await asyncio.sleep(1)

        if not applied_tab:
            logger.error("未找到'已报名'tab")
            return False

        # 点击
        try:
            await applied_tab.scroll_into_view_if_needed()
        except Exception:
            pass

        try:
            await applied_tab.click(timeout=5000)
        except Exception:
            try:
                await applied_tab.evaluate("el => el.click()")
            except Exception:
                pass

        await asyncio.sleep(1)

        # 验证
        body = await page.inner_text("body")
        if "Excel批量操作" in body or "取消报名" in body:
            logger.info("已切到'已报名'tab")
            return True

        logger.error("切换'已报名'tab失败")
        return False

    async def _upload_template(self, page: Page, template_file: str) -> bool:
        """上传取消活动模板"""
        # 等"Excel批量操作"出现
        excel_batch = None
        for _ in range(10):
            excel_batch = await page.query_selector("text=Excel批量操作")
            if excel_batch and await excel_batch.is_visible():
                break
            await asyncio.sleep(1)

        if not excel_batch:
            logger.error("未找到'Excel批量操作'")
            return False

        await excel_batch.click()
        logger.info("已点击'Excel批量操作'")

        # 滚动到底部
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

        # 等"Excel取消报名"出现
        excel_cancel = None
        for _ in range(10):
            excel_cancel = await page.query_selector("text=Excel取消报名")
            if excel_cancel and await excel_cancel.is_visible():
                break
            await asyncio.sleep(1)

        if not excel_cancel:
            logger.error("未找到'Excel取消报名'")
            return False

        try:
            await excel_cancel.click(timeout=5000)
        except Exception:
            await excel_cancel.evaluate("el => el.click()")

        logger.info("已点击'Excel取消报名'")

        # 等"上传文件"出现
        upload_btn = None
        for _ in range(10):
            upload_btn = await page.query_selector("text=上传文件")
            if upload_btn and await upload_btn.is_visible():
                break
            await asyncio.sleep(1)

        if not upload_btn:
            logger.error("未找到'上传文件'")
            return False

        try:
            async with page.expect_file_chooser(timeout=10000) as fc_info:
                await upload_btn.click()
            file_chooser = await fc_info.value
            await file_chooser.set_files(template_file)
            logger.info("已自动选择文件")
        except Exception as e:
            logger.error(f"文件选择失败: {e}")
            return False

        # 等1秒让文件上传
        await asyncio.sleep(1)

        # 点击"选择取消原因"标签
        try:
            await page.click("label[for='cancel_reason']")
            await asyncio.sleep(1)
            logger.info("已点击取消原因标签")
        except Exception:
            pass

        # 点击空的下拉框
        try:
            await page.click("[class*='auxo-select-single']:has([class*='selection-placeholder']:empty)")
            logger.info("已点击空下拉框")
        except Exception:
            pass

        # 直接选第一个选项
        await asyncio.sleep(0.5)

        # 等1秒让下拉选项展开
        await asyncio.sleep(1)

        # 直接选第一个选项
        options = await page.query_selector_all('[class*="auxo-select-item-option"]:visible')
        if options:
            await options[0].click()
            logger.info("已选择第一个选项")
        else:
            logger.error("未找到取消原因选项")
            return False

        # 等提交按钮出现并点击
        submit_btn = None
        for _ in range(5):
            for text in ["确定", "确认", "提交"]:
                submit_btn = await page.query_selector(f"button:has-text('{text}')")
                if submit_btn and await submit_btn.is_visible():
                    break
            if submit_btn:
                break
            await asyncio.sleep(1)

        if not submit_btn:
            logger.error("未找到提交按钮")
            return False

        await submit_btn.click()
        logger.info("已提交")
        await asyncio.sleep(1)
        return True

if __name__ == "__main__":
    import json
    import sys

    shops = json.loads(sys.argv[1]) if len(sys.argv) > 1 else []
    upload_type = sys.argv[2] if len(sys.argv) > 2 else "调价"

    if not shops:
        from config.manager import config as cfg
        shops = cfg.shops

    async def run():
        uploader = Uploader()
        if upload_type == "取消":
            await uploader.upload_cancel_templates(shops)
        else:
            await uploader.upload_price_files(shops)

    asyncio.run(run())
