#!/usr/bin/env bash
# Openstick UFI003 (MSM8916) Debian 13.8 一键刷写脚本（EDL / 9008 模式）
# 依赖: git clone https://github.com/bkerler/edl && pip install -r edl/requirements.txt
# 用法:
#   ./flash-edl.sh [镜像目录]            # 默认当前目录，需含 aboot.mbn boot.bin rootfs.bin
# 环境变量:
#   EDL       edl 可执行文件路径（默认 edl，可设为 "python /path/to/edl/edl.py"）
#   LOADER    firehose loader 路径（默认 bkerler/edl 内置的 cyanogen loader）
set -euo pipefail

DIR="${1:-.}"
EDL="${EDL:-edl}"
LOADER="${LOADER:-Loaders/cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin}"

for f in aboot.mbn boot.bin rootfs.bin; do
  [ -f "$DIR/$f" ] || { echo "缺少文件: $DIR/$f"; exit 1; }
done

echo "==> 1/5 读取分区表（请确认设备已进入 9008 模式）"
$EDL printgpt --loader="$LOADER" | tee gpt_before.txt

echo "==> 2/5 写入 aboot (lk2nd)"
$EDL w aboot "$DIR/aboot.mbn" --loader="$LOADER"

echo "==> 3/5 写入 boot"
$EDL w boot "$DIR/boot.bin" --loader="$LOADER"

echo "==> 4/5 写入 rootfs（约 380MB，耗时几分钟）"
$EDL w rootfs "$DIR/rootfs.bin" --loader="$LOADER"

echo "==> 5/5 重启"
$EDL reset --loader="$LOADER"
echo "完成！等待约 1 分钟，USB 网卡出现后: ssh user@192.168.5.1  (密码 1)"
