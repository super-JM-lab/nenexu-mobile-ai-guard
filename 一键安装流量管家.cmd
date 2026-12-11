@echo off
chcp 65001 >nul
title NENEXU 200G 流量管家 v2.4.12 一键安装与升级向导
cd /d "%~dp0"
echo ======================================================================
echo   NENEXU 电脑 200GiB 静态住宅防烧穿 + 美区智能推荐容灾池 一键安装 (v2.4.12)
echo   - 无需敲命令行，自动从 GitHub 拉取最新规则并升级 Clash Verge / NetGuard
echo   - 自动配置 :7898 防漏专窗 + 精准去重流量归因 + 美区防送中智能容灾池
echo ======================================================================
echo.
if exist ".git" (
    where git >nul 2>nul
    if %errorlevel%==0 (
        echo [同步] 正在从 GitHub 自动拉取最新安全规则...
        git pull --ff-only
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
    echo [提示] 安装未完成，请确认电脑已安装 Python 3 且已打开 Clash Verge Rev。
    pause
    exit /b %errorlevel%
)
echo.
echo [完成] 桌面已生成『NENEXU 200G流量管家』(快捷键 Ctrl+Alt+Q)，看板已启动！
timeout /t 4
