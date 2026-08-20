#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
表格处理模块
匹配货号、计算差价、生成上传文件
"""

import re
import sys
import warnings
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import PatternFill

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.manager import config
from utils.logger import logger

warnings.filterwarnings("ignore")


def extract_huohao_from_spec(spec_text):
    """从商品规格中精准提取货号"""
    if not spec_text or pd.isna(spec_text):
        return None

    spec_str = str(spec_text)

    pattern = r":([A-Za-z0-9\-]+)[，,}]"
    matches = re.findall(pattern, spec_str)

    for match in matches:
        clean = match.replace("-", "")
        clean = re.sub(r"[^A-Za-z0-9]", "", clean)
        if clean:
            return clean

    pattern2 = r":([A-Za-z0-9\-]+)"
    matches2 = re.findall(pattern2, spec_str)
    for match in matches2:
        clean = match.replace("-", "")
        clean = re.sub(r"[^A-Za-z0-9]", "", clean)
        if clean:
            return clean

    return None


def process_shop(shop_name: str):
    """处理单个店铺的表格"""
    logger.info("=" * 50)
    logger.info(f"开始处理：{shop_name}")
    logger.info("=" * 50)

    shop_path = Path(config.base_path) / shop_name

    price_file = shop_path / "价格.xlsx"
    product_file = shop_path / "商品.xlsx"
    output_dir = shop_path / "处理结果"
    output_file_1 = output_dir / "价格_处理后.xlsx"
    output_file_2 = output_dir / "调价上传文件.xlsx"
    template_file = shop_path / "取消活动模板.xlsx"
    order_file = Path(config.order_file)

    # 检查文件
    if not price_file.exists():
        logger.error(f"价格文件不存在：{price_file}")
        return None, None
    if not product_file.exists():
        logger.error(f"商品文件不存在：{product_file}")
        return None, None
    if not order_file.exists():
        logger.error(f"折单文件不存在：{order_file}")
        return None, None

    output_dir.mkdir(exist_ok=True)

    # 清空模板
    if template_file.exists():
        template_wb = load_workbook(template_file)
        template_ws = template_wb.active
        if template_ws.max_row >= 2:
            template_ws.delete_rows(2, template_ws.max_row - 1)
        template_wb.save(template_file)

    # 读取数据
    df_product = pd.read_excel(product_file)
    df_order = pd.read_excel(order_file)

    df_product["商品ID"] = df_product["商品ID"].fillna("").astype(str).str.strip()
    df_product["货号"] = df_product["货号"].fillna("").astype(str).str.strip()
    df_order["货号"] = df_order["货号"].fillna("").astype(str).str.strip()

    df_product["货号"] = df_product["货号"].str.upper()
    df_order["货号"] = df_order["货号"].str.upper()

    product_dict = dict(zip(df_product["商品ID"], df_product["货号"]))
    order_dict = dict(zip(df_order["货号"], df_order["总部指导价"]))

    # 加载价格表
    wb = load_workbook(price_file)
    ws = wb.active

    # 写入标题
    ws.cell(2, 7).value = "货号"
    ws.cell(2, 8).value = "总部指导价"
    ws.cell(2, 9).value = "差价"

    # 找列
    product_id_col = None
    price_col = None
    spec_col = None

    for col in range(1, ws.max_column + 1):
        val = str(ws.cell(2, col).value or "")
        if "商品id" in val and "必填" in val:
            product_id_col = col
        elif "价格" in val and "必填" in val:
            price_col = col
        elif "商品规格" in val:
            spec_col = col

    pink_fill = PatternFill(start_color="FFE4E1", end_color="FFE4E1", fill_type="solid")

    # 收集未匹配ID
    unmatched_ids = []
    match_count = 0
    spec_extract_count = 0
    row_count = 0

    for row in range(3, ws.max_row + 1):
        raw_id = ws.cell(row, product_id_col).value
        if raw_id is None:
            continue

        product_id = str(raw_id).strip()
        row_count += 1
        is_matched = False

        if product_id in product_dict:
            huohao = product_dict[product_id]

            if huohao in order_dict:
                is_matched = True
            else:
                if spec_col is not None:
                    spec_text = ws.cell(row, spec_col).value
                    extracted = extract_huohao_from_spec(spec_text)
                    if extracted and extracted in order_dict:
                        is_matched = True

        if not is_matched:
            unmatched_ids.append(product_id)

    unique_unmatched = list(set(unmatched_ids))

    # 匹配并写入
    valid_rows = []
    deleted_zero_count = 0
    match_count = 0
    spec_extract_count = 0

    for row in range(3, ws.max_row + 1):
        raw_id = ws.cell(row, product_id_col).value
        if raw_id is None:
            ws.cell(row, 7).value = "未匹配到"
            ws.cell(row, 8).value = "未匹配到"
            ws.cell(row, 9).value = "未匹配到"
            continue

        product_id = str(raw_id).strip()

        if product_id not in product_dict:
            ws.cell(row, 7).value = "未匹配到"
            ws.cell(row, 8).value = "未匹配到"
            ws.cell(row, 9).value = "未匹配到"
            continue

        huohao = product_dict[product_id]
        matched_huohao = None
        guide_price = None
        is_spec_extract = False

        if huohao in order_dict:
            matched_huohao = huohao
            guide_price = order_dict[huohao]

        if matched_huohao is None and spec_col is not None:
            spec_text = ws.cell(row, spec_col).value
            extracted = extract_huohao_from_spec(spec_text)
            if extracted and extracted in order_dict:
                matched_huohao = extracted
                guide_price = order_dict[extracted]
                spec_extract_count += 1
                is_spec_extract = True

        if matched_huohao is not None:
            ws.cell(row, 7).value = matched_huohao
            ws.cell(row, 8).value = guide_price

            price_value = ws.cell(row, price_col).value
            if isinstance(price_value, str):
                try:
                    price_value = float(price_value.replace(",", "").replace("¥", "").strip())
                except Exception:
                    price_value = None

            if price_value is not None and not pd.isna(price_value):
                try:
                    ws.cell(row, 9).value = float(price_value) - float(guide_price)
                    match_count += 1
                except Exception:
                    ws.cell(row, 9).value = "未匹配到"
            else:
                ws.cell(row, 9).value = "未匹配到"

            if is_spec_extract:
                for col in range(1, ws.max_column + 1):
                    ws.cell(row, col).fill = pink_fill
        else:
            ws.cell(row, 7).value = huohao
            ws.cell(row, 8).value = "未匹配到"
            ws.cell(row, 9).value = "未匹配到"

    wb.save(output_file_1)

    # 生成调价上传文件
    for row in range(3, ws.max_row + 1):
        diff_value = ws.cell(row, 9).value
        huohao = ws.cell(row, 7).value
        guide = ws.cell(row, 8).value

        is_matched = (huohao is not None and huohao != "未匹配到") and (
            guide is not None and guide != "未匹配到"
        )

        if is_matched and diff_value is not None and diff_value != "未匹配到":
            try:
                if float(diff_value) != 0:
                    valid_rows.append(row)
                else:
                    deleted_zero_count += 1
            except Exception:
                pass

    new_wb = load_workbook(price_file)
    new_ws = new_wb.active

    new_ws.cell(2, 7).value = "货号"
    new_ws.cell(2, 8).value = "总部指导价"
    new_ws.cell(2, 9).value = "差价"

    if new_ws.max_row >= 3:
        new_ws.delete_rows(3, new_ws.max_row - 2)

    for idx, source_row in enumerate(valid_rows, start=3):
        for col in range(1, ws.max_column + 1):
            new_ws.cell(idx, col).value = ws.cell(source_row, col).value

        guide_value = ws.cell(source_row, 8).value
        if guide_value is not None and guide_value != "未匹配到":
            new_ws.cell(idx, price_col).value = guide_value

    new_ws.delete_cols(9)
    new_ws.delete_cols(8)
    new_ws.delete_cols(7)

    for idx, source_row in enumerate(valid_rows, start=3):
        original_fill = ws.cell(source_row, 1).fill
        if original_fill and isinstance(original_fill, PatternFill):
            if hasattr(original_fill, "start_color") and original_fill.start_color:
                color_str = str(original_fill.start_color)
                if "FFE4E1" in color_str or "ffe4e1" in color_str:
                    for col in range(1, new_ws.max_column + 1):
                        new_ws.cell(idx, col).fill = pink_fill

    new_wb.save(output_file_2)

    # 写入取消活动模板
    df_upload = pd.read_excel(output_file_2, header=1)
    product_ids = df_upload["商品id(必填)"].astype(str).str.strip().tolist()
    unique_product_ids = list(set(product_ids))

    if template_file.exists():
        template_wb = load_workbook(template_file)
        template_ws = template_wb.active

        for idx, pid in enumerate(unique_product_ids, start=2):
            template_ws.cell(idx, 1).value = pid

        template_wb.save(template_file)

    # 输出统计
    logger.info(f"【{shop_name} 处理完成】")
    logger.info(f"  完全匹配行数：{match_count}")
    logger.info(f"  规格提取匹配：{spec_extract_count} 行（浅粉色）")
    logger.info(f"  差价=0被过滤：{deleted_zero_count} 行")
    logger.info(f"  最终保留行数：{len(valid_rows)} 行")
    logger.info(f"  模板写入商品ID：{len(unique_product_ids)} 个")
    if unique_unmatched:
        logger.warning(f"  未匹配ID（去重后 {len(unique_unmatched)} 个）：{','.join(unique_unmatched)}")

    return unique_unmatched, unique_product_ids


def process_all_shops(shops: list = None):
    """批量处理所有店铺"""
    if shops is None:
        shops = config.shops

    all_unmatched = {}

    logger.info("=" * 60)
    logger.info(f"批量处理启动，共 {len(shops)} 家店铺")
    logger.info("=" * 60)

    for shop in shops:
        unmatched, _ = process_shop(shop)
        if unmatched:
            all_unmatched[shop] = unmatched

    logger.info("=" * 60)
    logger.info("全部店铺处理完成！")
    logger.info("=" * 60)

    return all_unmatched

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

    result = process_all_shops(shops)
    print("RESULT:" + json.dumps(result, ensure_ascii=False))
