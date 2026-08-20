#!/bin/bash
# 抖店自动化工具 3.0 启动脚本（带自动重启）

cd "$(dirname "$0")"

echo "========================================"
echo "  抖店自动化工具 3.0"
echo "  修改代码后会自动重启"
echo "  按 Ctrl+C 退出"
echo "========================================"

while true; do
    python3 main.py
    exit_code=$?
    
    if [ $exit_code -eq 0 ]; then
        echo "程序正常退出"
        break
    else
        echo "程序异常退出 (代码: $exit_code)"
        echo "3秒后自动重启..."
        sleep 3
    fi
done
