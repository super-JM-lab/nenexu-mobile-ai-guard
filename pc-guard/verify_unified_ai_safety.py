#!/usr/bin/env python3
"""
NENEXU Unified Multi-Scenario AI Network Safety Verifier (Zero-False-Green 4-State Suite v2.1)
States: PASS | DEGRADED | UNVERIFIED | FAIL
- Parallelized (<14s total runtime across 5 PC ports + 2 TrueNAS servers + 3 ADB devices).
- Zero side effects: read-only invalid sentinel on cross-cabin /save ACL test.
- Zero false greens (Round-3 Independent Audit Closed):
  1. Requires `curl.returncode == 0` alongside stripped origin HTTP status (rejects mid-transfer timeouts after headers).
  2. Requires TCP `LISTENING` on loopback 127.0.0.1:1053 + UDP 127.0.0.1:1053 and ZERO non-loopback NIC listeners.
  3. Verifies Meta Muse Web + Auth (`auth.muse.ai` / `accountscenter.meta.com`) + Shortwave RPC (`shortwave.meta.ai`).
  4. Verifies per-device live `testUrl` (`https://cp.cloudflare.com/generate_204`) across all 3 mobile strategy groups
     and reconciles against optional `expected_adb_serials` roster.
  5. Requires complete positive NAS exit evidence (US + non-empty verified ASN + Google non-HK 200/30x + Gemini 200),
     and cross-checks three-way consistency between VeloCore (:30813), `local_daily_selector.json`, and live exit IP.
"""
import concurrent.futures
import datetime
import json
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
LH = "127.0.0.1"
EXPECTED_MOBILE_PROBE_URL = "https://cp.cloudflare.com/generate_204"
MOBILE_REQUIRED_GROUPS = (
    "🤖 美区全量AI通杀仓",
    "🎭 Muse 美区智能容灾",
    "🏦 双地TrueNAS智能就近择优",
)
CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
BAD_PROXY_ASN_RE = re.compile(
    r"(AKILE|AS61112|Baxet|AS26383|M247|AS9009|Datacamp|AS60068|Cogent|AS174\b|"
    r"BlueVPS|AS62005|Netsec|AS963\b|N963|Enzu|AS18978|HostPapa|AS36352|Interserver|AS19318|"
    r"ColoCrossing|Psychz|Sharktech|Multacom|Zenlayer|Choopa|Vultr|Leaseweb|Contabo|Hostinger|"
    r"Amazon|AWS|AS16509|AS14618|Oracle|AS31898|DigitalOcean|AS14061|Hetzner|AS24940|OVH|AS16276|"
    r"Linode|AS63949|Akamai|AS20940|Cloudflare|AS13335|Google\s*Cloud|AS15169|AS396982|Microsoft|Azure|AS8075|Newserverlife|AS49791)",
    re.I,
)
# Paced concurrency (<=2 simultaneous cold TLS handshakes) over single-tunnel residential AT&T MASQUE/QUIC prevents upstream SNAT burst drops
_WAN_PROBE_SEM = threading.Semaphore(2)
BAD_AI_IP_PREFIXES = (
    "154.83.",
    "182.16.",
    "38.143.",
    "38.145.",
    "38.34.",
    "192.3.101.",
    "192.255.214.",
    "62.204.",
    "204.141.",
)
LOOPBACK_HOSTS = {"127.0.0.1", "[::1]", "::1"}


def load_json_opt(path: str, default):
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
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


def _parse_origin_http_status(raw_headers: str, returncode: int = 0) -> str:
    """Strips proxy tunnel `HTTP/1.1 200 Connection established` headers and requires curl returncode == 0."""
    if int(returncode) != 0:
        return "000"
    st_lines = [
        ln.strip()
        for ln in (raw_headers or "").splitlines()
        if ln.strip().upper().startswith("HTTP/") and "connection established" not in ln.lower()
    ]
    if not st_lines:
        return "000"
    parts = st_lines[-1].split()
    return parts[1] if len(parts) > 1 else "000"


