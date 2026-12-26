#!/usr/bin/env python3
"""
NENEXU Unified Multi-Scenario AI Network Safety Verifier (Honest 4-State 7-Gate E2E Suite)
States: PASS | DEGRADED | UNVERIFIED | FAIL
- Zero false greens: circuit-breaker 503, NAS google.com.hk redirect, or missing ADB devices NEVER report PASS.
- Zero hardcoded private IPs or secrets: dynamically reads local runtime configuration & connected devices.
"""
import datetime
import json
import os
import re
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
BAD_PROXY_ASN_RE = re.compile(r"(AKILE|AS61112|Baxet|AS26383|M247|AS9009|Datacamp|AS60068)", re.I)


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


def probe_ipinfo_via_proxy(proxy_url: str, timeout: float = 6.0) -> dict:
    """Supports both http:// and socks5h:// via curl.exe or urllib, prioritizing ipwho.is over rate-limited ipinfo.io."""
    r1 = subprocess.run(
        ["curl.exe", "-4", "-sS", "--max-time", str(int(timeout)), "-A", "curl/8.7.1", "-x", proxy_url, "https://ipwho.is/"],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if r1.returncode == 0 and r1.stdout.strip().startswith("{"):
        try:
            d2 = json.loads(r1.stdout)
            if d2.get("ip") and d2.get("success") is not False:
                conn = d2.get("connection") or {}
                asn_s = f"AS{conn.get('asn')} " if conn.get("asn") else ""
                return {
                    "ip": str(d2.get("ip", "")).strip(),
                    "country": str(d2.get("country_code", "")).strip().upper(),
                    "region": str(d2.get("region", "")).strip(),
                    "city": str(d2.get("city", "")).strip(),
                    "org": f"{asn_s}{conn.get('org') or conn.get('isp') or ''}".strip(),
                }
        except Exception:
            pass

    # Check if proxy returned HTTP 503 circuit-breaker status
    r_hdr = subprocess.run(
        ["curl.exe", "-4", "-sS", "-D", "-", "-o", "NUL", "--max-time", "4", "-x", proxy_url, "https://chatgpt.com/cdn-cgi/trace"],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if "503" in r_hdr.stdout and ("circuit" in r_hdr.stdout.lower() or "service unavailable" in r_hdr.stdout.lower() or proxy_url.endswith((":18996", ":18997"))):
        raise RuntimeError("CIRCUIT_BREAKER_503")

    r2 = subprocess.run(
        ["curl.exe", "-4", "-sS", "--max-time", str(int(timeout)), "-A", "curl/8.7.1", "-x", proxy_url, "https://chatgpt.com/cdn-cgi/trace"],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if r2.returncode == 0 and "ip=" in r2.stdout:
        kv = dict(ln.split("=", 1) for ln in r2.stdout.splitlines() if "=" in ln)
        return {
            "ip": kv.get("ip", "").strip(),
            "country": kv.get("loc", "").strip().upper(),
            "region": "",
            "city": "",
            "org": "",
        }
    raise RuntimeError(f"PROBE_FAILED(rc={r2.returncode}, err={(r2.stderr or r1.stderr).strip()[:80]})")


def check_google_and_gemini_real(proxy_url: str, timeout: float = 8.0) -> dict:
    hdrs = subprocess.run(
        ["curl.exe", "-4", "-sS", "-D", "-", "-o", "NUL", "--max-time", str(int(timeout)), "-A", CHROME_UA, "-x", proxy_url, "https://www.google.com/"],
        capture_output=True, encoding="utf-8", errors="replace",
    ).stdout
    loc_lines = [l.strip() for l in hdrs.splitlines() if l.lower().startswith("location:")]
    status_lines = [l.strip() for l in hdrs.splitlines() if l.upper().startswith("HTTP/")]
    g_code = status_lines[-1].split()[1] if (status_lines and len(status_lines[-1].split()) > 1) else "000"
    loc = loc_lines[-1] if loc_lines else ""
    hk_redir = any(bad in loc.lower() for bad in ("google.com.hk", "pref=hkredirect", "google.cn"))

    gem_r = subprocess.run(
        ["curl.exe", "-4", "-sS", "-D", "-", "-o", "NUL", "--max-time", str(int(timeout + 2)), "-A", CHROME_UA, "-x", proxy_url, "https://gemini.google.com/app"],
        capture_output=True, encoding="utf-8", errors="replace",
    ).stdout
    gem_st = [l.strip() for l in gem_r.splitlines() if l.upper().startswith("HTTP/")]
    gem_code = gem_st[-1].split()[1] if (gem_st and len(gem_st[-1].split()) > 1) else "000"
    gem_loc = "\n".join(l.strip() for l in gem_r.splitlines() if l.lower().startswith("location:"))
    gem_faq = ("/faq" in gem_loc.lower() or "unsupported" in gem_loc.lower())

    rpc_code = subprocess.run(
        ["curl.exe", "-4", "-sS", "-o", "NUL", "-w", "%{http_code}", "--max-time", "8", "-A", CHROME_UA, "-x", proxy_url, "https://geminiweb-pa.clients6.google.com/"],
        capture_output=True, encoding="utf-8", errors="replace",
    ).stdout.strip()

    ok = (not hk_redir) and (g_code in ("200", "204", "301", "302")) and (gem_code == "200") and (not gem_faq) and (rpc_code not in ("000", ""))
    return {
        "ok": ok,
        "google_code": g_code,
        "hk_redirect": hk_redir,
        "location": loc[:80],
        "gemini_code": gem_code,
        "gemini_faq_blocked": gem_faq,
        "geminiweb_rpc_code": rpc_code,
    }


def check_ai_endpoints_real(proxy_url: str) -> dict:
    out = {}
    targets = (
        ("ChatGPT", "https://chatgpt.com/cdn-cgi/trace"),
        ("MuseHatch", "https://hatch-api.meta.ai/"),
        ("GeminiApp", "https://gemini.google.com/app"),
    )
    for name, url in targets:
        r = subprocess.run(
            ["curl.exe", "-4", "-L", "-sS", "-o", "NUL", "-w", "%{http_code}", "--max-time", "10", "-A", CHROME_UA, "-x", proxy_url, url],
            capture_output=True, encoding="utf-8", errors="replace",
        )
        out[name] = r.stdout.strip() or "000"
    return out


def query_mihomo_active_connections() -> list:
    try:
        pipes = [p for p in os.listdir("//./pipe") if "mihomo" in p.lower()]
    except Exception:
        pipes = []
    if not pipes:
        return []
    try:
        cv_rt = os.path.join(
            os.environ.get("APPDATA", ""),
            "io.github.clash-verge-rev.clash-verge-rev",
            "clash-verge.yaml",
        )
        sec = ""
        if os.path.isfile(cv_rt):
            m = re.search(r"(?m)^secret:\s*(.+)$", open(cv_rt, encoding="utf-8", errors="replace").read())
            if m:
                sec = m.group(1).strip().strip("'\"")
        req = (
            f"GET /connections HTTP/1.1\r\nHost: localhost\r\n"
            + (f"Authorization: Bearer {sec}\r\n" if sec else "")
            + "Connection: close\r\n\r\n"
        ).encode("utf-8")
        with open("//./pipe/" + pipes[0], "r+b", buffering=0) as f:
            f.write(req)
            chunks = []
            while True:
                b = f.read(65536)
                if not b:
                    break
                chunks.append(b)
        body = b"".join(chunks).decode("utf-8", errors="replace").split("\r\n\r\n", 1)[-1]
        i, j = body.find("{"), body.rfind("}")
        if i != -1 and j != -1:
            return json.loads(body[i : j + 1]).get("connections") or []
    except Exception:
        pass
    return []


def check_dns_1053_loopback_only() -> tuple:
    r = subprocess.run(["netstat", "-ano"], capture_output=True, encoding="utf-8", errors="replace", timeout=8)
    exposed = []
    loopback = []
    for ln in r.stdout.splitlines():
        if ":1053 " in ln:
            parts = ln.split()
            if len(parts) >= 2 and parts[1].endswith(":1053"):
                addr = parts[1]
                if addr.startswith(("0.0.0.0:", "[::]:", "*:")):
                    exposed.append(f"{parts[0]}:{addr}")
                elif addr.startswith("127.0.0.1:"):
                    loopback.append(f"{parts[0]}:{addr}")
    return (len(exposed) == 0), {"loopback": sorted(set(loopback)), "exposed": sorted(set(exposed))}


def run_all_safety_gates() -> dict:
    hl = load_json_opt(os.path.join(PANEL_DIR, "local_homelab.json"), {})
    wh = load_json_opt(os.path.join(PANEL_DIR, "us_workhorse_nodes.json"), [])
    ledger = load_json_opt(os.path.join(PANEL_DIR, "pc_lane_ledger.json"), {})
    pref_region = str(hl.get("preferred_us_region") or "").strip()

    results = []

    def record(gate: str, status: str, detail: str):
        assert status in ("PASS", "DEGRADED", "UNVERIFIED", "FAIL")
        results.append({"gate": gate, "status": status, "ok": status == "PASS", "detail": detail})

    # Gate 1: PC Single-Exit Atomic Consistency + Active Mihomo Socket Audit
    ports_to_check = [(30808, "http"), (7897, "http")]
    if tcp_listening(LH, 18989):
        ports_to_check.append((18989, "socks5h"))
    for opt_p in (18996, 18997):
        if tcp_listening(LH, opt_p):
            ports_to_check.append((opt_p, "http"))

    port_ips = {}
    port_meta = {}
    g1_fail = False
    g1_degraded = False
    for p, scheme in ports_to_check:
        try:
            info = probe_ipinfo_via_proxy(f"{scheme}://{LH}:{p}")
            port_ips[p] = info.get("ip", "")
            port_meta[p] = info
        except Exception as e:
            if p in (18996, 18997) and "CIRCUIT_BREAKER_503" in str(e):
                port_ips[p] = "CIRCUIT_BREAKER_503"
                g1_degraded = True
            else:
                port_ips[p] = f"ERR:{e}"
                g1_fail = True

    live_ips = {v for v in port_ips.values() if not str(v).startswith(("CIRCUIT_BREAKER", "ERR:"))}
    has_nas_loopback_in_pc_wh = any("TrueNAS" in str(n.get("name", "")) for n in (wh if isinstance(wh, list) else []))

    bad_active_sockets = []
    for c in query_mihomo_active_connections():
        md = c.get("metadata") or {}
        host = str(md.get("host") or md.get("sniffHost") or "").lower()
        proc = str(md.get("process") or md.get("processPath") or "").lower()
        chains = [str(x) for x in (c.get("chains") or [])]
        chain_s = "->".join(chains)
        is_ai_sock = any(t in host for t in ("gemini.google", "clients6.google", "chatgpt.com", "openai.com", "muse.ai", "meta.ai", "metaaivm.com")) or any(
            p_t in proc for p_t in ("gemini.exe", "chatgpt.exe", "muse.root.exe")
        )
        if is_ai_sock and any(bad_c in chain_s for bad_c in ("DIRECT", "TrueNAS", "CN-Domestic", "HK-Finance")):
            bad_active_sockets.append(f"{proc or host}:{chain_s}")

    if g1_fail or len(live_ips) != 1 or has_nas_loopback_in_pc_wh or bad_active_sockets:
        g1_st = "FAIL"
    elif g1_degraded:
        g1_st = "DEGRADED"
    else:
        g1_st = "PASS"
    record(
        "Gate 1 · PC 全端口单一出口与活跃套接字一致性 (熔断绝不假绿)",
        g1_st,
        f"ports={port_ips} | bad_ai_sockets={len(bad_active_sockets)} | no_nas_loopback={not has_nas_loopback_in_pc_wh}",
    )

    # Gate 2: Real HTTP Status Verification for Google / Gemini / GeminiWeb-PA RPC / ChatGPT / Muse Hatch
    try:
        gg = check_google_and_gemini_real(f"http://{LH}:7897")
        ai_codes = check_ai_endpoints_real(f"http://{LH}:7897")
        chatgpt_ok = ai_codes.get("ChatGPT") == "200"
        gemini_ok = ai_codes.get("GeminiApp") == "200" and gg["ok"]
        muse_ok = ai_codes.get("MuseHatch", "000") not in ("000", "")
        g2_st = "PASS" if (chatgpt_ok and gemini_ok and muse_ok) else "FAIL"
        record(
            "Gate 2 · PC 核心 AI 真实状态码与 Google/Clients6 零送港门禁",
            g2_st,
            f"google={gg['google_code']}(hk_redir={gg['hk_redirect']}) gemini={gg['gemini_code']}(faq={gg['gemini_faq_blocked']}) clients6_rpc={gg['geminiweb_rpc_code']} ai={ai_codes}",
        )
    except Exception as e:
        record("Gate 2 · PC 核心 AI 真实状态码与 Google/Clients6 零送港门禁", "FAIL", str(e))

    # Gate 3: US State-Lock, Clean Non-Proxy ASN & Loopback-Only DNS :1053 Gate
    m7897 = port_meta.get(7897) or {}
    reg_now = str(m7897.get("region") or "")
    org_now = str(m7897.get("org") or "")
    country_now = str(m7897.get("country") or "")
    bad_asn = bool(org_now and BAD_PROXY_ASN_RE.search(org_now))
    dns_ok, dns_detail = check_dns_1053_loopback_only()
    state_ok = (country_now == "US") and (not pref_region or reg_now.lower() == pref_region.lower())
    if not state_ok or bad_asn or not dns_ok:
        g3_st = "FAIL"
    elif not org_now:
        g3_st = "DEGRADED"
    else:
        g3_st = "PASS"
    record(
        "Gate 3 · 同州锚定、运营商纯净 ASN 与 127.0.0.1:1053 防暴露门禁",
        g3_st,
        f"country={country_now} region={reg_now}(want={pref_region or 'US'}) org={org_now}(bad_asn={bad_asn}) dns_1053_safe={dns_ok}({dns_detail['loopback']}, exposed={dns_detail['exposed']})",
    )

    # Gate 4: Claude (:7898) Fail-Closed Anti-Ban Gate (Fixed Inverted Logic!)
    resi_expired = bool(((ledger.get("quota_cache") or {}).get("is_expired", False)))
    if tcp_listening(LH, 7898):
        if resi_expired:
            try:
                leak_info = probe_ipinfo_via_proxy(f"http://{LH}:7898", timeout=4.0)
                leaked_ip = leak_info.get("ip", "")
                if leaked_ip:
                    record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "FAIL", f"LEAKED while residential expired -> {leaked_ip}")
                else:
                    record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "PASS", "住宅到期状态下返回空出口，严格阻断")
            except Exception:
                record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "PASS", "住宅到期状态下已严格 Fail-Closed 阻断，0 流量漏入任何公网 IP")
        else:
            try:
                r7898 = probe_ipinfo_via_proxy(f"http://{LH}:7898", timeout=5.0)
                ip7898 = r7898.get("ip", "")
                ok_7898 = bool(ip7898) and (ip7898 != port_ips.get(7897)) and (r7898.get("country") == "US")
                record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "PASS" if ok_7898 else "FAIL", f"resi_active ip={ip7898} org={r7898.get('org')}")
            except Exception as e:
                record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "FAIL", f"住宅有效期内 :7898 无法连通: {e}")
    else:
        record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "PASS" if resi_expired else "DEGRADED", ":7898 未监听")

    # Gate 5: Windows NCSI, Battery-Safe :18989 Task & Fresh In-Memory Patrol Daemon Gate
    op_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        ncsi = op_direct.open("http://www.msftconnecttest.com/connecttest.txt", timeout=4.0).read().decode("utf-8", "replace").strip()
        ncsi_ok = (ncsi == "Microsoft Connect Test")
    except Exception as e:
        ncsi = f"ERR:{e}"
        ncsi_ok = False

    batt_safe = True
    if os.name == "nt":
        r_xml = subprocess.run(["schtasks", "/query", "/tn", r"\NENEXU-MobileSync-18989-Bridge", "/xml"], capture_output=True, encoding="utf-8", errors="replace")
        if r_xml.returncode == 0 and "<StopIfGoingOnBatteries>true</StopIfGoingOnBatteries>" in r_xml.stdout:
            batt_safe = False

    daemon_fresh = True
    daemon_note = "ok"
    patrol_py = os.path.join(PANEL_DIR, "Patrol-QuotaGuard.py")
    if os.name == "nt" and os.path.isfile(patrol_py):
        mt = os.path.getmtime(patrol_py)
        ps_cmd = (
            "Get-CimInstance Win32_Process | Where-Object { ($_.Name -like 'python*') -and ($_.CommandLine -like '*Patrol-QuotaGuard.py*--daemon*') } "
            "| Select-Object ProcessId,@{N='Epoch';E={[int][double]::Parse((Get-Date $_.CreationDate.ToUniversalTime() -UFormat %s))}} | ConvertTo-Json -Compress"
        )
        r_dm = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, encoding="utf-8", errors="replace", timeout=8)
        raw_dm = r_dm.stdout.strip()
        if not raw_dm:
            daemon_fresh = False
            daemon_note = "no_daemon_running"
        else:
            obj_dm = json.loads(raw_dm)
            procs = obj_dm if isinstance(obj_dm, list) else [obj_dm]
            newest_ep = max(int(p.get("Epoch") or 0) for p in procs)
            if newest_ep + 30 < int(mt):
                daemon_fresh = False
                daemon_note = f"stale_pid(proc_epoch={newest_ep} < file_mtime={int(mt)})"
            else:
                daemon_note = f"fresh_pid={procs[-1].get('ProcessId')}"

    g5_st = "PASS" if (ncsi_ok and batt_safe and daemon_fresh) else ("FAIL" if not ncsi_ok else "DEGRADED")
    record(
        "Gate 5 · Windows NCSI 直连、拔电出差保活与守护进程热同步门禁",
        g5_st,
        f"ncsi={ncsi_ok} | task_18989_battery_safe={batt_safe} | daemon={daemon_note}",
    )

    # Gate 6: Dual-TrueNAS 24x7 Standby, Zero-Trust Cross-Cabin 403 & Real NAS Exit Quality Gate
    nas_urls = [u for u in (hl.get("own_nas_cabin_save_urls") or []) if isinstance(u, str) and u.startswith("http")]
    if nas_urls:
        nas_statuses = []
        g6_fail = False
        g6_degraded = False
        for su in nas_urls:
            p = urllib.parse.urlparse(su)
            host_n = p.hostname
            jm_web = f"{p.scheme}://{host_n}:18988/"
            fr_health = f"{p.scheme}://{host_n}:28988/api/health"
            fr_root = f"{p.scheme}://{host_n}:28988/"
            fr_save = f"{p.scheme}://{host_n}:28988/save"
            nas_socks = f"socks5h://{host_n}:18989"
            try:
                c1 = op_direct.open(jm_web, timeout=4.0).status
                fr_j = json.loads(op_direct.open(fr_health, timeout=4.0).read().decode("utf-8", "replace"))
                fr_st = (fr_j.get("active") or {}).get("status", "")

                # Zero-Trust test: owner admin IP MUST get 403 on friend console root & /save!
                fr_root_code = subprocess.run(
                    ["curl.exe", "-sS", "-o", "NUL", "-w", "%{http_code}", "--max-time", "4", "--noproxy", "*", fr_root],
                    capture_output=True, encoding="utf-8", errors="replace",
                ).stdout.strip()
                fr_save_code = subprocess.run(
                    ["curl.exe", "-sS", "-X", "POST", "-d", "sub_url=https://example.com/sub", "-o", "NUL", "-w", "%{http_code}", "--max-time", "4", "--noproxy", "*", fr_save],
                    capture_output=True, encoding="utf-8", errors="replace",
                ).stdout.strip()
                zt_ok = (fr_root_code == "403" and fr_save_code == "403")
                if c1 != 200 or not zt_ok:
                    g6_fail = True

                # Real NAS :18989 exit quality probe
                nas_geo = probe_ipinfo_via_proxy(nas_socks, timeout=8.0)
                nas_gg = check_google_and_gemini_real(nas_socks, timeout=8.0)
                nas_bad_asn = bool(nas_geo.get("org") and BAD_PROXY_ASN_RE.search(nas_geo["org"]))
                if nas_geo.get("country") != "US" or not nas_geo.get("ip"):
                    g6_fail = True
                elif nas_gg["hk_redirect"] or nas_bad_asn or nas_gg["gemini_code"] != "200":
                    g6_degraded = True
                nas_statuses.append(
                    f"{host_n}:jm={c1},zt_403={fr_root_code}/{fr_save_code},exit={nas_geo.get('ip')}({nas_geo.get('org') or nas_geo.get('country')}),hk_redir={nas_gg['hk_redirect']},gemini={nas_gg['gemini_code']},friend={fr_st}"
                )
            except Exception as e:
                g6_fail = True
                nas_statuses.append(f"{host_n}:ERR({e})")

        g6_st = "FAIL" if g6_fail else ("DEGRADED" if g6_degraded else "PASS")
        record("Gate 6 · 双地 TrueNAS 24x7 真实出口信誉与双舱零信任 403 门禁", g6_st, " | ".join(nas_statuses))
    else:
        record("Gate 6 · 双地 TrueNAS 24x7 真实出口信誉与双舱零信任 403 门禁", "UNVERIFIED", "未配置 own_nas_cabin_save_urls")

    # Gate 7: Connected Android ADB Mobile/Tablet Full Split-Exit & High-Inertia Gate
    try:
        adb_out = subprocess.run(["adb", "devices"], capture_output=True, encoding="utf-8", errors="replace", timeout=5).stdout.splitlines()
        serials = [ln.split()[0] for ln in adb_out[1:] if "\tdevice" in ln]
    except Exception:
        serials = []

    if not serials:
        record("Gate 7 · 移动/平板 ADB 真机同源 IP 与 Clients6 防双出口门禁", "UNVERIFIED", "当前无在线 ADB 设备")
    else:
        mob_reports = []
        g7_fail = False
        g7_unverified = False
        for ser in serials:
            ver = subprocess.run(["adb", "-s", ser, "shell", "curl -sS -m 3 http://127.0.0.1:9090/version"], capture_output=True, encoding="utf-8", errors="replace").stdout.strip()
            if not ver.startswith("{"):
                g7_unverified = True
                mob_reports.append(f"{ser}:no_clash_9090")
                continue

            rules_raw = subprocess.run(["adb", "-s", ser, "shell", "curl -sS -m 4 http://127.0.0.1:9090/rules"], capture_output=True, encoding="utf-8", errors="replace").stdout
            has_gq = "googlequicksearchbox" in rules_raw
            has_c6 = ("clients6.google.com" in rules_raw and "美区全量AI通杀仓" in rules_raw)

            px_raw = subprocess.run(["adb", "-s", ser, "shell", "curl -sS -m 4 http://127.0.0.1:9090/proxies"], capture_output=True, encoding="utf-8", errors="replace").stdout
            ai_now = ""
            try:
                px_map = json.loads(px_raw).get("proxies") or {}
                ai_now = (px_map.get("🤖 美区全量AI通杀仓") or {}).get("now", "")
            except Exception:
                pass

            ip_raw = subprocess.run(["adb", "-s", ser, "shell", "curl -4 -sS -m 8 -x http://127.0.0.1:7890 https://chatgpt.com/cdn-cgi/trace"], capture_output=True, encoding="utf-8", errors="replace").stdout
            kv_m = dict(ln.split("=", 1) for ln in ip_raw.splitlines() if "=" in ln)
            mob_ip = kv_m.get("ip", "ERR").strip()

            g_hdr = subprocess.run(["adb", "-s", ser, "shell", "curl -4 -sS -D - -o /dev/null -m 8 -x http://127.0.0.1:7890 https://www.google.com/"], capture_output=True, encoding="utf-8", errors="replace").stdout
            no_hk_redir = ("google.com.hk" not in g_hdr.lower() and "pref=hkredirect" not in g_hdr.lower() and "HTTP/" in g_hdr.upper())

            gem_code = subprocess.run(["adb", "-s", ser, "shell", "curl -4 -L -sS -o /dev/null -w '%{http_code}' -m 10 -x http://127.0.0.1:7890 https://gemini.google.com/app"], capture_output=True, encoding="utf-8", errors="replace").stdout.strip().strip("'")

            # Active backend RPC split-exit probe: fire geminiweb-pa.clients6.google.com & verify active/closed chain is NOT DIRECT!
            c6_code = subprocess.run(["adb", "-s", ser, "shell", "curl -4 -sS -o /dev/null -w '%{http_code}' -m 8 -x http://127.0.0.1:7890 https://geminiweb-pa.clients6.google.com/"], capture_output=True, encoding="utf-8", errors="replace").stdout.strip().strip("'")
            conns_raw = subprocess.run(["adb", "-s", ser, "shell", "curl -sS -m 4 http://127.0.0.1:9090/connections"], capture_output=True, encoding="utf-8", errors="replace").stdout
            c6_leaked_direct = False
            try:
                for mc in (json.loads(conns_raw).get("connections") or []):
                    mh = str((mc.get("metadata") or {}).get("host") or "").lower()
                    mch = "->".join(str(x) for x in (mc.get("chains") or []))
                    if "clients6.google.com" in mh and ("DIRECT" in mch or "全球日常出海仓" in mch or "本地与国内直连" in mch):
                        c6_leaked_direct = True
            except Exception:
                pass

            this_ok = (
                has_gq
                and has_c6
                and (not c6_leaked_direct)
                and (c6_code not in ("000", ""))
                and no_hk_redir
                and (gem_code == "200")
                and (mob_ip == port_ips.get(7897))
            )
            if not this_ok:
                g7_fail = True
            mob_reports.append(
                f"{ser}:ip={mob_ip},now={ai_now},qsb={has_gq},c6_rule={has_c6},c6_rpc={c6_code}(leak={c6_leaked_direct}),no_hk={no_hk_redir},gemini={gem_code}"
            )
        g7_st = "FAIL" if g7_fail else ("UNVERIFIED" if g7_unverified else "PASS")
        record("Gate 7 · 移动/平板 ADB 真机同源 IP 与 Clients6 防双出口门禁", g7_st, " | ".join(mob_reports))

    statuses = [r["status"] for r in results]
    if "FAIL" in statuses:
        overall = "FAIL"
    elif "DEGRADED" in statuses:
        overall = "DEGRADED"
    elif "UNVERIFIED" in statuses:
        overall = "UNVERIFIED"
    else:
        overall = "PASS"

    return {
        "overall_status": overall,
        "all_passed": overall == "PASS",
        "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "results": results,
    }


if __name__ == "__main__":
    rep = run_all_safety_gates()
    for r in rep["results"]:
        print(f"[{r['status']}] {r['gate']} -> {r['detail']}")
    print("OVERALL_STATUS:", rep["overall_status"])
    if rep["overall_status"] == "PASS":
        sys.exit(0)
    elif rep["overall_status"] in ("DEGRADED", "UNVERIFIED"):
        sys.exit(2)
    else:
        sys.exit(1)
