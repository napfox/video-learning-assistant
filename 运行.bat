@echo off
chcp 65001 >nul 2>&1
title 视频学习助手 V2 - 启动

echo.
echo   ╔══════════════════════════════════════╗
echo   ║   📺 视频学习助手 V2               ║
echo   ║   Study Assistant Web Edition      ║
echo   ╚══════════════════════════════════════╝
echo.
echo   正在启动服务器...

cd /d "%~dp0"

:: 检查 Python
python --version >nul 2>&1
if errorlevel 1 (
    echo   [错误] 未找到 Python，请先安装 Python 3.8+
    pause
    exit /b 1
)

:: 启动服务器（自动打开浏览器）
python server.py

pause
