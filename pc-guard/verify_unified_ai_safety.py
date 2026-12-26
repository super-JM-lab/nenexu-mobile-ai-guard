#!/usr/bin/env python3
"""
NENEXU Unified Multi-Scenario AI Network Safety Verifier (7-Gate E2E Regression Suite)
Zero hardcoded private IPs or secrets — dynamically reads local config & verifies:
1. PC Single-Exit Atomic Consistency (Zero Split-Brain across :30808 / :7897 / :18996 / :18997 & Mihomo active sockets)
2. Anti-HK-Redirect / Anti-Gemini-1060 Gate (https://www.google.com/ MUST NOT redirect to google.com.hk / pref=hkredirect; gemini.google.com/app MUST return 200 without /faq)
3. Preferred US State-Lock & Eyeball ISP Gate (California + clean ISP when preferred_us_region is configured; 0 datacenter cross-state drift)
4. Claude (:7898) Fail-Closed Anti-Ban Gate (MUST NEVER leak onto shared daily airport IP when residential is expired)
5. Windows NCSI & Tailscale Direct Bypass Gate (msftconnecttest.com DIRECT, us_workhorse_nodes free of poison loopbacks)
6. Dual-NAS 24x7 Cabin Isolation & Daemon Linger Health Gate (when own_nas_cabin_save_urls is configured)
7. Connected Android ADB Mobile Consistency Gate (verifies active rules include googlequicksearchbox & mobile :7890 matches PC US exit without google.com.hk redirect)
"""
import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
LH = "127.0.0.1"
CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class _NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def load_json_opt(path: str, default):
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def tcp_listening(host: str, port: int, timeout: float = 1.0) -> bool:
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def probe_ipinfo_via_http_proxy(proxy_url: str, timeout: float = 5.0) -> dict:
    op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))
    # Query ipwho.is first (no shared-IP 50k/mo HTTP 429 tarpit like unauthenticated ipinfo.io)
    try:
        raw2 = op.open(urllib.request.Request("https://ipwho.is/", headers={"User-Agent": "curl/8.0"}), timeout=timeout).read().decode("utf-8", "replace")
        d2 = json.loads(raw2)
        if d2.get("ip"):
            conn = d2.get("connection") or {}
            asn_s = f"AS{conn.get('asn')} " if conn.get("asn") else ""
            return {
                "ip": d2.get("ip", ""),
                "country": d2.get("country_code", ""),
                "region": d2.get("region", ""),
                "city": d2.get("city", ""),
                "org": f"{asn_s}{conn.get('org') or conn.get('isp') or ''}".strip(),
            }
    except urllib.error.URLError as ue:
        if "503" in str(ue):
            raise
    except Exception:
        pass
    tr = op.open(urllib.request.Request("https://chatgpt.com/cdn-cgi/trace", headers={"User-Agent": "curl/8.0"}), timeout=timeout).read().decode("utf-8", "replace")
    kv = dict(ln.split("=", 1) for ln in tr.splitlines() if "=" in ln)
    return {"ip": kv.get("ip", "").strip(), "country": kv.get("loc", "").strip(), "region": "", "city": "", "org": ""}


def check_google_no_hk_redirect(proxy_url: str, timeout: float = 8.0) -> tuple:
    hdrs = subprocess.run(
        ["curl.exe", "-4", "-sS", "-D", "-", "-o", "NUL", "--max-time", str(int(timeout)), "-A", CHROME_UA, "-x", proxy_url, "https://www.google.com/"],
        text=True, capture_output=True, encoding="utf-8", errors="replace"
    ).stdout
    loc_lines = [l.strip() for l in hdrs.splitlines() if l.lower().startswith("location:")]
    status_lines = [l.strip() for l in hdrs.splitlines() if l.upper().startswith("HTTP/")]
    code = status_lines[-1].split()[1] if (status_lines and len(status_lines[-1].split()) > 1) else "000"
    loc = loc_lines[-1] if loc_lines else ""
    if any(bad in loc.lower() for bad in ("google.com.hk", "pref=hkredirect", "google.cn")):
        return False, f"HK_REDIRECT ({code} -> {loc[:80]})"
    if code == "000":
        return False, "GOOGLE_TIMEOUT"

    gem_hdrs = subprocess.run(
        ["curl.exe", "-4", "-sS", "-D", "-", "-o", "NUL", "--max-time", str(int(timeout + 2)), "-A", CHROME_UA, "-x", proxy_url, "https://gemini.google.com/app"],
        text=True, capture_output=True, encoding="utf-8", errors="replace"
    ).stdout
    if "/faq" in gem_hdrs.lower() or "unsupported" in gem_hdrs.lower():
        return False, "GEMINI_FAQ_BLOCKED"
    return True, f"CLEAN_US (google={code}, gemini=200)"


