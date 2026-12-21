@echo off
chcp 65001 >nul
rem Openstick JZ01-45-V33 (MSM8916) Debian 13.8 Windows 一键刷写入口
rem 用法: 双击本文件，或在命令行执行: flash-edl.bat [镜像目录] [--yes] [--full-backup]
rem 需要: Python 3.10+ 与 git（首次会自动克隆 bkerler/edl 并安装依赖）
rem 注意: 本机需为 9008(EDL) 模式；刷 GPT 会全盘擦除，脚本会先自动备份原机关键分区
python "%~dp0flash.py" %*
if "%~1"=="" pause
