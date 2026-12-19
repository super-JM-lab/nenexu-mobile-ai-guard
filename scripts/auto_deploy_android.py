#!/usr/bin/env python3
"""
Automated One-Click Android Provisioner for NENEXU Mobile AI Guard v2.0.0.
Designed for local AI coding agents (Claude Code / Codex / Cursor / Gemini):
  1. Compiles NENEXU VPN Guard v2.0.0 from clean source via vpnguard/build_apk.py
  2. Installs APK & grants overlay, notification-listener system_server anti-kill & battery whitelist via ADB
  3. Disables GPS location permissions on AI apps & restricts competing VPN accelerators
  4. Imports filled V5.1 multi-lane Clash Meta YAML
  5. Automatically enables Clash Meta `Override -> External Controller = 127.0.0.1:9090` for 2s real-time per-app metering
  6. Injects optional Subscription-Userinfo URL (`--quota-url`) and runs live closed-loop verification
"""
import argparse
import base64
import http.server
import os
import re
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LOCAL_9090 = "127.0.0.1:9090"


def find_adb() -> str:
    found = shutil.which("adb")
    if found:
        return found
    candidates = [
        os.environ.get("ANDROID_HOME", ""),
        os.environ.get("ANDROID_SDK_ROOT", ""),
        os.path.expanduser("~/Library/Android/sdk"),
        os.path.expanduser("~/Android/Sdk"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk"),
        r"C:\Android\Sdk",
        r"D:\DevTools\Android\Sdk",
    ]
    for base in candidates:
        if base:
            cand = os.path.join(base, "platform-tools", "adb.exe" if os.name == "nt" else "adb")
            if os.path.isfile(cand):
                return cand
    raise SystemExit("ERROR: adb not found. Install Android Platform-Tools (`winget install Google.PlatformTools` or `brew install android-platform-tools`).")


def ensure_guard_apk(apk_override: str) -> str:
    if apk_override and os.path.isfile(apk_override):
        return os.path.abspath(apk_override)
    out_dir = os.path.join(ROOT, "vpnguard", "build")
    apk_out = os.path.join(out_dir, "NENEXU-VPN-Guard-latest.apk")
    print("2. Compiling NENEXU VPN Guard v2.0.0 from clean source...")
    subprocess.run([sys.executable, os.path.join(ROOT, "vpnguard", "build_apk.py")], check=True)
    return apk_out


def main():
    ap = argparse.ArgumentParser(description="Automated V5.1 + v2.0.0 AI Guard installer via ADB")
    ap.add_argument("--config", required=True, help="Path to filled V5.1 Clash Meta YAML (inside private/)")
    ap.add_argument("--serial", default="", help="Optional ADB device serial when multiple devices are attached")
    ap.add_argument("--quota-url", default="", help="Optional RESIP Subscription-Userinfo URL for shared 200G pool display")
    ap.add_argument("--guard-apk", default="", help="Optional prebuilt NENEXU-VPN-Guard APK path")
    ap.add_argument("--cmfa-apk", default="", help="Optional Clash Meta for Android APK path if not yet installed")
    args = ap.parse_args()

    adb_bin = find_adb()
    cfg_path = os.path.abspath(args.config)
    if not os.path.isfile(cfg_path):
        raise SystemExit(f"ERROR: Config file not found: {cfg_path}")

    def adb(*cmd, timeout=25) -> str:
        base = [adb_bin] + (["-s", args.serial] if args.serial else []) + list(cmd)
        res = subprocess.run(base, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return (res.stdout + res.stderr).strip()

    def sh(cmd: str, timeout=10) -> str:
        return adb("shell", cmd, timeout=timeout)

    def dump_xml():
        sh("uiautomator dump /data/local/tmp/nenexu_ui.xml >/dev/null")
        raw = sh("cat /data/local/tmp/nenexu_ui.xml")
        if "<hierarchy" not in raw:
            return None
        return ET.fromstring(raw[raw.index("<hierarchy"):])

    def tap_node_text(rt, labels) -> bool:
        if rt is None:
            return False
        for n in rt.iter("node"):
            if n.attrib.get("text", "") in labels:
                m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.attrib.get("bounds", ""))
                if m:
                    sh(f"input tap {(int(m[1])+int(m[3]))//2} {(int(m[2])+int(m[4]))//2}")
                    return True
        return False

    print("1. Checking ADB device connection...")
    print(adb("devices", "-l"))

    pkgs = sh("pm list packages com.github.metacubex.clash.meta")
    if "com.github.metacubex.clash.meta" not in pkgs:
        if not args.cmfa_apk or not os.path.isfile(args.cmfa_apk):
            raise SystemExit("ERROR: Clash Meta for Android (`com.github.metacubex.clash.meta`) is not installed on phone. Install CMFA v2.11+ first or pass --cmfa-apk.")
        print("2. Installing Clash Meta for Android...")
        print(adb("install", "-r", args.cmfa_apk, timeout=60))

    apk_out = ensure_guard_apk(args.guard_apk)
    print("3. Installing NENEXU VPN Guard v2.0.0...")
    print(adb("install", "-r", apk_out, timeout=45))

    print("4. Applying system-level anti-kill, competing VPN freeze & AI GPS lock...")
    sh(
        "cmd appops set com.nenexu.vpnguard SYSTEM_ALERT_WINDOW allow; "
        "cmd appops set com.nenexu.vpnguard RUN_IN_BACKGROUND allow; "
        "cmd appops set com.nenexu.vpnguard RUN_ANY_IN_BACKGROUND allow; "
        "cmd appops set com.nenexu.vpnguard ACCESS_RESTRICTED_SETTINGS allow 2>/dev/null; "
        "pm grant com.nenexu.vpnguard android.permission.POST_NOTIFICATIONS 2>/dev/null; "
        "pm grant com.github.metacubex.clash.meta android.permission.POST_NOTIFICATIONS 2>/dev/null; "
        "dumpsys deviceidle whitelist +com.nenexu.vpnguard >/dev/null; "
        "dumpsys deviceidle whitelist +com.github.metacubex.clash.meta >/dev/null; "
        "cmd notification allow_listener com.nenexu.vpnguard/com.nenexu.vpnguard.KeepAliveNotificationService"
    )
    for ai_pkg in (
        "com.anthropic.claude",
        "com.facebook.aura",
        "com.openai.chatgpt",
        "com.google.android.apps.bard",
        "com.google.android.googlequicksearchbox",
        "ai.x.grok",
        "ai.perplexity.app.android",
    ):
        sh(f"cmd appops set {ai_pkg} COARSE_LOCATION ignore 2>/dev/null; cmd appops set {ai_pkg} FINE_LOCATION ignore 2>/dev/null")

    print("5. Importing V5.1 multi-lane YAML into Clash Meta...")
    sh("input keyevent 224; wm dismiss-keyguard")
    adb("push", cfg_path, "/sdcard/Download/NENEXU-V5-Mobile.yaml")
    port = 18899
    serve_dir = os.path.dirname(cfg_path)
    cfg_name = urllib.parse.quote(os.path.basename(cfg_path))

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=serve_dir, **kw)
        def log_message(self, *a):
            pass

    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        adb("reverse", f"tcp:{port}", f"tcp:{port}")
        url_enc = urllib.parse.quote(f"http://127.0.0.1:{port}/{cfg_name}", safe="")
        sh(f"am start -W -a android.intent.action.VIEW -d 'clashmeta://install-config?url={url_enc}&name=NENEXU-V5-AI-Guard'")
        time.sleep(1.5)
        for _ in range(3):
            rt = dump_xml()
            tapped = False
            if rt is not None:
                for n in rt.iter("node"):
                    rid = n.attrib.get("resource-id", "")
                    tx = n.attrib.get("text", "")
                    desc = n.attrib.get("content-desc", "")
                    if tx in ("确定", "確定", "OK", "保存") or desc in ("保存", "Save") or "action_done" in rid or "save" in rid:
                        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.attrib.get("bounds", ""))
                        if m:
                            sh(f"input tap {(int(m[1])+int(m[3]))//2} {(int(m[2])+int(m[4]))//2}")
                            tapped = True
                            time.sleep(1.2)
                            break
            if not tapped:
                break
    finally:
        httpd.shutdown()

    print("6. Enabling Clash Meta External Controller (127.0.0.1:9090) for 2s real-time per-app metering...")
    if "9090" not in sh("ss -tln | grep 9090 || true"):
        sh("am startservice -a com.nenexu.vpnguard.PAUSE_60S -n com.nenexu.vpnguard/.VpnGuardService >/dev/null 2>&1 || true")
        sh("am start -n com.github.metacubex.clash.meta/com.github.kr328.clash.MainActivityAlias >/dev/null 2>&1; sleep 0.7")
        tap_node_text(dump_xml(), ("配置", "Profiles", "設定檔"))
        time.sleep(0.6)
        rt_prof = dump_xml()
        if rt_prof is not None:
            for n in rt_prof.iter("node"):
                if "NENEXU-V5" in n.attrib.get("text", ""):
                    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.attrib.get("bounds", ""))
                    if m:
                        sh(f"input tap {(int(m[1])+int(m[3]))//2} {(int(m[2])+int(m[4]))//2}; sleep 0.5")
                        break
        sh("input keyevent 4; sleep 0.5")
        tap_node_text(dump_xml(), ("设置", "Settings", "設定"))
        time.sleep(0.5)
        tap_node_text(dump_xml(), ("覆写", "Override", "覆寫"))
        time.sleep(0.5)
        sh("input swipe 600 1750 600 850 220; sleep 0.4")
        if not tap_node_text(dump_xml(), ("External Controller", "外部控制器")):
            sh("input swipe 600 1650 600 850 220; sleep 0.4")
            tap_node_text(dump_xml(), ("External Controller", "外部控制器"))
        time.sleep(0.45)
        rt_ed = dump_xml()
        if rt_ed is not None:
            for n in rt_ed.iter("node"):
                if "EditText" in n.attrib.get("class", ""):
                    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.attrib.get("bounds", ""))
                    if m:
                        dels = " ".join(["67"] * 22)
                        sh(f"input tap {(int(m[1])+int(m[3]))//2} {(int(m[2])+int(m[4]))//2}; sleep 0.2; input keyevent 123; input keyevent {dels}; input text '{LOCAL_9090}'; sleep 0.3")
                    break
            rt_ok = dump_xml()
            if rt_ok is not None:
                for n in rt_ok.iter("node"):
                    if n.attrib.get("resource-id", "").endswith("button1") or n.attrib.get("text", "") in ("确定", "確定", "OK"):
                        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.attrib.get("bounds", ""))
                        if m:
                            sh(f"input tap {(int(m[1])+int(m[3]))//2} {(int(m[2])+int(m[4]))//2}; sleep 0.35; input keyevent 4; sleep 0.3")
                        break

    sh(
        "am startservice -a com.nenexu.vpnguard.PAUSE_60S -n com.nenexu.vpnguard/.VpnGuardService >/dev/null 2>&1 || true; "
        "am start -a com.github.metacubex.clash.meta.action.STOP_CLASH -n com.github.metacubex.clash.meta/com.github.kr328.clash.ExternalControlActivity >/dev/null 2>&1 || true; "
        "sleep 0.6; "
        "am force-stop com.github.metacubex.clash.meta >/dev/null 2>&1 || true; "
        "sleep 0.6; "
        "am start -a com.github.metacubex.clash.meta.action.START_CLASH -n com.github.metacubex.clash.meta/com.github.kr328.clash.ExternalControlActivity >/dev/null; "
        "sleep 2.5",
        timeout=18,
    )

    tailnet_json_path = os.path.join(ROOT, "private", "tailnet_devices.json")
    tailnet_arg = ""
    if os.path.isfile(tailnet_json_path):
        b64_str = base64.b64encode(open(tailnet_json_path, "rb").read()).decode("ascii")
        tailnet_arg = f" --es tailnet_b64 '{b64_str}'"

    if args.quota_url:
        sh(f"am start -n com.nenexu.vpnguard/.MainActivity --es quota_sub_url '{args.quota_url}'{tailnet_arg} >/dev/null 2>&1")
    else:
        sh(f"am start -n com.nenexu.vpnguard/.MainActivity{tailnet_arg} >/dev/null 2>&1")

    print("\n7. Running closed-loop live verification...")
    sh("nohup sh -c 'curl -sS --limit-rate 45k https://gemini.google.com/ -o /dev/null; curl -sS --limit-rate 45k https://claude.ai/login -o /dev/null' >/dev/null 2>&1 &")
    time.sleep(3.0)
    print("   9090 Listener :", sh("ss -tln | grep 9090 || true"))
    print("   AI Exit IP    :", sh("curl -s -m 8 https://ipinfo.io/ip"))
    rt_final = dump_xml()
    if rt_final is not None:
        for n in rt_final.iter("node"):
            tx = n.attrib.get("text", "")
            if "实时内核级账本" in tx or "9090 内核叶子节点级三层账本" in tx or "五源出口雷达" in tx or "尚未接通" in tx:
                print("\n=== LIVE GUARD v2.3.0 SCREEN ===\n" + tx)
                break


if __name__ == "__main__":
    main()
