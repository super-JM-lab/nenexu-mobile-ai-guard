#!/usr/bin/env python3
"""
Automated One-Click Android Provisioner for NENEXU Mobile AI Guard (v1.3.0).
Designed to be executed by a local AI coding agent (Claude Code / Codex / Cursor / Gemini)
after inserting the user's own residential & daily proxy nodes into config/NENEXU-3Lane-Mobile.yaml.
"""
import argparse
import http.server
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

def find_adb() -> str:
    found = shutil.which("adb")
    if found:
        return found
    for env_key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        base = os.environ.get(env_key, "")
        if base:
            cand = os.path.join(base, "platform-tools", "adb.exe" if os.name == "nt" else "adb")
            if os.path.isfile(cand):
                return cand
    raise SystemExit("ERROR: adb not found in PATH or ANDROID_HOME/platform-tools.")

def main():
    ap = argparse.ArgumentParser(description="Automated 3-Lane AI Guard installer via ADB")
    ap.add_argument("--config", required=True, help="Path to filled 3-lane Clash Meta YAML")
    ap.add_argument("--serial", default="", help="Optional ADB device serial")
    ap.add_argument("--quota-url", default="", help="Optional Subscription-Userinfo URL for live quota display")
    ap.add_argument("--cmfa-apk", default="", help="Optional Clash Meta for Android APK path if not installed")
    args = ap.parse_args()

    adb_bin = find_adb()
    cfg_path = os.path.abspath(args.config)
    if not os.path.isfile(cfg_path):
        raise SystemExit(f"ERROR: Config file not found: {cfg_path}")

    def adb(*cmd, timeout=25) -> str:
        base = [adb_bin] + (["-s", args.serial] if args.serial else []) + list(cmd)
        res = subprocess.run(base, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return (res.stdout + res.stderr).strip()

    print("1. Checking ADB device connection...")
    print(adb("devices", "-l"))

    # Install Clash Meta if needed
    pkgs = adb("shell", "pm list packages com.github.metacubex.clash.meta")
    if "com.github.metacubex.clash.meta" not in pkgs:
        if not args.cmfa_apk or not os.path.isfile(args.cmfa_apk):
            raise SystemExit("ERROR: Clash Meta for Android is not installed. Pass --cmfa-apk or install CMFA first.")
        print("2. Installing Clash Meta for Android...")
        print(adb("install", "-r", args.cmfa_apk, timeout=60))

    # Build & install NENEXU VPN Guard v1.3.0
    apk_out = os.path.join(ROOT, "vpnguard", "build", "NENEXU-VPN-Guard-1.3.0.apk")
    if not os.path.isfile(apk_out):
        print("2. Compiling NENEXU VPN Guard v1.3.0 from clean source...")
        subprocess.run([sys.executable, os.path.join(ROOT, "vpnguard", "build_apk.py")], check=True)
    print("3. Installing NENEXU VPN Guard v1.3.0...")
    print(adb("install", "-r", apk_out, timeout=45))

    # Harden permissions, anti-kill system_server binding & AI location lock
    print("4. Applying system-level anti-kill & zero-leak permissions...")
    adb("shell", "cmd appops set com.nenexu.vpnguard SYSTEM_ALERT_WINDOW allow")
    adb("shell", "cmd appops set com.nenexu.vpnguard RUN_IN_BACKGROUND allow")
    adb("shell", "cmd appops set com.nenexu.vpnguard RUN_ANY_IN_BACKGROUND allow")
    adb("shell", "cmd appops set com.nenexu.vpnguard ACCESS_RESTRICTED_SETTINGS allow")
    adb("shell", "pm grant com.nenexu.vpnguard android.permission.POST_NOTIFICATIONS")
    adb("shell", "dumpsys deviceidle whitelist +com.nenexu.vpnguard")
    adb("shell", "dumpsys deviceidle whitelist +com.github.metacubex.clash.meta")
    adb("shell", "cmd notification allow_listener com.nenexu.vpnguard/com.nenexu.vpnguard.KeepAliveNotificationService")

    for ai_pkg in ("com.anthropic.claude", "com.openai.chatgpt", "com.google.android.apps.bard", "ai.x.grok", "ai.perplexity.app.android"):
        adb("shell", f"cmd appops set {ai_pkg} COARSE_LOCATION ignore")
        adb("shell", f"cmd appops set {ai_pkg} FINE_LOCATION ignore")

    # Push & trigger one-tap import into Clash Meta
    print("5. Pushing 3-lane config & importing into Clash Meta...")
    adb("push", cfg_path, "/sdcard/Download/NENEXU-3Lane-Mobile.yaml")
    port = 18899
    serve_dir = os.path.dirname(cfg_path)
    cfg_name = urllib.parse.quote(os.path.basename(cfg_path))

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw): super().__init__(*a, directory=serve_dir, **kw)
        def log_message(self, *a): pass

    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        adb("reverse", f"tcp:{port}", f"tcp:{port}")
        url_enc = urllib.parse.quote(f"http://127.0.0.1:{port}/{cfg_name}", safe="")
        adb("shell", f"am start -W -a android.intent.action.VIEW -d 'clashmeta://install-config?url={url_enc}&name=NENEXU-3Lane'")
        print("   -> Please tap Confirm/Save on Clash Meta screen if prompted, then start Clash Meta.")
        time.sleep(4)
    finally:
        httpd.shutdown()

    if args.quota_url:
        adb("shell", f"am start -W -n com.nenexu.vpnguard/.MainActivity --es quota_sub_url '{args.quota_url}'")
    else:
        adb("shell", "am start -W -n com.nenexu.vpnguard/.MainActivity")

    print("\n6. Verifying live exit IP isolation...")
    print("   AI Lane (ipinfo.io)  :", adb("shell", "curl -s -m 8 -x http://127.0.0.1:7890 https://ipinfo.io/ip"))
    print("   Daily Lane (ifconfig):", adb("shell", "curl -s -m 8 -x http://127.0.0.1:7890 https://ifconfig.me/ip"))
    print("\nDONE! Remember to disable 'Allow Bypass' in Clash Meta -> Settings -> Network, and set Manual Launch Management on Honor/Huawei.")

if __name__ == "__main__":
    main()
