#!/usr/bin/env python3
"""
NENEXU Lightweight Tier-2 Windows Elastic Hot-Standby :18989 Relay (Zero Hardcoded Private IPs)
- Designed for low-power standby Windows laptops (e.g. 8-12W idle) running local VeloCore (:30808).
- Forwards Tailnet :18989 -> local 127.0.0.1:30808 ONLY when:
  1. Client source IP is in `allowed_client_ips` (or `standby_allowed_client_ips` from local_standby_18989.json / local_homelab.json).
  2. Local 127.0.0.1:30808 upstream is verified `clean_us` (US + non-empty clean eyeball/ISP ASN + Google non-HK 200/30x).
- If the standby laptop is turned off or its local :30808 exit fails `clean_us`, :18989 fails closed immediately
  so mobile Clash Meta Tier-1/Tier-2/Tier-3 Fallback skips cleanly with zero poisoned packets and zero hang.
"""
import ctypes
import json
import os
import re
import socket
import socketserver
import subprocess
import threading
import time
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.environ.get("NENEXU_STANDBY_CONFIG") or os.path.join(BASE_DIR, "local_standby_18989.json")
RELAY_PORT = 18989
LOCAL_UPSTREAM_ADDR = ("127.0.0.1", 30808)
RELAY_IDLE_TIMEOUT_SEC = 900.0
EXIT_AUDIT_TTL_SEC = 25.0
MAX_ACTIVE_SOCKETS = 512

BAD_PROXY_ASN_RE = re.compile(
    r"(AKILE|AS61112|Baxet|AS26383|M247|AS9009|Datacamp|AS60068|Cogent|AS174\b|"
    r"BlueVPS|AS62005|Netsec|AS963\b|N963|Enzu|AS18978|HostPapa|AS36352|Interserver|AS19318|"
    r"ColoCrossing|Psychz|Sharktech|Multacom|Zenlayer|Choopa|Vultr|Leaseweb|Contabo|Hostinger|"
    r"Amazon|AWS|AS16509|AS14618|Oracle|AS31898|DigitalOcean|AS14061|Hetzner|AS24940|OVH|AS16276|Linode|Akamai|Cloudflare|AS13335)",
    re.I,
)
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

_ACTIVE_LOCK = threading.Lock()
_ACTIVE_SOCKETS = set()
_AUDIT_LOCK = threading.Lock()
_AUDIT_CACHE = {"admitted": False, "quality": "init", "checked_at": 0.0, "ip": "", "region": "", "org": ""}


