<#
.SYNOPSIS
    一键编译并发布 NENEXU 200G 流量管家（Windows PC 原生 WPF 客户端 + Android 专线守卫永久签名 APK）到 NENEXU Release Bus v1（内网私密轨）。
#>
param(
    [string]$PcVersion = '',
    [string]$Notes = 'NENEXU 200G 流量管家（PC + Android 双端）接入 NENEXU Release Bus v1 统一覆盖更新',
    [switch]$AllowDirtyGit,
    [switch]$SyncLocalInstalled
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pcDir = Join-Path $repoRoot 'pc-guard'
$vpnDir = Join-Path $repoRoot 'vpnguard'
$busRoot = if ($env:NENEXU_RELEASE_BUS_DIR) {
    $env:NENEXU_RELEASE_BUS_DIR
} else {
    Join-Path (Split-Path -Parent $repoRoot) 'nenexu-labs\nenexu-release-bus'
}
$busPublisher = Join-Path $busRoot 'Publish-AppRelease.ps1'
$sdkCs = Join-Path $busRoot 'sdk\csharp\ReleaseBusUpdater.cs'
Remove-Item -LiteralPath (Join-Path $pcDir 'network_blackbox.jsonl') -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path $pcDir 'network_telemetry.json') -Force -ErrorAction SilentlyContinue

if (-not (Test-Path -LiteralPath $busPublisher -PathType Leaf)) { throw "MISSING_BUS_PUBLISHER: $busPublisher" }
if (Test-Path -LiteralPath $sdkCs -PathType Leaf) {
    Copy-Item -LiteralPath $sdkCs -Destination (Join-Path $pcDir 'ReleaseBusUpdater.cs') -Force
}

if (-not $PcVersion) {
    $PcVersion = (Get-Content -LiteralPath (Join-Path $pcDir 'VERSION') -Raw -Encoding UTF8).Trim()
}
if ($PcVersion -notmatch '^\d+\.\d+\.\d+$') { throw "INVALID_PC_VERSION: $PcVersion" }

# Read Android versionCode & versionName from AndroidManifest.xml
$manifestTxt = Get-Content -LiteralPath (Join-Path $vpnDir 'AndroidManifest.xml') -Raw -Encoding UTF8
$mVerName = [regex]::Match($manifestTxt, 'android:versionName="([^"]+)"')
$mVerCode = [regex]::Match($manifestTxt, 'android:versionCode="(\d+)"')
if (-not $mVerName.Success -or -not $mVerCode.Success) { throw "ANDROID_MANIFEST_VERSION_PARSE_FAIL" }
$apkVer = $mVerName.Groups[1].Value
$apkCode = [int]$mVerCode.Groups[1].Value

# 1. Compile PC native WPF app (NENEXU流量管家.exe) + --selftest
$csc = @(
    'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe',
    'C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe'
) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
if (-not $csc) { throw "CSC_NOT_FOUND" }
$wpfDir = Join-Path (Split-Path -Parent $csc) 'WPF'
$buildDir = Join-Path $pcDir 'build'
New-Item -ItemType Directory -Force -Path $buildDir | Out-Null
$icoFile = Join-Path $buildDir 'nenexu_guard.ico'
if (-not (Test-Path -LiteralPath $icoFile -PathType Leaf)) {
    & python -c "import sys; sys.path.insert(0, r'$pcDir'); import install_pc_guard as m; m.generate_shield_ico(r'$icoFile')"
    if ($LASTEXITCODE -ne 0) { throw "ICO_GEN_FAIL" }
}

