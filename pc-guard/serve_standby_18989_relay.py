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
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
from ai_exit_policy import is_clean_us_ai_exit  # noqa: E402

CFG_FILE = os.environ.get("NENEXU_STANDBY_CONFIG") or os.path.join(BASE_DIR, "local_standby_18989.json")
HOMELAB_CFG_FALLBACK = os.path.join(BASE_DIR, "local_homelab.json")
RELAY_PORT = 18989
LOCAL_UPSTREAM_ADDR = ("127.0.0.1", 30808)
RELAY_IDLE_TIMEOUT_SEC = 300.0
EXIT_AUDIT_TTL_SEC = 20.0
GEO_IP_CACHE_TTL_SEC = 6 * 3600.0
MAX_GEO_IP_CACHE = 64
MAX_ACTIVE_SOCKETS = 512
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_ACTIVE_LOCK = threading.RLock()
_ACTIVE_SOCKETS = set()
_AUDIT_LOCK = threading.Lock()
_AUDIT_REFRESHING = False
_AUDIT_CACHE = {"admitted": False, "quality": "init", "checked_at": 0.0, "ip": "", "region": "", "org": "", "gen": 0}
_GEO_IP_CACHE = {}
_CFG_CACHE = {"path": "", "mtime": -1.0, "data": {}}


def load_standby_cfg() -> dict:
    for p in (CFG_FILE, HOMELAB_CFG_FALLBACK):
        if os.path.isfile(p):
            try:
                mt = os.path.getmtime(p)
                if _CFG_CACHE["path"] == p and _CFG_CACHE["mtime"] == mt:
                    return dict(_CFG_CACHE["data"])
                with open(p, "r", encoding="utf-8-sig") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    _CFG_CACHE.update({"path": p, "mtime": mt, "data": d})
                    return dict(d)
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
    now = time.monotonic()
    checked = float(_AUDIT_CACHE.get("checked_at") or 0.0)
    if not force and checked > 0.0 and (now - checked) < EXIT_AUDIT_TTL_SEC:
        return dict(_AUDIT_CACHE)
    with _AUDIT_LOCK:
        now = time.monotonic()
        checked = float(_AUDIT_CACHE.get("checked_at") or 0.0)
        if not force and checked > 0.0 and (now - checked) < EXIT_AUDIT_TTL_SEC:
            return dict(_AUDIT_CACHE)
        return _audit_local_upstream_locked(now)