def load_standby_cfg() -> dict:
    if os.path.isfile(CFG_FILE):
        try:
            with open(CFG_FILE, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def acquire_singleton_mutex() -> bool:
    if os.name != "nt":
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    h = k32.CreateMutexW(None, False, "Global\\NENEXU_Standby_18989_Relay_Mutex")
    if not h or ctypes.get_last_error() == 183:
        return False
    acquire_singleton_mutex._handle = h
    return True


def sever_all_active_sockets() -> int:
    with _ACTIVE_LOCK:
        items = list(_ACTIVE_SOCKETS)
        _ACTIVE_SOCKETS.clear()
    closed = 0
    for sk in items:
        try:
            sk.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass
        try:
            sk.close()
            closed += 1
        except Exception:
            pass
    return closed


def audit_local_upstream(force: bool = False) -> dict:
    now = time.time()
    if not force and (now - float(_AUDIT_CACHE.get("checked_at") or 0.0)) < EXIT_AUDIT_TTL_SEC:
        return dict(_AUDIT_CACHE)
    with _AUDIT_LOCK:
        now = time.time()
        if not force and (now - float(_AUDIT_CACHE.get("checked_at") or 0.0)) < EXIT_AUDIT_TTL_SEC:
            return dict(_AUDIT_CACHE)
        return _audit_local_upstream_locked(now)


def _audit_local_upstream_locked(now: float) -> dict:

    cfg = load_standby_cfg()
    want_region = str(cfg.get("preferred_us_region") or "California").strip()
    up_host, up_port = LOCAL_UPSTREAM_ADDR
    px = f"http://{up_host}:{up_port}"

    s = socket.socket()
    s.settimeout(0.8)
    try:
        s.connect((up_host, up_port))
    except Exception:
        res = {"admitted": False, "quality": "blocked_upstream_offline", "checked_at": now, "ip": "", "region": "", "org": ""}
        _AUDIT_CACHE.update(res)
        sever_all_active_sockets()
        return dict(res)
    finally:
        s.close()

    ip_s, cc_s, reg_s, org_s = "", "", "", ""
    for geo_u in ("https://ipwho.is/", "https://ipinfo.io/json"):
        try:
            op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": px, "https": px}))
            raw = op.open(urllib.request.Request(geo_u, headers={"User-Agent": "curl/8.7.1", "Accept": "application/json"}), timeout=5.0).read().decode("utf-8", "replace")
            j = json.loads(raw)
            if "ipwho.is" in geo_u:
                if j.get("success") is False or not j.get("ip"):
                    continue
                conn_o = j.get("connection") or {}
                asn_p = f"AS{conn_o.get('asn')} " if conn_o.get("asn") else ""
                ip_s = str(j.get("ip") or "").strip()
                cc_s = str(j.get("country_code") or "").strip().upper()
                reg_s = str(j.get("region") or "").strip()
                org_s = f"{asn_p}{conn_o.get('org') or conn_o.get('isp') or ''}".strip()
            else:
                if not j.get("ip"):
                    continue
                ip_s = str(j.get("ip") or "").strip()
                cc_s = str(j.get("country") or "").strip().upper()
                reg_s = str(j.get("region") or "").strip()
                org_s = str(j.get("org") or "").strip()
            if ip_s and cc_s and org_s:
                break
        except Exception:
            continue

    g_ok = False
    hk_redir = False
    curl_bin = "curl.exe" if os.name == "nt" else "curl"
    try:
        rg = subprocess.run(
            [curl_bin, "-4", "-sS", "-D", "-", "-o", "NUL" if os.name == "nt" else "/dev/null", "--connect-timeout", "4", "-m", "6", "-x", px, "https://www.google.com/"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
        st_lines = [
            ln.strip()
            for ln in (rg.stdout or "").splitlines()
            if ln.strip().upper().startswith("HTTP/") and "connection established" not in ln.lower()
        ]
        loc_lines = [ln.strip().lower() for ln in (rg.stdout or "").splitlines() if ln.lower().startswith("location:")]
        g_code = st_lines[-1].split()[1] if (rg.returncode == 0 and st_lines and len(st_lines[-1].split()) > 1) else "000"
        hk_redir = any(b in (loc_lines[-1] if loc_lines else "") for b in ("google.com.hk", "pref=hkredirect", "google.cn"))
        g_ok = (rg.returncode == 0) and (g_code in ("200", "204", "301", "302")) and (not hk_redir)
    except Exception:
        g_ok = False

    bad_asn = bool(org_s and BAD_PROXY_ASN_RE.search(org_s)) or any(ip_s.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES)
    region_ok = (not want_region) or (bool(reg_s) and reg_s.lower() == want_region.lower())
    if not ip_s or cc_s != "US":
        qual = "blocked_non_us"
    elif hk_redir:
        qual = "blocked_hk_redirect"
    elif not org_s or bad_asn:
        qual = "blocked_bad_or_missing_asn"
    elif not region_ok:
        qual = f"blocked_region_mismatch_{reg_s or 'unknown'}"
    elif not g_ok:
        qual = "blocked_google_unverified"
    else:
        qual = "clean_us"

    res = {
        "admitted": (qual == "clean_us"),
        "quality": qual,
        "checked_at": now,
        "ip": ip_s,
        "region": reg_s,
        "org": org_s,
    }
    _AUDIT_CACHE.update(res)
    if qual != "clean_us":
        sever_all_active_sockets()
    return dict(res)


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 128


def _configure_fast_tcp_keepalive(sock: socket.socket, idle_sec: int = 15, interval_sec: int = 5, count: int = 4) -> None:
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except Exception:
        pass
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    except Exception:
        pass
    if hasattr(socket, "SIO_KEEPALIVE_VALS"):
        try:
            sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, int(idle_sec * 1000), int(interval_sec * 1000)))
        except Exception:
            pass
    else:
        for opt_name, val in (("TCP_KEEPIDLE", idle_sec), ("TCP_KEEPALIVE", idle_sec), ("TCP_KEEPINTVL", interval_sec), ("TCP_KEEPCNT", count)):
            opt = getattr(socket, opt_name, None)
            if opt is not None:
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, opt, int(val))
                except Exception:
                    pass