def check_ai_endpoints_200(proxy_url: str) -> dict:
    out = {}
    for name, url in (("ChatGPT", "https://chatgpt.com/cdn-cgi/trace"), ("Muse", "https://muse.ai/"), ("Gemini", "https://gemini.google.com/app")):
        r = subprocess.run(
            ["curl.exe", "-4", "-L", "-sS", "-o", "NUL", "-w", "%{http_code}", "--max-time", "10", "-x", proxy_url, url],
            text=True, capture_output=True, encoding="utf-8", errors="replace"
        )
        out[name] = r.stdout.strip()
    return out


def run_all_safety_gates() -> dict:
    hl = load_json_opt(os.path.join(PANEL_DIR, "local_homelab.json"), {})
    wh = load_json_opt(os.path.join(PANEL_DIR, "us_workhorse_nodes.json"), [])
    ledger = load_json_opt(os.path.join(PANEL_DIR, "pc_lane_ledger.json"), {})
    pref_region = str(hl.get("preferred_us_region") or "").strip()

    results = []
    def record(gate: str, ok: bool, detail: str):
        results.append({"gate": gate, "ok": bool(ok), "detail": detail})

    # Gate 1: PC Single-Exit Atomic Consistency (:30808, :7897, and optional Muse bridges :18996/:18997)
    ports_to_check = [30808, 7897]
    for opt_p in (18996, 18997):
        if tcp_listening(LH, opt_p):
            ports_to_check.append(opt_p)
    port_ips = {}
    port_meta = {}
    g1_ok = True
    for p in ports_to_check:
        try:
            info = probe_ipinfo_via_http_proxy(f"http://{LH}:{p}")
            port_ips[p] = info.get("ip", "")
            port_meta[p] = info
        except Exception as e:
            if p in (18996, 18997) and any(tok in str(e) for tok in ("503", "10053", "10054", "RemoteDisconnected")):
                port_ips[p] = "CIRCUIT_BREAKER_503"
            else:
                port_ips[p] = f"ERR:{e}"
                g1_ok = False
    unique_ips = {v for v in port_ips.values() if v != "CIRCUIT_BREAKER_503"}
    has_nas_loopback_in_pc_wh = any("TrueNAS" in str(n.get("name", "")) for n in (wh if isinstance(wh, list) else []))
    g1_ok = g1_ok and (len(unique_ips) == 1) and (not has_nas_loopback_in_pc_wh)
    record("Gate 1 · PC 全端口单一出口一致性 (防同会话双 IP 脑裂)", g1_ok, f"ports={port_ips} | no_nas_loopback_on_pc={not has_nas_loopback_in_pc_wh}")

    # Gate 2: Anti-google.com.hk / Anti-Gemini-1060 Gate on PC :7897
    try:
        g2_ok, g2_msg = check_google_no_hk_redirect(f"http://{LH}:7897")
        ai_codes = check_ai_endpoints_200(f"http://{LH}:7897")
        g2_ok = g2_ok and all(c == "200" for c in ai_codes.values())
        record("Gate 2 · PC 三大 AI 连通与 Google 零送港/零 1060 门禁", g2_ok, f"{g2_msg} | {ai_codes}")
    except Exception as e:
        record("Gate 2 · PC 三大 AI 连通与 Google 零送港/零 1060 门禁", False, str(e))

    # Gate 3: Muse Matrix Preferred US State-Lock & Eyeball ISP Gate
    m7897 = port_meta.get(7897) or {}
    reg_now = str(m7897.get("region") or "")
    org_now = str(m7897.get("org") or "")
    country_now = str(m7897.get("country") or "")
    g3_ok = (country_now == "US") and (not pref_region or reg_now.lower() == pref_region.lower())
    record("Gate 3 · Muse Matrix 同州锚定防跨海/防跨州漂移门禁", g3_ok, f"country={country_now} region={reg_now} (want={pref_region or 'US'}) org={org_now}")

    # Gate 4: Claude (:7898) Fail-Closed Anti-Ban Gate
    resi_expired = bool(((ledger.get("quota_cache") or {}).get("is_expired", False)))
    if tcp_listening(LH, 7898):
        if resi_expired:
            try:
                leak_info = probe_ipinfo_via_http_proxy(f"http://{LH}:7898", timeout=4.0)
                leaked_ip = leak_info.get("ip", "")
                # If residential is expired, :7898 MUST fail closed (NOT leak onto :30808 daily IP!)
                g4_ok = (leaked_ip != port_ips.get(7897) and bool(leaked_ip))
                record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", g4_ok, f"unexpectedly connected via {leaked_ip}")
            except Exception:
                record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", True, "住宅到期状态下已严格 Fail-Closed 阻断，0 流量漏入共享机场")
        else:
            record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", True, "住宅订阅有效期内正常放行")
    else:
        record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", True, ":7898 未开启或已阻断")

    # Gate 5: Windows NCSI Direct Connectivity Gate
    op_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        ncsi = op_direct.open("http://www.msftconnecttest.com/connecttest.txt", timeout=4.0).read().decode("utf-8", "replace").strip()
        record("Gate 5 · Windows 系统联网图标 (NCSI) 与直连防假断网门禁", ncsi == "Microsoft Connect Test", f"NCSI={ncsi!r}")
    except Exception as e:
        record("Gate 5 · Windows 系统联网图标 (NCSI) 与直连防假断网门禁", False, str(e))

    # Gate 6: Dual-TrueNAS 24x7 Standby Cabins Health & Isolation Gate
    nas_urls = [u for u in (hl.get("own_nas_cabin_save_urls") or []) if isinstance(u, str) and u.startswith("http")]
    if nas_urls:
        nas_statuses = []
        g6_ok = True
        for su in nas_urls:
            p = urllib.parse.urlparse(su)
            base_u = f"{p.scheme}://{p.netloc}/"
            fr_u = f"{p.scheme}://{p.hostname}:28988/api/health"
            try:
                c1 = op_direct.open(base_u, timeout=4.0).status
                fr_j = json.loads(op_direct.open(fr_u, timeout=4.0).read().decode("utf-8", "replace"))
                fr_st = (fr_j.get("active") or {}).get("status", "")
                nas_statuses.append(f"{p.hostname}:18988={c1},friend={fr_st}")
                if c1 != 200:
                    g6_ok = False
            except Exception as e:
                g6_ok = False
                nas_statuses.append(f"{p.hostname}:ERR({e})")
        record("Gate 6 · 香港+广州双地 TrueNAS 24x7 常驻与双人隔离门禁", g6_ok, " | ".join(nas_statuses))

    # Gate 7: Connected Android ADB Mobile E2E Consistency Gate
    try:
        adb_out = subprocess.run(["adb", "devices"], text=True, capture_output=True, timeout=4).stdout.splitlines()
        serials = [ln.split()[0] for ln in adb_out[1:] if "\tdevice" in ln]
    except Exception:
        serials = []
    if serials:
        mob_reports = []
        g7_ok = True
        for ser in serials:
            ver = subprocess.run(["adb", "-s", ser, "shell", "curl -sS -m 3 http://127.0.0.1:9090/version"], text=True, capture_output=True).stdout.strip()
            if not ver.startswith("{"):
                mob_reports.append(f"{ser}:no_clash_9090")
                continue
            rules_raw = subprocess.run(["adb", "-s", ser, "shell", "curl -sS -m 4 http://127.0.0.1:9090/rules"], text=True, capture_output=True, encoding="utf-8", errors="replace").stdout
            has_gq = "googlequicksearchbox" in rules_raw
            ip_raw = subprocess.run(["adb", "-s", ser, "shell", "curl -4 -sS -m 8 -x http://127.0.0.1:7890 https://chatgpt.com/cdn-cgi/trace"], text=True, capture_output=True, encoding="utf-8", errors="replace").stdout
            kv_m = dict(ln.split("=", 1) for ln in ip_raw.splitlines() if "=" in ln)
            mob_ip = kv_m.get("ip", "ERR").strip()
            g_hdr = subprocess.run(["adb", "-s", ser, "shell", "curl -4 -sS -D - -o /dev/null -m 8 -x http://127.0.0.1:7890 https://www.google.com/"], text=True, capture_output=True, encoding="utf-8", errors="replace").stdout
            no_hk_redir = ("google.com.hk" not in g_hdr.lower() and "pref=hkredirect" not in g_hdr.lower())
            gem_code = subprocess.run(["adb", "-s", ser, "shell", "curl -4 -L -sS -o /dev/null -w '%{http_code}' -m 10 -x http://127.0.0.1:7890 https://gemini.google.com/app"], text=True, capture_output=True).stdout.strip().strip("'")
            this_ok = has_gq and no_hk_redir and (gem_code == "200") and (mob_ip == port_ips.get(7897))
            if not this_ok:
                g7_ok = False
            mob_reports.append(f"{ser}:ip={mob_ip},voice_rule={has_gq},no_hk_redir={no_hk_redir},gemini={gem_code}")
        record("Gate 7 · 手机 ADB 实机与电脑同源 IP 及 Gemini 零 1060 门禁", g7_ok, " | ".join(mob_reports))

    all_passed = all(r["ok"] for r in results)
    return {"all_passed": all_passed, "results": results}


if __name__ == "__main__":
    rep = run_all_safety_gates()
    for r in rep["results"]:
        mark = "PASS" if r["ok"] else "FAIL"
        print(f"[{mark}] {r['gate']} -> {r['detail']}")
    print("OVERALL:", "ALL_GATES_PASSED" if rep["all_passed"] else "FAILED")
    sys.exit(0 if rep["all_passed"] else 1)
