#!/usr/bin/env bash
# Openstick UFI003 (MSM8916) Debian 13.8 一键刷写脚本（EDL / 9008 模式）
# 依赖: git clone https://github.com/bkerler/edl && pip install -r edl/requirements.txt
# 用法:
#   ./flash-edl.sh [镜像目录]     # 默认当前目录
#   镜像目录需含 aboot.mbn，以及 rootfs.img/boot.img（raw .img）或 rootfs.bin/boot.bin（Android sparse .bin），二者皆可
# 环境变量:
#   EDL     edl 命令（默认 edl，可设为 "python /path/to/edl/edl.py"）
#   LOADER  firehose loader（默认 bkerler/edl 内置 cyanogen loader）
set -euo pipefail

DIR="${1:-.}"
EDL="${EDL:-edl}"
LOADER="${LOADER:-Loaders/cyanogen/007050e100000000_4e3eefa63a67eb7a_fhprg_peek.bin}"

# 优先使用 raw .img，其次 Android sparse .bin；遇到 .gz 自动解压
pick() {
  local base="$1" ext out
  for ext in img bin img.gz bin.gz; do
    if [ -f "$DIR/$base.$ext" ]; then
      case "$ext" in
        *.gz)
          out="$DIR/$base.${ext%.gz}"
          echo "==> 解压 $base.$ext" >&2
          gunzip -c "$DIR/$base.$ext" > "$out"
          echo "$out"
          ;;
        *)
          echo "$DIR/$base.$ext"
          ;;
      esac
      return 0
    fi
  done
  echo "缺少文件: $DIR/$base.img 或 $DIR/$base.bin" >&2
  return 1
}

[ -f "$DIR/aboot.mbn" ] || { echo "缺少文件: $DIR/aboot.mbn"; exit 1; }
BOOT="$(pick boot)"
ROOTFS="$(pick rootfs)"

echo "==> 1/5 读取分区表（请确认设备已进入 9008 模式）"
$EDL printgpt --loader="$LOADER" | tee gpt_before.txt

echo "==> 2/5 写入 aboot (lk2nd)"
$EDL w aboot "$DIR/aboot.mbn" --loader="$LOADER"

echo "==> 3/5 写入 boot ($(basename "$BOOT"))"
$EDL w boot "$BOOT" --loader="$LOADER"

echo "==> 4/5 写入 rootfs ($(basename "$ROOTFS")，约 400MB~1.5GB，耗时几分钟)"
$EDL w rootfs "$ROOTFS" --loader="$LOADER"

echo "==> 5/5 重启"
$EDL reset --loader="$LOADER"
echo "完成！等待约 1 分钟，USB 网卡出现后: ssh user@192.168.5.1  (密码 1)"
