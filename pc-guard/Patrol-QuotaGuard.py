#!/usr/bin/env python3
"""
NENEXU PC 200GiB Residential Quota Collector & Built-In Daily Node Switcher (v2.1.0)
100% Python Standard Library — supports:
  - Clash Verge Rev / Mihomo Party / FlClash (Windows Named Pipe & HTTP Controller)
  - Built-in Daily Node Switching (`--list-daily`, `--switch-daily "<node_name>"`)
  - Headless Native Loopback Kernel (`velocore.exe` on 127.0.0.1:30808 / 30813) auto-start & recovery for `MASQUE flow` nodes
  - Strict fail-closed validation (never spoofs another node, never falls back daily traffic to 200G residential line)
"""
import ctypes
import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
CFG_FILE = os.path.join(BASE_DIR, "local_config.json")
LEDGER_FILE = os.path.join(BASE_DIR, "local_ledger.json")
HEADLESS_CONF = os.path.join(BASE_DIR, "local_headless_velocore.conf")

RESI_KEYWORDS = ("ai 纯净住宅", "200g专供", "att-residential", "at&t", "resip", "vimovox", "住宅")
DAILY_GROUP_CANDIDATES = ("🌏 日常外网分流 (0耗住宅)", "US-Workhorse")
BRIDGE_CANDIDATES = ("🔗 本机原生内核回环 (MASQUE)", "US-VeloCore-Bridge")
CREATE_NO_WINDOW = 0x08000000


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
    mixed_port = 7897
    for c in candidates:
        if os.path.isfile(c):
            try:
                txt = open(c, "r", encoding="utf-8", errors="replace").read()
                m_mp = re.search(r"^mixed-port:\s*(\d+)", txt, re.M)
                if m_mp:
                    mixed_port = int(m_mp.group(1))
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
    return endpoints, found_secret, mixed_port


