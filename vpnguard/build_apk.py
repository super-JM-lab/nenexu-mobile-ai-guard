#!/usr/bin/env python3
"""
Cross-platform zero-Gradle APK builder for NENEXU VPN Guard (v2.0.0+).
Discovers Android SDK (build-tools + platforms) and JDK automatically across Windows, macOS, and Linux.
"""
import glob
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.abspath(os.path.dirname(__file__))
MANIFEST = os.path.join(ROOT, "AndroidManifest.xml")
OUT = os.path.join(ROOT, "build")
if os.path.exists(OUT):
    shutil.rmtree(OUT)
os.makedirs(os.path.join(OUT, "classes"), exist_ok=True)
os.makedirs(os.path.join(OUT, "dex"), exist_ok=True)

manifest_txt = open(MANIFEST, encoding="utf-8").read()
m_ver = re.search(r'android:versionName="([^"]+)"', manifest_txt)
VER_NAME = m_ver.group(1) if m_ver else "2.0.0"

IS_WIN = platform.system() == "Windows"
EXE = ".exe" if IS_WIN else ""
BAT = ".bat" if IS_WIN else ""


def find_sdk() -> str:
    candidates = [
        os.environ.get("ANDROID_HOME", ""),
        os.environ.get("ANDROID_SDK_ROOT", ""),
        os.path.expanduser("~/Library/Android/sdk"),
        os.path.expanduser("~/Android/Sdk"),
        "/usr/local/lib/android/sdk",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk"),
        r"C:\Android\Sdk",
        r"D:\DevTools\Android\Sdk",
    ]
    for c in candidates:
        if c and os.path.isdir(os.path.join(c, "build-tools")) and os.path.isdir(os.path.join(c, "platforms")):
            return c
    raise SystemExit("ERROR: Android SDK not found. Set ANDROID_HOME (requires build-tools & platforms/android-33+).")


SDK = find_sdk()
bt_versions = sorted(os.listdir(os.path.join(SDK, "build-tools")))
plat_versions = sorted(
    [p for p in os.listdir(os.path.join(SDK, "platforms")) if p.startswith("android-")],
    key=lambda x: int(x.split("-")[1]) if x.split("-")[1].isdigit() else 0,
)
if not bt_versions or not plat_versions:
    raise SystemExit("ERROR: Android SDK requires at least one build-tools and platforms/android-XX package.")

BT = os.path.join(SDK, "build-tools", bt_versions[-1])
ANDROID_JAR = os.path.join(SDK, "platforms", plat_versions[-1], "android.jar")

java_home = os.environ.get("JAVA_HOME", "")
JAVAC = os.path.join(java_home, "bin", f"javac{EXE}") if java_home else shutil.which("javac")
KEYTOOL = os.path.join(java_home, "bin", f"keytool{EXE}") if java_home else shutil.which("keytool")
if not JAVAC or not KEYTOOL:
    raise SystemExit("ERROR: JDK (javac / keytool) not found. Install JDK 11+ or set JAVA_HOME.")


def run(cmd):
    print("RUN:", " ".join(cmd))
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr, file=sys.stderr)
        raise SystemExit(res.returncode)


java_files = glob.glob(os.path.join(ROOT, "src", "**", "*.java"), recursive=True)
run([JAVAC, "-encoding", "UTF-8", "--release", "11", "-cp", ANDROID_JAR, "-d", os.path.join(OUT, "classes"), *java_files])

class_files = glob.glob(os.path.join(OUT, "classes", "**", "*.class"), recursive=True)
run([os.path.join(BT, f"d8{BAT}"), "--lib", ANDROID_JAR, "--min-api", "26", "--output", os.path.join(OUT, "dex"), *class_files])

unaligned_apk = os.path.join(OUT, "unsigned.apk")
run([os.path.join(BT, f"aapt2{EXE}"), "link", "-I", ANDROID_JAR, "--manifest", MANIFEST, "-o", unaligned_apk])

with zipfile.ZipFile(unaligned_apk, "a", compression=zipfile.ZIP_DEFLATED) as zf:
    zf.write(os.path.join(OUT, "dex", "classes.dex"), "classes.dex")
    priv_tailnet_dir = os.path.join(os.path.dirname(ROOT), "private", "tailnet_directory.json")
    if os.path.isfile(priv_tailnet_dir):
        zf.write(priv_tailnet_dir, "assets/tailnet_directory.json")

aligned_apk = os.path.join(OUT, "aligned.apk")
run([os.path.join(BT, f"zipalign{EXE}"), "-f", "4", unaligned_apk, aligned_apk])

priv_dir = os.path.join(os.path.dirname(ROOT), "private")
os.makedirs(priv_dir, exist_ok=True)
ks = os.environ.get("ANDROID_SIGNING_KS") or os.path.join(priv_dir, "release-signing.jks")
ks_pass = os.environ.get("ANDROID_SIGNING_PASS") or "androidguard"
if not os.path.isfile(ks):
    run([
        KEYTOOL, "-genkeypair", "-v", "-keystore", ks, "-alias", "vpnguard",
        "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
        "-storepass", ks_pass, "-keypass", ks_pass,
        "-dname", "CN=NENEXU Mobile AI Guard, O=OpenSource, C=US",
    ])

versioned_apk = os.path.join(OUT, f"NENEXU-VPN-Guard-{VER_NAME}.apk")
latest_apk = os.path.join(OUT, "NENEXU-VPN-Guard-latest.apk")
run([
    os.path.join(BT, f"apksigner{BAT}"), "sign",
    "--ks", ks, "--ks-pass", f"pass:{ks_pass}", "--key-pass", f"pass:{ks_pass}",
    "--out", versioned_apk, aligned_apk,
])
shutil.copy2(versioned_apk, latest_apk)

print(f"SUCCESS: {versioned_apk} ({os.path.getsize(versioned_apk)} bytes)")