class StandbyRelayHandler(socketserver.BaseRequestHandler):
    def handle(self):
        client_ip = self.client_address[0]
        cfg = load_standby_cfg()
        allowed = set(cfg.get("allowed_client_ips") or cfg.get("standby_allowed_client_ips") or ["127.0.0.1"])
        allowed.add("127.0.0.1")
        if (client_ip not in allowed) or (not audit_local_upstream(force=False).get("admitted")):
            try:
                self.request.close()
            except Exception:
                pass
            return

        upstream = None
        registered = False
        try:
            upstream = socket.create_connection(LOCAL_UPSTREAM_ADDR, timeout=6.0)
            with _ACTIVE_LOCK:
                if len(_ACTIVE_SOCKETS) >= MAX_ACTIVE_SOCKETS:
                    return
                _ACTIVE_SOCKETS.add(self.request)
                _ACTIVE_SOCKETS.add(upstream)
                registered = True

            for s in (self.request, upstream):
                _configure_fast_tcp_keepalive(s, idle_sec=15, interval_sec=5, count=4)
                try:
                    s.settimeout(RELAY_IDLE_TIMEOUT_SEC)
                except Exception:
                    pass

            def _pipe(src, dst):
                try:
                    while True:
                        buf = src.recv(65536)
                        if not buf:
                            break
                        dst.sendall(buf)
                except Exception:
                    pass
                finally:
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except Exception:
                        pass

            t_up = threading.Thread(target=_pipe, args=(self.request, upstream), daemon=True)
            t_dn = threading.Thread(target=_pipe, args=(upstream, self.request), daemon=True)
            t_up.start()
            t_dn.start()
            t_up.join()
            t_dn.join()
        except Exception:
            pass
        finally:
            if registered:
                with _ACTIVE_LOCK:
                    _ACTIVE_SOCKETS.discard(self.request)
                    if upstream is not None:
                        _ACTIVE_SOCKETS.discard(upstream)
            for sk in (upstream, self.request):
                if sk is not None:
                    try:
                        sk.close()
                    except Exception:
                        pass


if __name__ == "__main__":
    if not acquire_singleton_mutex():
        raise SystemExit(0)

    cfg0 = load_standby_cfg()
    target_bind_ips = list(dict.fromkeys(["127.0.0.1"] + list(cfg0.get("bind_ips") or [])))
    bound = set()

    def _try_bind_all():
        for bip in target_bind_ips:
            if bip in bound:
                continue
            try:
                srv = ThreadedTCPServer((bip, RELAY_PORT), StandbyRelayHandler)
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                bound.add(bip)
                print(f"STANDBY_18989_LISTENING: socks5://{bip}:{RELAY_PORT}", flush=True)
            except Exception as exc:
                print(f"WARN bind {bip}:{RELAY_PORT} -> {exc}", flush=True)

    _try_bind_all()
    if "127.0.0.1" not in bound:
        raise SystemExit("ERROR: Could not bind 127.0.0.1:18989")

    def _bg_patrol():
        while True:
            if len(bound) < len(target_bind_ips):
                _try_bind_all()
            audit_local_upstream(force=False)
            time.sleep(20.0)

    threading.Thread(target=_bg_patrol, daemon=True).start()
    threading.Event().wait()
