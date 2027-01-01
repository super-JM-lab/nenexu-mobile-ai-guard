#!/usr/bin/env python3
"""
One-Click Zero-CLI Installer & Native WPF App Builder for NENEXU PC 200G Quota Guard (Windows 10/11).
- Automatically deploys the 3-Lane SSOT Clash Verge guard (`stage2_deploy_and_cutover.py`),
- Auto-discovers the shared 200G residential subscription URL from Clash Verge (`profiles.yaml`),
- Compiles `NenexuQuotaApp.cs` using Windows built-in .NET Framework 4 `csc.exe` (zero external dependencies),
- Creates Desktop & Start Menu shortcuts (`Ctrl+Alt+Q`), registers silent boot patrol, and opens the dashboard.
"""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
from ai_exit_policy import read_ssot_version  # noqa: E402

BUILD_DIR = os.path.join(BASE_DIR, "build")
CFG_FILE = os.path.join(BASE_DIR, "local_config.json")
CS_FILE = os.path.join(BASE_DIR, "NenexuQuotaApp.cs")
STAGE2_PY = os.path.join(BASE_DIR, "stage2_deploy_and_cutover.py")
PATROL_PY = os.path.join(BASE_DIR, "Patrol-QuotaGuard.py")
ICO_FILE = os.path.join(BUILD_DIR, "nenexu_guard.ico")
EXE_FILE = os.path.join(BUILD_DIR, "NENEXU流量管家.exe")


