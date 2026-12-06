#!/usr/bin/env python3
"""
NENEXU PC 200GiB Residential Quota & Per-Process Traffic Collector (v2.0.0)
100% Python Standard Library — works out-of-the-box on Windows 10/11 with Clash Verge Rev,
Mihomo Party, FlClash, or Clash for Windows (supports both Windows Named Pipe & HTTP Controller).
"""
import ctypes
import json
import os
import re
import sys
import time
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
CFG_FILE = os.path.join(BASE_DIR, "local_config.json")
LEDGER_FILE = os.path.join(BASE_DIR, "local_ledger.json")

RESI_KEYWORDS = ("ai 纯净住宅", "200g专供", "att-residential", "at&t", "resip", "vimovox", "住宅")


def load_json(path, default):
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def discover_sub_url_from_clash_verge() -> str:
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return ""
    pfile = os.path.join(appdata, "io.github.clash-verge-rev.clash-verge-rev", "profiles.yaml")
    if not os.path.isfile(pfile):
        return ""
    try:
        raw = open(pfile, "r", encoding="utf-8", errors="replace").read()
        urls = re.findall(r"url:\s*['\"]?(https://[^\s'\"]+)['\"]?", raw)
        for u in urls:
            if "resip" in u.lower():
                return u.strip()
        return urls[0].strip() if urls else ""
    except Exception:
        return ""


def discover_mihomo_http_endpoints():
    endpoints = []
    appdata = os.environ.get("APPDATA", "")
    userprof = os.environ.get("USERPROFILE", "")
    candidates = [
        os.path.join(appdata, "io.github.clash-verge-rev.clash-verge-rev", "config.yaml"),
        os.path.join(appdata, "io.github.clash-verge-rev.clash-verge-rev", "clash-verge.yaml"),
        os.path.join(appdata, "mihomo-party", "work", "config.yaml"),
        os.path.join(userprof, ".config", "clash", "config.yaml"),
        os.path.join(userprof, ".config", "mihomo", "config.yaml"),
    ]
    found_secret = ""
    for c in candidates:
        if os.path.isfile(c):
            try:
                txt = open(c, "r", encoding="utf-8", errors="replace").read()
                m_sec = re.search(r"^secret:\s*['\"]?([^\s#'\"]*)['\"]?", txt, re.M)
                if m_sec and m_sec.group(1):
                    found_secret = m_sec.group(1).strip()
                m_ec = re.search(r"^external-controller:\s*['\"]?([0-9.:]+)['\"]?", txt, re.M)
                if m_ec:
                    addr = m_ec.group(1).strip()
                    if addr.startswith(":"):
                        addr = "127.0.0.1" + addr
                    elif addr.startswith("0.0.0.0:"):
                        addr = "127.0.0.1:" + addr.split(":", 1)[1]
                    endpoints.append((addr, found_secret))
            except Exception:
                pass
    for default_port in ("127.0.0.1:9097", "127.0.0.1:9090", "127.0.0.1:59090"):
        endpoints.append((default_port, found_secret))
    return endpoints, found_secret