$exeOut = Join-Path $buildDir 'NENEXU流量管家.exe'
$tmpExe = Join-Path $env:TEMP ("nenexu-quota-build-" + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() + ".exe")
$verCs = Join-Path $env:TEMP ("nenexu-quota-asmver-" + [Guid]::NewGuid().ToString("N") + ".cs")
$asmVerTxt = "using System.Reflection;`r`n[assembly: AssemblyTitle(`"NENEXU QuotaGuard`")]`r`n[assembly: AssemblyProduct(`"NENEXU QuotaGuard`")]`r`n[assembly: AssemblyVersion(`"$PcVersion.0`")]`r`n[assembly: AssemblyFileVersion(`"$PcVersion.0`")]`r`n"
[System.IO.File]::WriteAllText($verCs, $asmVerTxt, (New-Object System.Text.UTF8Encoding($false)))
$cscArgs = @(
    '/nologo', '/target:winexe', '/optimize+', '/codepage:65001',
    ("/out:" + $tmpExe),
    ("/win32icon:" + $icoFile),
    ("/lib:" + $wpfDir),
    '/r:System.dll', '/r:System.Core.dll', '/r:System.Drawing.dll',
    '/r:System.Windows.Forms.dll',
    '/r:System.Web.Extensions.dll', '/r:System.Xaml.dll',
    '/r:WindowsBase.dll', '/r:PresentationCore.dll', '/r:PresentationFramework.dll',
    (Join-Path $pcDir 'NenexuQuotaApp.cs'),
    (Join-Path $pcDir 'ReleaseBusUpdater.cs'),
    $verCs
)
try {
    & $csc @cscArgs
} finally {
    Remove-Item -LiteralPath $verCs -Force -ErrorAction SilentlyContinue
}
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $tmpExe -PathType Leaf)) { throw "PC_CSC_COMPILE_FAIL" }
Move-Item -LiteralPath $tmpExe -Destination $exeOut -Force

$stOut = & $exeOut --selftest
if ($LASTEXITCODE -ne 0 -or ($stOut -notlike "*SELFTEST_OK_V*")) {
    throw "PC_SELFTEST_FAIL: exit=$LASTEXITCODE out=$stOut"
}
Write-Host "[PASS] PC 端编译与自检通过: $stOut ($((Get-Item $exeOut).Length) B)" -ForegroundColor Green

# Syntax-check all PC Guard Python modules
foreach ($pyf in @('ai_exit_policy.py', 'lint_architecture_gates.py', 'Patrol-QuotaGuard.py', 'stage2_deploy_and_cutover.py', 'verify_unified_ai_safety.py', 'verify_funnel_public_ingress.py', 'serve_standby_18989_relay.py')) {
    $fp = Join-Path $pcDir $pyf
    if (Test-Path -LiteralPath $fp -PathType Leaf) {
        & python -B -c "import ast, pathlib; ast.parse(pathlib.Path(r'$fp').read_text(encoding='utf-8'), filename=r'$pyf')"
        if ($LASTEXITCODE -ne 0) { throw "PY_SYNTAX_FAIL: $pyf" }
    }
}

# 2. Package Windows ZIP
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$gitSha = (& git -C $repoRoot rev-parse --short=7 HEAD 2>$null | Select-Object -First 1)
if ($gitSha) { $gitSha = $gitSha.Trim() } else { $gitSha = '' }
$ErrorActionPreference = $prevEap

$distDir = Join-Path $repoRoot 'dist'
New-Item -ItemType Directory -Force -Path $distDir | Out-Null
$winZip = Join-Path $distDir ("NENEXU-QuotaGuard-Windows-" + $PcVersion + ".zip")
$stageDir = Join-Path $env:TEMP ("quota-guard-stage-" + $PcVersion + "-" + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds())
New-Item -ItemType Directory -Force -Path $stageDir | Out-Null

try {
    Copy-Item -LiteralPath $exeOut -Destination (Join-Path $stageDir 'NENEXU流量管家.exe') -Force
    New-Item -ItemType Directory -Force -Path (Join-Path $stageDir 'build') | Out-Null
    Copy-Item -LiteralPath $exeOut -Destination (Join-Path $stageDir 'build\NENEXU流量管家.exe') -Force
    Copy-Item -LiteralPath $icoFile -Destination (Join-Path $stageDir 'nenexu_guard.ico') -Force
    Copy-Item -LiteralPath $icoFile -Destination (Join-Path $stageDir 'build\nenexu_guard.ico') -Force
    foreach ($f in @('ai_exit_policy.py', 'Patrol-QuotaGuard.py', 'stage2_deploy_and_cutover.py', 'verify_unified_ai_safety.py', 'verify_funnel_public_ingress.py', 'serve_standby_18989_relay.py', 'install_pc_guard.py', 'VERSION')) {
        $src = Join-Path $pcDir $f
        if (Test-Path -LiteralPath $src -PathType Leaf) {
            Copy-Item -LiteralPath $src -Destination (Join-Path $stageDir $f) -Force
        }
    }
    $bm = [ordered]@{
        schema       = 'nenexu.app-build.v1'
        app_id       = 'quota-guard'
        version      = $PcVersion
        android_ver  = $apkVer
        version_code = $apkCode
        git_sha      = $gitSha
        built_at     = (Get-Date -Format 'o')
    }
    [System.IO.File]::WriteAllText((Join-Path $stageDir 'build-manifest.json'), (($bm | ConvertTo-Json -Depth 4) + "`n"), (New-Object System.Text.UTF8Encoding($false)))
    if (Test-Path -LiteralPath $winZip) { Remove-Item -LiteralPath $winZip -Force }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory($stageDir, $winZip, [System.IO.Compression.CompressionLevel]::Optimal, $false)
    Write-Host "[PASS] Windows 更新包已封板: $winZip ($((Get-Item $winZip).Length) B)" -ForegroundColor Green

    # 3. Build & verify Android permanent-signed APK
    & python (Join-Path $vpnDir 'build_apk.py')
    if ($LASTEXITCODE -ne 0) { throw "ANDROID_BUILD_FAIL" }
    $builtApk = Join-Path $vpnDir ("build\NENEXU-VPN-Guard-" + $apkVer + ".apk")
    if (-not (Test-Path -LiteralPath $builtApk -PathType Leaf)) { throw "ANDROID_APK_MISSING: $builtApk" }
    $distApk = Join-Path $distDir ("NENEXU-QuotaGuard-Android-" + $apkVer + ".apk")
    Copy-Item -LiteralPath $builtApk -Destination $distApk -Force

    # Verify APK signature & badging with real Android build-tools
    $userAndroidSdk = if ($env:USERPROFILE) { Join-Path $env:USERPROFILE 'DevSpace\android-sdk' } else { '' }
    $sdkRoot = @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT, 'D:\DevTools\Android\Sdk', $userAndroidSdk, 'C:\Android\Sdk') |
        Where-Object { $_ -and (Test-Path -LiteralPath (Join-Path $_ 'build-tools')) } | Select-Object -First 1
    if ($sdkRoot) {
        $btDir = Get-ChildItem -LiteralPath (Join-Path $sdkRoot 'build-tools') -Directory | Sort-Object Name -Descending | Select-Object -First 1
        if ($btDir) {
            $apksigner = Join-Path $btDir.FullName 'apksigner.bat'
            $aapt2 = Join-Path $btDir.FullName 'aapt2.exe'
            if (Test-Path -LiteralPath $apksigner) {
                $sigOut = & $apksigner verify --print-certs $distApk
                if ($LASTEXITCODE -ne 0) { throw "APKSIGNER_VERIFY_FAIL" }
                $shaLine = ($sigOut | Where-Object { $_ -match 'SHA-256 digest' } | Select-Object -First 1)
                Write-Host "[PASS] Android APK 永久签名验真通过: $shaLine" -ForegroundColor Green
            }
            if (Test-Path -LiteralPath $aapt2) {
                $pkgLine = (& $aapt2 dump badging $distApk | Where-Object { $_ -like 'package:*' } | Select-Object -First 1)
                Write-Host "[PASS] Android APK 清单核验: $pkgLine" -ForegroundColor Green
            }
        }
    }

    # Local dist Keep-Last-2
    foreach ($pat in @('NENEXU-QuotaGuard-Windows-*.zip', 'NENEXU-QuotaGuard-Android-*.apk')) {
        Get-ChildItem -LiteralPath $distDir -Filter $pat |
            Sort-Object LastWriteTime -Descending |
            Select-Object -Skip 2 |
            ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force -ErrorAction SilentlyContinue }
    }

    # 4. Publish BOTH windows + android assets to NENEXU Release Bus v1 (private lane!)
    $fullNotes = "$Notes（PC v$PcVersion · Android APK v$apkVer / code=$apkCode）"
    $pubParams = @{
        AppId       = 'quota-guard'
        DisplayName = 'NENEXU 200G 流量管家'
        Version     = $PcVersion
        VersionCode = $apkCode
        Category    = 'multi'
        Visibility  = 'private'
        SourceRepo  = $repoRoot
        RepoLabel   = 'super-JM-lab/nenexu-mobile-ai-guard'
        Notes       = $fullNotes
        Assets      = @{
            windows = $winZip
            android = $distApk
        }
    }
    if ($AllowDirtyGit) { $pubParams['AllowDirtyGit'] = $true }
    & $busPublisher @pubParams

    if ($SyncLocalInstalled) {
        $instDir = if ($env:NENEXU_QUOTA_PANEL_DIR) { $env:NENEXU_QUOTA_PANEL_DIR } elseif ($env:USERPROFILE) { Join-Path $env:USERPROFILE 'DevSpace\Tools\NENEXU-Quota-Panel' } else { '' }
        if ($instDir -and (Test-Path -LiteralPath $instDir -PathType Container)) {
            Get-Process -Name 'NENEXU流量管家' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
            Start-Sleep -Milliseconds 300
            foreach ($item in (Get-ChildItem -LiteralPath $stageDir -File)) {
                Copy-Item -LiteralPath $item.FullName -Destination (Join-Path $instDir $item.Name) -Force
            }
            $instBuildDir = Join-Path $instDir 'build'
            if (Test-Path -LiteralPath $instBuildDir -PathType Container) {
                Copy-Item -LiteralPath $exeOut -Destination (Join-Path $instBuildDir 'NENEXU流量管家.exe') -Force
                Copy-Item -LiteralPath $icoFile -Destination (Join-Path $instBuildDir 'nenexu_guard.ico') -Force
            }
            $mobSyncDir = Join-Path $instDir 'mobile-sync'
            if (Test-Path -LiteralPath $mobSyncDir -PathType Container) {
                Copy-Item -LiteralPath $distApk -Destination (Join-Path $mobSyncDir 'NENEXU-VPN-Guard-latest.apk') -Force
            }
            Get-ChildItem -LiteralPath $instDir -Filter '*.tmp' -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
            [System.IO.File]::WriteAllText((Join-Path $instDir '.last_applied_stage2_ver'), $PcVersion, (New-Object System.Text.UTF8Encoding($false)))
            Write-Host "[PASS] 已同步本机安装目录: $instDir" -ForegroundColor Green
        }
    }
} finally {
    Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
}
