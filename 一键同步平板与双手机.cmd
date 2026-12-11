@echo off
chcp 65001 >nul
title NENEXU 平板与双手机一键同步器 (v2.5.7 · V5.3)
cd /d "%~dp0"

echo ========================================================
echo   NENEXU 平板 + 双手机 一键同步器 (v2.5.7 / Clash V5.3)
echo ========================================================
echo.

set "ADB=D:\DevTools\Android\Sdk\platform-tools\adb.exe"
if not exist "%ADB%" (
    echo [提示] 未找到本地 ADB，请直接在手机/平板浏览器打开：
    echo        http://100.88.44.40:18988
    pause
    exit /b 0
)

echo [1/2] 正在重新校验最新满血版 APK (50 应用 + 13 组网设备)...
python private\generate_tailnet_directory_and_apk.py

echo.
echo [2/2] 正在检测已连接的安卓手机 / 平板...
for /f "skip=1 tokens=1,2" %%A in ('"%ADB%" devices') do (
    if "%%B"=="device" (
        echo   - 发现设备 %%A，正在无损升级 NENEXU 专线守卫 v2.2.0...
        "%ADB%" -s %%A install -r "private\NENEXU-VPN-Guard-latest.apk"
        "%ADB%" -s %%A shell am start -n com.nenexu.vpnguard/.MainActivity
    )
)

echo.
echo [完成] 若有未插线的手机/平板，直接在设备浏览器访问：
echo        http://100.88.44.40:18988
echo        即可零数据线一键升级 APK + 导入 V5.3（已清退旧 RackNerd + 香港小红书内地原版防跳区）！
echo.
pause