def generate_shield_ico(path: str):
    """Generates a crisp 48x48 32-bit ARGB shield icon using pure Python stdlib."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    w, h = 48, 48
    pixels = bytearray(w * h * 4)
    cx = (w - 1) / 2.0
    for y_bmp in range(h):
        y = (h - 1) - y_bmp
        for x in range(w):
            dx = abs(x - cx)
            in_shield = False
            if 4 <= y <= 24:
                half_w = 18.5
                in_shield = dx <= half_w
            elif 24 < y <= 43:
                t = (y - 24) / 19.0
                half_w = 18.5 * (1.0 - t * 0.88)
                in_shield = dx <= half_w

            idx = (y_bmp * w + x) * 4
            if not in_shield:
                pixels[idx : idx + 4] = b"\x00\x00\x00\x00"
                continue

            edge = (y <= 6) or (dx >= 16.0 and y <= 24) or (y > 24 and dx >= 18.5 * (1.0 - ((y - 24) / 19.0) * 0.88) - 2.3)
            bar1 = 15 <= y <= 19 and dx <= 10
            bar2 = 23 <= y <= 27 and dx <= 10
            bar3 = 31 <= y <= 34 and dx <= 6
            if edge:
                pixels[idx : idx + 4] = bytes([248, 189, 56, 255])
            elif bar1 or bar2 or bar3:
                pixels[idx : idx + 4] = bytes([153, 211, 52, 255])
            else:
                pixels[idx : idx + 4] = bytes([59, 41, 30, 255])

    and_mask_row = ((w + 31) // 32) * 4
    and_mask = bytes(and_mask_row * h)
    bih = struct.pack("<IIIHHIIIIII", 40, w, h * 2, 1, 32, 0, len(pixels) + len(and_mask), 0, 0, 0, 0)
    img_data = bih + bytes(pixels) + and_mask
    ico_hdr = struct.pack("<HHH", 0, 1, 1)
    ico_dir = struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(img_data), 6 + 16)
    try:
        with open(path, "wb") as f:
            f.write(ico_hdr + ico_dir + img_data)
    except PermissionError:
        if not (os.path.isfile(path) and os.path.getsize(path) > 0):
            raise


def find_csc() -> str:
    candidates = [
        r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
        r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    raise SystemExit("ERROR: Windows built-in .NET Framework v4.0.30319 csc.exe not found.")


def main():
    ap = argparse.ArgumentParser(description="Build & install NENEXU PC 200G Quota Guard desktop app")
    ap.add_argument("--quota-url", default="", help="Optional shared 200G residential Subscription URL (auto-discovered from Clash Verge if omitted)")
    ap.add_argument("--no-launch", action="store_true", help="Compile & register without opening GUI window")
    ap.add_argument("--skip-stage2", action="store_true", help="Skip initial Clash Verge 3-lane rule deployment")
    args = ap.parse_args()

    os.makedirs(BUILD_DIR, exist_ok=True)
    cfg = {}
    if os.path.isfile(CFG_FILE):
        try:
            with open(CFG_FILE, encoding="utf-8") as cf:
                cfg = json.load(cf)
        except Exception:
            cfg = {}
    if args.quota_url.strip():
        cfg["quota_sub_url"] = args.quota_url.strip()

    py_dir = os.path.dirname(sys.executable)
    pythonw = os.path.join(py_dir, "pythonw.exe")
    runner = pythonw if os.path.isfile(pythonw) else sys.executable
    cfg["python_exe"] = sys.executable
    with open(CFG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/IM", "NENEXU流量管家.exe"], capture_output=True)

    print("1. Generating multi-DPI shield icon...")
    generate_shield_ico(ICO_FILE)

    if os.name != "nt":
        print("Non-Windows environment detected; icon generation verified:", ICO_FILE)
        return

    csc = find_csc()
    fw_dir = os.path.dirname(csc)
    wpf_dir = os.path.join(fw_dir, "WPF")

    subprocess.run(["taskkill", "/F", "/IM", "NENEXU流量管家.exe"], capture_output=True)

    print("2. Compiling native WPF desktop app (NENEXU流量管家.exe)...")
    pc_ver = read_ssot_version(BASE_DIR)
    asm_cs = os.path.join(BUILD_DIR, "_AssemblyVersionInfo.cs")
    with open(asm_cs, "w", encoding="utf-8") as af:
        af.write(
            "using System.Reflection;\n"
            '[assembly: AssemblyTitle("NENEXU QuotaGuard")]\n'
            '[assembly: AssemblyProduct("NENEXU QuotaGuard")]\n'
            f'[assembly: AssemblyVersion("{pc_ver}.0")]\n'
            f'[assembly: AssemblyFileVersion("{pc_ver}.0")]\n'
        )
    cmd = [
        csc,
        "/nologo",
        "/target:winexe",
        "/optimize+",
        "/codepage:65001",
        f"/out:{EXE_FILE}",
        f"/win32icon:{ICO_FILE}",
        f"/lib:{wpf_dir}",
        "/r:System.dll",
        "/r:System.Core.dll",
        "/r:System.Drawing.dll",
        "/r:System.Windows.Forms.dll",
        "/r:System.Web.Extensions.dll",
        "/r:System.Xaml.dll",
        "/r:WindowsBase.dll",
        "/r:PresentationCore.dll",
        "/r:PresentationFramework.dll",
        CS_FILE,
        os.path.join(BASE_DIR, "ReleaseBusUpdater.cs"),
        asm_cs,
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    finally:
        try:
            if os.path.isfile(asm_cs):
                os.remove(asm_cs)
        except Exception:
            pass
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr, file=sys.stderr)
        raise SystemExit(res.returncode)
    root_exe = os.path.join(BASE_DIR, "NENEXU流量管家.exe")
    shutil.copy2(EXE_FILE, root_exe)
    print("   -> Built:", EXE_FILE, f"({os.path.getsize(EXE_FILE)} bytes, PE v{pc_ver}.0)")

    if (not args.skip-stage2 if hasattr(args, "skip-stage2") else (not args.skip_stage2)) and os.path.isfile(STAGE2_PY):
        print("3. Deploying 3-Lane Claude :7898 Top-Lock & US-AI Auto-Failover rules to Clash Verge...")
        subprocess.run([sys.executable, STAGE2_PY], cwd=BASE_DIR, check=True)
        with open(os.path.join(BASE_DIR, ".last_applied_stage2_ver"), "w", encoding="utf-8") as sf:
            sf.write(pc_ver)

    print("4. Collecting initial live traffic & 200G pool snapshot...")
    subprocess.run([sys.executable, PATROL_PY, "--force-quota"], check=True)

    print("5. Running EXE --selftest verification...")
    st = subprocess.run([EXE_FILE, "--selftest"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
    print("   ->", st.stdout.strip())
    if st.returncode != 0:
        raise SystemExit("ERROR: EXE --selftest failed: " + st.stderr)

    print("6. Creating Desktop & Start Menu shortcuts (Ctrl+Alt+Q)...")
    ps_shortcut = f"""
