#!/usr/bin/env python3
"""
NENEXU Dual-NAS 24x7 Isolated Dual-Cabin AI Gateway (Pure Python 3 Stdlib + Native Mihomo)
- Cabin A (Owner / JM): :18988 Web Console & 1-Tap Config Sync + :18989 Whitelisted US AI Proxy Relay -> local Mihomo :31808
- Cabin B (Partner / Friend): :28988 Self-Service Web Console + :28989 Whitelisted US AI Proxy Relay -> local Mihomo :32808
100% subscription isolation, source-IP whitelist isolation, and per-device byte ledger.
Zero hardcoded private IPs or subscription secrets in source code.
"""
import datetime
import hmac
import html
import http.server
import ipaddress
import json
import os
import re
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("NENEXU_GATEWAY_CONFIG") or os.path.join(BASE_DIR, "gateway_local_config.json")
MIHOMO_BIN = os.environ.get("NENEXU_MIHOMO_BIN") or os.path.join(BASE_DIR, "bin", "mihomo")


def resolve_executable_mihomo_bin() -> str:
    """TrueNAS SCALE 25.10 blocks direct execve() on /mnt ZFS data pools (ENOSYS),
    while /dev/shm tmpfs is mounted exec-enabled. Stage binary to /dev/shm idempotently when on Linux."""
    src_bin = MIHOMO_BIN
    if os.name == "nt" or not os.path.isfile(src_bin):
        return src_bin
    shm_dir = "/dev/shm"
    if os.path.isdir(shm_dir) and src_bin.startswith("/mnt/"):
        dst_bin = os.path.join(shm_dir, f"nenexu-mihomo-{os.getuid()}")
        try:
            need_copy = (not os.path.isfile(dst_bin)) or (os.path.getsize(dst_bin) != os.path.getsize(src_bin))
            if need_copy:
                tmp_b = f"{dst_bin}.tmp.{os.getpid()}"
                shutil.copy2(src_bin, tmp_b)
                os.chmod(tmp_b, 0o755)
                os.replace(tmp_b, dst_bin)
            else:
                os.chmod(dst_bin, 0o755)
            return dst_bin
        except Exception:
            return src_bin
    return src_bin
TZ_HK = datetime.timezone(datetime.timedelta(hours=8))

MAX_LEDGER_DAYS = 14
MAX_DEVICES_PER_DAY = 64
MAX_ACTIVE_RELAY_SOCKETS = 512
RELAY_IDLE_TIMEOUT_SEC = 300.0
EXIT_QUALITY_CACHE_TTL_SEC = 25.0
FLUSH_INTERVAL_SEC = 15.0


