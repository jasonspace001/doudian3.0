#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
价格检查模块
对比商品实际价格与折单指导价
"""

import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.manager import config
from utils.logger import logger


def extract_huohao_from_spec(spec_text):
    """从商品规格中提取货号"""
    if not spec_text or pd.isna(spec_text):
        return None

    spec_str = str(spec_text)
    patterns = [
        r"颜色分类[:：]([^，,}]+)",
        r"颜色[:：]([^，,}]+)",
    ]

    for pattern in patterns:
        matches = re.findall(pattern, spec_str)
        for match in matches:
            clean = match.strip()
            if re.search(r"[A-Za-z]", clean) and re.search(r"[0-9]", clean):
                return clean

    return None


def check_shop(shop_name: str):
    """检查单个店铺的价格"""
    logger.info(f"开始检查: {shop_name}")

    shop_path = Path(config.base_path) / shop_name
    product_file = shop_path / "商品.xlsx"
    output_dir = shop_path / "处理结果"
    order_file = Path(config.order_file)

    if not product_file.exists():
        logger.error(f"商品文件不存在")
        return [], []

    if not order_file.exists():
        logger.error(f"折单文件不存在")
        return [], []

    output_dir.mkdir(exist_ok=True)

    df_product = pd.read_excel(product_file)
    df_order = pd.read_excel(order_file)

    df_product["货号"] = df_product["货号"].fillna("").astype(str).str.strip().str.upper()
    df_order["货号"] = df_order["货号"].fillna("").astype(str).str.strip().str.upper()

    order_dict = dict(zip(df_order["货号"], df_order["总部指导价"]))

    mismatches = []
    unmatched = []
    matched = 0

    for idx, row in df_product.iterrows():
        huohao = row["货号"]
        actual_price = row["商品价格"]

        if huohao in order_dict:
            target_price = order_dict[huohao]
        else:
            extracted = extract_huohao_from_spec(row.get("商品规格", ""))
            if extracted and extracted.upper() in order_dict:
                huohao = extracted.upper()
                target_price = order_dict[huohao]
            else:
                unmatched.append(
                    {
                        "商品ID": row["商品ID"],
                        "货号": row["货号"],
                        "商品名称": row["商品名称"],
                    }
                )
                continue

        matched += 1

        try:
            actual = float(actual_price)
            target = float(target_price)
            if abs(actual - target) > 0.01:
                mismatches.append(
                    {
                        "商品ID": row["商品ID"],
                        "货号": huohao,
                        "商品名称": row["商品名称"],
                        "实际价格": actual,
                        "折单价": target,
                        "差价": actual - target,
                    }
                )
        except Exception:
            continue

    logger.info(f"  匹配: {matched}个")
    logger.info(f"  价格不一致: {len(mismatches)}个")
    logger.info(f"  未匹配: {len(unmatched)}个")

    for m in mismatches:
        logger.warning(
            f"    [不一致] {m['货号']} 实际:{m['实际价格']} 折单:{m['折单价']} 差价:{m['差价']}"
        )

    for u in unmatched:
        logger.warning(f"    [未匹配] {u['货号']} {u['商品名称'][:30]}")

    return mismatches, unmatched


def check_all_shops(shops: list = None):
    """检查所有店铺"""
    if shops is None:
        shops = config.shops

    all_mismatches = {}
    all_unmatched = {}

    for shop in shops:
        mismatches, unmatched = check_shop(shop)
        if mismatches:
            all_mismatches[shop] = mismatches
        if unmatched:
            all_unmatched[shop] = unmatched

    logger.info("=" * 50)
    logger.info("检查完成")
    logger.info("=" * 50)

    total_mismatch = sum(len(v) for v in all_mismatches.values())
    total_unmatched = sum(len(v) for v in all_unmatched.values())
    logger.info(f"总计: {total_mismatch}个不一致, {total_unmatched}个未匹配")

    # 保存结果
    for shop in shops:
        output_dir = Path(config.base_path) / shop / "处理结果"
        result_file = output_dir / "价格检查.xlsx"

        mismatches = all_mismatches.get(shop, [])
        unmatched = all_unmatched.get(shop, [])

        if mismatches or unmatched:
            with pd.ExcelWriter(result_file) as writer:
                if mismatches:
                    pd.DataFrame(mismatches).to_excel(
                        writer, sheet_name="价格不一致", index=False
                    )
                if unmatched:
                    pd.DataFrame(unmatched).to_excel(
                        writer, sheet_name="未匹配", index=False
                    )
            logger.success(f"  {shop}: 已保存价格检查.xlsx")
        else:
            logger.success(f"  {shop}: 全部一致")

    return all_mismatches, all_unmatched

if __name__ == "__main__":
    import json
    import sys

    shops = []
    selected = sys.argv[1] if len(sys.argv) > 1 else ""
    if selected:
        try:
            shops = json.loads(selected)
        except Exception:
            pass

    if not shops:
        shops = config.shops

    mismatches, unmatched = check_all_shops(shops)
    result = {"mismatches": {k: len(v) for k, v in mismatches.items()},
              "unmatched": {k: len(v) for k, v in unmatched.items()}}
    print("RESULT:" + json.dumps(result, ensure_ascii=False))
