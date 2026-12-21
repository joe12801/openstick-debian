#!/usr/bin/env bash
# Openstick JZ01-45-V33 (MSM8916) Debian 13.8 一键刷写脚本（EDL + fastboot）
# 用法:
#   ./flash-edl.sh [镜像目录] [其他 flash.py 参数]
# 例如:
#   chmod +x flash-edl.sh && ./flash-edl.sh .            # 默认会显示步骤并询问
#   ./flash-edl.sh . -y                                  # 不询问直接刷
#   ./flash-edl.sh . --full-backup -y                    # 另外整盘备份原厂 3.87GB（推荐留档）
# 依赖: python3、fastboot（sudo apt install fastboot / brew install android-platform-tools）、
#       首次会自动克隆 bkerler/edl 并安装依赖（也可 --edl 指定已有 edl）。
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$DIR/flash.py" "$@"