def get_cached_admission_nonblocking() -> dict:
    """Returns current cached admission state immediately without stalling incoming connections on 18s WAN probes;
    triggers an async background refresh if TTL has expired."""
    global _AUDIT_REFRESHING
    snap = dict(_AUDIT_CACHE)
    now = time.monotonic()
    checked = float(snap.get("checked_at") or 0.0)
    if checked <= 0.0 or (now - checked) >= EXIT_AUDIT_TTL_SEC:
        if (now - checked) >= (EXIT_AUDIT_TTL_SEC * 2.5):
            snap["admitted"] = False
        if not _AUDIT_REFRESHING:
            _AUDIT_REFRESHING = True

            def _bg_refresh():
                global _AUDIT_REFRESHING
                try:
                    audit_local_upstream(force=True)
                finally:
                    _AUDIT_REFRESHING = False

            threading.Thread(target=_bg_refresh, daemon=True).start()
    return snap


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
        next_gen = int(_AUDIT_CACHE.get("gen") or 0) + 1
        res = {"admitted": False, "quality": "blocked_upstream_offline", "checked_at": now, "ip": "", "region": "", "org": "", "gen": next_gen}
        _AUDIT_CACHE.update(res)
        sever_all_active_sockets()
        return dict(res)
    finally:
        s.close()

    live_ip = ""
    op_px = urllib.request.build_opener(urllib.request.ProxyHandler({"http": px, "https": px}))
    for ip_u in ("https://api.ipify.org?format=json", "https://www.cloudflare.com/cdn-cgi/trace"):
        try:
            raw_ip = op_px.open(urllib.request.Request(ip_u, headers={"User-Agent": "curl/8.7.1"}), timeout=4.0).read().decode("utf-8", "replace")
            if "ipify.org" in ip_u:
                live_ip = str(json.loads(raw_ip).get("ip") or "").strip()
            else:
                for ln in raw_ip.splitlines():
                    if ln.startswith("ip="):
                        live_ip = ln.split("=", 1)[1].strip()
                        break
            if live_ip:
                break
        except Exception:
            continue

    ip_s, cc_s, reg_s, org_s = "", "", "", ""
    curl_bin = "curl.exe" if os.name == "nt" else "curl"
    cached_geo = _GEO_IP_CACHE.get(live_ip) if live_ip else None
    if cached_geo and (now - float(cached_geo.get("ts") or 0.0)) < GEO_IP_CACHE_TTL_SEC:
        ip_s = live_ip
        cc_s = str(cached_geo.get("cc") or "")
        reg_s = str(cached_geo.get("region") or "")
        org_s = str(cached_geo.get("org") or "")
    else:
        for geo_u in ("https://ipinfo.io/json", "https://ipapi.co/json/", "https://ipwho.is/"):
            raw = ""
            try:
                op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": px, "https": px}))
                raw = op.open(urllib.request.Request(geo_u, headers={"User-Agent": "curl/8.7.1", "Accept": "application/json"}), timeout=5.0).read().decode("utf-8", "replace")
            except Exception:
                raw = ""
            if (not raw) or (not raw.lstrip().startswith("{")):
                try:
                    rc = subprocess.run(
                        [curl_bin, "-4", "-sS", "--connect-timeout", "4", "-m", "5", "-x", px, geo_u],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        creationflags=CREATE_NO_WINDOW,
                        timeout=7,
                    )
                    if rc.returncode == 0 and (rc.stdout or "").lstrip().startswith("{"):
                        raw = rc.stdout
                except Exception:
                    raw = ""
            if not raw:
                continue
            try:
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
                elif "ipapi.co" in geo_u:
                    if j.get("error") or not j.get("ip"):
                        continue
                    ip_s = str(j.get("ip") or "").strip()
                    cc_s = str(j.get("country_code") or "").strip().upper()
                    reg_s = str(j.get("region") or "").strip()
                    asn_v = str(j.get("asn") or "").strip()
                    o_v = str(j.get("org") or "").strip()
                    org_s = f"{asn_v} {o_v}".strip() if (asn_v and not o_v.upper().startswith(asn_v.upper())) else (o_v or asn_v)
                else:
                    if not j.get("ip"):
                        continue
                    ip_s = str(j.get("ip") or "").strip()
                    cc_s = str(j.get("country") or "").strip().upper()
                    reg_s = str(j.get("region") or "").strip()
                    org_s = str(j.get("org") or "").strip()
                if ip_s and cc_s and org_s:
                    if len(_GEO_IP_CACHE) >= MAX_GEO_IP_CACHE:
                        oldest_ip = min(_GEO_IP_CACHE.keys(), key=lambda k: float(_GEO_IP_CACHE[k].get("ts") or 0.0))
                        _GEO_IP_CACHE.pop(oldest_ip, None)
                    _GEO_IP_CACHE[ip_s] = {"cc": cc_s, "region": reg_s, "org": org_s, "ts": now}
                    break
            except Exception:
                continue
        if (not (ip_s and cc_s and org_s)) and cached_geo and live_ip:
            ip_s = live_ip
            cc_s = str(cached_geo.get("cc") or "")
            reg_s = str(cached_geo.get("region") or "")
            org_s = str(cached_geo.get("org") or "")

    g_ok = False
    hk_redir = False
    try:
        rg = subprocess.run(
            [curl_bin, "-4", "-sS", "-D", "-", "-o", "NUL" if os.name == "nt" else "/dev/null", "--connect-timeout", "4", "-m", "6", "-x", px, "https://www.google.com/"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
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

    clean_asn_ip = is_clean_us_ai_exit(ip_s, cc_s, org_s, reject_datacenter=True)
    region_ok = (not want_region) or (bool(reg_s) and reg_s.lower() == want_region.lower())
    if not ip_s or cc_s != "US":
        qual = "blocked_non_us"
    elif hk_redir:
        qual = "blocked_hk_redirect"
    elif not clean_asn_ip:
        qual = "blocked_bad_or_missing_asn"
    elif not region_ok:
        qual = f"blocked_region_mismatch_{reg_s or 'unknown'}"
    elif not g_ok:
        qual = "blocked_google_unverified"
    else:
        qual = "clean_us"

    cur_gen = int(_AUDIT_CACHE.get("gen") or 0)
    if qual != "clean_us":
        cur_gen += 1
    res = {
        "admitted": (qual == "clean_us"),
        "quality": qual,
        "checked_at": now,
        "ip": ip_s,
        "region": reg_s,
        "org": org_s,
        "gen": cur_gen,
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
        adm_snap = get_cached_admission_nonblocking()
        if (client_ip not in allowed) or (not adm_snap.get("admitted")):
            try:
                self.request.close()
            except Exception:
                pass
            return
        snap_gen = int(adm_snap.get("gen") or 0)

        upstream = None
        registered = False
        try:
            upstream = socket.create_connection(LOCAL_UPSTREAM_ADDR, timeout=5.0)
            with _ACTIVE_LOCK:
                if (not _AUDIT_CACHE.get("admitted")) or (int(_AUDIT_CACHE.get("gen") or 0) != snap_gen) or (len(_ACTIVE_SOCKETS) >= MAX_ACTIVE_SOCKETS):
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

            done_ev = threading.Event()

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
                    done_ev.set()
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except Exception:
                        pass

            t_up = threading.Thread(target=_pipe, args=(self.request, upstream), daemon=True)
            t_dn = threading.Thread(target=_pipe, args=(upstream, self.request), daemon=True)
            t_up.start()
            t_dn.start()
            done_ev.wait(timeout=RELAY_IDLE_TIMEOUT_SEC)
            t_up.join(timeout=15.0)
            t_dn.join(timeout=15.0)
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

    audit_local_upstream(force=True)

    def _bg_patrol():
        while True:
            time.sleep(15.0)
            if len(bound) < len(target_bind_ips):
                _try_bind_all()
            audit_local_upstream(force=True)

    threading.Thread(target=_bg_patrol, daemon=True).start()
    threading.Event().wait()