def now_hk_str(fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    return datetime.datetime.now(TZ_HK).strftime(fmt)


def load_json(path: str, default):
    if not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json_atomic(path: str, data) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def fmt_bytes(num_bytes: int) -> str:
    b = float(max(0, int(num_bytes)))
    if b >= 1024 ** 3:
        return f"{b / (1024 ** 3):.2f} GiB"
    if b >= 1024 ** 2:
        return f"{b / (1024 ** 2):.2f} MB"
    if b >= 1024:
        return f"{b / 1024:.1f} KB"
    return f"{int(b)} B"


def mask_sub_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return "未配置（0 消耗他人订阅）"
    try:
        p = urllib.parse.urlparse(u)
        tail = (p.path or "")[-6:] if len(p.path or "") > 10 else "***"
        return f"{p.scheme}://{p.netloc}/...{tail}"
    except Exception:
        return u[:18] + "..."


def extract_clean_sub_url(raw_text: str) -> str:
    """Extracts clean https:// or http:// subscription URL even if user pastes surrounding WeChat/tutorial text."""
    s = (raw_text or "").strip()
    if not s:
        return ""
    m = re.search(r"https?://[^\s\"'<>，。；！）)】\]]+", s)
    return m.group(0).strip() if m else s


BAD_PROXY_ASN_RE = re.compile(
    r"(AKILE|AS61112|Baxet|AS26383|M247|AS9009|Datacamp|AS60068|Cogent|AS174\b|"
    r"BlueVPS|AS62005|Netsec|AS963\b|N963|Enzu|AS18978|HostPapa|AS36352|Interserver|AS19318|"
    r"ColoCrossing|Psychz|Sharktech|Multacom|Zenlayer|Choopa|Vultr|Leaseweb|Contabo|Hostinger)",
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
KNOWN_POISONED_NODE_TOKENS = [
    "倍率",
    r"[2-9]\d*x",
    "[2-9]x",
    "到期",
    "剩余",
    "官网",
    "套餐",
    "网址",
    "群",
    "1060sk",
    "1061sk",
    r"100\d优化",
    r"101\d优化",
    "1020优化",
    "1055优化",
    "1056优化",
    r"1005\b",
    "1070",
    "1071",
    "1072",
    "1073",
    "1075",
    "1078",
    "1079",
    "1080",
    "1081",
]
CGNAT_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")


class _SafeHTTPSRedirectHandler(urllib.request.HTTPRedirectHandler):
    """OWASP hop-by-hop anti-SSRF redirect validator: blocks >3 hops, http://, or private/CGNAT/loopback IPs."""

    max_repeats = 3
    max_redirections = 3

    def __init__(self, max_hops: int = 3):
        super().__init__()
        self._max_hops = max(1, int(max_hops))
        self._hops_seen = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        abs_url = urllib.parse.urljoin(req.full_url, newurl)
        if not validate_sub_url(abs_url, resolve_dns=True):
            raise urllib.error.URLError(f"Blocked unsafe redirect target: {abs_url}")
        prior_hops = len(getattr(req, "redirect_dict", {}) or {})
        self._hops_seen += 1
        if prior_hops >= self._max_hops or self._hops_seen > self._max_hops:
            raise urllib.error.URLError(f"Blocked excessive redirects (>{self._max_hops} hops)")
        return super().redirect_request(req, fp, code, msg, headers, abs_url)


def _is_public_unicast_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if (
        not ip_obj.is_global
        or ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return False
    if ip_obj.version == 4 and ip_obj in CGNAT_TAILSCALE_NET:
        return False
    return True


def validate_sub_url(url: str, resolve_dns: bool = False) -> bool:
    """Strict HTTPS-only, anti-SSRF subscription URL validator (blocks http://, localhost, RFC1918, loopback, link-local, and Tailscale CGNAT)."""
    u = (url or "").strip()
    if not u or any(c in u for c in ("\r", "\n", '"', "'", " ", "\t")):
        return False
    p = urllib.parse.urlparse(u)
    if p.scheme.lower() != "https" or not p.netloc or not p.hostname:
        return False
    host = p.hostname.strip().lower().rstrip(".")
    if not host or host in ("localhost",) or host.endswith((".local", ".lan", ".internal", ".ts.net", ".home", ".arpa")):
        return False
    try:
        ipaddress.ip_address(host)
        return _is_public_unicast_ip(host)
    except ValueError:
        pass
    if "." not in host:
        return False
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, p.port or 443, type=socket.SOCK_STREAM)
            if not infos:
                return False
            for fam, _, _, _, sockaddr in infos:
                if fam in (socket.AF_INET, socket.AF_INET6):
                    if not _is_public_unicast_ip(sockaddr[0]):
                        return False
        except Exception:
            return False
    return True


def build_mihomo_cabin_yaml(sub_url: str, mixed_port: int, controller_port: int, extra_proxies=None, extra_excludes=None) -> str:
    extra_proxies = [p for p in (extra_proxies or []) if isinstance(p, dict) and p.get("name") and p.get("type")]
    extra_lines = "\n".join("  - " + json.dumps(p, ensure_ascii=False) for p in extra_proxies)
    extra_names = [p["name"] for p in extra_proxies]
    proxies_section = f"proxies:\n{extra_lines}\n" if extra_lines else "proxies:\n  - {name: 'PENDING-SUB', type: direct}\n"

    if validate_sub_url(sub_url) or extra_names:
        excl_tokens = list(KNOWN_POISONED_NODE_TOKENS)
        for tok in (extra_excludes or []):
            t_clean = re.escape(str(tok).strip())
            if t_clean and t_clean not in excl_tokens:
                excl_tokens.append(t_clean)
        excl_regex = "(?i)(" + "|".join(excl_tokens) + ")"
        excl_yaml_escaped = json.dumps(excl_regex, ensure_ascii=False)
        # Fail-Closed fallback tail: if 0 clean US nodes exist in cabin_sub, Mihomo falls through to REJECT (never serves poisoned nodes!)
        group_proxies = list(extra_names) + ["REJECT"]
        extra_proxies_yaml = "\n    proxies:\n" + "\n".join(f"      - {json.dumps(n, ensure_ascii=False)}" for n in group_proxies)
        provider_section = ""
        use_section = ""
        if validate_sub_url(sub_url):
            provider_section = f"""proxy-providers:
  cabin_sub:
    type: http
    url: {json.dumps(sub_url.strip(), ensure_ascii=False)}
    path: ./providers/cabin_sub.yaml
    interval: 3600
    header:
      User-Agent:
        - "ClashMetaForAndroid/2.11.5"
    filter: "(?i)(美国|\\\\bUS\\\\b|United States|America|洛杉矶|硅谷|圣何塞|西雅图|纽约|芝加哥|达拉斯|俄勒冈)"
    exclude-filter: {excl_yaml_escaped}
    health-check:
      enable: true
      url: "https://www.gstatic.com/generate_204"
      interval: 45
      timeout: 4000
      lazy: false
"""
            use_section = "\n    use:\n      - cabin_sub"

        # US-ONLY Fail-Closed: Overseas-Emergency (JP/SG/KR/EU) removed so AI sessions NEVER drift outside the US
        return f"""mixed-port: {int(mixed_port)}
bind-address: 127.0.0.1
allow-lan: false
mode: rule
log-level: warning
ipv6: false
unified-delay: true
tcp-concurrent: true
external-controller: 127.0.0.1:{int(controller_port)}
dns:
  enable: true
  ipv6: false
  default-nameserver:
    - 223.5.5.5
    - 119.29.29.29
    - 1.1.1.1
  nameserver:
    - https://1.1.1.1/dns-query
    - https://8.8.8.8/dns-query
{proxies_section}{provider_section}proxy-groups:
  - name: "US-AI-Auto"
    type: fallback
    url: "https://www.gstatic.com/generate_204"
    interval: 45
    timeout: 4500
    max-failed-times: 3
    lazy: false{extra_proxies_yaml}{use_section}
  - name: "CABIN-EXIT"
    type: select
    proxies:
      - "US-AI-Auto"
rules:
  - "MATCH,CABIN-EXIT"
"""
    return ""


class BoundedCabinLedger:
    """Thread-safe, memory-bounded per-device daily & cumulative byte ledger (Rule 22 compliant)."""

    def __init__(self, ledger_path: str):
        self.ledger_path = ledger_path
        self.lock = threading.Lock()
        raw = load_json(ledger_path, {})
        self.total_by_ip = dict(raw.get("total_by_ip") or {})
        self.daily = dict(raw.get("daily") or {})
        self._dirty = False
        self._last_flush = time.time()
        self._prune_locked()

    def _prune_locked(self) -> None:
        if len(self.daily) > MAX_LEDGER_DAYS:
            for k in sorted(self.daily.keys())[:-MAX_LEDGER_DAYS]:
                self.daily.pop(k, None)
        if len(self.total_by_ip) > MAX_DEVICES_PER_DAY * 2:
            top_ips = sorted(self.total_by_ip.items(), key=lambda kv: -int(kv[1]))[:MAX_DEVICES_PER_DAY]
            self.total_by_ip = dict(top_ips)

    def record_bytes(self, client_ip: str, nbytes: int) -> None:
        if nbytes <= 0:
            return
        today = now_hk_str("%Y-%m-%d")
        with self.lock:
            day_map = self.daily.setdefault(today, {})
            if client_ip not in day_map and len(day_map) >= MAX_DEVICES_PER_DAY:
                client_ip = "other_overflow"
            day_map[client_ip] = int(day_map.get(client_ip, 0)) + int(nbytes)
            self.total_by_ip[client_ip] = int(self.total_by_ip.get(client_ip, 0)) + int(nbytes)
            self._dirty = True
            now = time.time()
            if now - self._last_flush >= FLUSH_INTERVAL_SEC:
                self._flush_locked(now)

    def _flush_locked(self, now: float) -> None:
        self._prune_locked()
        try:
            save_json_atomic(self.ledger_path, {
                "updated_at": now_hk_str(),
                "total_by_ip": self.total_by_ip,
                "daily": self.daily,
            })
            self._dirty = False
            self._last_flush = now
        except Exception:
            pass

    def flush(self) -> None:
        with self.lock:
            if self._dirty:
                self._flush_locked(time.time())

    def snapshot(self, device_labels: dict) -> dict:
        today = now_hk_str("%Y-%m-%d")
        with self.lock:
            today_map = dict(self.daily.get(today) or {})
            tot_map = dict(self.total_by_ip)
        all_ips = sorted(set(today_map.keys()) | set(tot_map.keys()), key=lambda ip: -(today_map.get(ip, 0) * 1000 + tot_map.get(ip, 0)))
        rows = []
        today_sum = 0
        tot_sum = 0
        for ip in all_ips:
            tb = int(today_map.get(ip, 0))
            cb = int(tot_map.get(ip, 0))
            today_sum += tb
            tot_sum += cb
            rows.append({
                "ip": ip,
                "label": device_labels.get(ip, "已授权组网终端"),
                "today_bytes": tb,
                "total_bytes": cb,
            })
        return {"today": today, "today_sum": today_sum, "total_sum": tot_sum, "rows": rows}


class IsolatedCabinRuntime:
    """Manages one completely isolated Mihomo core + whitelisted relay + self-service web console."""

    def __init__(self, global_cfg: dict, cabin_key: str):
        self.global_cfg = global_cfg
        self.cabin_key = cabin_key
        self.node_role = global_cfg.get("node_name", "TrueNAS")
        self.bind_ips = list(global_cfg.get("bind_ips") or ["127.0.0.1"])
        self.cabin_dir = os.path.join(BASE_DIR, f"runtime_{cabin_key}")
        os.makedirs(os.path.join(self.cabin_dir, "providers"), exist_ok=True)
        self.state_file = os.path.join(self.cabin_dir, "cabin_state.json")
        self.ledger = BoundedCabinLedger(os.path.join(self.cabin_dir, "traffic_ledger.json"))
        self.proc_lock = threading.Lock()
        self.mihomo_proc = None
        self._audit_lock = threading.Lock()
        self._exit_quality_cache = {"quality": "unknown", "checked_at": 0.0, "active_node": ""}
        self._relay_sock_lock = threading.Lock()
        self._active_relay_sockets = set()
        self._node_peek_cache = {"node": "", "ts": 0.0}

        # Seed initial cabin_state.json from global_cfg if not yet created
        init_c = (global_cfg.get("cabins") or {}).get(cabin_key) or {}
        st = load_json(self.state_file, {})
        changed = False
        for k in ("title", "owner_label", "web_port", "relay_port", "mihomo_port", "controller_port",
                  "primary_gateway", "secondary_gateway", "peer_sync_url", "peer_token"):
            if init_c.get(k) is not None and st.get(k) != init_c.get(k):
                st[k] = init_c[k]
                changed = True
        if "sub_url" not in st:
            st["sub_url"] = init_c.get("initial_sub_url", "")
            changed = True
        base_wl = dict(init_c.get("allowed_devices") or {})
        if init_c.get("strict_sync_whitelist"):
            # Purge any non-owner / shared admin IPs from isolated partner cabin whitelist
            cur_wl = dict(base_wl)
            if st.get("allowed_devices") != cur_wl:
                st["allowed_devices"] = cur_wl
                changed = True
        else:
            cur_wl = dict(st.get("allowed_devices") or {})
            for ip, lbl in base_wl.items():
                if ip not in cur_wl:
                    cur_wl[ip] = lbl
                    changed = True
            if self.cabin_key == "jm":
                cur_wl.setdefault("127.0.0.1", "本机回环自检")
            st["allowed_devices"] = cur_wl
        if "static_files_dir" not in st and init_c.get("static_files_dir"):
            st["static_files_dir"] = init_c["static_files_dir"]
            changed = True
        if changed:
            save_json_atomic(self.state_file, st)

    def get_state(self) -> dict:
        return load_json(self.state_file, {})

    def is_ip_allowed(self, ip: str, allow_admin: bool = False, health_only: bool = False) -> bool:
        """Zero-Trust cabin isolation:
        - Only devices in this cabin's `allowed_devices` may access `/`, `/save`, `/cabin-client.yaml`, or the `:relay_port` proxy.
        - `admin_ips` and `127.0.0.1` may query read-only anonymized `/api/health` (`health_only=True`),
          and `127.0.0.1` / `admin_ips` only get full console access on the `jm` owner cabin, NEVER on `friend` cabin.
        """
        st = self.get_state()
        allowed = st.get("allowed_devices") or {}
        if ip in allowed:
            return True
        if health_only:
            admins = set(self.global_cfg.get("admin_ips") or [])
            if ip == "127.0.0.1" or ip in admins:
                return True
        if allow_admin and self.cabin_key == "jm":
            admins = set(self.global_cfg.get("admin_ips") or [])
            if ip == "127.0.0.1" or ip in admins:
                return True
        return False

    def ensure_mihomo_running(self, force_restart: bool = False) -> bool:
        st = self.get_state()
        sub_url = (st.get("sub_url") or "").strip()
        m_port = int(st.get("mihomo_port") or 31808)
        c_port = int(st.get("controller_port") or 31813)
        cfg_yaml = build_mihomo_cabin_yaml(sub_url, m_port, c_port, st.get("extra_proxies"))

        exec_bin = resolve_executable_mihomo_bin()
        with self.proc_lock:
            if not cfg_yaml or not os.path.isfile(exec_bin):
                self._stop_mihomo_locked()
                return False
            if self.mihomo_proc is not None and self.mihomo_proc.poll() is None and not force_restart:
                return True
            self._stop_mihomo_locked()
            cfg_file = os.path.join(self.cabin_dir, "config.yaml")
            with open(cfg_file, "w", encoding="utf-8") as f:
                f.write(cfg_yaml)
            log_path = os.path.join(self.cabin_dir, "mihomo.log")
            log_f = open(log_path, "ab")
            try:
                self.mihomo_proc = subprocess.Popen(
                    [exec_bin, "-d", self.cabin_dir, "-f", cfg_file],
                    stdin=subprocess.DEVNULL,
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                    close_fds=True,
                )
            finally:
                log_f.close()
            return True

    def _stop_mihomo_locked(self) -> None:
        if self.mihomo_proc is not None:
            try:
                if self.mihomo_proc.poll() is None:
                    self.mihomo_proc.terminate()
                    try:
                        self.mihomo_proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        self.mihomo_proc.kill()
                        self.mihomo_proc.wait(timeout=2.0)
            except Exception:
                pass
            self.mihomo_proc = None

    def stop(self) -> None:
        self.sever_active_relay_sockets()
        with self.proc_lock:
            self._stop_mihomo_locked()
        self.ledger.flush()

    def register_relay_sockets(self, cli_sock, up_sock) -> bool:
        with self._relay_sock_lock:
            if len(self._active_relay_sockets) >= MAX_ACTIVE_RELAY_SOCKETS:
                return False
            if cli_sock is not None:
                self._active_relay_sockets.add(cli_sock)
            if up_sock is not None:
                self._active_relay_sockets.add(up_sock)
            return True

    def unregister_relay_sockets(self, cli_sock, up_sock) -> None:
        with self._relay_sock_lock:
            if cli_sock is not None:
                self._active_relay_sockets.discard(cli_sock)
            if up_sock is not None:
                self._active_relay_sockets.discard(up_sock)

    def sever_active_relay_sockets(self) -> int:
        with self._relay_sock_lock:
            to_close = list(self._active_relay_sockets)
            self._active_relay_sockets.clear()
        closed = 0
        for sk in to_close:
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

    def _peek_mihomo_selected_node(self, max_age: float = 2.0):
        """Returns current Mihomo US-AI-Auto selected node name, or None if controller isn't queried/configured."""
        now = time.time()
        if (now - float(self._node_peek_cache.get("ts") or 0.0)) < max_age and self._node_peek_cache.get("ts"):
            return self._node_peek_cache.get("node")
        st = self.get_state()
        c_port = int(st.get("controller_port") or 0)
        if c_port <= 0:
            return None
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{c_port}/proxies/US-AI-Auto", timeout=0.9) as r:
                d = json.loads(r.read().decode("utf-8"))
                now_n = str(d.get("now") or "")
            self._node_peek_cache = {"node": now_n, "ts": now}
            return now_n
        except Exception:
            return None

    def audit_exit_quality(self, force: bool = False) -> dict:
        now = time.time()
        cur_node = self._peek_mihomo_selected_node()
        has_running_mihomo = (self.mihomo_proc is not None and self.mihomo_proc.poll() is None)
        snap = dict(self._exit_quality_cache)
        cached_node = snap.get("active_node")
        node_unknown_with_ctrl = (has_running_mihomo or bool(cached_node)) and (cur_node is None)
        node_changed = (cur_node is not None and cached_node not in (None, "") and cur_node != cached_node)
        if (
            not force
            and not node_unknown_with_ctrl
            and not node_changed
            and (now - float(snap.get("checked_at") or 0.0)) < EXIT_QUALITY_CACHE_TTL_SEC
        ):
            return snap

        with self._audit_lock:
            now = time.time()
            snap = dict(self._exit_quality_cache)
            cached_node = snap.get("active_node")
            node_changed = (cur_node is not None and cached_node not in (None, "") and cur_node != cached_node)
            if (
                not force
                and not node_unknown_with_ctrl
                and not node_changed
                and (now - float(snap.get("checked_at") or 0.0)) < EXIT_QUALITY_CACHE_TTL_SEC
            ):
                return snap

            st = self.get_state()
            if not validate_sub_url(st.get("sub_url", "")) and not st.get("extra_proxies"):
                res = {"quality": "waiting_sub", "admitted": False, "checked_at": now, "active_node": cur_node or ""}
                self._exit_quality_cache = res
                self.sever_active_relay_sockets()
                return dict(res)
            if node_unknown_with_ctrl:
                res = {"quality": "blocked_controller_unreachable", "admitted": False, "checked_at": now, "active_node": ""}
                self._exit_quality_cache = res
                self.sever_active_relay_sockets()
                return dict(res)
            if cur_node in ("REJECT",):
                res = {"quality": "blocked_no_clean_us", "admitted": False, "checked_at": now, "active_node": cur_node}
                self._exit_quality_cache = res
                self.sever_active_relay_sockets()
                return dict(res)

            m_port = int(st.get("mihomo_port") or 31808)
            want_reg = str(st.get("preferred_us_region") or "").strip()
            px = f"http://127.0.0.1:{m_port}"
            ip_s, cc_s, reg_s, org_s = "", "", "", ""
            for geo_u in ("https://ipwho.is/", "https://ipinfo.io/json"):
                try:
                    op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": px, "https": px}))
                    raw_ip = op.open(urllib.request.Request(geo_u, headers={"User-Agent": "curl/8.0", "Accept": "application/json"}), timeout=5.0).read().decode("utf-8", "replace")
                    j_ip = json.loads(raw_ip)
                    if "ipwho.is" in geo_u:
                        if j_ip.get("success") is False or not j_ip.get("ip"):
                            continue
                        conn_o = j_ip.get("connection") or {}
                        asn_p = f"AS{conn_o.get('asn')} " if conn_o.get("asn") else ""
                        ip_s = str(j_ip.get("ip") or "").strip()
                        cc_s = str(j_ip.get("country_code") or "").strip().upper()
                        reg_s = str(j_ip.get("region") or "").strip()
                        org_s = f"{asn_p}{conn_o.get('org') or conn_o.get('isp') or ''}".strip()
                    else:
                        if not j_ip.get("ip"):
                            continue
                        ip_s = str(j_ip.get("ip") or "").strip()
                        cc_s = str(j_ip.get("country") or "").strip().upper()
                        reg_s = str(j_ip.get("region") or "").strip()
                        org_s = str(j_ip.get("org") or "").strip()
                    if ip_s and cc_s and org_s:
                        break
                except Exception:
                    continue

            if not ip_s:
                try:
                    op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": px, "https": px}))
                    tr = op.open(urllib.request.Request("https://chatgpt.com/cdn-cgi/trace", headers={"User-Agent": "curl/8.0"}), timeout=5.0).read().decode("utf-8", "replace")
                    kv = dict(ln.split("=", 1) for ln in tr.splitlines() if "=" in ln)
                    ip_s = kv.get("ip", "").strip()
                    cc_s = kv.get("loc", "").strip().upper()
                except Exception:
                    res = {"quality": "blocked_no_clean_us", "admitted": False, "checked_at": now, "active_node": cur_node or ""}
                    self._exit_quality_cache = res
                    self.sever_active_relay_sockets()
                    return dict(res)

            hk_redir = False
            g_code = "000"
            g_ok = False
            try:
                r_g = subprocess.run(
                    ["curl", "-4", "-sS", "-D", "-", "-o", "/dev/null", "-m", "6", "-x", px, "https://www.google.com/"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8,
                )
                st_lines = [
                    l.strip()
                    for l in (r_g.stdout or "").splitlines()
                    if l.strip().upper().startswith("HTTP/") and "connection established" not in l.lower()
                ]
                loc_lines = [l.strip() for l in (r_g.stdout or "").splitlines() if l.lower().startswith("location:")]
                if r_g.returncode == 0 and st_lines and len(st_lines[-1].split()) > 1:
                    g_code = st_lines[-1].split()[1]
                loc_v = loc_lines[-1].lower() if loc_lines else ""
                if any(b in loc_v for b in ("google.com.hk", "pref=hkredirect", "google.cn")):
                    hk_redir = True
                g_ok = (r_g.returncode == 0) and (g_code in ("200", "204", "301", "302")) and (not hk_redir)
            except Exception:
                g_ok = False

            bad_asn = bool(org_s and BAD_PROXY_ASN_RE.search(org_s))
            bad_ip = any(ip_s.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES)
            region_ok = (not want_reg) or (bool(reg_s) and reg_s.lower() == want_reg.lower())
            # Strictly affirmative Fail-Closed criteria: missing country, missing ASN/Org, region mismatch, or unverified Google MUST block!
            if not ip_s:
                qual = "blocked_no_clean_us"
            elif not cc_s or cc_s != "US":
                qual = f"blocked_non_us_{(cc_s or 'unknown').lower()}"
            elif hk_redir:
                qual = "blocked_hk_redirect"
            elif bad_asn or bad_ip:
                qual = "blocked_bad_asn"
            elif not org_s:
                qual = "blocked_unverified_asn"
            elif not region_ok:
                qual = f"blocked_region_mismatch_{(reg_s or 'unknown').lower()}"
            elif not g_ok:
                qual = "blocked_google_unverified"
            else:
                qual = "clean_us"

            res = {
                "quality": qual,
                "admitted": (qual == "clean_us"),
                "ip": ip_s,
                "country": cc_s,
                "region": reg_s,
                "org": org_s,
                "google_code": g_code,
                "google_hk_redirect": hk_redir,
                "bad_asn": (bad_asn or bad_ip),
                "checked_at": now,
                "active_node": cur_node or "",
            }
            self._exit_quality_cache = res
            if qual != "clean_us":
                self.sever_active_relay_sockets()
            return dict(res)

    def is_relay_admitted(self) -> bool:
        """Fail-Closed Exit Admission Control: NEVER forward client AI traffic unless NAS active exit is verified `clean_us`!"""
        cur_node = self._peek_mihomo_selected_node()
        if cur_node in ("REJECT",):
            self.sever_active_relay_sockets()
            return False
        cached_node = self._exit_quality_cache.get("active_node")
        force_recheck = (cur_node is not None and cached_node not in (None, "") and cur_node != cached_node)
        eq = self.audit_exit_quality(force=force_recheck)
        return eq.get("quality") == "clean_us"

    def query_active_node(self) -> dict:
        st = self.get_state()
        if not validate_sub_url(st.get("sub_url", "")) and not st.get("extra_proxies"):
            return {"status": "waiting_sub", "node": "待填入个人订阅（0 消耗他人流量）", "exit_quality": "waiting_sub", "relay_admitted": False}
        c_port = int(st.get("controller_port") or 31813)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{c_port}/proxies/US-AI-Auto", timeout=1.8) as r:
                d = json.loads(r.read().decode("utf-8"))
                now_n = d.get("now") or ""
                all_n = [n for n in (d.get("all") or []) if n != "REJECT"]
            eq = self.audit_exit_quality(force=False)
            qual = eq.get("quality", "unknown")
            admitted = (qual == "clean_us") and bool(now_n) and (now_n != "REJECT")
            status_s = "online" if admitted else ("blocked_fail_closed" if now_n == "REJECT" or qual.startswith("blocked_") else "warming")
            return {
                "status": status_s,
                "node": now_n if admitted else f"Fail-Closed 阻断保护 ({qual}: 无干净标准协议美区节点，拒绝转发毒节点)",
                "count": len(all_n),
                "exit_quality": qual,
                "relay_admitted": admitted,
                "google_hk_redirect": bool(eq.get("google_hk_redirect", False)),
                "exit_country": eq.get("country", ""),
                "exit_region": eq.get("region", ""),
                "exit_org": eq.get("org", ""),
            }
        except Exception:
            return {"status": "starting", "node": "内核正在启动或拉取订阅...", "count": 0, "exit_quality": "starting", "relay_admitted": False}

    def verify_remote_sub_redirects_safe(self, url: str) -> tuple:
        """Actively verifies subscription URL with hop-by-hop anti-SSRF redirect handler (max 3 HTTPS public hops, strict Fail-Closed)."""
        if not validate_sub_url(url, resolve_dns=True):
            return False, "订阅链接安全校验未通过：必须为公网 https:// 域名或公网单播 IP（已阻断私网/组网地址）"
        opener = urllib.request.build_opener(_SafeHTTPSRedirectHandler(max_hops=3))
        req = urllib.request.Request(url, headers={"User-Agent": "ClashMetaForAndroid/2.11.5"}, method="GET")
        try:
            with opener.open(req, timeout=6.0) as resp:
                final_u = resp.geturl()
                if not validate_sub_url(final_u, resolve_dns=True):
                    return False, "订阅重定向目标命中非公网或非 HTTPS 地址，已被安全网关拦截"
                resp.read(256)
            return True, "ok"
        except urllib.error.HTTPError as he:
            if "Blocked" in str(he):
                return False, "订阅重定向链超过 3 跳或命中非安全地址，已被防 SSRF 网关阻断"
            return False, f"订阅远端返回异常状态码 (HTTP {he.code})，为防止未验证重定向已拒绝保存"
        except urllib.error.URLError as ue:
            if "Blocked excessive redirects" in str(ue):
                return False, "订阅重定向跳数超过 3 次上限，已被防 SSRF 网关阻断"
            if "Blocked unsafe redirect" in str(ue):
                return False, "订阅重定向链包含内网或非 HTTPS 地址，已被防 SSRF 网关阻断"
            return False, f"订阅远端 HTTPS 握手或连通性校验失败 ({str(ue.reason)[:80]})，已按 Fail-Closed 原则拒绝写入"
        except Exception as exc:
            return False, f"订阅远端安全预检异常 ({str(exc)[:80]})，已按 Fail-Closed 原则拒绝写入"

    def update_subscription(self, new_sub_url: str, extra_ip: str = "", extra_label: str = "", propagate_peer: bool = True) -> tuple:
        u = extract_clean_sub_url(new_sub_url)
        st = self.get_state()
        if u:
            if not validate_sub_url(u, resolve_dns=True):
                return False, "订阅链接安全校验未通过：必须为公网 https:// 机场订阅链接（已拦截 http 明文及局域网/组网私网地址）"
            ok_redir, msg_redir = self.verify_remote_sub_redirects_safe(u)
            if not ok_redir:
                return False, msg_redir
        if u:
            st["sub_url"] = u
        if extra_ip:
            ip_c = extra_ip.strip()
            if re.match(r"^100\.\d{1,3}\.\d{1,3}\.\d{1,3}$", ip_c):
                st.setdefault("allowed_devices", {})[ip_c] = (extra_label or "自助添加组网设备").strip()[:40]
            else:
                return False, "新增设备 IP 必须是 100.x.x.x 格式的 Tailscale 组网地址"
        save_json_atomic(self.state_file, st)
        self.ensure_mihomo_running(force_restart=True)

        peer_msg = ""
        peer_url = (st.get("peer_sync_url") or "").strip()
        peer_tok = (st.get("peer_token") or "").strip()
        if propagate_peer and peer_url and peer_tok:
            try:
                payload = json.dumps({
                    "token": peer_tok,
                    "sub_url": st.get("sub_url", ""),
                    "extra_ip": extra_ip.strip() if extra_ip else "",
                    "extra_label": extra_label.strip() if extra_label else "",
                }).encode("utf-8")
                req = urllib.request.Request(
                    peer_url,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    if resp.status == 200:
                        peer_msg = "（已自动同步至异地热备 NAS！）"
            except Exception:
                peer_msg = "（本机已生效；异地 NAS 将在连通后同步）"
        return True, "保存成功，常驻网关已加载你自己的专属订阅！" + peer_msg

    def build_universal_client_yaml(self) -> str:
        st = self.get_state()
        pri = st.get("primary_gateway") or f"100.64.0.10:{st.get('relay_port', 28989)}"
        sec = st.get("secondary_gateway") or f"100.64.0.20:{st.get('relay_port', 28989)}"
        ph, pp = pri.split(":", 1)
        sh, sp = sec.split(":", 1)
        owner = st.get("owner_label", "专属舱")
        sub_url = (st.get("sub_url") or "").strip()
        has_sub = validate_sub_url(sub_url)
        safe_sub_json = json.dumps(sub_url, ensure_ascii=False) if has_sub else '""'

        provider_block = ""
        cloud_group_block = ""
        fallback_chain = '      - "⚡ 双地NAS智能就近择优"'
        if has_sub:
            excl_pat = "|".join(list(KNOWN_POISONED_NODE_TOKENS) + [r"倍率", r"[2-9]\d*x", r"[2-9]x", r"到期", r"剩余", r"官网", r"套餐", r"网址"])
            excl_json = json.dumps(f"(?i)({excl_pat})", ensure_ascii=False)
            provider_block = f"""proxy-providers:
  my_cloud_us:
    type: http
    url: {safe_sub_json}
    interval: 3600
    path: ./providers/my_cloud_us.yaml
    filter: "(?i)(美国|\\\\bUS\\\\b|United States|America|AT&T|Verizon|LA|Seattle|San Jose|洛杉矶|硅谷|圣何塞)"
    exclude-filter: {excl_json}
    health-check:
      enable: true
      url: "https://cp.cloudflare.com/generate_204"
      interval: 120
"""
            cloud_group_block = """  - name: "☁️ 个人订阅云端直连兜底 (免组网漫游)"
    type: fallback
    use:
      - my_cloud_us
    url: "https://cp.cloudflare.com/generate_204"
    interval: 90
    timeout: 8500
    max-failed-times: 2
    lazy: true
"""
            fallback_chain += '\n      - "☁️ 个人订阅云端直连兜底 (免组网漫游)"'

        return f"""# NENEXU 双地 TrueNAS 24x7 常驻独立舱 · 全国/全球出差零感漫游配置 ({owner})
# 双地 NAS 高惯性主备容灾 ({pri} / {sec}) + 个人订阅云端直连兜底（防抖锁死单一出口防 1060）
mixed-port: 7890
allow-lan: false
mode: rule
log-level: warning
ipv6: false
unified-delay: true
tcp-concurrent: true
find-process-mode: always
tun:
  enable: true
  stack: mixed
  auto-route: true
  auto-detect-interface: true
  mtu: 1280
  dns-hijack:
    - any:53
    - tcp://any:53
dns:
  enable: true
  listen: 127.0.0.1:1053
  ipv6: false
  respect-rules: true
  enhanced-mode: fake-ip
  fake-ip-range: 198.18.0.1/16
  fake-ip-filter:
    - "*.lan"
    - "*.local"
    - "*.ts.net"
    - "+.nenexu.com"
    - "nas"
    - "hk-truenas"
    - "+.msftconnecttest.com"
    - "+.msftncsi.com"
    - "connectivitycheck.gstatic.com"
    - "connectivitycheck.android.com"
    - "connectivitycheck.platform.hicloud.com"
    - "wifi.hihonor.com"
    - "captive.apple.com"
    - "connect.rom.miui.com"
    - "+.neverssl.com"
  default-nameserver: [223.5.5.5, 119.29.29.29, 1.1.1.1]
  proxy-server-nameserver: ["https://223.5.5.5/dns-query", "https://doh.pub/dns-query"]
  nameserver: ["https://223.5.5.5/dns-query", "https://doh.pub/dns-query"]
  nameserver-policy:
    "+.nenexu.com": ["https://223.5.5.5/dns-query", "https://doh.pub/dns-query"]
    "+.openai.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.chatgpt.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.oaistatic.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.oaiusercontent.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.gemini.google.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.gemini.google": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.aistudio.google.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.clients6.google.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.googleapis.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.google.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.muse.ai": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.meta.ai": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.shortwave.meta.ai": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.shortwave.facebook.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.hatch-api.meta.ai": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.metaaivm.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.anthropic.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.claude.ai": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.claude.com": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.claude.ai": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
    "+.ai": ["https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", "https://8.8.8.8/dns-query#🤖 双地常驻AI智能漫游"]
{provider_block}proxies:
  - {{name: "🏦 常驻NAS网关A ({ph})", type: socks5, server: {ph}, port: {int(pp)}, udp: false}}
  - {{name: "🏦 常驻NAS网关B ({sh})", type: socks5, server: {sh}, port: {int(sp)}, udp: false}}
proxy-groups:
  - name: "⚡ 双地NAS智能就近择优"
    type: fallback
    url: "https://cp.cloudflare.com/generate_204"
    interval: 90
    timeout: 8500
    max-failed-times: 2
    lazy: false
    proxies:
      - "🏦 常驻NAS网关A ({ph})"
      - "🏦 常驻NAS网关B ({sh})"
{cloud_group_block}  - name: "🤖 双地常驻AI智能漫游"
    type: fallback
    url: "https://cp.cloudflare.com/generate_204"
    interval: 60
    timeout: 8500
    max-failed-times: 3
    lazy: false
    proxies:
{fallback_chain}
  - name: "🌏 日常海外选路"
    type: select
    proxies:
      - "🤖 双地常驻AI智能漫游"
      - "DIRECT"
rules:
  # 酒店 / 机场 / 高铁公共 Wi-Fi Portal 认证弹窗置顶直连放行
  - "DOMAIN,connectivitycheck.gstatic.com,DIRECT"
  - "DOMAIN,connectivitycheck.android.com,DIRECT"
  - "DOMAIN,connectivitycheck.platform.hicloud.com,DIRECT"
  - "DOMAIN,wifi.hihonor.com,DIRECT"
  - "DOMAIN,captive.apple.com,DIRECT"
  - "DOMAIN,connect.rom.miui.com,DIRECT"
  - "DOMAIN-SUFFIX,msftconnecttest.com,DIRECT"
  - "DOMAIN-SUFFIX,msftncsi.com,DIRECT"
  - "DOMAIN-SUFFIX,neverssl.com,DIRECT"
  # 拦截 WebRTC STUN 真实 IP 泄漏、QUIC UDP:443 跨网黑洞与移动端 HTTPDNS 抢答
  - "AND,((NETWORK,udp),(DST-PORT,443)),REJECT"
  - "DOMAIN,httpdns.baishancloud.com,REJECT"
  - "DOMAIN,httpdns-sc.aliyuncs.com,REJECT"
  - "IP-CIDR,119.29.29.98/32,REJECT,no-resolve"
  - "IP-CIDR,119.29.29.99/32,REJECT,no-resolve"
  - "DOMAIN-KEYWORD,stun,REJECT"
  - "AND,((NETWORK,udp),(DST-PORT,3478)),REJECT"
  - "AND,((NETWORK,udp),(DST-PORT,19302)),REJECT"
  - "AND,((NETWORK,udp),(DST-PORT,5349)),REJECT"
  - "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve"
  - "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve"
  - "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve"
  - "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve"
  - "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve"
  - "DOMAIN-SUFFIX,nenexu.com,DIRECT"
  # 国内大模型与办公直连保护（置于 .ai 泛后缀之前，零误绕零烧订阅流量）
  - "DOMAIN-SUFFIX,deepseek.com,DIRECT"
  - "DOMAIN-SUFFIX,kimi.com,DIRECT"
  - "DOMAIN-SUFFIX,moonshot.cn,DIRECT"
  - "DOMAIN-SUFFIX,doubao.com,DIRECT"
  - "DOMAIN-SUFFIX,tongyi.com,DIRECT"
  - "DOMAIN-SUFFIX,qianwen.com,DIRECT"
  - "DOMAIN-SUFFIX,hailuoai.com,DIRECT"
  - "DOMAIN-SUFFIX,baichuan-ai.com,DIRECT"
  - "DOMAIN-SUFFIX,zhipuai.cn,DIRECT"
  - "DOMAIN-SUFFIX,bigmodel.cn,DIRECT"
  - "DOMAIN-SUFFIX,metaso.cn,DIRECT"
  - "PROCESS-NAME,com.openai.chatgpt,🤖 双地常驻AI智能漫游"
  - "PROCESS-NAME,com.google.android.apps.bard,🤖 双地常驻AI智能漫游"
  - "PROCESS-NAME,com.google.android.googlequicksearchbox,🤖 双地常驻AI智能漫游"
  - "PROCESS-NAME,com.facebook.aura,🤖 双地常驻AI智能漫游"
  - "PROCESS-NAME,com.anthropic.claude,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,openai.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,chatgpt.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,oaistatic.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,oaiusercontent.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,gemini.google.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,gemini.google,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,aistudio.google.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,clients6.google.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,generativelanguage.googleapis.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,proactivebackend-pa.googleapis.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,signaler-pa.googleapis.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,robin-pa.googleapis.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,robinfrontend-pa.googleapis.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,googleapis.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,google.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,gstatic.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,muse.ai,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,meta.ai,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,shortwave.meta.ai,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,metaaivm.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,on.aws,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,hatch-api.meta.ai,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,auth.meta.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,rupload.facebook.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,anthropic.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,claude.ai,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,grok.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,perplexity.ai,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,cursor.com,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,ai,🤖 双地常驻AI智能漫游"
  - "DOMAIN-SUFFIX,github.com,🌏 日常海外选路"
  - "DOMAIN-SUFFIX,youtube.com,🌏 日常海外选路"
  - "DOMAIN-SUFFIX,googlevideo.com,🌏 日常海外选路"
  - "GEOIP,CN,DIRECT"
  - "MATCH,🌏 日常海外选路"
"""


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 128

    def server_bind(self):
        # Linux IP_FREEBIND (15): ensures binding exact Tailscale IP (100.x.x.x) succeeds at NAS boot
        # even if tailscaled finishes bringing up tailscale0 a few seconds after systemd starts this daemon.
        if os.name != "nt":
            try:
                self.socket.setsockopt(socket.IPPROTO_IP, 15, 1)
            except Exception:
                pass
        super().server_bind()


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


def make_cabin_relay_handler(cabin: IsolatedCabinRuntime):
    class _CabinRelayHandler(socketserver.BaseRequestHandler):
        def handle(self):
            client_ip = self.client_address[0]
            if (not cabin.is_ip_allowed(client_ip, allow_admin=False)) or (not cabin.is_relay_admitted()):
                try:
                    self.request.close()
                except Exception:
                    pass
                return

            st = cabin.get_state()
            m_port = int(st.get("mihomo_port") or 31808)
            upstream = None
            try:
                upstream = socket.create_connection(("127.0.0.1", m_port), timeout=4.0)
                if not cabin.register_relay_sockets(self.request, upstream):
                    return
                for s in (self.request, upstream):
                    _configure_fast_tcp_keepalive(s, idle_sec=15, interval_sec=5, count=4)
                    try:
                        s.settimeout(RELAY_IDLE_TIMEOUT_SEC)
                    except Exception:
                        pass

                def _pipe(src, dst):
                    moved = 0
                    try:
                        while True:
                            buf = src.recv(65536)
                            if not buf:
                                break
                            dst.sendall(buf)
                            moved += len(buf)
                            if moved >= 262144:
                                cabin.ledger.record_bytes(client_ip, moved)
                                moved = 0
                    except Exception:
                        pass
                    finally:
                        if moved > 0:
                            cabin.ledger.record_bytes(client_ip, moved)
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
                cabin.unregister_relay_sockets(self.request, upstream)
                for sk in (upstream, self.request):
                    if sk is not None:
                        try:
                            sk.close()
                        except Exception:
                            pass

    return _CabinRelayHandler


def make_cabin_web_handler(cabin: IsolatedCabinRuntime):
    class _CabinWebHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _send_bytes(self, code: int, ctype: str, body: bytes, extra_headers=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for hk, hv in (extra_headers or {}).items():
                self.send_header(hk, hv)
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            client_ip = self.client_address[0]
            path = self.path.split("?", 1)[0]
            try:
                raw_len = int(self.headers.get("Content-Length") or "0")
            except (TypeError, ValueError):
                self._send_bytes(400, "application/json", b'{"ok":false,"error":"invalid_content_length"}')
                return
            if raw_len < 0 or raw_len > 65536:
                self._send_bytes(413 if raw_len > 65536 else 400, "application/json", b'{"ok":false,"error":"content_length_out_of_range"}')
                return
            raw = self.rfile.read(raw_len) if raw_len > 0 else b""

            if path == "/api/peer-sync":
                try:
                    data = json.loads(raw.decode("utf-8"))
                    st = cabin.get_state()
                    expected = (st.get("peer_token") or "").strip()
                    got_tok = str(data.get("token") or "")
                    if not expected or not hmac.compare_digest(got_tok, expected):
                        self._send_bytes(403, "application/json", b'{"ok":false,"error":"forbidden"}')
                        return
                    ok, msg = cabin.update_subscription(
                        data.get("sub_url", ""),
                        data.get("extra_ip", ""),
                        data.get("extra_label", ""),
                        propagate_peer=False,
                    )
                    self._send_bytes(200 if ok else 400, "application/json", json.dumps({"ok": ok, "msg": msg}).encode("utf-8"))
                except Exception as e:
                    self._send_bytes(400, "application/json", json.dumps({"ok": False, "error": str(e)}).encode("utf-8"))
                return

            if not cabin.is_ip_allowed(client_ip, allow_admin=True, health_only=False):
                self._send_bytes(403, "text/plain; charset=utf-8", "403 Forbidden: 零信任隔离保护，仅限本独立舱专属白名单设备修改配置".encode("utf-8"))
                return

            if path == "/save":
                form = urllib.parse.parse_qs(raw.decode("utf-8", errors="replace"))
                sub_u = (form.get("sub_url", [""])[0] or "").strip()
                ex_ip = (form.get("extra_ip", [""])[0] or "").strip()
                ex_lbl = (form.get("extra_label", [""])[0] or "").strip()
                ok, msg = cabin.update_subscription(sub_u, ex_ip, ex_lbl, propagate_peer=True)
                q = urllib.parse.quote(msg)
                self.send_response(303)
                self.send_header("Location", f"/?msg={q}&ok={'1' if ok else '0'}")
                self.end_headers()
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found")

        def do_GET(self):
            client_ip = self.client_address[0]
            path_Part, _, query_str = self.path.partition("?")

            if path_Part == "/api/health":
                if not cabin.is_ip_allowed(client_ip, allow_admin=False, health_only=True):
                    self._send_bytes(403, "application/json", b'{"ok":false}')
                    return
                nd = cabin.query_active_node()
                self._send_bytes(200, "application/json; charset=utf-8", json.dumps({
                    "ok": True,
                    "node_role": cabin.node_role,
                    "cabin": cabin.cabin_key,
                    "active": nd,
                }, ensure_ascii=False).encode("utf-8"))
                return

            if not cabin.is_ip_allowed(client_ip, allow_admin=True, health_only=False):
                self._send_bytes(403, "text/plain; charset=utf-8", (
                    f"403 独立舱零信任隔离保护：你的当前组网 IP ({client_ip}) 不在此专属舱白名单内，禁止跨舱读取订阅或消耗流量。"
                ).encode("utf-8"))
                return

            st = cabin.get_state()
            static_dir = st.get("static_files_dir") or ""
            static_map = {
                "/NENEXU-PAD-Mobile.yaml": ("NENEXU-PAD-Mobile.yaml", "text/yaml; charset=utf-8"),
                "/NENEXU-M8P-Mobile.yaml": ("NENEXU-M8P-Mobile.yaml", "text/yaml; charset=utf-8"),
                "/NENEXU-GT7P-Mobile.yaml": ("NENEXU-GT7P-Mobile.yaml", "text/yaml; charset=utf-8"),
                "/NENEXU-VPN-Guard-JM-Full-2.3.1.apk": ("NENEXU-VPN-Guard-latest.apk", "application/vnd.android.package-archive"),
            }
            if cabin.cabin_key == "jm" and path_Part in static_map and static_dir:
                fn, ctype = static_map[path_Part]
                fp = os.path.join(static_dir, fn)
                if os.path.isfile(fp):
                    data = open(fp, "rb").read()
                    self._send_bytes(200, ctype, data, {"Content-Disposition": f'attachment; filename="{path_Part.lstrip("/")}"'})
                    return

            if path_Part == "/cabin-client.yaml":
                y = cabin.build_universal_client_yaml().encode("utf-8")
                self._send_bytes(200, "text/yaml; charset=utf-8", y, {
                    "Content-Disposition": f'attachment; filename="NENEXU-{cabin.cabin_key.upper()}-DualNAS.yaml"'
                })
                return

            if path_Part in ("/", "/index.html"):
                qs = urllib.parse.parse_qs(query_str)
                flash_msg = (qs.get("msg", [""])[0] or "").strip()
                flash_ok = (qs.get("ok", ["1"])[0] == "1")
                host_hdr = self.headers.get("Host") or f"127.0.0.1:{st.get('web_port', 18988)}"
                page = self._render_dashboard_html(host_hdr, client_ip, st, flash_msg, flash_ok)
                self._send_bytes(200, "text/html; charset=utf-8", page)
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"404 Not Found")

        def _render_dashboard_html(self, host_hdr: str, client_ip: str, st: dict, flash_msg: str, flash_ok: bool) -> bytes:
            nd = cabin.query_active_node()
            snap = cabin.ledger.snapshot(st.get("allowed_devices") or {})
            base = f"http://{host_hdr}"
            title = html.escape(st.get("title") or "NENEXU 双地 TrueNAS 24x7 独立网关舱")
            owner = html.escape(st.get("owner_label") or cabin.cabin_key)
            pri = html.escape(st.get("primary_gateway") or "")
            sec = html.escape(st.get("secondary_gateway") or "")
            masked_sub = html.escape(mask_sub_url(st.get("sub_url", "")))
            node_badge = html.escape(f"{nd.get('node', '--')} (候选池 {nd.get('count', 0)} 节点)")

            flash_html = ""
            if flash_msg:
                bg = "#064E3B" if flash_ok else "#7F1D1D"
                bd = "#10B981" if flash_ok else "#EF4444"
                flash_html = f'<div class="card" style="background:{bg};border-color:{bd};font-weight:700;">{html.escape(flash_msg)}</div>'

            rows_html = ""
            for r in snap["rows"]:
                rows_html += (
                    f"<tr><td>{html.escape(r['label'])}<br><span class='muted'>{html.escape(r['ip'])}</span></td>"
                    f"<td style='text-align:right;font-weight:700;color:#38BDF8;'>{fmt_bytes(r['today_bytes'])}</td>"
                    f"<td style='text-align:right;color:#CBD5E1;'>{fmt_bytes(r['total_bytes'])}</td></tr>"
                )
            if not rows_html:
                rows_html = "<tr><td colspan='3' class='muted'>暂无设备连接记录（本舱仅统计本舱白名单设备流量）</td></tr>"

            if cabin.cabin_key == "jm":
                pad_u = urllib.parse.quote(f"{base}/NENEXU-PAD-Mobile.yaml", safe="")
                m8p_u = urllib.parse.quote(f"{base}/NENEXU-M8P-Mobile.yaml", safe="")
                gt7_u = urllib.parse.quote(f"{base}/NENEXU-GT7P-Mobile.yaml", safe="")
                uni_u = urllib.parse.quote(f"{base}/cabin-client.yaml", safe="")
                import_card = f"""
                <div class="card">
                  <h2>📲 一键接入你的手机 / 平板 / 其他电脑（24x7 免开笔记本）</h2>
                  <p>已升级为 <b>香港 TrueNAS ({pri}) 首选 ➔ 广州 TrueNAS ({sec}) 自动热备</b>。点击对应设备即可一键导入 Clash Meta（已导入过的手机点右上角「⟳ 更新」即可）：</p>
                  <a class="btn btn-green" href="clashmeta://install-config?url={m8p_u}&name=NENEXU-24x7-M8P">📱 荣耀 Magic8 Pro 一键导入 (双NAS常驻版)</a>
                  <a class="btn btn-green" href="clashmeta://install-config?url={gt7_u}&name=NENEXU-24x7-GT7P">📱 真我 GT 7 Pro 一键导入 (双NAS常驻版)</a>
                  <a class="btn btn-green" href="clashmeta://install-config?url={pad_u}&name=NENEXU-24x7-Pad">📟 荣耀平板 MagicPad3 Pro 一键导入 (双NAS常驻版)</a>
                  <a class="btn btn-blue" href="clash://install-config?url={uni_u}&name=NENEXU-JM-DualNAS">💻 其他电脑 Clash Verge 一键接入双NAS常驻网关</a>
                  <a class="btn btn-sub" href="/cabin-client.yaml">⬇ 下载通用 YAML 配置文件</a>
                </div>"""
            else:
                uni_u = urllib.parse.quote(f"{base}/cabin-client.yaml", safe="")
                import_card = f"""
                <div class="card">
                  <h2>📖 三步傻瓜式使用指南（独立专属舱 · 100% 物理隔离不混流量）</h2>
                  <p><b>第 1 步</b>：在下方「我的个人机场订阅」粘贴<b>你自己购买的订阅链接</b>并点保存（系统会自动同步到广州主 NAS 与香港备 NAS，全程只消耗你自己的订阅，绝不混用他人账号）。<br>
                     <b>第 2 步</b>：确保手机或电脑已开启 Tailscale 组网，然后点击下方按钮一键导入到手机 Clash Meta 或电脑 Clash Verge。<br>
                     <b>第 3 步</b>：导入后即使你的电脑关机，手机与其他设备也能 24 小时走 <b>广州 NAS ({pri}) 主线 + 香港 NAS ({sec}) 自动备份</b> 稳定使用 AI！</p>
                  <a class="btn btn-green" href="clashmeta://install-config?url={uni_u}&name=DualNAS-24x7-Mobile">📱 手机 / 平板 Clash Meta 一键导入双NAS配置</a>
                  <a class="btn btn-blue" href="clash://install-config?url={uni_u}&name=DualNAS-24x7-PC">💻 电脑 Clash Verge 一键导入双NAS配置</a>
                  <a class="btn btn-sub" href="/cabin-client.yaml">⬇ 直接下载 YAML 配置文件（手动导入用）</a>
                </div>"""

            doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
  *, *::before, *::after {{ box-sizing: border-box; }}
  body {{ background:#0B1220; color:#F8FAFC; font-family:system-ui,-apple-system,"Microsoft YaHei UI",sans-serif; margin:0; padding:16px; }}
  .wrap {{ max-width:680px; margin:0 auto; width:100%; }}
  .card {{ background:#131C31; border:1px solid #1E293B; border-radius:14px; padding:16px; margin-bottom:14px; min-width:0; max-width:100%; overflow-wrap:anywhere; }}
  h1 {{ font-size:19px; margin:0 0 8px 0; color:#38BDF8; }}
  h2 {{ font-size:15.5px; margin:0 0 10px 0; color:#E2E8F0; }}
  p {{ font-size:13px; color:#94A3B8; line-height:1.6; margin:0 0 12px 0; }}
  .tag {{ display:inline-block; background:#0F172A; color:#34D399; border:1px solid #059669; border-radius:999px; font-size:12px; padding:3px 10px; margin-bottom:10px; }}
  .kv-grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(min(220px, 100%), 1fr)); gap:10px; margin-top:8px; }}
  .kv {{ background:#0F172A; border:1px solid #1E293B; border-radius:10px; padding:10px 12px; min-width:0; }}
  .kv-lbl {{ font-size:11.5px; color:#94A3B8; }}
  .kv-val {{ font-size:13.5px; font-weight:700; color:#F8FAFC; margin-top:4px; overflow-wrap:anywhere; }}
  a.btn, button.btn {{ display:block; width:100%; text-decoration:none; text-align:center; font-weight:700; font-size:14.5px; padding:12px 14px; border-radius:10px; margin-bottom:9px; border:none; cursor:pointer; }}
  .btn-green {{ background:#059669; color:#FFFFFF; }}
  .btn-blue {{ background:#0284C7; color:#FFFFFF; }}
  .btn-sub {{ background:#1E293B; color:#CBD5E1; font-size:13px; padding:9px 12px; }}
  input.inp {{ width:100%; background:#0F172A; border:1px solid #334155; color:#F8FAFC; border-radius:8px; padding:10px 12px; font-size:13.5px; margin-bottom:9px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th, td {{ padding:8px 6px; border-bottom:1px solid #1E293B; text-align:left; overflow-wrap:anywhere; }}
  th {{ color:#94A3B8; font-weight:600; font-size:12px; }}
  .muted {{ color:#64748B; font-size:11.5px; }}
</style>
</head>
<body>
<div class="wrap">
  {flash_html}
  <div class="card">
    <span class="tag">🔒 独立双舱物理隔离 · 当前节点：{html.escape(cabin.node_role)} · 你的来访 IP：{html.escape(client_ip)}</span>
    <h1>{title}</h1>
    <p>归属人：<b>{owner}</b> ｜ 首选网关：<b>{pri}</b> ｜ 异地热备：<b>{sec}</b></p>
    <div class="kv-grid">
      <div class="kv"><div class="kv-lbl">当前绑定个人订阅（完全独立不混用）</div><div class="kv-val">{masked_sub}</div></div>
      <div class="kv"><div class="kv-lbl">当前常驻美区承载节点</div><div class="kv-val" style="color:#34D399;">{node_badge}</div></div>
      <div class="kv"><div class="kv-lbl">本舱今日总流量</div><div class="kv-val" style="color:#38BDF8;">{fmt_bytes(snap['today_sum'])}</div></div>
      <div class="kv"><div class="kv-lbl">本舱历史累计流量</div><div class="kv-val">{fmt_bytes(snap['total_sum'])}</div></div>
    </div>
  </div>

  {import_card}

  <div class="card">
    <h2>⚙️ 绑定 / 更换我自己的机场订阅 & 添加我的新设备白名单</h2>
    <div class="kv" style="margin-bottom:12px;">
      <div class="kv-lbl" style="color:#38BDF8;font-weight:700;margin-bottom:6px;">📌 什么是「订阅链接」？10 秒钟在这 3 个地方任选其一复制即可：</div>
      <div style="font-size:12.5px;color:#CBD5E1;line-height:1.65;">
        1️⃣ <b>机场官网后台</b>：登录你买流量的网站首页 ➔ 点<b>「一键订阅」</b>➔ 点<b>「复制订阅地址 / 复制 Clash 订阅」</b>（复制出来是一串 <code>https://...</code> 网址）。<br>
        2️⃣ <b>电脑已装 v2rayN</b>：打开 v2rayN ➔ 点顶部<b>「订阅分组 → 订阅分组设置」</b>➔ 双击正在用的那一行 ➔ 复制里面的<b>「可选地址 (Url)」</b>。<br>
        3️⃣ <b>电脑已装 Clash Verge</b>：点左侧<b>「订阅」</b>➔ 右键正在用的卡片点<b>「编辑信息」</b>➔ 复制里面的<b>「远程链接」</b>。
      </div>
    </div>
    <form method="POST" action="/save">
      <input class="inp" type="text" name="sub_url" placeholder="直接粘贴你的订阅链接（哪怕连带整段中文提示一起粘贴也能自动提取 https://...）" />
      <div style="display:flex;flex-wrap:wrap;gap:8px;">
        <input class="inp" style="flex:1 1 180px;" type="text" name="extra_ip" placeholder="可选：新增我的设备 Tailscale IP (100.x.x.x)" />
        <input class="inp" style="flex:1 1 180px;" type="text" name="extra_label" placeholder="可选：设备备注名 (如 我的新手机)" />
      </div>
      <button class="btn btn-blue" type="submit">💾 保存并同步至香港 + 广州双地 NAS</button>
    </form>
  </div>

  <div class="card">
    <h2>📊 本舱各设备流量明细对账表（按源 IP 精确计量）</h2>
    <table>
      <thead><tr><th>设备名称 / 组网 IP</th><th style="text-align:right;">今日流量 ({html.escape(snap['today'])})</th><th style="text-align:right;">累计流量</th></tr></thead>
      <tbody>{rows_html}</tbody>
    </table>
  </div>
</div>
</body>
</html>"""
            return doc.encode("utf-8")

    return _CabinWebHandler


def run_gateway_daemon(cfg_path: str = CONFIG_PATH):
    lock_fp = open(os.path.join(BASE_DIR, "gateway.lock"), "w")
    if os.name != "nt":
        import fcntl
        try:
            fcntl.flock(lock_fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit(0)

    gcfg = load_json(cfg_path, {})
    if not gcfg or not gcfg.get("cabins"):
        raise SystemExit(f"Missing cabins in {cfg_path}")

    cabins = [IsolatedCabinRuntime(gcfg, ck) for ck in sorted(gcfg["cabins"].keys())]
    servers = []
    bind_ips = list(dict.fromkeys(["127.0.0.1"] + list(gcfg.get("bind_ips") or [])))

    for cb in cabins:
        cb.ensure_mihomo_running()
        st = cb.get_state()
        w_port = int(st["web_port"])
        r_port = int(st["relay_port"])
        w_cls = make_cabin_web_handler(cb)
        r_cls = make_cabin_relay_handler(cb)
        for bip in bind_ips:
            for p_num, h_cls, tag in ((w_port, w_cls, "WEB"), (r_port, r_cls, "RELAY")):
                try:
                    srv = ThreadedTCPServer((bip, p_num), h_cls)
                    t = threading.Thread(target=srv.serve_forever, daemon=True)
                    t.start()
                    servers.append(srv)
                    print(f"[{cb.cabin_key}:{tag}] listening on {bip}:{p_num}", flush=True)
                except Exception as e:
                    print(f"[WARN] bind {cb.cabin_key}:{tag} {bip}:{p_num} -> {e}", flush=True)

    if not servers:
        for cb in cabins:
            cb.stop()
        raise SystemExit("ERROR: Failed to bind any server ports")

    stop_evt = threading.Event()

    def _on_sig(signum, frame):
        stop_evt.set()

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, signal.SIG_IGN)

    try:
        for cb in cabins:
            threading.Thread(target=cb.audit_exit_quality, kwargs={"force": True}, daemon=True).start()
        while not stop_evt.wait(20.0):
            for cb in cabins:
                cb.ensure_mihomo_running(force_restart=False)
                cb.audit_exit_quality(force=False)
                cb.ledger.flush()
    finally:
        for srv in servers:
            try:
                srv.shutdown()
            except Exception:
                pass
        for cb in cabins:
            cb.stop()


if __name__ == "__main__":
    run_gateway_daemon()
