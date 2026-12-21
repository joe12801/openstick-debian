@echo off
chcp 65001 >nul
rem Openstick UFI003 (MSM8916) Debian 13.8 Windows 一键刷写入口
rem 用法: 双击本文件，或在命令行执行: flash-edl.bat [镜像目录] [--yes]
rem 需要: Python 3.10+ 与 git（首次会自动克隆 bkerler/edl 并安装依赖）
python "%~dp0flash.py" %*
if "%~1"=="" pause
