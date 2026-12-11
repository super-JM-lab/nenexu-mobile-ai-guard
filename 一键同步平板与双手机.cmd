@echo off
chcp 65001 >nul
title NENEXU 平板与双手机一键同步器 (v2.6.1 · V5.5)
cd /d "%~dp0"

set "TS_IP=<本机Tailscale_IP>"
for /f "delims=" %%T in ('tailscale ip -4 2^>nul') do if "%TS_IP%"=="<本机Tailscale_IP>" set "TS_IP=%%T"

echo ========================================================
echo   NENEXU 平板 + 双手机 一键同步器 (v2.6.1 / Clash V5.5)
echo ========================================================
echo.

set "ADB=D:\DevTools\Android\Sdk\platform-tools\adb.exe"
if not exist "%ADB%" (
    echo [提示] 未找到本地 ADB，请直接在手机/平板浏览器打开：
    echo        http://%TS_IP%:18988
    pause
    exit /b 0
)

echo [1/2] 正在检测已连接的安卓手机 / 平板...
for /f "skip=1 tokens=1,2" %%A in ('"%ADB%" devices') do (
    if "%%B"=="device" (
        echo   - 发现设备 %%A，正在无损升级 NENEXU 专线守卫...
        "%ADB%" -s %%A install -r "vpnguard\build\NENEXU-VPN-Guard-latest.apk"
        "%ADB%" -s %%A shell am start -n com.nenexu.vpnguard/.MainActivity
    )
)

echo.
echo [完成] 若有未插线的手机/平板，直接在设备浏览器访问：
echo        http://%TS_IP%:18988
echo        即可零数据线一键升级 APK + 导入 V5.5 全量 AI 免重配规则！
echo.
pause