$ErrorActionPreference = 'Stop'
$ws = New-Object -ComObject WScript.Shell
$desk = [Environment]::GetFolderPath('Desktop')
$smenu = [Environment]::GetFolderPath('StartMenu')
foreach ($dir in @($desk, $smenu)) {{
  if ($dir -and (Test-Path $dir)) {{
    $oldLnk = Join-Path $dir 'NENEXU 200G流量管家.lnk'
    if (Test-Path -LiteralPath $oldLnk) {{ Remove-Item -LiteralPath $oldLnk -Force -ErrorAction SilentlyContinue }}
    $lnk = $ws.CreateShortcut((Join-Path $dir 'NENEXU 流量管家.lnk'))
    $lnk.TargetPath = '{EXE_FILE}'
    $lnk.WorkingDirectory = '{BASE_DIR}'
    $lnk.IconLocation = '{ICO_FILE}'
    $lnk.Description = 'NENEXU 流量管家 · 美区智能双线热备与分应用流量对账'
    if ($dir -eq $desk) {{ $lnk.Hotkey = 'Ctrl+Alt+Q' }}
    $lnk.Save()
  }}
}}
"""
    r_sc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_shortcut], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r_sc.returncode != 0:
        raise SystemExit("ERROR: Failed to create desktop/start-menu shortcuts: " + (r_sc.stderr or r_sc.stdout))

    print("7. Registering AtLogOn fast BootGuard daemon + 2-min silent patrol task & HKCU Run backup...")
    ps_task = f"""
$ErrorActionPreference = 'Stop'
$act = New-ScheduledTaskAction -Execute '{runner}' -Argument '"{PATROL_PY}"' -WorkingDirectory '{BASE_DIR}'
$trLogon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$trRep = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 2) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'NENEXU-QuotaLedger-Patrol' -Action $act -Trigger @($trLogon, $trRep) -Settings $settings -Force | Out-Null

$actDaemon = New-ScheduledTaskAction -Execute '{runner}' -Argument '"{PATROL_PY}" --daemon' -WorkingDirectory '{BASE_DIR}'
$trDaemonLogon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
Register-ScheduledTask -TaskName 'NENEXU-BootGuard-Daemon' -Action $actDaemon -Trigger @($trDaemonLogon) -Settings $settings -Force | Out-Null
"""
    r_tk = subprocess.run(["powershell", "-NoProfile", "-Command", ps_task], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r_tk.returncode != 0:
        raise SystemExit("ERROR: Failed to register NENEXU-QuotaLedger-Patrol scheduled task: " + (r_tk.stderr or r_tk.stdout))

    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "NENEXU_BootGuard", 0, winreg.REG_SZ, f'"{runner}" "{PATROL_PY}" --daemon')
        winreg.SetValueEx(k, "NENEXU_QuotaPanel", 0, winreg.REG_SZ, f'"{EXE_FILE}" --minimized')
    subprocess.Popen([runner, PATROL_PY, "--daemon"], cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=0x08000208)

    if not args.no_launch:
        print("8. Launching NENEXU流量管家.exe on desktop...")
        subprocess.Popen([EXE_FILE], cwd=BASE_DIR)

    print("DONE! Desktop icon 'NENEXU 流量管家' (Ctrl+Alt+Q) & 2-min auto-patrol are active.")


if __name__ == "__main__":
    main()
