#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
队列调度模块
按顺序执行任务
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.manager import config
from core.downloader import Downloader
from core.exporter import Exporter
from core.uploader import Uploader
from core.off_shelf import OffShelfManager
from core.processor import process_all_shops
from core.checker import check_all_shops
from utils.logger import logger


class QueueRunner:
    """队列调度器"""

    def __init__(self):
        self.exporter = Exporter()
        self.downloader = Downloader()
        self.uploader = Uploader()
        self.off_shelf = OffShelfManager()

    async def run(self, tasks: list, shops: list):
        """执行任务队列"""
        logger.info(f"队列启动: {len(tasks)}个任务")
        logger.info(f"店铺: {', '.join(shops)}")

        all_unmatched = {}

        for i, task in enumerate(tasks):
            name = task.get("name", "")
            interval = task.get("interval", 1)

            logger.info("=" * 50)
            logger.info(f"[{i + 1}/{len(tasks)}] {name}")
            logger.info("=" * 50)

            try:
                if name == "生成商品":
                    await self.exporter.export_products(shops)

                elif name == "生成价格":
                    await self.exporter.export_prices(shops)

                elif name == "下载商品":
                    await self.downloader.download_products(shops)

                elif name == "下载价格":
                    await self.downloader.download_prices(shops)

                elif name == "处理表格":
                    all_unmatched = process_all_shops(shops)

                elif name == "下架未匹配":
                    if all_unmatched:
                        await self.off_shelf.off_shelf(all_unmatched)
                    else:
                        logger.info("没有未匹配商品，跳过下架")

                elif name == "上传取消模板":
                    await self.uploader.upload_cancel_templates(shops)

                elif name == "上传调价文件":
                    await self.uploader.upload_price_files(shops)

                elif name == "检查价格":
                    check_all_shops(shops)

                else:
                    logger.warning(f"未知任务: {name}")
                    continue

                logger.success(f"[完成] {name}")

            except Exception as e:
                logger.error(f"[失败] {name}: {e}")
                break

            # 等待间隔
            if i < len(tasks) - 1:
                next_name = tasks[i + 1].get("name", "")
                logger.info(f"[等待] 等待 {interval} 秒...")
                logger.info(f"[下一步] 接下来执行: {next_name}")
                await asyncio.sleep(interval)

        logger.info("队列执行完毕")