def named_pipe_http_request(pipe_path: str, secret: str, method="GET", path="/connections", body_obj=None):
    if os.name != "nt":
        return None, 0
    k32 = ctypes.windll.kernel32
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    handle = k32.CreateFileW(pipe_path, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
    if handle == INVALID_HANDLE_VALUE or handle == -1:
        return None, 0
    try:
        body_bytes = json.dumps(body_obj).encode("utf-8") if body_obj is not None else b""
        hdrs = [f"{method} {path} HTTP/1.1", "Host: localhost"]
        if secret:
            hdrs.append(f"Authorization: Bearer {secret}")
        if body_obj is not None:
            hdrs.append("Content-Type: application/json")
            hdrs.append(f"Content-Length: {len(body_bytes)}")
        hdrs.append("Connection: close")
        req = ("\r\n".join(hdrs) + "\r\n\r\n").encode("utf-8") + body_bytes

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
            return None, 0
        hdr, body = raw.split("\r\n\r\n", 1)
        m_code = re.search(r"\s(\d{3})\s", hdr.splitlines()[0] if hdr else "")
        code = int(m_code.group(1)) if m_code else 200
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
            return json.loads(body[brace : rbrace + 1]), code
        return {}, code
    except Exception:
        return None, 0
    finally:
        k32.CloseHandle(handle)


def mihomo_request(method="GET", path="/connections", body_obj=None):
    endpoints, secret, _ = discover_mihomo_http_endpoints()
    if os.name == "nt":
        try:
            pipes = [p for p in os.listdir(r"\\.\pipe") if "mihomo" in p.lower() or "verge" in p.lower()]
            for p in pipes:
                full_pipe = r"\\.\pipe\\" + p
                for sec in ([secret, "set-your-secret", ""] if secret else ["set-your-secret", ""]):
                    data, code = named_pipe_http_request(full_pipe, sec, method, path, body_obj)
                    if data is not None and code in (200, 204):
                        return data, code, f"NamedPipe ({p[:28]})"
        except Exception:
            pass

    seen = set()
    for addr, sec in endpoints:
        if addr in seen:
            continue
        seen.add(addr)
        for s_try in ([sec, "set-your-secret", ""] if sec else ["", "set-your-secret"]):
            try:
                b_bytes = json.dumps(body_obj).encode("utf-8") if body_obj is not None else None
                req = urllib.request.Request(f"http://{addr}{path}", data=b_bytes, method=method)
                if s_try:
                    req.add_header("Authorization", f"Bearer {s_try}")
                if b_bytes is not None:
                    req.add_header("Content-Type", "application/json")
                with urllib.request.urlopen(req, timeout=1.5) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    parsed = json.loads(raw) if raw.strip().startswith("{") else {}
                    return parsed, resp.status, f"HTTP ({addr})"
            except Exception:
                continue
    return None, 0, "未检测到运行中的 Clash / Mihomo 内核"


def discover_velocore_paths():
    cfg = load_json(CFG_FILE, {})
    v_exe = cfg.get("velocore_exe", "")
    v_conf = cfg.get("velocore_conf", "")
    if v_exe and v_conf and os.path.isfile(v_exe) and os.path.isfile(v_conf):
        return v_exe, v_conf

    roots = [
        r"C:\v2rayN",
        r"D:\v2rayN",
        r"D:\Downloads\06-Network\vpn-tools\v2rayN",
        os.path.expanduser(r"~\Downloads"),
        os.path.expanduser(r"~\Desktop"),
        r"C:\Program Files",
    ]
    for r in roots:
        if not os.path.isdir(r):
            continue
        try:
            for cand_exe in glob.glob(os.path.join(r, "**", "velocore.exe"), recursive=True):
                v2_dir = os.path.abspath(os.path.join(os.path.dirname(cand_exe), "..", ".."))
                cand_conf = os.path.join(v2_dir, "binConfigs", "config.json")
                if os.path.isfile(cand_conf):
                    cfg["velocore_exe"] = cand_exe
                    cfg["velocore_conf"] = cand_conf
                    save_json(CFG_FILE, cfg)
                    return cand_exe, cand_conf
        except Exception:
            continue
    return "", ""


def ensure_velocore_headless():
    """Auto-starts & heals headless native kernel on 127.0.0.1:30808 / 30813 when MASQUE nodes are present."""
    if os.name != "nt":
        return False
    try:
        urllib.request.urlopen("http://127.0.0.1:30813/proxies", timeout=0.9).read(64)
        return True
    except Exception:
        pass

    v_exe, v_conf = discover_velocore_paths()
    if not v_exe or not v_conf:
        return False

    try:
        v2_dir = os.path.abspath(os.path.join(os.path.dirname(v_exe), "..", ".."))
        raw_conf = open(v_conf, encoding="utf-8", errors="replace").read()
        raw_conf = re.sub(r"(?m)^mixed-listen\s*=.*$", "mixed-listen = 127.0.0.1:30808", raw_conf)
        raw_conf = re.sub(r"(?m)^api-listen\s*=.*$", "api-listen = 127.0.0.1:30813", raw_conf)
        raw_conf = re.sub(r"(?m)^ruleset-update-interval\s*=.*$", "ruleset-update-interval = 14400", raw_conf)
        raw_conf = re.sub(r"(?ms)(\[Tun\][^\[]*?enable\s*=\s*)true", r"\1false", raw_conf)
        with open(HEADLESS_CONF, "w", encoding="utf-8") as f:
            f.write(raw_conf)

        subprocess.Popen(
            [v_exe, "-c", HEADLESS_CONF],
            cwd=v2_dir,
            creationflags=CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(12):
            time.sleep(0.25)
            try:
                urllib.request.urlopen("http://127.0.0.1:30813/proxies", timeout=0.8).read(64)
                return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def list_daily_nodes():
    from quota_route import MODE, OVERRIDE

    ensure_velocore_headless()
    m_data, _, _ = mihomo_request("GET", "/proxies")
    px_map = (m_data or {}).get("proxies") or {}

    daily_group = ""
    for g in DAILY_GROUP_CANDIDATES:
        if g in px_map and px_map[g].get("type") in ("Selector", "Fallback"):
            daily_group = g
            break

    bridge_name = ""
    if daily_group:
        all_g = px_map.get(daily_group, {}).get("all") or []
        for b in BRIDGE_CANDIDATES:
            if b in all_g:
                bridge_name = b
                break

    mihomo_now = px_map.get(daily_group, {}).get("now", "") if daily_group else ""
    velo_now = ""
    items = []

    if bridge_name:
        try:
            vd = json.loads(urllib.request.urlopen("http://127.0.0.1:30813/proxies", timeout=1.5).read().decode("utf-8"))
            v_proxies = vd.get("proxies") or {}
            pgrp = v_proxies.get("proxy") or {}
            velo_now = pgrp.get("now", "")
            for n in pgrp.get("all") or []:
                if n in ("DIRECT", "REJECT", "GLOBAL"):
                    continue
                ntype = v_proxies.get(n, {}).get("type", "NATIVE")
                items.append({
                    "id": f"velo::{n}",
                    "name": n,
                    "proto": ntype,
                    "via": "loopback-velocore",
                    "display": f"{n}  [{ntype}]",
                })
        except Exception:
            pass

    if daily_group:
        for n in px_map.get(daily_group, {}).get("all") or []:
            if n == bridge_name or n == "DIRECT" or any(rk in n.lower() for rk in RESI_KEYWORDS):
                continue
            ntype = px_map.get(n, {}).get("type", "Mihomo")
            items.append({
                "id": f"mihomo::{n}",
                "name": n,
                "proto": ntype,
                "via": "mihomo-direct",
                "display": f"{n}  [{ntype}]",
            })

    active_name = velo_now if (mihomo_now == bridge_name and velo_now) else mihomo_now
    active_id = f"velo::{velo_now}" if (mihomo_now == bridge_name and velo_now) else (f"mihomo::{mihomo_now}" if mihomo_now else "")
    return {
        "daily_group": daily_group,
        "bridge_name": bridge_name,
        "mihomo_now": mihomo_now,
        "velo_now": velo_now,
        "active_name": active_name,
        "active_id": active_id,
        "paid_override": px_map.get(MODE, {}).get("now") == OVERRIDE,
        "nodes": items,
    }


def probe_daily_exit_ip():
    _, _, mixed_port = discover_mihomo_http_endpoints()
    px = urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{mixed_port}", "https": f"http://127.0.0.1:{mixed_port}"})
    op = urllib.request.build_opener(px)
    last_err = None
    for attempt in range(2):
        try:
            if attempt > 0:
                time.sleep(0.7)
            raw = op.open(urllib.request.Request("https://www.cloudflare.com/cdn-cgi/trace", headers={"User-Agent": "Mozilla/5.0"}), timeout=6.0).read().decode("utf-8", errors="replace")
            kv = {}
            for line in raw.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    kv[k.strip()] = v.strip()
            if kv.get("ip"):
                return kv.get("ip", ""), kv.get("loc", ""), kv.get("colo", "")
        except Exception as e:
            last_err = e
    if last_err:
        raise last_err
    return "", "", ""


def switch_daily_node(target_query: str):
    info = list_daily_nodes()
    if info["paid_override"]:
        return {"ok": False, "error": "请先恢复日常分流，再切换日常节点。"}
    daily_group = info["daily_group"]
    bridge_name = info["bridge_name"]
    if not daily_group:
        return {"ok": False, "error": "未检测到可切换的『日常外网分流 (0耗住宅)』选择组，请先启用最新 NENEXU-PC-ClashVerge-StopBleed.js 扩展脚本并重载。"}

    q = target_query.strip()
    matched = None
    for it in info["nodes"]:
        if q in (it["id"], it["name"], it["display"]):
            matched = it
            break

    if not matched:
        return {
            "ok": False,
            "error": f"拒绝切换：未在订阅中找到节点『{q}』或内核不支持该协议（已严格拦截，绝不用其他节点冒充，也绝不回退至住宅线路）。",
        }

    node_name = matched["name"]
    proto = matched["proto"]
    via = matched["via"]

    if via == "loopback-velocore":
        if not ensure_velocore_headless():
            return {"ok": False, "error": f"本机原生回环内核 (127.0.0.1:30813) 未启动，无法承载 {proto} 节点『{node_name}』。"}
        try:
            for grp, val in [("GLOBAL", "proxy"), ("proxy", node_name)]:
                req = urllib.request.Request(
                    f"http://127.0.0.1:30813/proxies/{urllib.parse.quote(grp, safe='')}",
                    data=json.dumps({"name": val}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="PUT",
                )
                urllib.request.urlopen(req, timeout=3.0).read()

            enc_dg = urllib.parse.quote(daily_group, safe="")
            _, code, _ = mihomo_request("PUT", f"/proxies/{enc_dg}", {"name": bridge_name})
            if code not in (200, 204):
                return {"ok": False, "error": f"Mihomo 切换本机回环桥失败 (HTTP {code})。"}

            vd_after = json.loads(urllib.request.urlopen("http://127.0.0.1:30813/proxies", timeout=2.0).read().decode("utf-8"))
            v_now = vd_after.get("proxies", {}).get("proxy", {}).get("now", "")
            md_after, _, _ = mihomo_request("GET", "/proxies")
            m_now = (md_after or {}).get("proxies", {}).get(daily_group, {}).get("now", "")
            if v_now != node_name or m_now != bridge_name:
                return {"ok": False, "error": f"内核状态确认失败 (velocore={v_now}, mihomo={m_now})。"}
        except Exception as e:
            return {"ok": False, "error": f"切换原生回环节点『{node_name}』异常：{e}"}
    else:
        enc_dg = urllib.parse.quote(daily_group, safe="")
        _, code, _ = mihomo_request("PUT", f"/proxies/{enc_dg}", {"name": node_name})
        if code not in (200, 204):
            return {"ok": False, "error": f"Mihomo 切换节点『{node_name}』失败 (HTTP {code})。"}
        md_after, _, _ = mihomo_request("GET", "/proxies")
        m_now = (md_after or {}).get("proxies", {}).get(daily_group, {}).get("now", "")
        if m_now != node_name:
            return {"ok": False, "error": f"Mihomo 回读状态不一致 (期望 {node_name}，实际 {m_now})。"}

    try:
        exit_ip, loc, colo = probe_daily_exit_ip()
    except Exception as e:
        return {"ok": False, "error": f"节点『{node_name} ({proto})』实测连接超时不可用：{e}（未用其他节点冒充，也未回退住宅线路）。"}

    if not exit_ip:
        return {"ok": False, "error": f"节点『{node_name}』未能返回有效实际出口 IP。"}

    cfg = load_json(CFG_FILE, {})
    cfg["selected_daily_id"] = matched["id"]
    cfg["selected_daily_name"] = node_name
    cfg["selected_daily_proto"] = proto
    cfg["selected_daily_exit_ip"] = exit_ip
    cfg["selected_daily_loc"] = loc
    save_json(CFG_FILE, cfg)

    return {
        "ok": True,
        "id": matched["id"],
        "name": node_name,
        "proto": proto,
        "via": via,
        "exit_ip": exit_ip,
        "loc": loc,
        "colo": colo,
        "confirmed_kernel": True,
    }


def restore_saved_daily_node():
    cfg = load_json(CFG_FILE, {})
    saved_id = cfg.get("selected_daily_id", "")
    info = list_daily_nodes()
    if saved_id and info["active_id"] != saved_id:
        switch_daily_node(saved_id)
        info = list_daily_nodes()
    return info


def ensure_sysproxy_locked():
    """Restores Windows System Proxy to Mihomo mixed-port if exiting v2rayN cleared it."""
    if os.name != "nt":
        return False
    _, _, mixed_port = discover_mihomo_http_endpoints()
    target = f"127.0.0.1:{mixed_port}"
    try:
        import socket, winreg
        with socket.create_connection(("127.0.0.1", mixed_port), timeout=0.6):
            pass
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings", 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            en, _ = winreg.QueryValueEx(k, "ProxyEnable")
            srv, _ = winreg.QueryValueEx(k, "ProxyServer")
            if en != 1 or str(srv) != target:
                winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, target)
                ctypes.windll.wininet.InternetSetOptionW(0, 39, 0, 0)
                ctypes.windll.wininet.InternetSetOptionW(0, 37, 0, 0)
                return True
    except Exception:
        pass
    return False


def ensure_local_overrides(ledger: dict, cfg: dict):
    """Optional gitignored local hooks (auto_tray_exes / auto_mount_shares) for private homelab devices."""
    if os.name != "nt":
        return
    now_ts = time.time()
    if now_ts - float(ledger.get("local_hook_ts", 0)) < 90:
        return
    ledger["local_hook_ts"] = now_ts

    for exe_path in cfg.get("auto_tray_exes") or []:
        if exe_path and os.path.isfile(exe_path):
            exe_name = os.path.basename(exe_path)
            try:
                tl = subprocess.check_output(["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/NH"], text=True, errors="ignore", creationflags=CREATE_NO_WINDOW)
                if exe_name.lower() not in tl.lower():
                    subprocess.Popen(["explorer.exe", exe_path], creationflags=CREATE_NO_WINDOW)
            except Exception:
                pass

    for mount in cfg.get("auto_mount_shares") or []:
        drv = str(mount.get("drive", "")).strip()
        share = str(mount.get("share", "")).strip()
        if drv and share and not os.path.isdir(drv + "\\"):
            try:
                subprocess.run(["net", "use", drv, share, "/persistent:yes"], creationflags=CREATE_NO_WINDOW, capture_output=True, timeout=5)
            except Exception:
                pass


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

    data, _, source_label = mihomo_request("GET", "/connections")
    seen_conns = ledger.get("seen_conns", {})
    active_count = 0

    if data is not None and "connections" in data:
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
            chains_low = " | ".join(str(x) for x in chains).lower()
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

    if os.name == "nt":
        ensure_sysproxy_locked()
        ensure_local_overrides(ledger, cfg)
    daily_info = restore_saved_daily_node() if os.name == "nt" else {"active_id": "", "active_name": "", "nodes": []}
    cfg = load_json(CFG_FILE, {})
    ledger["daily_selector"] = {
        "active_id": daily_info.get("active_id", ""),
        "active_name": daily_info.get("active_name", ""),
        "active_proto": cfg.get("selected_daily_proto", ""),
        "exit_ip": cfg.get("selected_daily_exit_ip", "--"),
        "exit_loc": cfg.get("selected_daily_loc", ""),
        "nodes": daily_info.get("nodes", []),
    }
    ledger["mihomo_status"] = source_label
    ledger["mihomo_online"] = data is not None
    ledger["active_connections"] = active_count
    ledger["sys_proxy"] = get_windows_sys_proxy()
    ledger["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save_json(LEDGER_FILE, ledger)
    return ledger


def run_background_daemon():
    """Singleton silent boot & runtime watchdog (guards headless MASQUE + system proxy every 12s)."""
    if os.name != "nt":
        return
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\NENEXU_PCGuard_Daemon_v2")
    if ctypes.windll.kernel32.GetLastError() == 183:
        return
    for _ in range(15):
        d, _, _ = mihomo_request("GET", "/proxies")
        if d:
            break
        time.sleep(2.0)
    while True:
        try:
            collect_once(force_quota=False)
        except Exception:
            pass
        time.sleep(12.0)


if __name__ == "__main__":
    if "--daemon" in sys.argv:
        run_background_daemon()
    elif "--list-daily" in sys.argv:
        print(json.dumps(list_daily_nodes(), ensure_ascii=False, indent=2))
    elif "--switch-daily" in sys.argv:
        idx = sys.argv.index("--switch-daily")
        target = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""
        print(json.dumps(switch_daily_node(target), ensure_ascii=False))
    else:
        force = "--force-quota" in sys.argv
        out = collect_once(force_quota=force)
        if "--print" in sys.argv:
            summary = {k: v for k, v in out.items() if k != "seen_conns"}
            print(json.dumps(summary, ensure_ascii=False, indent=2))
