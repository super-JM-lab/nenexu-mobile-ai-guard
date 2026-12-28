@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "QG_VER=0.0.0"
if exist "VERSION" set /p QG_VER=<VERSION
title NENEXU 200G 流量管家 v%QG_VER% 一键安装与升级向导
echo ======================================================================
echo   NENEXU 电脑 200GiB 静态住宅防烧穿 + 美区智能推荐容灾池 一键安装 (v%QG_VER%)
echo   - 无需敲命令行，自动适配单份/双份 Clash Verge 订阅（兼容无 VeloCore 环境）
echo   - 自动配置 :7898 防漏专窗 + 精准去重流量归因 + 美区防送中智能容灾池
echo ======================================================================
echo.
if exist ".git" (
    where git >nul 2>nul
    if %errorlevel%==0 (
        echo [同步] 正在从 GitHub 自动拉取最新安全规则...
        git pull --ff-only
        if %errorlevel% neq 0 (
            echo [告警] Git 自动快进更新未成功（可能存在本地未提交改动或网络暂未连通），请先确认工作区状态后重试。
            pause
            exit /b %errorlevel%
        )
        echo.
    )
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 "pc-guard\install_pc_guard.py"
) else (
    python "pc-guard\install_pc_guard.py"
)
if %errorlevel% neq 0 (
    echo.
    echo [提示] 安装未完成，请确认电脑已安装 Python 3.10+ 且已在 Clash Verge Rev 中导入至少一份含美区 1x 节点的订阅。
    pause
    exit /b %errorlevel%
)
echo.
echo [完成] 桌面已生成『NENEXU 200G流量管家』(快捷键 Ctrl+Alt+Q)，看板已启动！
timeout /t 4