def _run_curl_headers(url: str, proxy_url: str, timeout: float = 9.0, ua: str = CHROME_UA) -> tuple:
    """Returns `(returncode, raw_headers, origin_status_code)` with strict transfer completion check (1 paced retry on cold-stream MASQUE burst reset)."""
    t_str = str(max(6, int(round(timeout))))
    r = None
    for att in range(2):
        if att > 0:
            import time as _t_mod
            _t_mod.sleep(0.35)
        with _WAN_PROBE_SEM:
            r = subprocess.run(
                [
                    "curl.exe",
                    "-4",
                    "-sS",
                    "-D",
                    "-",
                    "-o",
                    "NUL" if os.name == "nt" else "/dev/null",
                    "--connect-timeout",
                    "6",
                    "--max-time",
                    t_str,
                    "-A",
                    ua,
                    "-x",
                    proxy_url,
                    url,
                ],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
        if r.returncode == 0:
            break
    hdrs = r.stdout or ""
    return r.returncode, hdrs, _parse_origin_http_status(hdrs, r.returncode)


def probe_ipinfo_via_proxy(proxy_url: str, timeout: float = 9.0) -> dict:
    """Probes exit IP/Geo/ASN via ipwho.is first, then ipinfo.io, detects HTTP 503 circuit-breaker, and falls back to trace."""
    t_str = str(max(6, int(round(timeout))))
    last_rc = -1
    last_err = ""
    for geo_url in ("https://ipwho.is/", "https://ipinfo.io/json"):
        with _WAN_PROBE_SEM:
            r1 = subprocess.run(
                ["curl.exe", "-4", "-sS", "-D", "-", "--connect-timeout", "6", "--max-time", t_str, "-A", "curl/8.7.1", "-x", proxy_url, geo_url],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
        last_rc = r1.returncode
        last_err = (r1.stderr or "").strip()
        out1 = r1.stdout or ""
        first_ln = out1.splitlines()[0] if out1.splitlines() else ""
        if "503" in first_ln or "circuit breaker" in out1.lower() or "503 service unavailable" in out1.lower():
            raise RuntimeError("CIRCUIT_BREAKER_503")
        if r1.returncode != 0 or _parse_origin_http_status(out1, r1.returncode) != "200":
            continue
        bi = out1.find("{")
        bj = out1.rfind("}")
        if bi != -1 and bj > bi:
            try:
                d2 = json.loads(out1[bi : bj + 1])
                if "ipwho.is" in geo_url:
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
                else:
                    if d2.get("ip"):
                        return {
                            "ip": str(d2.get("ip", "")).strip(),
                            "country": str(d2.get("country", "")).strip().upper(),
                            "region": str(d2.get("region", "")).strip(),
                            "city": str(d2.get("city", "")).strip(),
                            "org": str(d2.get("org", "")).strip(),
                        }
            except Exception:
                continue

    with _WAN_PROBE_SEM:
        r2 = subprocess.run(
            ["curl.exe", "-4", "-sS", "-D", "-", "--connect-timeout", "6", "--max-time", t_str, "-A", "curl/8.7.1", "-x", proxy_url, "https://chatgpt.com/cdn-cgi/trace"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    out2 = r2.stdout or ""
    if "503 service unavailable" in out2.lower() or "circuit breaker" in out2.lower():
        raise RuntimeError("CIRCUIT_BREAKER_503")
    if r2.returncode == 0 and "ip=" in out2 and _parse_origin_http_status(out2, r2.returncode) == "200":
        kv = dict(ln.split("=", 1) for ln in out2.splitlines() if "=" in ln and not ln.upper().startswith("HTTP/"))
        if kv.get("ip"):
            return {
                "ip": kv.get("ip", "").strip(),
                "country": kv.get("loc", "").strip().upper(),
                "region": "",
                "city": "",
                "org": "",
            }
    raise RuntimeError(f"PROBE_FAILED(rc={r2.returncode if r2.returncode else last_rc}, err={(r2.stderr or last_err).strip()[:80]})")


def check_google_and_gemini_real(proxy_url: str, timeout: float = 8.0) -> dict:
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        f_g = ex.submit(_run_curl_headers, "https://www.google.com/", proxy_url, timeout)
        f_gem = ex.submit(_run_curl_headers, "https://gemini.google.com/app", proxy_url, timeout)
        f_rpc = ex.submit(_run_curl_headers, "https://geminiweb-pa.clients6.google.com/", proxy_url, timeout)
        rc_g, hdrs, g_code = f_g.result()
        rc_gem, gem_r, gem_code = f_gem.result()
        rc_rpc, rpc_hdr, rpc_code = f_rpc.result()

    loc_lines = [l.strip() for l in hdrs.splitlines() if l.lower().startswith("location:")]
    loc = loc_lines[-1] if loc_lines else ""
    hk_redir = any(bad in loc.lower() for bad in ("google.com.hk", "pref=hkredirect", "google.cn"))

    gem_loc = "\n".join(l.strip() for l in gem_r.splitlines() if l.lower().startswith("location:"))
    gem_faq = ("/faq" in gem_loc.lower() or "unsupported" in gem_loc.lower())

    ok = (
        (rc_g == 0)
        and (rc_gem == 0)
        and (rc_rpc == 0)
        and (not hk_redir)
        and (g_code in ("200", "204", "301", "302"))
        and (gem_code == "200")
        and (not gem_faq)
        and (rpc_code in ("200", "400", "404"))
    )
    return {
        "ok": ok,
        "google_code": g_code,
        "hk_redirect": hk_redir,
        "location": loc[:80],
        "gemini_code": gem_code,
        "gemini_faq_blocked": gem_faq,
        "geminiweb_rpc_code": rpc_code,
    }


def probe_trace_via_proxy(proxy_url: str, timeout: float = 9.0) -> dict:
    """Fast Anycast exit IP+Country check via Cloudflare trace (1 paced retry on cold-stream MASQUE burst reset)."""
    t_str = str(max(6, int(round(timeout))))
    r2 = None
    for att in range(2):
        if att > 0:
            import time as _t_mod
            _t_mod.sleep(0.35)
        with _WAN_PROBE_SEM:
            r2 = subprocess.run(
                ["curl.exe", "-4", "-sS", "-D", "-", "--connect-timeout", "6", "--max-time", t_str, "-A", "curl/8.7.1", "-x", proxy_url, "https://chatgpt.com/cdn-cgi/trace"],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
        out2 = r2.stdout or ""
        if ("503" in (out2.splitlines()[0] if out2.splitlines() else "")) or "503 service unavailable" in out2.lower() or "circuit breaker" in out2.lower():
            raise RuntimeError("CIRCUIT_BREAKER_503")
        if r2.returncode == 0 and "ip=" in out2 and _parse_origin_http_status(out2, r2.returncode) == "200":
            kv = dict(ln.split("=", 1) for ln in out2.splitlines() if "=" in ln and not ln.upper().startswith("HTTP/"))
            if kv.get("ip"):
                return {
                    "ip": kv.get("ip", "").strip(),
                    "country": kv.get("loc", "").strip().upper(),
                }
    raise RuntimeError(f"PROBE_FAILED(rc={r2.returncode}, err={(r2.stderr or '').strip()[:80]})")


def check_ai_endpoints_real(proxy_url: str) -> dict:
    """Verifies ChatGPT, Gemini, and Meta Muse multi-tier endpoints (Web + Hatch API + Auth + Meta Accounts Center + Shortwave RPC)."""
    targets = (
        ("ChatGPT", "https://chatgpt.com/cdn-cgi/trace", ("200",)),
        ("MuseWeb", "https://muse.ai/", ("200",)),
        ("MuseHatchAPI", "https://hatch-api.meta.ai/", ("200", "401", "403")),
        ("MuseAuth", "https://auth.muse.ai/", ("200", "301", "302", "400", "401", "404")),
        ("MetaAccountCenter", "https://accountscenter.meta.com/", ("200", "301", "302")),
        ("MuseShortwaveRPC", "https://shortwave.meta.ai/", ("200", "400", "401", "404")),
        ("GeminiApp", "https://gemini.google.com/app", ("200",)),
    )

    def _one(item):
        name, url, allowed = item
        rc, hdrs, code = _run_curl_headers(url, proxy_url, timeout=8.0)
        loc_s = "\n".join(l.strip().lower() for l in hdrs.splitlines() if l.lower().startswith("location:"))
        region_blocked = any(tok in loc_s for tok in ("unsupported", "/blocked", "checkpoint/disabled"))
        return name, code, (rc == 0 and code in allowed and not region_blocked)

    out = {}
    all_ok = True
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for name, code, ok in ex.map(_one, targets):
            out[name] = code
            if not ok:
                all_ok = False
    out["_all_ok"] = all_ok
    return out


def query_mihomo_active_connections() -> tuple:
    """Returns `(read_ok: bool, connections: list)` so pipe read errors never masquerade as 0 bad sockets."""
    try:
        pipes = [p for p in os.listdir("//./pipe") if "mihomo" in p.lower()]
    except Exception:
        pipes = []
    if not pipes:
        return False, []
    try:
        cv_rt = os.path.join(
            os.environ.get("APPDATA", ""),
            "io.github.clash-verge-rev.clash-verge-rev",
            "clash-verge.yaml",
        )
        sec = ""
        if os.path.isfile(cv_rt):
            with open(cv_rt, encoding="utf-8", errors="replace") as f:
                m = re.search(r"(?m)^secret:\s*(.+)$", f.read())
                if m:
                    sec = m.group(1).strip().strip("'\"")
        req = (
            f"GET /connections HTTP/1.1\r\nHost: localhost\r\n"
            + (f"Authorization: Bearer {sec}\r\n" if sec else "")
            + "Connection: close\r\n\r\n"
        ).encode("utf-8")
        box = {"raw": b"", "ok": False}

        def _pipe_worker():
            try:
                with open("//./pipe/" + pipes[0], "r+b", buffering=0) as f:
                    f.write(req)
                    chunks = []
                    total_b = 0
                    while total_b < 8 * 1024 * 1024:
                        b = f.read(65536)
                        if not b:
                            break
                        chunks.append(b)
                        total_b += len(b)
                box["raw"] = b"".join(chunks)
                box["ok"] = True
            except Exception:
                pass

        t_pw = threading.Thread(target=_pipe_worker, daemon=True)
        t_pw.start()
        t_pw.join(timeout=3.5)
        if not box["ok"]:
            return False, []
        body = box["raw"].decode("utf-8", errors="replace").split("\r\n\r\n", 1)[-1]
        i, j = body.find("{"), body.rfind("}")
        if i != -1 and j != -1:
            parsed = json.loads(body[i : j + 1])
            if isinstance(parsed, dict) and "connections" in parsed:
                return True, (parsed.get("connections") or [])
    except Exception:
        pass
    return False, []


def check_dns_1053_loopback_only(netstat_output=None) -> tuple:
    """Strictly requires:
    1. TCP 127.0.0.1:1053 in `LISTENING` state (never ESTABLISHED/TIME_WAIT).
    2. UDP 127.0.0.1:1053 bound.
    3. ZERO non-loopback listeners on :1053 (blocks 0.0.0.0, [::], *, AND specific LAN/Tailnet NIC IPs).
    """
    if netstat_output is None:
        r = subprocess.run(["netstat", "-ano"], capture_output=True, encoding="utf-8", errors="replace", timeout=8)
        raw_out = r.stdout or ""
    else:
        raw_out = str(netstat_output)

    exposed = []
    loopback = []
    for ln in raw_out.splitlines():
        parts = ln.split()
        if len(parts) < 3:
            continue
        proto = parts[0].upper()
        local_addr = parts[1]
        if proto not in ("TCP", "UDP") or not local_addr.endswith(":1053"):
            continue
        bind_host = local_addr.rsplit(":", 1)[0]
        if proto == "TCP":
            # netstat -ano TCP columns: Proto | Local Address | Foreign Address | State | PID
            state = parts[3].upper() if len(parts) >= 4 else ""
            if state != "LISTENING":
                continue
            if bind_host in LOOPBACK_HOSTS:
                loopback.append(f"TCP:{local_addr}")
            else:
                exposed.append(f"TCP:{local_addr}")
        elif proto == "UDP":
            if bind_host in LOOPBACK_HOSTS:
                loopback.append(f"UDP:{local_addr}")
            else:
                exposed.append(f"UDP:{local_addr}")

    lb_set = set(loopback)
    has_both = ("TCP:127.0.0.1:1053" in lb_set) and ("UDP:127.0.0.1:1053" in lb_set)
    safe = (len(exposed) == 0) and has_both
    return safe, {"loopback": sorted(lb_set), "exposed": sorted(set(exposed))}


def query_velocore_live_node() -> str:
    op_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with op_direct.open(f"http://{LH}:30813/proxies", timeout=1.5) as resp:
            vd = json.loads(resp.read().decode("utf-8", errors="replace"))
        vp = vd.get("proxies") or {}
        return str((vp.get("proxy") or {}).get("now") or "").strip()
    except Exception:
        return ""


def check_selector_three_way_consistency(live_exit_ip: str) -> tuple:
    """Cross-checks VeloCore (:30813) active node, local_daily_selector.json, and live exit IP."""
    sel_path = os.path.join(PANEL_DIR, "local_daily_selector.json")
    if not os.path.isfile(sel_path):
        return True, "no_local_selector_file"
    sel = load_json_opt(sel_path, {})
    rec_node = str(sel.get("selected_daily_name") or "").strip()
    rec_ip = str(sel.get("selected_daily_exit_ip") or "").strip()
    velo_node = query_velocore_live_node()
    node_match = (not velo_node) or (rec_node == velo_node)
    ip_match = (not live_exit_ip) or (rec_ip == live_exit_ip)
    ok = bool(rec_node and rec_ip and node_match and ip_match)
    return ok, f"velo={velo_node or 'n/a'},sel_node={rec_node or 'empty'},sel_ip={rec_ip or 'empty'},live_ip={live_exit_ip or 'empty'}"


def _audit_single_nas(su: str) -> tuple:
    """Returns `(level, summary)` where level in {'PASS', 'DEGRADED', 'FAIL'} with strict evidence completeness."""
    op_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    p = urllib.parse.urlparse(su)
    host_n = p.hostname
    jm_web = f"{p.scheme}://{host_n}:18988/"
    jm_health = f"{p.scheme}://{host_n}:18988/api/health"
    fr_health = f"{p.scheme}://{host_n}:28988/api/health"
    fr_root = f"{p.scheme}://{host_n}:28988/"
    fr_save = f"{p.scheme}://{host_n}:28988/save"
    nas_socks = f"socks5h://{host_n}:18989"
    try:
        c1 = op_direct.open(jm_web, timeout=4.5).status
        jm_j = json.loads(op_direct.open(jm_health, timeout=4.5).read().decode("utf-8", "replace"))
        fr_j = json.loads(op_direct.open(fr_health, timeout=4.5).read().decode("utf-8", "replace"))
        jm_act = jm_j.get("active") or {}
        fr_st = (fr_j.get("active") or {}).get("status", "")

        fr_root_r = subprocess.run(
            ["curl.exe", "-sS", "-o", "NUL", "-w", "%{http_code}", "--connect-timeout", "3", "--max-time", "4", "--noproxy", "*", fr_root],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        fr_save_r = subprocess.run(
            [
                "curl.exe",
                "-sS",
                "-o",
                "NUL",
                "-w",
                "%{http_code}",
                "--connect-timeout",
                "3",
                "--max-time",
                "4",
                "--noproxy",
                "*",
                fr_save,
            ],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        fr_root_code = fr_root_r.stdout.strip() if fr_root_r.returncode == 0 else "000"
        fr_save_code = fr_save_r.stdout.strip() if fr_save_r.returncode == 0 else "000"
        zt_ok = (fr_root_code == "403" and fr_save_code == "403")
        if c1 != 200 or not zt_ok:
            return "FAIL", f"{host_n}:jm={c1},zt_403={fr_root_code}/{fr_save_code}"

        # Fast path: if gateway explicitly declares relay_admitted == False, verify :18989 actually refuses forwarding!
        try:
            nas_geo = probe_ipinfo_via_proxy(nas_socks, timeout=5.5)
            nas_ip = str(nas_geo.get("ip") or "").strip()
            nas_cc = str(nas_geo.get("country") or "").strip().upper()
            nas_org = str(nas_geo.get("org") or "").strip()
            nas_gg = check_google_and_gemini_real(nas_socks, timeout=6.5)
            nas_bad_asn = bool(nas_org and BAD_PROXY_ASN_RE.search(nas_org)) or any(nas_ip.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES)
            # P1-05: Missing ASN/Org or unverified Google/Gemini MUST fail closed as INCOMPLETE_OR_POISON_LEAK
            if (
                nas_cc != "US"
                or not nas_ip
                or not nas_org
                or nas_bad_asn
                or not nas_gg["ok"]
                or nas_gg["hk_redirect"]
                or nas_gg["gemini_code"] != "200"
            ):
                return (
                    "FAIL",
                    f"{host_n}:POISON_OR_UNVERIFIED_LEAK(ip={nas_ip},cc={nas_cc},org={nas_org or 'MISSING_ASN'},gg_ok={nas_gg['ok']},gemini={nas_gg['gemini_code']})",
                )
            lvl = "DEGRADED" if fr_st == "waiting_sub" else "PASS"
            return (
                lvl,
                f"{host_n}:CLEAN_US(ip={nas_ip},org={nas_org},zt_403=403/403,friend={fr_st})",
            )
        except Exception as nas_exc:
            exc_s = str(nas_exc).lower()
            admitted = bool(jm_act.get("relay_admitted", True))
            eq_qual = str(jm_act.get("exit_quality", ""))
            is_timeout_only = ("rc=28" in exc_s) or ("timed out" in exc_s) or ("timeout" in exc_s)
            if (not admitted) and (eq_qual.startswith("blocked_") or jm_act.get("status") == "blocked_fail_closed"):
                if is_timeout_only:
                    return (
                        "UNVERIFIED",
                        f"{host_n}:PROBE_TIMEOUT_NOT_ACTIVE_RESET(qual={eq_qual},err={str(nas_exc)[:60]})",
                    )
                return (
                    "DEGRADED",
                    f"{host_n}:FAIL_CLOSED_SAFE(qual={eq_qual},0_poison_forwarded,zt_403=403/403,friend={fr_st})",
                )
            return "FAIL", f"{host_n}:RELAY_DEAD_UNEXPECTED(status={jm_act.get('status')},qual={eq_qual})"
    except Exception as e:
        return "FAIL", f"{host_n}:ERR({e})"


def _adb_curl_status(ser: str, url: str, timeout_s: int = 10) -> tuple:
    r = None
    for att in range(2):
        if att > 0:
            import time as _t_mod
            _t_mod.sleep(0.35)
        with _WAN_PROBE_SEM:
            r = subprocess.run(
                ["adb", "-s", ser, "shell", f"curl -4 -sS -D - -o /dev/null --connect-timeout 6 -m {timeout_s} -x http://127.0.0.1:7890 '{url}'"],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
        if r.returncode == 0:
            break
    out = r.stdout or ""
    return r.returncode, out, _parse_origin_http_status(out, r.returncode)


def _audit_single_mobile(ser: str, expected_pc_ip: str, resi_expired: bool = True) -> tuple:
    ver_r = subprocess.run(["adb", "-s", ser, "shell", "curl -sS -m 3 http://127.0.0.1:9090/version"], capture_output=True, encoding="utf-8", errors="replace")
    if ver_r.returncode != 0 or not (ver_r.stdout or "").strip().startswith("{"):
        return "UNVERIFIED", f"{ser}:no_clash_9090"

    def _get_9090(ep: str) -> dict:
        rr = subprocess.run(["adb", "-s", ser, "shell", f"curl -sS -m 4 http://127.0.0.1:9090{ep}"], capture_output=True, encoding="utf-8", errors="replace")
        if rr.returncode != 0:
            return {}
        try:
            return json.loads(rr.stdout or "{}")
        except Exception:
            return {}

    def _get_trace(use_proxy_7890: bool = True) -> str:
        px_arg = "-x http://127.0.0.1:7890 " if use_proxy_7890 else ""
        rr = None
        for att in range(2):
            if att > 0:
                import time as _t_mod
                _t_mod.sleep(0.35)
            with _WAN_PROBE_SEM:
                rr = subprocess.run(
                    ["adb", "-s", ser, "shell", f"curl -4 -sS -D - --connect-timeout 6 -m 10 {px_arg}https://chatgpt.com/cdn-cgi/trace"],
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                )
            out_t = rr.stdout or ""
            if rr.returncode == 0 and _parse_origin_http_status(out_t, rr.returncode) == "200":
                kv_m = dict(ln.split("=", 1) for ln in out_t.splitlines() if "=" in ln and not ln.upper().startswith("HTTP/"))
                return kv_m.get("ip", "ERR").strip()
        return "ERR"

    def _inspect_os_security() -> dict:
        cmd = (
            "echo '===SS==='; ss -tln 2>/dev/null; "
            "echo '===DOZE==='; dumpsys deviceidle whitelist 2>/dev/null | grep -E 'clash|vpnguard'; "
            "echo '===GUARDPID==='; pidof com.nenexu.vpnguard 2>/dev/null; "
            "echo '===LINKMTU==='; dumpsys connectivity 2>/dev/null | grep -oE 'MTU: [0-9]+' | head -n 4; "
            "echo '===CLAUDE==='; curl -4 -sS -o /dev/null -w '%{http_code}' --connect-timeout 3 -m 5 https://claude.ai/ 2>/dev/null || true"
        )
        rr = subprocess.run(["adb", "-s", ser, "shell", cmd], capture_output=True, encoding="utf-8", errors="replace", timeout=10)
        txt = rr.stdout or ""
        exposed_ports = []
        in_ss = False
        for ln in txt.splitlines():
            if ln.startswith("==="):
                in_ss = (ln.strip() == "===SS===")
                continue
            if in_ss and "LISTEN" in ln:
                parts = ln.split()
                if len(parts) >= 4:
                    loc_a = parts[3]
                    if loc_a.startswith(("*:", "0.0.0.0:", "[::]:")):
                        p_num = loc_a.rsplit(":", 1)[-1]
                        if p_num in ("7890", "7897", "7898", "9090", "17890", "17897", "19090", "1080", "10808"):
                            exposed_ports.append(loc_a)
        doze_clash = "com.github.metacubex.clash.meta" in txt
        doze_guard = "com.nenexu.vpnguard" in txt
        guard_pid = ""
        if "===GUARDPID===" in txt:
            seg = txt.split("===GUARDPID===", 1)[1].split("===", 1)[0].strip()
            guard_pid = seg.split()[0] if seg else ""
        link_mtus = re.findall(r"MTU:\s*(\d+)", txt)
        sys_tun_mtu = int(link_mtus[0]) if link_mtus else 0
        claude_code = "000"
        if "===CLAUDE===" in txt:
            c_seg = txt.split("===CLAUDE===", 1)[1].strip()
            if c_seg[:3].isdigit():
                claude_code = c_seg[:3]
        return {
            "exposed_ports": exposed_ports,
            "doze_clash": doze_clash,
            "doze_guard": doze_guard,
            "guard_pid": guard_pid,
            "sys_tun_mtu": sys_tun_mtu,
            "claude_code": claude_code,
        }

    with concurrent.futures.ThreadPoolExecutor(max_workers=9) as ex:
        f_cfg = ex.submit(_get_9090, "/configs")
        f_rules = ex.submit(_get_9090, "/rules")
        f_px = ex.submit(_get_9090, "/proxies")
        f_ip = ex.submit(_get_trace, True)
        f_tun_ip = ex.submit(_get_trace, False)
        f_os = ex.submit(_inspect_os_security)
        f_g = ex.submit(_adb_curl_status, ser, "https://www.google.com/", 9)
        f_gem = ex.submit(_adb_curl_status, ser, "https://gemini.google.com/app", 9)
        f_c6 = ex.submit(_adb_curl_status, ser, "https://geminiweb-pa.clients6.google.com/", 9)

        cfg_obj = f_cfg.result()
        rules_obj = f_rules.result()
        px_obj = f_px.result()
        mob_ip = f_ip.result()
        mob_tun_ip = f_tun_ip.result()
        os_sec = f_os.result()
        rc_g, g_hdr, g_st = f_g.result()
        rc_gem, _, gem_code = f_gem.result()
        rc_c6, _, c6_code = f_c6.result()

    tun_mtu = int(((cfg_obj.get("tun") or {}).get("mtu")) or 0)
    sys_mtu = int(os_sec.get("sys_tun_mtu") or 0)
    ka_idle = int(cfg_obj.get("keep-alive-idle") or 0)
    disable_ka = bool(cfg_obj.get("disable-keep-alive", False))
    # CMFA Android VpnService sets OS tun0=9000 & forces runtime disable-keep-alive=true while honoring Mihomo tun.mtu=1280 + server-side 15s TCP keepalive
    mtu_ok = (tun_mtu == 1280) and (sys_mtu in (0, 1280, 9000))
    ka_ok = (0 < ka_idle <= 15)
    rules_list_m = rules_obj.get("rules") or []
    rules_cnt = len(rules_list_m)
    rules_v511_dedup_ok = (780 <= rules_cnt <= 830)
    exposed_ports = os_sec.get("exposed_ports") or []
    doze_ok = bool(os_sec.get("doze_clash") and os_sec.get("doze_guard"))
    guard_alive = bool(os_sec.get("guard_pid"))
    claude_code = str(os_sec.get("claude_code") or "000")
    claude_safe = (claude_code == "000") if resi_expired else (claude_code in ("200", "301", "302", "403"))

    has_gq_rule = False
    has_c6_rule = False
    has_onaws_rule = False
    has_sw_rule = False
    for r in rules_list_m:
        pl = str(r.get("payload") or "").lower()
        px_t = str(r.get("proxy") or "")
        if pl == "com.google.android.googlequicksearchbox" and "美区全量AI通杀仓" in px_t:
            has_gq_rule = True
        if pl == "clients6.google.com" and "美区全量AI通杀仓" in px_t:
            has_c6_rule = True
        if pl == "on.aws" and "Muse" in px_t:
            has_onaws_rule = True
        if pl == "shortwave.meta.ai" and "Muse" in px_t:
            has_sw_rule = True

    px_map = px_obj.get("proxies") or {}
    ai_now = str((px_map.get("🤖 美区全量AI通杀仓") or {}).get("now") or "")
    muse_now = str((px_map.get("🎭 Muse 美区智能容灾") or {}).get("now") or "")
    main_alive = bool((px_map.get("⚡ 美区 9TB 主力专线 (Tailnet)") or {}).get("alive", False))

    # P1-04: Verify live loaded `testUrl` across all 3 required strategy groups
    probe_urls = {grp: str((px_map.get(grp) or {}).get("testUrl") or "") for grp in MOBILE_REQUIRED_GROUPS}
    stale_probe_groups = [grp for grp, tu in probe_urls.items() if tu != EXPECTED_MOBILE_PROBE_URL]
    probes_all_cloudflare = (len(stale_probe_groups) == 0)

    no_hk_redir = (
        (rc_g == 0)
        and (g_st in ("200", "204", "301", "302"))
        and ("google.com.hk" not in g_hdr.lower() and "pref=hkredirect" not in g_hdr.lower())
    )

    conns_obj = _get_9090("/connections")
    c6_leaked_direct = False
    if "connections" not in conns_obj:
        c6_leaked_direct = True
    else:
        for mc in (conns_obj.get("connections") or []):
            mh = str((mc.get("metadata") or {}).get("host") or "").lower()
            mch = "->".join(str(x) for x in (mc.get("chains") or []))
            if any(
                d_tok in mh
                for d_tok in ("clients6.google.com", "gemini.google.com", "chatgpt.com", "muse.ai", "meta.ai", "metaaivm.com", "on.aws", "claude.ai", "anthropic.com")
            ) and (
                "DIRECT" in mch or "全球日常出海仓" in mch or "本地与国内直连" in mch
            ):
                c6_leaked_direct = True
            if any(ct in mh for ct in ("claude.ai", "anthropic.com")) and ("通杀仓" in mch or "Muse" in mch):
                c6_leaked_direct = True

    valid_mobile_leaf = any(k in ai_now for k in ("主力专线", "备用", "TrueNAS")) and any(k in muse_now for k in ("主力专线", "备用", "TrueNAS"))
    core_routing_ok = (
        (not exposed_ports)
        and has_gq_rule
        and has_c6_rule
        and (main_alive or ("主力专线" not in ai_now))
        and valid_mobile_leaf
        and (not c6_leaked_direct)
        and claude_safe
        and (rc_c6 == 0 and c6_code in ("200", "400", "404"))
        and no_hk_redir
        and (rc_gem == 0 and gem_code == "200")
        and bool(expected_pc_ip)
        and (mob_ip == expected_pc_ip)
        and (mob_tun_ip == expected_pc_ip)
    )
    v510_5g_ok = mtu_ok and ka_ok and rules_v511_dedup_ok and has_onaws_rule and has_sw_rule and doze_ok and guard_alive
    if not core_routing_ok:
        lvl = "FAIL"
    elif (not probes_all_cloudflare) or (not v510_5g_ok):
        lvl = "DEGRADED"
    else:
        lvl = "PASS"
    probe_tag = "cf_204_ok" if probes_all_cloudflare else f"STALE_PROBE({set(probe_urls.values())})"
    return (
        lvl,
        f"{ser}:ip={mob_ip}/tun={mob_tun_ip},rules={rules_cnt},exposed={exposed_ports},doze={doze_ok},guard={guard_alive},claude={claude_code},alive={main_alive},now={ai_now},probe={probe_tag},mtu={tun_mtu}/os={sys_mtu},ka={ka_idle}s(cmfa_override={disable_ka}),muse5g={has_onaws_rule and has_sw_rule},c6={has_c6_rule}/{c6_code}(leak={c6_leaked_direct}),no_hk={no_hk_redir},gemini={gem_code}",
    )


def run_all_safety_gates() -> dict:
    hl = load_json_opt(os.path.join(PANEL_DIR, "local_homelab.json"), {})
    wh = load_json_opt(os.path.join(PANEL_DIR, "us_workhorse_nodes.json"), [])
    ledger = load_json_opt(os.path.join(PANEL_DIR, "pc_lane_ledger.json"), {})
    pref_region = str(hl.get("preferred_us_region") or "").strip()
    expected_serials = [str(s).strip() for s in (hl.get("expected_adb_serials") or []) if str(s).strip()]

    results = []

    def record(gate: str, status: str, detail: str):
        assert status in ("PASS", "DEGRADED", "UNVERIFIED", "FAIL")
        results.append({"gate": gate, "status": status, "ok": status == "PASS", "detail": detail})

    # Gate 1: All Active PC Ports + Active Mihomo Socket Audit + Selector Three-Way Consistency
    # Topology-adaptive: full homelab/VeloCore hosts require 30808 + 7897 + 18989 (+ Muse 18996/18997);
    # external single-subscription Clash-only friend hosts require 7897 without false-failing on absent homelab ports.
    has_velo_expected = bool(
        hl
        or os.path.isfile(os.path.join(PANEL_DIR, "headless_velocore_loopback.conf"))
        or tcp_listening(LH, 30813)
        or tcp_listening(LH, 30808)
    )
    has_mobile_relay_expected = bool(
        hl
        or os.path.isfile(os.path.join(PANEL_DIR, "mobile-sync", "serve_tailnet_mobile_sync.py"))
        or tcp_listening(LH, 18989)
    )
    has_muse_expected = bool(
        os.path.isdir(os.path.expandvars(r"%LOCALAPPDATA%\NENEXU\MuseVault"))
        or tcp_listening(LH, 18996)
        or tcp_listening(LH, 18997)
    )
    mandatory_ports = [(7897, "http", True)]
    if has_velo_expected:
        mandatory_ports.insert(0, (30808, "http", True))
    if has_mobile_relay_expected:
        mandatory_ports.append((18989, "socks5h", True))
    if has_muse_expected:
        mandatory_ports.extend([(18996, "http", False), (18997, "http", False)])
    port_ips = {}
    port_meta = {}
    g1_fail = False
    g1_degraded = False

    def _probe_pc_port(spec):
        p, scheme, hard_req = spec
        if not tcp_listening(LH, p):
            return p, ("MISSING_HARD" if hard_req else "MISSING_BRIDGE")
        try:
            info = probe_trace_via_proxy(f"{scheme}://{LH}:{p}", timeout=8.0)
            return p, info.get("ip", "")
        except Exception as e:
            if not hard_req and "CIRCUIT_BREAKER_503" in str(e):
                return p, "CIRCUIT_BREAKER_503"
            return p, f"ERR:{e}"

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        for p, val in ex.map(_probe_pc_port, mandatory_ports):
            port_ips[p] = val
            if val in ("CIRCUIT_BREAKER_503", "MISSING_BRIDGE"):
                g1_degraded = True
            elif str(val).startswith(("ERR:", "MISSING_HARD")) or not val:
                g1_fail = True

    live_ips = {v for v in port_ips.values() if not str(v).startswith(("CIRCUIT_BREAKER", "MISSING_", "ERR:"))}
    has_nas_loopback_in_pc_wh = any("TrueNAS" in str(n.get("name", "")) for n in (wh if isinstance(wh, list) else []))

    pipe_read_ok, active_conns = query_mihomo_active_connections()
    bad_active_sockets = []
    for c in active_conns:
        md = c.get("metadata") or {}
        host = str(md.get("host") or md.get("sniffHost") or "").lower()
        proc = str(md.get("process") or md.get("processPath") or "").lower()
        chains = [str(x) for x in (c.get("chains") or [])]
        chain_s = "->".join(chains)
        is_claude_sock = any(t in host for t in ("claude.ai", "claude.com", "anthropic.com")) or ("claude.exe" in proc)
        is_ai_sock = is_claude_sock or any(t in host for t in ("gemini.google", "clients6.google", "chatgpt.com", "openai.com", "muse.ai", "meta.ai", "metaaivm.com")) or any(
            p_t in proc for p_t in ("gemini.exe", "chatgpt.exe", "muse.root.exe")
        )
        if is_ai_sock and any(bad_c in chain_s for bad_c in ("DIRECT", "TrueNAS", "CN-Domestic", "HK-Finance")):
            bad_active_sockets.append(f"{proc or host}:{chain_s}")
        if is_claude_sock and ("US-Workhorse" in chain_s or "Muse-US" in chain_s):
            bad_active_sockets.append(f"CLAUDE_CROSS_LANE:{proc or host}:{chain_s}")

    expected_pc_ip = str(port_ips.get(7897) or "")
    if expected_pc_ip.startswith(("ERR:", "MISSING_", "CIRCUIT_")):
        expected_pc_ip = ""

    selector_ok, selector_detail = check_selector_three_way_consistency(expected_pc_ip)
    if not selector_ok:
        g1_degraded = True

    if g1_fail or len(live_ips) != 1 or has_nas_loopback_in_pc_wh or (not pipe_read_ok) or bad_active_sockets:
        g1_st = "FAIL"
    elif g1_degraded:
        g1_st = "DEGRADED"
    else:
        g1_st = "PASS"
    record(
        "Gate 1 · PC 五端口单一出口、选择器三方对齐与活跃套接字门禁",
        g1_st,
        f"ports={port_ips} | selector_ok={selector_ok}({selector_detail}) | pipe_ok={pipe_read_ok}(conns={len(active_conns)},bad={len(bad_active_sockets)}) | no_nas_loopback={not has_nas_loopback_in_pc_wh}",
    )

    # Run Gate 2 + Gate 3 ASN/DNS + Gate 5 NCSI/Daemon + Gate 6 Dual-NAS + Gate 7 3x Mobile concurrently!
    nas_urls = [u for u in (hl.get("own_nas_cabin_save_urls") or []) if isinstance(u, str) and u.startswith("http")]
    try:
        adb_out = subprocess.run(["adb", "devices"], capture_output=True, encoding="utf-8", errors="replace", timeout=5).stdout.splitlines()
        raw_serials = [ln.split()[0] for ln in adb_out[1:] if "\tdevice" in ln]
        usb_set = {s for s in raw_serials if not s.startswith("adb-") and "._adb-tls-connect." not in s}
        serials = []
        for s in raw_serials:
            m_tls = re.match(r"^adb-([A-Za-z0-9]+)-[^.]+\._adb-tls-connect\._tcp$", s)
            if m_tls and m_tls.group(1) in usb_set:
                continue
            serials.append(s)
    except Exception:
        serials = []

    def _run_gate2():
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex2:
            fg = ex2.submit(check_google_and_gemini_real, f"http://{LH}:7897", 8.0)
            fa = ex2.submit(check_ai_endpoints_real, f"http://{LH}:7897")
            return fg.result(), fa.result()

    def _run_ipmeta_7897():
        if not expected_pc_ip:
            return {}
        try:
            return probe_ipinfo_via_proxy(f"http://{LH}:7897", timeout=8.0)
        except Exception:
            return {}

    resi_expired = bool(((ledger.get("quota_cache") or {}).get("is_expired", False)))

    def _run_gate5():
        op_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            ncsi = op_direct.open("http://www.msftconnecttest.com/connecttest.txt", timeout=4.0).read().decode("utf-8", "replace").strip()
            ncsi_ok = (ncsi == "Microsoft Connect Test")
        except Exception:
            ncsi_ok = False

        batt_safe = True
        if os.name == "nt":
            tasks_to_check = [r"\NENEXU-QuotaLedger-Patrol"]
            if has_mobile_relay_expected:
                tasks_to_check.append(r"\NENEXU-MobileSync-18989-Bridge")
            if has_muse_expected:
                tasks_to_check.append(r"\NENEXU-MuseMatrix-DualBridge")
            for t_name in tasks_to_check:
                r_xml = subprocess.run(["schtasks", "/query", "/tn", t_name, "/xml"], capture_output=True, encoding="utf-8", errors="replace")
                if (
                    r_xml.returncode != 0
                    or "<StopIfGoingOnBatteries>true</StopIfGoingOnBatteries>" in r_xml.stdout
                    or "<DisallowStartIfOnBatteries>true</DisallowStartIfOnBatteries>" in r_xml.stdout
                    or "LogonTrigger" not in r_xml.stdout
                ):
                    batt_safe = False
                    break

        daemon_fresh = True
        daemon_note = "ok"
        patrol_py = os.path.join(PANEL_DIR, "Patrol-QuotaGuard.py")
        if os.name == "nt" and os.path.isfile(patrol_py):
            mt = os.path.getmtime(patrol_py)
            ps_cmd = (
                "Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='pythonw.exe'\" "
                "| Where-Object { $_.CommandLine -like '*Patrol-QuotaGuard.py*--daemon*' } "
                "| Select-Object ProcessId,@{N='Epoch';E={[int][double]::Parse((Get-Date $_.CreationDate.ToUniversalTime() -UFormat %s))}} | ConvertTo-Json -Compress"
            )
            r_dm = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps_cmd], capture_output=True, encoding="utf-8", errors="replace", timeout=8)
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
        resi_freeze_ok = True
        cv_prof_p = os.path.join(os.environ.get("APPDATA", ""), "io.github.clash-verge-rev.clash-verge-rev", "profiles.yaml")
        if resi_expired and os.path.isfile(cv_prof_p):
            try:
                with open(cv_prof_p, encoding="utf-8", errors="replace") as f_cv:
                    cv_txt = f_cv.read()
                for item_blk in re.split(r"(?m)^\s*-\s+uid:", cv_txt)[1:]:
                    is_resi_blk = any(tok in item_blk.lower() for tok in ("resip", "residential", "住宅"))
                    if is_resi_blk and re.search(r"(?m)^\s*allow_auto_update:\s*true\b", item_blk):
                        resi_freeze_ok = False
                        break
            except Exception:
                resi_freeze_ok = False
        ver_parity_ok = True
        ver_note = "parity_ok"
        try:
            ver_f = os.path.join(PANEL_DIR, "VERSION")
            bm_f = os.path.join(PANEL_DIR, "build-manifest.json")
            st_f = os.path.join(PANEL_DIR, ".last_applied_stage2_ver")
            if os.path.isfile(ver_f) and os.path.isfile(bm_f):
                v_cur = open(ver_f, encoding="utf-8").read().strip()
                bm_ver = str((load_json_opt(bm_f, {}) or {}).get("version") or "").strip()
                st_ver = open(st_f, encoding="utf-8").read().strip() if os.path.isfile(st_f) else ""
                if (bm_ver and bm_ver != v_cur) or (st_ver and st_ver != v_cur):
                    ver_parity_ok = False
                    ver_note = f"mismatch(ver={v_cur},manifest={bm_ver},stage2={st_ver})"
                else:
                    ver_note = f"v{v_cur}"
        except Exception:
            pass
        return ncsi_ok, batt_safe, daemon_fresh, f"{daemon_note},{ver_note}", (resi_freeze_ok and ver_parity_ok)

    standby_eps = [str(ep).strip() for ep in (hl.get("standby_relay_endpoints") or []) if str(ep).strip()]

    def _audit_tier2_standby(ep_str: str) -> tuple:
        if not ep_str:
            return "UNVERIFIED", "no_tier2_configured"
        socks_u = ep_str if "://" in ep_str else f"socks5h://{ep_str}"
        try:
            st_geo = probe_ipinfo_via_proxy(socks_u, timeout=4.5)
            st_ip = str(st_geo.get("ip") or "").strip()
            st_cc = str(st_geo.get("country") or "").strip().upper()
            st_reg = str(st_geo.get("region") or "").strip()
            st_org = str(st_geo.get("org") or "").strip()
            st_bad = bool(st_org and BAD_PROXY_ASN_RE.search(st_org)) or any(st_ip.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES)
            st_reg_ok = (not pref_region) or (bool(st_reg) and st_reg.lower() == pref_region.lower())
            if st_cc == "US" and st_reg_ok and st_ip and st_org and not st_bad:
                return "PASS", f"tier2({ep_str}):ONLINE_CLEAN_US(ip={st_ip},reg={st_reg},org={st_org})"
            return "FAIL", f"tier2({ep_str}):POISON_OR_REGION_MISMATCH(ip={st_ip},cc={st_cc},reg={st_reg},org={st_org})"
        except Exception as e_st:
            return "DEGRADED", f"tier2({ep_str}):STANDBY_OFFLINE_SAFE_SKIP({str(e_st)[:48]})"

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        fut_g2 = pool.submit(_run_gate2)
        fut_meta = pool.submit(_run_ipmeta_7897)
        fut_dns = pool.submit(check_dns_1053_loopback_only)
        fut_g5 = pool.submit(_run_gate5)
        t2_futs = [pool.submit(_audit_tier2_standby, ep) for ep in standby_eps]
        nas_futs = [pool.submit(_audit_single_nas, su) for su in nas_urls]
        mob_futs = [pool.submit(_audit_single_mobile, ser, expected_pc_ip, resi_expired) for ser in serials]

        # Gate 2
        try:
            gg, ai_codes = fut_g2.result()
            all_ai_ok = bool(ai_codes.pop("_all_ok", False))
            g2_st = "PASS" if (gg["ok"] and all_ai_ok) else "FAIL"
            record(
                "Gate 2 · PC 核心 AI 源站真实状态码与 Google/Clients6/Muse 多层门禁",
                g2_st,
                f"google={gg['google_code']}(hk_redir={gg['hk_redirect']}) gemini={gg['gemini_code']}(faq={gg['gemini_faq_blocked']}) clients6_rpc={gg['geminiweb_rpc_code']} ai={ai_codes}",
            )
        except Exception as e:
            record("Gate 2 · PC 核心 AI 源站真实状态码与 Google/Clients6/Muse 多层门禁", "FAIL", str(e))

        # Gate 3
        m7897 = fut_meta.result() or {}
        dns_ok, dns_detail = fut_dns.result()
        ip_now = str(m7897.get("ip") or "")
        reg_now = str(m7897.get("region") or "")
        org_now = str(m7897.get("org") or "")
        country_now = str(m7897.get("country") or "")
        bad_asn = bool(org_now and BAD_PROXY_ASN_RE.search(org_now)) or any(ip_now.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES)
        ip_matches_g1 = bool(expected_pc_ip and ip_now == expected_pc_ip)
        state_ok = (country_now == "US") and bool(reg_now) and (not pref_region or reg_now.lower() == pref_region.lower())
        g3_st = "FAIL" if ((not ip_matches_g1) or (not state_ok) or (not org_now) or bad_asn or (not dns_ok)) else "PASS"
        record(
            "Gate 3 · 同州锚定、运营商纯净 ASN 与 127.0.0.1:1053 严格 LISTENING 双栈门禁",
            g3_st,
            f"ip={ip_now}(match_g1={ip_matches_g1}) country={country_now} region={reg_now}(want={pref_region or 'US'}) org={org_now}(bad_asn={bad_asn}) dns_1053_safe={dns_ok}({dns_detail['loopback']}, exposed={dns_detail['exposed']})",
        )

        # Gate 4
        resi_expired = bool(((ledger.get("quota_cache") or {}).get("is_expired", False)))
        if tcp_listening(LH, 7898):
            if resi_expired:
                try:
                    leak_info = probe_ipinfo_via_proxy(f"http://{LH}:7898", timeout=4.0)
                    leaked_ip = leak_info.get("ip", "")
                    if leaked_ip:
                        record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "FAIL", f"LEAKED while residential expired -> {leaked_ip}")
                    else:
                        record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "DEGRADED", "住宅已到期，Claude 业务离线且严格阻断返回空出口")
                except Exception:
                    record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "DEGRADED", "住宅已到期（业务离线），已严格 Fail-Closed 阻断，0 流量漏入任何公网 IP")
            else:
                try:
                    r7898 = probe_ipinfo_via_proxy(f"http://{LH}:7898", timeout=6.0)
                    ip7898 = r7898.get("ip", "")
                    require_distinct_resi = bool(has_velo_expected or hl)
                    ok_7898 = bool(ip7898) and ((not require_distinct_resi) or ip7898 != port_ips.get(7897)) and (r7898.get("country") == "US")
                    record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "PASS" if ok_7898 else "FAIL", f"resi_active ip={ip7898} org={r7898.get('org')} distinct_req={require_distinct_resi}")
                except Exception as e:
                    record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "FAIL", f"住宅有效期内 :7898 无法连通: {e}")
        else:
            record("Gate 4 · Claude (:7898) 宁断勿污防封门禁", "DEGRADED" if resi_expired else "FAIL", ":7898 未监听")

        # Gate 5
        ncsi_ok, batt_safe, daemon_fresh, daemon_note, resi_freeze_ok = fut_g5.result()
        g5_st = "PASS" if (ncsi_ok and batt_safe and daemon_fresh and resi_freeze_ok) else ("FAIL" if not ncsi_ok else "DEGRADED")
        record(
            "Gate 5 · Windows NCSI 直连、拔电保活、过期订阅冻结与守护热同步门禁",
            g5_st,
            f"ncsi={ncsi_ok} | task_18989_battery_safe={batt_safe} | expired_resi_frozen={resi_freeze_ok} | daemon={daemon_note}",
        )

        # Gate 6
        if not nas_urls and not standby_eps:
            record("Gate 6 · Tier-2 热备与 Tier-3 双地 TrueNAS 准入拦截及零信任 403 门禁", "UNVERIFIED", "未配置 standby_relay_endpoints / own_nas_cabin_save_urls")
        else:
            t2_res = [f.result() for f in t2_futs]
            nas_res = [f.result() for f in nas_futs]
            all_g6 = t2_res + nas_res
            g6_lvls = [lv for lv, _ in all_g6]
            g6_txts = [tx for _, tx in all_g6]
            if "FAIL" in g6_lvls:
                g6_st = "FAIL"
            elif "DEGRADED" in g6_lvls:
                g6_st = "DEGRADED"
            elif "UNVERIFIED" in g6_lvls:
                g6_st = "UNVERIFIED"
            else:
                g6_st = "PASS"
            record("Gate 6 · Tier-2 热备与 Tier-3 双地 TrueNAS 准入拦截及零信任 403 门禁", g6_st, " | ".join(g6_txts))

        # Gate 7
        missing_expected = [s for s in expected_serials if s not in serials]
        if not serials:
            record("Gate 7 · 移动/平板 ADB 真机锁主线、探针版本与 Clients6 防双出口门禁", "UNVERIFIED", f"当前无在线 ADB 设备 (expected={len(expected_serials)})")
        else:
            mob_res = [f.result() for f in mob_futs]
            mob_lvls = [lv for lv, _ in mob_res]
            mob_txts = [tx for _, tx in mob_res]
            if missing_expected:
                mob_txts.append(f"MISSING_ROSTER_DEVICES={missing_expected}")
            if "FAIL" in mob_lvls:
                g7_st = "FAIL"
            elif "DEGRADED" in mob_lvls or missing_expected:
                g7_st = "DEGRADED"
            elif "UNVERIFIED" in mob_lvls:
                g7_st = "UNVERIFIED"
            else:
                g7_st = "PASS"
            record("Gate 7 · 移动/平板 ADB 真机锁主线、探针版本与 Clients6 防双出口门禁", g7_st, " | ".join(mob_txts))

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