def query_named_pipe_json(pipe_path: str, secret: str):
    if os.name != "nt":
        return None
    k32 = ctypes.windll.kernel32
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    handle = k32.CreateFileW(pipe_path, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
    if handle == INVALID_HANDLE_VALUE or handle == -1:
        return None
    try:
        auth = f"Authorization: Bearer {secret}\r\n" if secret else ""
        req = (
            "GET /connections HTTP/1.1\r\n"
            "Host: localhost\r\n"
            f"{auth}"
            "Connection: close\r\n\r\n"
        ).encode("utf-8")
        written = ctypes.c_ulong(0)
        k32.WriteFile(handle, req, len(req), ctypes.byref(written), None)

        chunks = []
        buf = ctypes.create_string_buffer(65536)
        read_n = ctypes.c_ulong(0)
        while True:
            ok = k32.ReadFile(handle, buf, 65536, ctypes.byref(read_n), None)
            if not ok or read_n.value == 0:
                break
            chunks.append(buf.raw[: read_n.value])
        raw = b"".join(chunks).decode("utf-8", errors="replace")
        if "\r\n\r\n" not in raw:
            return None
        hdr, body = raw.split("\r\n\r\n", 1)
        if "200" not in hdr.splitlines()[0]:
            return None
        if "transfer-encoding: chunked" in hdr.lower():
            decoded = []
            idx = 0
            while idx < len(body):
                rn = body.find("\r\n", idx)
                if rn == -1:
                    break
                size_hex = body[idx:rn].strip().split(";")[0]
                if not size_hex:
                    break
                csize = int(size_hex, 16)
                if csize == 0:
                    break
                start = rn + 2
                decoded.append(body[start : start + csize])
                idx = start + csize + 2
            body = "".join(decoded)
        brace = body.find("{")
        rbrace = body.rfind("}")
        if brace != -1 and rbrace > brace:
            return json.loads(body[brace : rbrace + 1])
    except Exception:
        return None
    finally:
        k32.CloseHandle(handle)
    return None


def fetch_mihomo_connections():
    endpoints, secret = discover_mihomo_http_endpoints()
    if os.name == "nt":
        try:
            pipes = [p for p in os.listdir(r"\\.\pipe") if "mihomo" in p.lower() or "verge" in p.lower()]
            for p in pipes:
                full_pipe = r"\\.\pipe\\" + p
                for sec in ([secret, "set-your-secret", ""] if secret else ["set-your-secret", ""]):
                    data = query_named_pipe_json(full_pipe, sec)
                    if data and "connections" in data:
                        return data, f"NamedPipe ({p[:28]})"
        except Exception:
            pass

    seen = set()
    for addr, sec in endpoints:
        if addr in seen:
            continue
        seen.add(addr)
        for s_try in ([sec, "set-your-secret", ""] if sec else ["", "set-your-secret"]):
            try:
                req = urllib.request.Request(f"http://{addr}/connections")
                if s_try:
                    req.add_header("Authorization", f"Bearer {s_try}")
                with urllib.request.urlopen(req, timeout=1.2) as resp:
                    if resp.status == 200:
                        return json.loads(resp.read().decode("utf-8", errors="replace")), f"HTTP ({addr})"
            except Exception:
                continue
    return None, "未检测到运行中的 Clash / Mihomo 内核"


def get_windows_sys_proxy() -> str:
    if os.name != "nt":
        return "非 Windows 环境"
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as k:
            en, _ = winreg.QueryValueEx(k, "ProxyEnable")
            srv, _ = winreg.QueryValueEx(k, "ProxyServer")
            return f"已开启 ({srv})" if en else f"未开启 (配置为 {srv})"
    except Exception:
        return "读取系统代理未知"


def fetch_sub_quota(url: str):
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "clash-verge/v2.0.0"})
        with urllib.request.urlopen(req, timeout=7) as resp:
            hdr = resp.headers.get("subscription-userinfo") or resp.headers.get("Subscription-Userinfo") or ""
            if not hdr:
                return None
            vals = {}
            for k in ("upload", "download", "total", "expire"):
                m = re.search(rf"{k}=(\d+)", hdr)
                vals[k] = int(m.group(1)) if m else 0
            used_b = vals["upload"] + vals["download"]
            total_b = vals["total"] if vals["total"] > 0 else 200 * (1024 ** 3)
            rem_b = max(0, total_b - used_b)
            return {
                "used_bytes": used_b,
                "total_bytes": total_b,
                "remain_bytes": rem_b,
                "used_gib": round(used_b / (1024 ** 3), 2),
                "total_gib": round(total_b / (1024 ** 3), 2),
                "remain_gib": round(rem_b / (1024 ** 3), 2),
                "remain_pct": round((rem_b / total_b) * 100.0, 1) if total_b > 0 else 0.0,
                "expire_ts": vals["expire"],
                "expire_str": time.strftime("%Y-%m-%d %H:%M", time.localtime(vals["expire"])) if vals["expire"] > 0 else "长期有效",
                "days_left": max(0, int((vals["expire"] - time.time()) // 86400)) if vals["expire"] > 0 else 0,
                "fetched_at": time.strftime("%H:%M:%S"),
                "fetched_epoch": int(time.time()),
            }
    except Exception:
        return None


def collect_once(force_quota=False):
    cfg = load_json(CFG_FILE, {})
    sub_url = cfg.get("quota_sub_url", "") or discover_sub_url_from_clash_verge()
    if sub_url and not cfg.get("quota_sub_url"):
        cfg["quota_sub_url"] = sub_url
        save_json(CFG_FILE, cfg)

    ledger = load_json(LEDGER_FILE, {
        "total_att_bytes": 0,
        "total_saved_bytes": 0,
        "daily_history": {},
        "procs": {},
        "seen_conns": {},
        "quota_cache": None,
    })

    today = time.strftime("%Y-%m-%d")
    day_rec = ledger["daily_history"].setdefault(today, {"att_bytes": 0, "saved_bytes": 0})
    if len(ledger["daily_history"]) > 14:
        for old_k in sorted(ledger["daily_history"].keys())[:-14]:
            ledger["daily_history"].pop(old_k, None)

    data, source_label = fetch_mihomo_connections()
    seen_conns = ledger.get("seen_conns", {})
    active_count = 0

    if data is not None:
        conns = data.get("connections") or []
        active_count = len(conns)
        current_ids = set()
        for c in conns:
            cid = c.get("id") or ""
            if not cid:
                continue
            current_ids.add(cid)
            cur_b = int(c.get("upload") or 0) + int(c.get("download") or 0)
            prev_b = int(seen_conns.get(cid, 0))
            delta = cur_b if cid not in seen_conns else max(0, cur_b - prev_b)
            seen_conns[cid] = cur_b
            if delta <= 0:
                continue

            chains = c.get("chains") or []
            chains_str = " | ".join(str(x) for x in chains)
            chains_low = chains_str.lower()
            is_resi = any(k in chains_low for k in RESI_KEYWORDS)

            meta = c.get("metadata") or {}
            proc = meta.get("process") or meta.get("processPath") or ""
            proc = os.path.basename(proc.replace("\\", "/")) if proc else (meta.get("host") or "系统/其他网络请求")

            p_entry = ledger["procs"].setdefault(proc, {"att_bytes": 0, "saved_bytes": 0, "last_lane": ""})
            if is_resi:
                ledger["total_att_bytes"] = int(ledger.get("total_att_bytes", 0)) + delta
                day_rec["att_bytes"] = int(day_rec.get("att_bytes", 0)) + delta
                p_entry["att_bytes"] = int(p_entry.get("att_bytes", 0)) + delta
                p_entry["last_lane"] = "扣200G美国住宅"
            else:
                ledger["total_saved_bytes"] = int(ledger.get("total_saved_bytes", 0)) + delta
                day_rec["saved_bytes"] = int(day_rec.get("saved_bytes", 0)) + delta
                p_entry["saved_bytes"] = int(p_entry.get("saved_bytes", 0)) + delta
                p_entry["last_lane"] = "免流旁路(0扣200G)"

        ledger["seen_conns"] = {k: v for k, v in seen_conns.items() if k in current_ids}

    q_cache = ledger.get("quota_cache")
    now_ep = int(time.time())
    if sub_url and (force_quota or not q_cache or (now_ep - int(q_cache.get("fetched_epoch", 0))) >= 180):
        fresh_q = fetch_sub_quota(sub_url)
        if fresh_q:
            ledger["quota_cache"] = fresh_q

    ledger["mihomo_status"] = source_label
    ledger["mihomo_online"] = data is not None
    ledger["active_connections"] = active_count
    ledger["sys_proxy"] = get_windows_sys_proxy()
    ledger["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save_json(LEDGER_FILE, ledger)
    return ledger


if __name__ == "__main__":
    force = "--force-quota" in sys.argv
    out = collect_once(force_quota=force)
    if "--print" in sys.argv:
        summary = {k: v for k, v in out.items() if k != "seen_conns"}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
