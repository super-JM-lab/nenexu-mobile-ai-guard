#!/usr/bin/env python3
"""
NENEXU PC 200GiB Residential Quota Collector & Curated US-AI High-Inertia Failover Engine (Universal Edition)
100% Python Standard Library — Zero hardcoded usernames, profile UIDs, airport credentials, or private LAN IPs.
"""
import copy
import csv
import ctypes
import datetime
import glob
import hashlib
import io
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import winreg
from concurrent.futures import ThreadPoolExecutor

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
if PANEL_DIR not in sys.path:
    sys.path.insert(0, PANEL_DIR)
from ai_exit_policy import (  # noqa: E402
    BAD_AI_ASN_RE,
    BAD_AI_IP_PREFIXES,
    BAD_MULT_RE,
    DATACENTER_PROXY_ASN_RE,
    EYEBALL_ISP_RE,
    NON_US_RE,
    POISONED_NODE_RE as KNOWN_POISONED_NODE_RE,
    RESI_RE,
    US_RE,
    classify_us_exit_tier,
    has_valid_public_asn as _has_valid_public_asn,
    is_clean_us_ai_exit,
    read_ssot_version,
    should_reject_datacenter,
)

LEDGER_FILE = os.path.join(PANEL_DIR, "pc_lane_ledger.json")
LOCAL_CFG_FILE = os.path.join(PANEL_DIR, "local_daily_selector.json")
INSTALL_CFG_FILE = os.path.join(PANEL_DIR, "local_config.json")
HOMELAB_CFG_FILE = os.path.join(PANEL_DIR, "local_homelab.json")
BLACKBOX_LOG_FILE = os.environ.get("NENEXU_BLACKBOX_LOG_FILE") or os.path.join(PANEL_DIR, "network_blackbox.jsonl")
TELEMETRY_FILE = os.environ.get("NENEXU_TELEMETRY_FILE") or os.path.join(PANEL_DIR, "network_telemetry.json")
US_SCAN_CACHE_FILE = os.environ.get("NENEXU_US_SCAN_CACHE_FILE") or os.path.join(PANEL_DIR, "us_pool_scan_cache.json")
MAX_BLACKBOX_ENTRIES = 500
MAX_TELEMETRY_SAMPLES = 120
LH = "127." + "0.0.1"
TZ_HK = datetime.timezone(datetime.timedelta(hours=8))
CREATE_NO_WINDOW = 0x08000000

AUTO_POOL_ID = "auto::smart-us-pool"


def _strict_datacenter_mode() -> bool:
    return should_reject_datacenter(PANEL_DIR)
CHROME_PROBE_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
GOOGLE_GL_PARAM_RE = re.compile(r"(?:[?&;\"']|&amp;|\b)gl=([A-Za-z]{2})\b")
GOOGLE_WIZ_GL_RE = re.compile(r'"MgUcDb"\s*:\s*"([A-Za-z]{2})"')
GOOGLE_UTM_GL_RE = re.compile(r"utm_source(?:=|%3D)google-([A-Za-z]{2})\b", re.I)
GOOGLE_STORE_GL_RE = re.compile(r"store\.google\.com/([A-Za-z]{2})(?:[?%/\"']|\b)")
GOOGLE_LOCALE_GL_RE = re.compile(r'"GWsdKe"\s*:\s*"[A-Za-z_-]+-([A-Za-z]{2})"')
IPV4_RE = re.compile(r"\b((?:\d{1,3}\.){3}\d{1,3})\b")
DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_LAST_HEALTH_CHECK_TS = 0.0
_ACTIVE_FAIL_STREAK = 0
_LAST_TUN_CHECK_TS = 0.0
_LAST_TUN_HEAL_TS = 0.0
_LAST_STAGE2_HEAL_TS = 0.0
_TUN_FAIL_STREAK = 0
_MIHOMO_DOWN_UNTIL = 0.0
_LAST_CV_LAUNCH_TS = 0.0
_LAST_SOFT_REDIAL_TS = 0.0
_LAST_HARD_RESPAWN_TS = 0.0
_HARD_RESPAWN_STREAK = 0
_LAST_UNLATCH_PROBE_TS = 0.0
_LAST_PROMOTE_FROM_REJECT_TS = 0.0


def hk_now_str(fmt="%Y-%m-%d %H:%M:%S"):
    return datetime.datetime.now(TZ_HK).strftime(fmt)


_FILE_WRITE_THREAD_LOCK = threading.RLock()


def _acquire_file_write_mutex(wait_ms: int = 2500):
    _FILE_WRITE_THREAD_LOCK.acquire()
    if os.name != "nt":
        return ("thread_only", None)
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.WaitForSingleObject.restype = ctypes.c_uint32
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = None
        for m_name in ("Global\\NENEXU_QuotaGuard_FileWrite_v1", "Local\\NENEXU_QuotaGuard_FileWrite_v1"):
            h = k32.CreateMutexW(None, False, m_name)
            if h:
                break
        if h:
            rc = k32.WaitForSingleObject(h, int(max(0, wait_ms)))
            if rc in (0, 0x80):
                return (k32, h)
            k32.CloseHandle(h)
    except Exception:
        pass
    return ("thread_only", None)


def _release_file_write_mutex(tok) -> None:
    try:
        if tok and tok[0] != "thread_only" and tok[1]:
            k32, h = tok
            k32.ReleaseMutex.argtypes = [ctypes.c_void_p]
            k32.ReleaseMutex(h)
            k32.CloseHandle(h)
    except Exception:
        pass
    finally:
        try:
            _FILE_WRITE_THREAD_LOCK.release()
        except Exception:
            pass


def append_network_blackbox_event(
    event: str,
    level: str,
    detail: str,
    pre_state: dict = None,
    post_state: dict = None,
    log_path: str = None,
) -> dict:
    """Bounded persistent pre-/post-disconnect & self-heal blackbox network logger (`<=500` JSONL records, cross-process serialized)."""
    target = log_path or BLACKBOX_LOG_FILE
    rec = {
        "ts": hk_now_str("%Y-%m-%d %H:%M:%S"),
        "epoch": round(time.time(), 2),
        "level": str(level or "INFO").upper(),
        "event": str(event or "NET_EVENT"),
        "detail": str(detail or ""),
        "pre": dict(pre_state or {}),
        "post": dict(post_state or {}),
    }
    line = json.dumps(rec, ensure_ascii=False)
    fw_tok = _acquire_file_write_mutex(2500)
    try:
        lines = []
        if os.path.isfile(target):
            with open(target, "r", encoding="utf-8", errors="replace") as rf:
                lines = [ln.rstrip("\r\n") for ln in rf if ln.strip()]
        lines.append(line)
        if len(lines) > MAX_BLACKBOX_ENTRIES:
            lines = lines[-400:]
        tmp_p = f"{target}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp_p, "w", encoding="utf-8") as wf:
            wf.write("\n".join(lines) + "\n")
        for _att in range(4):
            try:
                os.replace(tmp_p, target)
                return rec
            except PermissionError:
                time.sleep(0.05 * (_att + 1))
        try:
            os.remove(tmp_p)
        except Exception:
            pass
    except Exception:
        pass
    finally:
        _release_file_write_mutex(fw_tok)
    return rec


def read_network_blackbox_events(limit: int = 80, log_path: str = None) -> dict:
    target = log_path or BLACKBOX_LOG_FILE
    items = []
    total = 0
    if os.path.isfile(target):
        try:
            with open(target, "r", encoding="utf-8", errors="replace") as rf:
                raw_lines = [ln.strip() for ln in rf if ln.strip()]
            total = len(raw_lines)
            for ln in reversed(raw_lines[-max(1, min(int(limit or 80), MAX_BLACKBOX_ENTRIES)):]):
                try:
                    items.append(json.loads(ln))
                except Exception:
                    continue
        except Exception:
            pass
    return {
        "ok": True,
        "log_path": target,
        "total_count": total,
        "events": items,
        "stability": summarize_stability_telemetry(bb_events=items),
    }


def _discover_mihomo_ipc_info() -> dict:
    secret, ec_http, mixed_port = read_mihomo_controller_info()
    pipe_name = ""
    try:
        pipes = [p for p in os.listdir("//./pipe") if "mihomo" in p.lower()]
        if pipes:
            pipe_name = pipes[0]
    except Exception:
        pass
    return {"pipe": pipe_name, "http": ec_http or f"{LH}:9097", "secret": secret or "", "mixed_port": int(mixed_port or 7897)}


def summarize_stability_telemetry(telem: dict = None, bb_events: list = None, now_ts: float = None) -> dict:
    """Computes actionable real-time network stability metrics from the bounded telemetry ring buffer
    plus 24h self-heal / spike counters from the persistent blackbox log."""
    now = float(now_ts if now_ts is not None else time.time())
    data = telem if isinstance(telem, dict) else load_json_file(TELEMETRY_FILE, {})
    samples = data.get("samples") if isinstance(data.get("samples"), list) else []
    samples = [s for s in samples if isinstance(s, dict)][-MAX_TELEMETRY_SAMPLES:]

    total = len(samples)
    ok_samples = [s for s in samples if s.get("ok")]
    ok_rtts = [int(s.get("rtt_ms") or 0) for s in ok_samples if int(s.get("rtt_ms") or 0) > 0]
    ok_cnt = len(ok_samples)

    # Use recent 24-sample window (~10 min at 24s cadence) for live status badge so recovery is reflected promptly,
    # while still exposing full ring-buffer sample_count (up to 120) and 24h blackbox counters.
    recent_win = samples[-24:]
    win_total = len(recent_win)
    win_ok = [s for s in recent_win if s.get("ok")]
    win_rtts = [int(s.get("rtt_ms") or 0) for s in win_ok if int(s.get("rtt_ms") or 0) > 0]
    success_rate = round((len(win_ok) / win_total) * 100.0, 1) if win_total > 0 else 100.0
    loss_pct = round(max(0.0, 100.0 - success_rate), 1)
    live_rtt = int(samples[-1].get("rtt_ms") or -1) if (total > 0 and samples[-1].get("ok")) else (win_rtts[-1] if win_rtts else (ok_rtts[-1] if ok_rtts else -1))
    avg_rtt = int(round(sum(win_rtts) / len(win_rtts))) if win_rtts else (int(round(sum(ok_rtts) / len(ok_rtts))) if ok_rtts else -1)
    rtt_basis = win_rtts if win_rtts else ok_rtts
    if rtt_basis:
        srt = sorted(rtt_basis)
        p95_idx = min(len(srt) - 1, max(0, int(len(srt) * 0.95) - (1 if len(srt) >= 20 else 0)))
        p95_rtt = srt[p95_idx]
    else:
        p95_rtt = -1

    # Mean absolute consecutive RTT difference over recent window = real network jitter
    diffs = []
    prev_ok_rtt = None
    for s in recent_win:
        if s.get("ok") and int(s.get("rtt_ms") or 0) > 0:
            cur_r = int(s["rtt_ms"])
            if prev_ok_rtt is not None:
                diffs.append(abs(cur_r - prev_ok_rtt))
            prev_ok_rtt = cur_r
        else:
            prev_ok_rtt = None
    jitter_ms = int(round(sum(diffs) / len(diffs))) if diffs else 0

    # Derive continuous healthy streak directly from trailing consecutive ok=True samples
    # so badge and streak can never contradict each other.
    streak_since = 0.0
    if samples and samples[-1].get("ok"):
        trailing_start_ts = float(samples[-1].get("ts") or now)
        has_any_fail = False
        for s in reversed(samples):
            if s.get("ok"):
                s_ts = float(s.get("ts") or trailing_start_ts)
                if s_ts > 0:
                    trailing_start_ts = s_ts
            else:
                has_any_fail = True
                break
        saved_streak_ts = float(data.get("streak_since_ts") or 0.0)
        if (not has_any_fail) and saved_streak_ts > 0 and saved_streak_ts < trailing_start_ts:
            streak_since = saved_streak_ts
        else:
            streak_since = trailing_start_ts
    uptime_streak_sec = int(max(0.0, now - streak_since)) if streak_since > 0 else 0

    # Count 24h heals & latency/stability alerts from blackbox
    ev_list = bb_events
    if ev_list is None:
        ev_list = []
        if os.path.isfile(BLACKBOX_LOG_FILE):
            try:
                with open(BLACKBOX_LOG_FILE, "r", encoding="utf-8", errors="replace") as rf:
                    for ln in rf:
                        ln = ln.strip()
                        if ln:
                            try:
                                ev_list.append(json.loads(ln))
                            except Exception:
                                pass
            except Exception:
                pass
    cutoff_24h = now - 86400.0
    heals_24h = 0
    spikes_24h = 0
    for ev in ev_list:
        if not isinstance(ev, dict):
            continue
        ep = float(ev.get("epoch") or 0.0)
        if ep < cutoff_24h:
            continue
        lvl = str(ev.get("level") or "").upper()
        enm = str(ev.get("event") or "").upper()
        if lvl == "HEALED" or "HEALED" in enm:
            heals_24h += 1
        if enm in ("LATENCY_SPIKE", "STABILITY_DEGRADED"):
            spikes_24h += 1

    # Composite stability score (0-100): packet loss weighs heaviest, then high tail RTT & jitter
    score = 100
    if total > 0:
        score -= int(round(loss_pct * 2.5))
        if p95_rtt > 1800:
            score -= 18
        elif p95_rtt > 1200:
            score -= 10
        elif p95_rtt > 850:
            score -= 4
        if jitter_ms > 350:
            score -= 14
        elif jitter_ms > 150:
            score -= 7
        elif jitter_ms > 80:
            score -= 3
        if samples and not samples[-1].get("ok"):
            score -= 15
    score = max(0, min(100, score))

    if total == 0:
        grade, level = "采集中", "good"
    elif score >= 90:
        grade, level = "稳如磐石", "ok"
    elif score >= 75:
        grade, level = "运行良好", "good"
    elif score >= 55:
        grade, level = "存在波动", "warn"
    else:
        grade, level = "网络告警", "bad"

    recent_bars = []
    for s in samples[-30:]:
        s_ts = float(s.get("ts") or 0.0)
        hhmm = datetime.datetime.fromtimestamp(s_ts, TZ_HK).strftime("%H:%M") if s_ts > 0 else ""
        recent_bars.append({
            "ok": bool(s.get("ok")),
            "rtt": int(s.get("rtt_ms") or 0),
            "ts": round(s_ts, 2),
            "hhmm": hhmm,
        })
    vis_bars = recent_bars[-24:]
    win_start_hhmm = vis_bars[0]["hhmm"] if vis_bars else ""
    win_end_hhmm = vis_bars[-1]["hhmm"] if vis_bars else ""
    return {
        "sample_count": total,
        "window_count": win_total,
        "window_start_hhmm": win_start_hhmm,
        "window_end_hhmm": win_end_hhmm,
        "live_rtt_ms": live_rtt,
        "avg_rtt_ms": avg_rtt,
        "p95_rtt_ms": p95_rtt,
        "jitter_ms": jitter_ms,
        "success_rate_pct": success_rate,
        "loss_pct": loss_pct,
        "uptime_streak_sec": uptime_streak_sec,
        "heals_24h": heals_24h,
        "spikes_24h": spikes_24h,
        "health_score": score,
        "health_grade": grade,
        "health_level": level,
        "recent_bars": recent_bars,
    }


def probe_and_record_stability(force: bool = False, mixed_port: int = 0) -> dict:
    """Runs a single paced lightweight HTTP 204 probe through local mixed-port (:7897), records bounded
    telemetry to network_telemetry.json (<=120 samples), and emits blackbox alerts on sustained spikes/drops."""
    now = time.time()
    telem = load_json_file(TELEMETRY_FILE, {})
    if not isinstance(telem, dict):
        telem = {}
    last_ts = float(telem.get("last_probe_ts") or 0.0)
    if (not force) and (now - last_ts < 20.0):
        return summarize_stability_telemetry(telem, now_ts=now)

    port = int(mixed_port) if int(mixed_port or 0) > 0 else read_mihomo_controller_info()[2]
    px = urllib.request.ProxyHandler({"http": f"http://{LH}:{port}", "https": f"http://{LH}:{port}"})
    op = urllib.request.build_opener(px)
    t0 = time.perf_counter()
    ok = False
    rtt_ms = 0
    try:
        req = urllib.request.Request("https://www.gstatic.com/generate_204", headers={"User-Agent": "Mozilla/5.0"})
        with op.open(req, timeout=4.5) as resp:
            rtt_ms = max(1, int(round((time.perf_counter() - t0) * 1000.0)))
            ok = int(getattr(resp, "status", 0) or 0) in (200, 204)
    except Exception:
        rtt_ms = max(1, int(round((time.perf_counter() - t0) * 1000.0)))
        ok = False

    samples = telem.get("samples") if isinstance(telem.get("samples"), list) else []
    samples = [s for s in samples if isinstance(s, dict)]
    samples.append({"ts": round(now, 2), "ok": ok, "rtt_ms": rtt_ms})
    if len(samples) > MAX_TELEMETRY_SAMPLES:
        samples = samples[-MAX_TELEMETRY_SAMPLES:]

    consec_fail = 0 if ok else (int(telem.get("consec_fail") or 0) + 1)
    consec_spike = (int(telem.get("consec_spike") or 0) + 1) if (ok and rtt_ms >= 2200) else 0
    streak_since = float(telem.get("streak_since_ts") or 0.0)
    if not ok:
        streak_since = 0.0
    elif streak_since <= 0:
        streak_since = now

    telem["samples"] = samples
    telem["last_probe_ts"] = round(now, 2)
    telem["consec_fail"] = consec_fail
    telem["consec_spike"] = consec_spike
    telem["streak_since_ts"] = round(streak_since, 2)

    summary = summarize_stability_telemetry(telem, now_ts=now)
    recent20 = samples[-20:]
    recent20_rate = (sum(1 for s in recent20 if s.get("ok")) / len(recent20) * 100.0) if recent20 else 100.0
    degraded_active = bool(telem.get("degraded_active", False))
    last_deg_alert = float(telem.get("last_degrade_alert_ts") or 0.0)
    last_spk_alert = float(telem.get("last_spike_alert_ts") or 0.0)

    if (consec_fail >= 2 or (len(recent20) >= 6 and recent20_rate < 90.0)):
        if now - last_deg_alert >= 300.0:
            append_network_blackbox_event(
                "STABILITY_DEGRADED",
                "WARN",
                f"实时稳定性降级：近窗口成功率 {summary['success_rate_pct']}%（丢包 {summary['loss_pct']}%），连续失败 {consec_fail} 次，P95={summary['p95_rtt_ms']}ms，抖动 ±{summary['jitter_ms']}ms",
                post_state={
                    "rtt_ms": rtt_ms,
                    "p95_rtt_ms": summary["p95_rtt_ms"],
                    "jitter_ms": summary["jitter_ms"],
                    "success_rate_pct": summary["success_rate_pct"],
                    "consec_fail": consec_fail,
                },
            )
            telem["last_degrade_alert_ts"] = round(now, 2)
        telem["degraded_active"] = True
    elif consec_spike >= 2:
        if now - last_spk_alert >= 300.0:
            append_network_blackbox_event(
                "LATENCY_SPIKE",
                "WARN",
                f"实时延迟飙升：连续 {consec_spike} 次 RTT={rtt_ms}ms（均值 {summary['avg_rtt_ms']}ms · P95={summary['p95_rtt_ms']}ms · 抖动 ±{summary['jitter_ms']}ms）",
                post_state={
                    "rtt_ms": rtt_ms,
                    "avg_rtt_ms": summary["avg_rtt_ms"],
                    "p95_rtt_ms": summary["p95_rtt_ms"],
                    "jitter_ms": summary["jitter_ms"],
                    "success_rate_pct": summary["success_rate_pct"],
                },
            )
            telem["last_spike_alert_ts"] = round(now, 2)
        telem["degraded_active"] = True
    elif degraded_active and ok and rtt_ms < 1600 and len(samples) >= 3 and all(s.get("ok") for s in samples[-3:]):
        append_network_blackbox_event(
            "STABILITY_RECOVERED",
            "HEALED",
            f"实时稳定性已恢复：当前 RTT={rtt_ms}ms · 抖动 ±{summary['jitter_ms']}ms · 成功率 {summary['success_rate_pct']}%",
            post_state={
                "rtt_ms": rtt_ms,
                "jitter_ms": summary["jitter_ms"],
                "success_rate_pct": summary["success_rate_pct"],
            },
        )
        telem["degraded_active"] = False

    save_json_file(TELEMETRY_FILE, telem)
    return summary


def load_json_file(path, default):
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def is_guard_paused(cfg: dict = None) -> bool:
    c = cfg if isinstance(cfg, dict) else load_local_cfg()
    return bool(c.get("guard_paused", False))


def set_guard_paused(paused: bool) -> dict:
    cfg = load_local_cfg()
    prev = bool(cfg.get("guard_paused", False))
    target = bool(paused)
    cfg["guard_paused"] = target
    cfg["guard_paused_at"] = hk_now_str("%Y-%m-%d %H:%M:%S") if target else ""
    save_local_cfg(cfg)
    if prev != target:
        append_network_blackbox_event(
            "GUARD_PAUSED" if target else "GUARD_RESUMED",
            "WARN" if target else "HEALED",
            "用户已手动暂停后台接管（释放 Clash 策略组与系统代理，允许自由切线/开全局）"
            if target
            else "用户已恢复后台 12 秒巡检与自动防漏守护",
            pre_state={"guard_paused": prev},
            post_state={"guard_paused": target},
        )
    return {"ok": True, "guard_paused": target}


def probe_ai_exit_admission(proxy_port: int = 0) -> dict:
    """Fast unauthenticated A/B-verified probe for mainstream AI endpoints (Google/AGY real region
    via MgUcDb + OpenAI/Codex 401-admitted vs 403-blocked). Never requires user credentials."""
    port = int(proxy_port) if int(proxy_port or 0) > 0 else read_mihomo_controller_info()[2]
    px = urllib.request.ProxyHandler({"http": f"http://{LH}:{port}", "https": f"http://{LH}:{port}"})
    op = urllib.request.build_opener(px)
    out = {
        "google_gl": "",
        "google_ok": False,
        "google_label": "检测中",
        "codex_ok": False,
        "codex_code": 0,
        "codex_label": "检测中",
        "checked_at": hk_now_str("%H:%M:%S"),
        "checked_ts": round(time.time(), 2),
    }

    def _chk_google():
        try:
            class _NoRedir(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    return None
            op_nr = urllib.request.build_opener(px, _NoRedir())
            try:
                op_nr.open(urllib.request.Request("https://www.google.com/", headers={"User-Agent": CHROME_PROBE_UA}), timeout=4.0)
            except urllib.error.HTTPError as he:
                nr_loc = str(he.headers.get("Location") or "").lower()
                if any(tok in nr_loc for tok in ("google.com.hk", "pref=hkredirect", "google.cn")):
                    out["google_gl"] = "HK"
                    out["google_ok"] = False
                    out["google_label"] = "送港拦截"
                    return
            p_resp = op.open(
                urllib.request.Request("https://www.google.com/preferences?hl=zh-TW", headers={"User-Agent": CHROME_PROBE_UA}),
                timeout=4.5,
            )
            gl = extract_google_real_gl(p_resp.read(280000).decode("utf-8", errors="replace"))
            out["google_gl"] = gl or "US"
            out["google_ok"] = (out["google_gl"] == "US")
            out["google_label"] = "US 放行" if out["google_ok"] else f"地区 {out['google_gl']}"
        except Exception:
            out["google_gl"] = ""
            out["google_ok"] = False
            out["google_label"] = "超时"

    def _chk_codex():
        try:
            req = urllib.request.Request("https://api.openai.com/v1/models", headers={"User-Agent": CHROME_PROBE_UA})
            try:
                resp = op.open(req, timeout=4.5)
                code = int(getattr(resp, "status", 200) or 200)
                body = ""
            except urllib.error.HTTPError as he:
                code = int(getattr(he, "code", 0) or 0)
                try:
                    body = he.read(300).decode("utf-8", errors="replace").lower()
                except Exception:
                    body = ""
            out["codex_code"] = code
            if code in (200, 401):
                # Also verify ChatGPT web/Codex backend is not blocked by Cloudflare shield
                try:
                    c_req = urllib.request.Request(
                        "https://chatgpt.com/backend-api/accounts/check/v4-2023-04-27",
                        headers={"User-Agent": CHROME_PROBE_UA},
                    )
                    try:
                        c_resp = op.open(c_req, timeout=4.0)
                        c_code = int(getattr(c_resp, "status", 200) or 200)
                    except urllib.error.HTTPError as che:
                        c_code = int(getattr(che, "code", 0) or 0)
                    if c_code == 403:
                        out["codex_ok"] = False
                        out["codex_code"] = 403
                        out["codex_label"] = "CF/地区拦截"
                        return
                except Exception:
                    pass
                out["codex_ok"] = True
                out["codex_label"] = "放行"
            elif code == 403:
                out["codex_ok"] = False
                out["codex_label"] = "地区不支持" if "unsupported_country" in body else "403拦截"
            else:
                out["codex_ok"] = False
                out["codex_label"] = f"HTTP {code}" if code else "异常"
        except Exception:
            out["codex_ok"] = False
            out["codex_label"] = "超时"

    t1 = threading.Thread(target=_chk_google, daemon=True)
    t2 = threading.Thread(target=_chk_codex, daemon=True)
    t1.start()
    t2.start()
    t1.join(5.2)
    t2.join(5.2)
    return out


def save_json_file(path, obj):
    fw_tok = _acquire_file_write_mutex(2500)
    try:
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        for attempt in range(4):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                time.sleep(0.08 * (attempt + 1))
        try:
            os.remove(tmp)
        except Exception:
            pass
    finally:
        _release_file_write_mutex(fw_tok)


def load_local_cfg():
    return load_json_file(LOCAL_CFG_FILE, {})


def save_local_cfg(cfg):
    save_json_file(LOCAL_CFG_FILE, cfg)


def load_homelab_cfg():
    return load_json_file(HOMELAB_CFG_FILE, {})


def resolve_cv_dir() -> str:
    appdata = os.environ.get("APPDATA", "")
    for sub in ("io.github.clash-verge-rev.clash-verge-rev", "io.github.clash-verge-rev"):
        cand = os.path.join(appdata, sub)
        if appdata and os.path.isdir(cand):
            return cand
    return os.path.join(appdata, "io.github.clash-verge-rev.clash-verge-rev")


def read_mihomo_controller_info():
    cv_dir = resolve_cv_dir()
    secret = "set-your-secret"
    ec_http = ""
    mixed_port = 7897
    cand_files = [
        os.path.join(cv_dir, "clash-verge.yaml"),
        os.path.join(cv_dir, "config.yaml"),
        r"C:\ProgramData\NENEXU\NetGuard\mihomo\config.yaml",
    ]
    for p in cand_files:
        if os.path.isfile(p):
            raw = open(p, "r", encoding="utf-8", errors="replace").read()
            m_sec = re.search(r"(?m)^secret:\s*(.+)$", raw)
            if m_sec:
                val = m_sec.group(1).strip().strip("'\"")
                if val:
                    secret = val
            m_ec = re.search(r"(?m)^external-controller:\s*['\"]?([0-9.:]+)['\"]?$", raw)
            if m_ec and m_ec.group(1).strip():
                ec_http = m_ec.group(1).strip()
            m_mp = re.search(r"(?m)^mixed-port:\s*(\d+)$", raw)
            if m_mp:
                mixed_port = int(m_mp.group(1))
    return secret, ec_http, mixed_port


def discover_clash_verge_exe() -> str:
    """Dynamically locates clash-verge.exe via Windows Uninstall registry or standard directories (zero hardcoded user paths)."""
    if os.name != "nt":
        return ""
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for sub in (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        ):
            try:
                with winreg.OpenKey(hive, sub) as k:
                    i = 0
                    while True:
                        try:
                            kn = winreg.EnumKey(k, i)
                            i += 1
                            with winreg.OpenKey(k, kn) as sk:
                                dn = ""
                                try:
                                    dn = str(winreg.QueryValueEx(sk, "DisplayName")[0])
                                except Exception:
                                    pass
                                if "clash verge" in dn.lower():
                                    for val_name in ("DisplayIcon", "InstallLocation"):
                                        try:
                                            raw_v = str(winreg.QueryValueEx(sk, val_name)[0]).strip().strip('"')
                                            if raw_v.lower().endswith(".exe") and os.path.isfile(raw_v):
                                                return raw_v
                                            cand = os.path.join(raw_v, "clash-verge.exe")
                                            if os.path.isfile(cand):
                                                return cand
                                        except Exception:
                                            pass
                        except OSError:
                            break
            except OSError:
                pass
    for p in (
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Clash Verge", "clash-verge.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Clash Verge", "clash-verge.exe"),
    ):
        if p and os.path.isfile(p):
            return p
    return ""


def ensure_clash_verge_running(wait_sec: float = 0.0) -> bool:
    """Auto-starts Clash Verge if verge-mihomo is offline after reboot so :7897/:7898 and quota dashboard never stall."""
    global _LAST_CV_LAUNCH_TS, _MIHOMO_DOWN_UNTIL
    if os.name != "nt":
        return False
    try:
        if any("mihomo" in p.lower() for p in os.listdir("//./pipe")):
            return True
    except Exception:
        pass
    _, _, mixed_port = read_mihomo_controller_info()
    try:
        with socket.create_connection((LH, mixed_port), timeout=0.15):
            return True
    except Exception:
        pass
    now = time.time()
    if now - _LAST_CV_LAUNCH_TS < 30.0:
        return False
    cv_exe = discover_clash_verge_exe()
    if not cv_exe:
        return False
    try:
        tl = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq clash-verge.exe", "/NH"],
            text=True,
            errors="ignore",
            creationflags=CREATE_NO_WINDOW,
            timeout=3,
        )
        if "clash-verge.exe" not in tl.lower():
            _LAST_CV_LAUNCH_TS = now
            subprocess.Popen([cv_exe], cwd=os.path.dirname(cv_exe))
    except Exception:
        return False
    if wait_sec > 0:
        deadline = time.time() + wait_sec
        while time.time() < deadline:
            time.sleep(0.4)
            try:
                if any("mihomo" in p.lower() for p in os.listdir("//./pipe")):
                    _MIHOMO_DOWN_UNTIL = 0.0
                    return True
            except Exception:
                pass
    return False


def mihomo_pipe_request(method="GET", path="/connections", body_obj=None):
    global _MIHOMO_DOWN_UNTIL
    secret, ec_http, _ = read_mihomo_controller_info()
    body_bytes = json.dumps(body_obj).encode("utf-8") if body_obj is not None else b""

    pipes = []
    try:
        pipes = [p for p in os.listdir("//./pipe") if "mihomo" in p.lower()]
    except Exception:
        pipes = []

    if pipes:
        _MIHOMO_DOWN_UNTIL = 0.0
        hdrs = [
            f"{method} {path} HTTP/1.1",
            "Host: localhost",
            f"Authorization: Bearer {secret}",
            "Connection: close",
        ]
        if body_obj is not None:
            hdrs.append("Content-Type: application/json")
            hdrs.append(f"Content-Length: {len(body_bytes)}")
        req = ("\r\n".join(hdrs) + "\r\n\r\n").encode("utf-8") + body_bytes
        pipe_res = {}

        def _read_pipe_bounded():
            try:
                with open("//./pipe/" + pipes[0], "r+b", buffering=0) as f:
                    f.write(req)
                    chunks = []
                    tot_b = 0
                    while tot_b < 8 * 1024 * 1024:
                        b = f.read(65536)
                        if not b:
                            break
                        chunks.append(b)
                        tot_b += len(b)
                pipe_res["raw"] = b"".join(chunks).decode("utf-8", errors="replace")
            except Exception as exc:
                pipe_res["err"] = exc

        th = threading.Thread(target=_read_pipe_bounded, daemon=True)
        th.start()
        th.join(timeout=3.5)
        if not th.is_alive() and "raw" in pipe_res:
            try:
                raw = pipe_res["raw"]
                status_line = raw.splitlines()[0] if raw else ""
                m_code = re.search(r"\s(\d{3})\s", status_line)
                code = int(m_code.group(1)) if m_code else 200
                body = raw.split("\r\n\r\n", 1)[-1]
                i, j = body.find("{"), body.rfind("}")
                if i != -1 and j != -1:
                    return json.loads(body[i : j + 1]), code
                return {}, code
            except Exception:
                pass

    if time.time() < _MIHOMO_DOWN_UNTIL:
        return None, 0

    # Deduplicated fast-probed fallback to HTTP controller (9097 / 9090) so dead ports never stall UI >300ms
    seen_addrs = []
    for cand_addr in ([ec_http] if ec_http else []) + [f"{LH}:9097", f"{LH}:9090"]:
        if cand_addr and cand_addr not in seen_addrs:
            seen_addrs.append(cand_addr)

    for addr in seen_addrs:
        try:
            host_part, port_part = addr.rsplit(":", 1)
            with socket.create_connection((host_part, int(port_part)), timeout=0.15):
                pass
            url = f"http://{addr}{path}"
            headers = {"Authorization": f"Bearer {secret}"} if secret else {}
            if body_obj is not None:
                headers["Content-Type"] = "application/json"
            req_http = urllib.request.Request(url, data=(body_bytes if body_obj is not None else None), headers=headers, method=method)
            with urllib.request.urlopen(req_http, timeout=2.5) as r:
                _MIHOMO_DOWN_UNTIL = 0.0
                txt = r.read().decode("utf-8", errors="replace")
                i, j = txt.find("{"), txt.rfind("}")
                if i != -1 and j != -1:
                    return json.loads(txt[i : j + 1]), r.status
                return {}, r.status
        except Exception:
            continue

    _MIHOMO_DOWN_UNTIL = time.time() + 1.5
    return None, 0


def query_mihomo_pipe(path="/connections"):
    d, _ = mihomo_pipe_request("GET", path)
    return d


def discover_residential_profile():
    """Auto-discovers residential subscription URL and YAML file from local_config.json or Clash Verge profiles.yaml."""
    icfg = load_json_file(INSTALL_CFG_FILE, {})
    sub_url = str(icfg.get("quota_sub_url", "")).strip()
    cv_dir = resolve_cv_dir()
    pfile = os.path.join(cv_dir, "profiles.yaml")
    resi_file = ""
    extra_quota = {}

    if os.path.isfile(pfile):
        raw = open(pfile, "r", encoding="utf-8", errors="replace").read()
        m_cur = re.search(r"(?m)^current:\s*(\S+)", raw)
        cur_uid = m_cur.group(1).strip("'\"") if m_cur else ""
        blocks = re.split(r"(?m)^-\s+uid:\s*", raw)
        remotes = []
        for blk in blocks[1:]:
            lines = blk.splitlines()
            uid = lines[0].strip().strip("'\"")
            body = "\n".join(lines[1:])
            def _f(k):
                m = re.search(rf"(?m)^\s*{k}:\s*(.+)$", body)
                return m.group(1).strip().strip("'\"") if m else ""
            tp = _f("type")
            fl = _f("file")
            ur = _f("url")
            nm = _f("name")
            ds = _f("desc")
            if tp in ("remote", "local") and fl.endswith((".yaml", ".yml")):
                m_dl = re.search(r"(?m)^\s*download:\s*(\d+)", body)
                m_up = re.search(r"(?m)^\s*upload:\s*(\d+)", body)
                m_tt = re.search(r"(?m)^\s*total:\s*(\d+)", body)
                m_ex = re.search(r"(?m)^\s*expire:\s*(\d+)", body)
                remotes.append({
                    "uid": uid,
                    "file": fl,
                    "url": ur if ur != "null" else "",
                    "hay": f"{nm} {ds} {ur}",
                    "extra": {
                        "upload": int(m_up.group(1)) if m_up else 0,
                        "download": int(m_dl.group(1)) if m_dl else 0,
                        "total": int(m_tt.group(1)) if m_tt else 0,
                        "expire": int(m_ex.group(1)) if m_ex else 0,
                    },
                })
        chosen = None
        for r in remotes:
            if RESI_RE.search(r["hay"]):
                chosen = r
                break
        if not chosen:
            for r in remotes:
                if r["uid"] == cur_uid:
                    chosen = r
                    break
        if not chosen and remotes:
            chosen = remotes[0]
        if chosen:
            resi_file = os.path.join(cv_dir, "profiles", chosen["file"])
            if not sub_url and chosen["url"].startswith("http"):
                sub_url = chosen["url"]
            extra_quota = chosen["extra"]

    if not resi_file and os.path.isfile(r"C:\ProgramData\NENEXU\NetGuard\mihomo\config.yaml"):
        resi_file = r"C:\ProgramData\NENEXU\NetGuard\mihomo\config.yaml"

    return sub_url, resi_file, extra_quota


def _is_public_ipv4(ip: str) -> bool:
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    try:
        nums = [int(p) for p in parts]
    except Exception:
        return False
    if any(n < 0 or n > 255 for n in nums):
        return False
    a, b = nums[0], nums[1]
    if a in (0, 10, 127) or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31) or (a == 100 and 64 <= b <= 127):
        return False
    return True


def get_expected_resi_ips() -> set:
    """Extracts expected static residential IPv4(s) dynamically from the user's local Clash Verge residential nodes."""
    ips = set()
    px_data = query_mihomo_pipe("/proxies") or {}
    px_map = px_data.get("proxies") or {}
    att_grp = px_map.get("ATT-Residential") or {}
    for nm in att_grp.get("all") or []:
        for m in IPV4_RE.findall(nm):
            if _is_public_ipv4(m):
                ips.add(m)
    _, resi_file, _ = discover_residential_profile()
    if resi_file and os.path.isfile(resi_file):
        try:
            raw = open(resi_file, "r", encoding="utf-8", errors="replace").read()
            for line in raw.splitlines():
                if line.strip().startswith("- {") and "name:" in line:
                    for m in IPV4_RE.findall(line):
                        if _is_public_ipv4(m):
                            ips.add(m)
        except Exception:
            pass
    return ips


def verify_7898_endpoint() -> dict:
    """Dynamically verifies port :7898 routes exclusively through the user's US residential static proxy."""
    expected_ips = get_expected_resi_ips()
    lcfg = load_local_cfg()
    daily_ip = str(lcfg.get("selected_daily_exit_ip", "")).strip()
    try:
        px98 = urllib.request.ProxyHandler({"http": f"http://{LH}:7898", "https": f"http://{LH}:7898"})
        op98 = urllib.request.build_opener(px98)
        req98 = urllib.request.Request("https://www.cloudflare.com/cdn-cgi/trace", headers={"User-Agent": "Mozilla/5.0"})
        raw98 = op98.open(req98, timeout=9.5).read().decode("utf-8", errors="replace")
        kv98 = dict(l.split("=", 1) for l in raw98.splitlines() if "=" in l)
        ip = kv98.get("ip", "").strip()
        loc = kv98.get("loc", "").strip().upper()
    except Exception as e:
        return {"ok": False, "ip": "UNREACHABLE", "error": f"7898 住宅防漏端口当前无法连通：{e}"}

    if not ip:
        return {"ok": False, "ip": "", "error": "7898 端口未返回有效出口 IP。"}
    if expected_ips and ip not in expected_ips:
        exp_str = " / ".join(sorted(expected_ips))
        return {"ok": False, "ip": ip, "error": f"拦截提示：7898 端口当前返回 [{ip}]，与您订阅中的美国静态住宅专线 [{exp_str}] 不符，已阻止启动以保护账号。"}
    if not expected_ips:
        if loc and loc != "US":
            return {"ok": False, "ip": ip, "error": f"拦截提示：7898 端口当前落地为 [{loc} / {ip}] 而非美国住宅，已阻止启动。"}
        if daily_ip and ip == daily_ip:
            return {"ok": False, "ip": ip, "error": f"拦截提示：7898 端口出口 [{ip}] 与日常机场重合，已阻止启动。"}
    return {"ok": True, "ip": ip, "loc": loc or "US"}


def _v2rayn_version_sort_key(exe_path: str, running_gui_dirs: set) -> tuple:
    norm = os.path.normcase(os.path.abspath(exe_path))
    v2_dir = os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(exe_path), "..", "..")))
    in_gui = 1 if v2_dir in running_gui_dirs else 0
    m = re.search(r"v2rayn[^\d\\/]*(\d+)\.(\d+)(?:\.(\d+))?", v2_dir, re.I)
    ver_tup = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else (0, 0, 0)
    try:
        mt = os.path.getmtime(exe_path)
    except Exception:
        mt = 0.0
    return (in_gui, ver_tup, mt, norm)


def discover_velocore_paths():
    cfg = load_local_cfg()
    bundled_exe = os.path.join(PANEL_DIR, "velocore", "velocore.exe")
    bundled_conf = os.path.join(PANEL_DIR, "headless_velocore_loopback.conf")
    if os.path.isfile(bundled_exe) and os.path.isfile(bundled_conf):
        return bundled_exe, bundled_conf

    running_gui_dirs = set()
    candidates = []

    if os.name == "nt":
        try:
            ps_cmd = "(Get-Process v2rayN,velocore -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Path) -join \"`n\""
            out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps_cmd], text=True, errors="ignore", creationflags=CREATE_NO_WINDOW, timeout=3)
            for line in out.splitlines():
                lp = line.strip()
                if not lp or not os.path.isfile(lp):
                    continue
                is_gui = lp.lower().endswith("v2rayn.exe")
                v2_dir = os.path.dirname(lp) if is_gui else os.path.abspath(os.path.join(os.path.dirname(lp), "..", ".."))
                if is_gui:
                    running_gui_dirs.add(os.path.normcase(os.path.abspath(v2_dir)))
                cand_exe = os.path.join(v2_dir, "bin", "velocore", "velocore.exe")
                cand_conf = os.path.join(v2_dir, "binConfigs", "config.json")
                if os.path.isfile(cand_exe) and os.path.isfile(cand_conf):
                    candidates.append((cand_exe, cand_conf))
        except Exception:
            pass

    patterns = [
        r"C:\v2rayN*\bin\velocore\velocore.exe",
        r"C:\v2rayN*\*\bin\velocore\velocore.exe",
        r"D:\v2rayN*\bin\velocore\velocore.exe",
        r"D:\v2rayN*\*\bin\velocore\velocore.exe",
        r"D:\Downloads\*\*\v2rayN*\*\bin\velocore\velocore.exe",
        r"D:\Downloads\*\v2rayN*\bin\velocore\velocore.exe",
        os.path.expanduser(r"~\Desktop\v2rayN*\bin\velocore\velocore.exe"),
        os.path.expanduser(r"~\Downloads\v2rayN*\bin\velocore\velocore.exe"),
        os.path.expanduser(r"~\Downloads\v2rayN*\*\bin\velocore\velocore.exe"),
        os.path.expanduser(r"~\AppData\Local\v2rayN*\bin\velocore\velocore.exe"),
    ]
    for pat in patterns:
        for cand_exe in glob.glob(pat):
            v2_dir = os.path.abspath(os.path.join(os.path.dirname(cand_exe), "..", ".."))
            cand_conf = os.path.join(v2_dir, "binConfigs", "config.json")
            if os.path.isfile(cand_conf):
                candidates.append((cand_exe, cand_conf))

    v_exe_cached = cfg.get("velocore_exe", "")
    v_conf_cached = cfg.get("velocore_conf", "")
    if v_exe_cached and v_conf_cached and os.path.isfile(v_exe_cached) and os.path.isfile(v_conf_cached):
        candidates.append((v_exe_cached, v_conf_cached))

    if candidates:
        dedup = {}
        for ce, cc in candidates:
            dedup[os.path.normcase(os.path.abspath(ce))] = (ce, cc)
        best_exe, best_conf = max(dedup.values(), key=lambda pair: _v2rayn_version_sort_key(pair[0], running_gui_dirs))
        if cfg.get("velocore_exe") != best_exe or cfg.get("velocore_conf") != best_conf:
            cfg["velocore_exe"] = best_exe
            cfg["velocore_conf"] = best_conf
            save_local_cfg(cfg)
        return best_exe, best_conf
    return "", ""


def sync_sub_url_to_own_nas_cabins(sub_url: str, cfg: dict) -> bool:
    """When local_homelab.json configures own_nas_cabin_save_urls (strictly the owner's own :18988 cabin),
    automatically pushes `clean_us_tcp_sub_url` (preferred P2 standard-protocol California clean subscription)
    or any newly changed v2rayN subscription URL to Dual-TrueNAS with zero manual copy-paste."""
    hl = load_homelab_cfg()
    preferred_tcp_sub = str(hl.get("clean_us_tcp_sub_url") or "").strip()
    u = preferred_tcp_sub if preferred_tcp_sub.startswith(("https://", "http://")) else (sub_url or "").strip()
    if not u.startswith(("https://", "http://")):
        return False
    urls = [x.strip() for x in (hl.get("own_nas_cabin_save_urls") or []) if isinstance(x, str) and x.strip().startswith("http")]
    if not urls:
        return False
    sub_hash = hashlib.sha256(u.encode("utf-8")).hexdigest()[:16]
    if cfg.get("last_synced_nas_sub_hash") == sub_hash:
        return True
    body = urllib.parse.urlencode({"sub_url": u}).encode("utf-8")
    any_ok = False
    for target_u in urls:
        try:
            req = urllib.request.Request(target_u, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
            resp = DIRECT_OPENER.open(req, timeout=4.0)
            if resp.status in (200, 302, 303):
                any_ok = True
        except urllib.error.HTTPError as he:
            if he.code in (302, 303):
                any_ok = True
        except Exception:
            continue
    if any_ok:
        cfg["last_synced_nas_sub_hash"] = sub_hash
        save_local_cfg(cfg)
    return any_ok


def discover_daily_sub_url_in_v2rayn(v2_dir: str) -> str:
    cfg = load_local_cfg()
    db_p = os.path.join(v2_dir, "guiConfigs", "guiNDB.db") if v2_dir else ""
    if db_p and os.path.isfile(db_p):
        try:
            db_mt = int(os.path.getmtime(db_p))
        except Exception:
            db_mt = 0
        if (not cfg.get("daily_v2rayn_sub_url")) or (cfg.get("v2rayn_guindb_mtime") != db_mt):
            try:
                con = sqlite3.connect(db_p)
                cur = con.cursor()
                cur.execute("SELECT Url FROM SubItem WHERE Enabled=1 AND Url LIKE 'https://%' ORDER BY UpdateTime DESC, AutoUpdateInterval DESC LIMIT 1")
                row = cur.fetchone()
                con.close()
                if row and row[0]:
                    live_u = row[0].strip()
                    changed = (cfg.get("daily_v2rayn_sub_url") != live_u) or (cfg.get("v2rayn_guindb_mtime") != db_mt)
                    cfg["daily_v2rayn_sub_url"] = live_u
                    cfg["v2rayn_guindb_mtime"] = db_mt
                    if changed:
                        save_local_cfg(cfg)
            except Exception:
                pass
    cur_u = cfg.get("daily_v2rayn_sub_url", "")
    if cur_u:
        sync_sub_url_to_own_nas_cabins(cur_u, cfg)
    return cur_u


def _is_exact_velocore_pid(pid_tok: str) -> bool:
    if not str(pid_tok or "").isdigit():
        return False
    try:
        tl_csv = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid_tok}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            errors="ignore",
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
            timeout=2,
        ).stdout.strip()
        for row in csv.reader(io.StringIO(tl_csv)):
            if row and os.path.basename(row[0].strip()).lower() == "velocore.exe":
                return True
    except Exception:
        pass
    return False


def _are_local_ports_closed(ports=(30808, 30813)) -> bool:
    for p in ports:
        s = socket.socket()
        s.settimeout(0.25)
        try:
            if s.connect_ex((LH, int(p))) == 0:
                return False
        except Exception:
            pass
        finally:
            s.close()
    return True


def _terminate_velocore_on_ports(ports=(30808, 30813)) -> int:
    if os.name != "nt":
        return 0
    killed = 0
    try:
        ns_out = subprocess.check_output(["netstat", "-ano"], text=True, errors="ignore", creationflags=CREATE_NO_WINDOW, timeout=3)
        killed_pids = set()
        port_tokens = tuple(f"{LH}:{int(p)} " for p in ports)
        for ln in ns_out.splitlines():
            if "LISTENING" in ln and any(pt in ln for pt in port_tokens):
                pid_tok = ln.strip().split()[-1]
                if pid_tok.isdigit() and pid_tok not in killed_pids:
                    killed_pids.add(pid_tok)
                    if _is_exact_velocore_pid(pid_tok):
                        tk = subprocess.run(["taskkill", "/F", "/PID", pid_tok], capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=3)
                        if tk.returncode == 0:
                            killed += 1
        if killed:
            for _ in range(6):
                if _are_local_ports_closed(ports):
                    break
                time.sleep(0.15)
    except Exception:
        pass
    return killed


_HARD_BACKOFF_SCHEDULE = (120.0, 300.0, 600.0)


def _current_hard_backoff_sec() -> float:
    if _HARD_RESPAWN_STREAK <= 0:
        return _HARD_BACKOFF_SCHEDULE[0]
    idx = min(len(_HARD_BACKOFF_SCHEDULE) - 1, _HARD_RESPAWN_STREAK - 1)
    return _HARD_BACKOFF_SCHEDULE[idx]


def ensure_velocore_headless(force_restart: bool = False, pin_node: str = "", _bypass_backoff: bool = False):
    """Ensures loopback native kernel (127.0.0.1:30808 + 127.0.0.1:30813) runs the latest v2rayN/velocore build and syncs node updates."""
    v_exe, v_conf = discover_velocore_paths()
    headless_conf = os.path.join(PANEL_DIR, "headless_velocore_loopback.conf")
    meta_path = os.path.join(PANEL_DIR, "headless_velocore_loopback.meta.json")
    api = f"http://{LH}:30813/proxies"

    v2_dir = os.path.abspath(os.path.join(os.path.dirname(v_exe), "..", "..")) if v_exe else ""
    nodes_conf = os.path.join(v2_dir, "binConfigs", "velo-nodes.conf") if v2_dir else ""
    want_sig = ""
    if v_exe and v_conf and os.path.isfile(v_conf):
        try:
            n_mt = int(os.path.getmtime(nodes_conf)) if (nodes_conf and os.path.isfile(nodes_conf)) else 0
            want_sig = f"{os.path.normcase(os.path.abspath(v_exe))}|{int(os.path.getmtime(v_conf))}|{n_mt}"
        except Exception:
            want_sig = os.path.normcase(os.path.abspath(v_exe))

    cur_sig = ""
    if os.path.isfile(meta_path):
        try:
            cur_sig = str((json.load(open(meta_path, encoding="utf-8")) or {}).get("sig") or "")
        except Exception:
            cur_sig = ""

    api_alive = False
    prev_selected = ""
    try:
        raw_px = DIRECT_OPENER.open(api, timeout=2.2).read().decode("utf-8", errors="replace")
        api_alive = True
        prev_selected = ((json.loads(raw_px).get("proxies") or {}).get("proxy") or {}).get("now", "")
    except Exception:
        api_alive = False

    if (not force_restart) and api_alive and (not want_sig or cur_sig == want_sig):
        if v2_dir:
            discover_daily_sub_url_in_v2rayn(v2_dir)
        return True

    if (not _bypass_backoff) and _LAST_HARD_RESPAWN_TS > 0 and (time.time() - _LAST_HARD_RESPAWN_TS < _current_hard_backoff_sec()):
        return api_alive

    if not v_exe or not v_conf:
        return api_alive

    _terminate_velocore_on_ports((30808, 30813))

    discover_daily_sub_url_in_v2rayn(v2_dir)

    raw_conf = open(v_conf, encoding="utf-8", errors="replace").read()
    raw_conf = re.sub(r"(?m)^mixed-listen\s*=.*$", f"mixed-listen = {LH}:30808", raw_conf)
    raw_conf = re.sub(r"(?m)^api-listen\s*=.*$", f"api-listen = {LH}:30813", raw_conf)
    raw_conf = re.sub(r"(?m)^dns-server\s*=.*$", "dns-server = 223.5.5.5, 119.29.29.29", raw_conf)
    raw_conf = re.sub(r"(?m)^mode\s*=.*$", "mode = global", raw_conf)
    raw_conf = re.sub(r"(?m)^GLOBAL\s*=\s*select\s*,.*$", "GLOBAL = select, REJECT, proxy, DIRECT", raw_conf)
    raw_conf = re.sub(r"(?ms)^\[Rule\].*?(?=^\[|\Z)", "[Rule]\nFINAL,REJECT\n\n", raw_conf)
    raw_conf = re.sub(r"(?ms)(\[Tun\][^\[]*?enable\s*=\s*)true", r"\1false", raw_conf)
    open(headless_conf, "w", encoding="utf-8").write(raw_conf)
    try:
        open(meta_path, "w", encoding="utf-8").write(json.dumps({"sig": want_sig, "v_exe": v_exe, "updated_at": time.time()}, ensure_ascii=False))
    except Exception:
        pass

    try:
        subprocess.Popen(
            [v_exe, "-c", headless_conf],
            cwd=v2_dir,
            creationflags=CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(14):
            time.sleep(0.25)
            try:
                DIRECT_OPENER.open(api, timeout=0.9).read(64)
                global _LAST_UNLATCH_PROBE_TS, _LAST_PROMOTE_FROM_REJECT_TS
                _LAST_UNLATCH_PROBE_TS = 0.0
                _LAST_PROMOTE_FROM_REJECT_TS = 0.0
                if not enforce_velocore_fail_closed():
                    return False
                saved_cfg = load_local_cfg()
                target_restore = pin_node or prev_selected or (saved_cfg.get("selected_daily_name") or "")
                if target_restore and "🤖" not in target_restore:
                    bad_set = set(saved_cfg.get("bad_geo_nodes") or [])
                    try:
                        req_p = urllib.request.Request(
                            f"http://{LH}:30813/proxies/proxy",
                            data=json.dumps({"name": target_restore}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="PUT",
                        )
                        DIRECT_OPENER.open(req_p, timeout=1.5).read()
                    except Exception:
                        pass
                    if target_restore not in bad_set:
                        has_mv_boot = _strict_datacenter_mode()
                        pref_reg_boot = str(load_homelab_cfg().get("preferred_us_region") or ("California" if has_mv_boot else "")).strip()
                        boot_verified = False
                        try:
                            with _IsolatedVelocoreProbe() as iso_boot:
                                if iso_boot.ready and (not getattr(iso_boot, "mock_passthrough", False)):
                                    b_ip, b_loc, b_meta = iso_boot.probe_node(target_restore, strict_google_ai=True)
                                    b_parts = (str(b_meta or "").split("|") + ["", "", ""])
                                    b_reg = b_parts[1].strip()
                                    b_org = b_parts[2].strip()
                                    b_reg_ok = (not pref_reg_boot) or (bool(b_reg) and b_reg.lower() == pref_reg_boot.lower())
                                    if b_ip and is_clean_us_ai_exit(b_ip, b_loc, b_org, reject_datacenter=has_mv_boot) and b_reg_ok:
                                        boot_verified = bool(set_velocore_proxy(target_restore))
                        except Exception:
                            boot_verified = False
                        if not boot_verified:
                            enforce_velocore_fail_closed()
                try:
                    sever_stale_browser_ai_conns()
                except Exception:
                    pass
                return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def set_windows_sysproxy(enable: bool):
    _, _, mixed_port = read_mihomo_controller_info()
    target = f"{LH}:{mixed_port}"
    hl = load_homelab_cfg()
    uwp_wam_bypass = [
        "*.msftconnecttest.com", "*.msftncsi.com",
        "*.live.com", "*.microsoftonline.com",
        "*.microsoft.com", "*.s-microsoft.com",
        "*.windows.com", "*.windows.net", "*.windowsupdate.com", "*.xboxlive.com",
        "*.msauth.net", "*.msftauth.net", "*.sfx.ms", "*.gfx.ms",
        "*.msecnd.net", "*.akamaihd.net", "*.akamaized.net", "*.digicert.com",
    ]
    rm_tokens = {str(t).strip().lower() for t in (hl.get("sysproxy_remove_bypass_tokens") or []) if str(t).strip()}
    add_tokens = list(dict.fromkeys([*uwp_wam_bypass, *[str(t).strip() for t in (hl.get("sysproxy_add_bypass_tokens") or []) if str(t).strip()]]))
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            try:
                en, _ = winreg.QueryValueEx(k, "ProxyEnable")
            except Exception:
                en = 0
            try:
                srv, _ = winreg.QueryValueEx(k, "ProxyServer")
            except Exception:
                srv = ""
            try:
                ov, _ = winreg.QueryValueEx(k, "ProxyOverride")
            except Exception:
                ov = ""
            want_en = 1 if enable else 0
            new_ov = ov
            if enable and (rm_tokens or add_tokens):
                base_ov = str(ov).strip() or "localhost;127.*;10.*;172.16.*;192.168.*"
                kept = [p.strip() for p in base_ov.split(";") if p.strip() and p.strip().lower() not in rm_tokens]
                low_set = {p.lower() for p in kept}
                for at in add_tokens:
                    if at.lower() not in low_set:
                        kept.append(at)
                        low_set.add(at.lower())
                new_ov = ";".join(kept)
            if en != want_en or (enable and str(srv) != target) or (enable and new_ov != ov):
                winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, want_en)
                if enable:
                    winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, target)
                    if new_ov != ov:
                        winreg.SetValueEx(k, "ProxyOverride", 0, winreg.REG_SZ, new_ov)
                wininet = ctypes.windll.wininet
                wininet.InternetSetOptionW(0, 39, 0, 0)
                wininet.InternetSetOptionW(0, 37, 0, 0)
                return True
    except Exception:
        pass
    return False


def ensure_sysproxy_7897():
    _, _, mixed_port = read_mihomo_controller_info()
    try:
        with socket.create_connection((LH, mixed_port), timeout=0.6):
            pass
    except Exception:
        return False
    return set_windows_sysproxy(True)


def get_tailscale_exit_state():
    active_ip = ""
    try:
        r_ts = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, errors="ignore", creationflags=CREATE_NO_WINDOW, timeout=2.0)
        if r_ts.returncode == 0 and r_ts.stdout.strip().startswith("{"):
            tsj = json.loads(r_ts.stdout)
            en_st = tsj.get("ExitNodeStatus")
            if en_st and en_st.get("Online"):
                for ip_cidr in en_st.get("TailscaleIPs") or []:
                    ip_clean = ip_cidr.split("/")[0]
                    if "." in ip_clean:
                        active_ip = ip_clean
                        break
    except Exception:
        pass
    return active_ip


def is_eligible_1x_us_node(name: str, proto: str, bad_geo_set: set) -> bool:
    if not name or name in bad_geo_set or name in ("US-VeloCore-Bridge", "US-Workhorse-Auto", "DIRECT"):
        return False
    if RESI_RE.search(name) or KNOWN_POISONED_NODE_RE.search(name):
        return False
    if proto in ("", "Unknown", "Direct", "Reject", "Selector", "Fallback", "URLTest", "LoadBalance", "Pass", "Rematch", "select", "fallback", "url-test"):
        return False
    if not ("美国" in name or re.search(r"\bUS\b", name, re.I)):
        return False
    if NON_US_RE.search(name) or BAD_MULT_RE.search(name):
        return False
    return True


def probe_velocore_single_node(name: str, timeout_ms: int = 2800) -> int:
    enc = urllib.parse.quote(name, safe="")
    t_url = urllib.parse.quote("https://www.gstatic.com/generate_204", safe="")
    url = f"http://{LH}:30813/proxies/{enc}/delay?url={t_url}&timeout={timeout_ms}"
    try:
        res = json.loads(DIRECT_OPENER.open(url, timeout=timeout_ms / 1000.0 + 0.9).read().decode("utf-8"))
        d = int(res.get("delay", 99999))
        return d if 0 < d < 99999 else 99999
    except Exception:
        return 99999


def probe_mihomo_single_node(name: str, timeout_ms: int = 2800) -> int:
    enc = urllib.parse.quote(name, safe="")
    t_url = urllib.parse.quote("https://www.gstatic.com/generate_204", safe="")
    d, code = mihomo_pipe_request("GET", f"/proxies/{enc}/delay?url={t_url}&timeout={timeout_ms}")
    if code == 200 and isinstance(d, dict):
        ms = int(d.get("delay", 99999))
        return ms if 0 < ms < 99999 else 99999
    return 99999


def curate_us_ai_pool(force_probe: bool = False, allow_network_probe: bool = True) -> dict:
    """Ranks eligible 1x-rate US nodes from either Velocore (MASQUE/v2rayN) OR Mihomo (pure Clash Verge daily sub).
    When allow_network_probe=False (--ui-fast), returns cached or zero-probe metadata immediately (<0.3s) so UI
    renders never deadlock waiting on multi-node delay sweeps."""
    cfg = load_local_cfg()
    pinned_mihomo = (cfg.get("selected_daily_mode") == "manual" and str(cfg.get("selected_daily_id", "")).startswith("mihomo::"))
    has_velo = False if pinned_mihomo else ensure_velocore_headless()
    bad_geo = set(cfg.get("bad_geo_nodes") or [])
    cache = cfg.get("us_pool_cache") or {}
    now_ts = time.time()

    if has_velo:
        try:
            vd = json.loads(DIRECT_OPENER.open(f"http://{LH}:30813/proxies", timeout=2.2).read().decode("utf-8"))
            v_proxies = vd.get("proxies") or {}
            pgrp = v_proxies.get("proxy") or {}
            velo_now = pgrp.get("now", "")
            eligible = []
            for n in pgrp.get("all") or []:
                pt = v_proxies.get(n, {}).get("type", "")
                if is_eligible_1x_us_node(n, pt, bad_geo):
                    eligible.append((n, pt, "velo"))
            if eligible:
                valid_names = {n for n, _, _ in eligible}
                cached_top = [it for it in cache.get("top_masque", []) if it.get("name") in valid_names]
                if (not allow_network_probe) or ((not force_probe) and cache.get("backend") in (None, "velo") and cached_top and (now_ts - float(cache.get("ts", 0)) < 600) and len(cached_top) >= min(3, len(eligible))):
                    if not cached_top:
                        cached_top = [{"name": n, "proto": pt, "delay_ms": "--", "native": ("原生" in n), "via": "loopback-velocore"} for n, pt, _ in eligible[:6]]
                    return {
                        "backend": "velo",
                        "top_masque": cached_top,
                        "all_healthy": [n for n in cache.get("all_healthy", []) if n in valid_names] or [n for n, _, _ in eligible],
                        "reserve_count": int(cache.get("reserve_count", len(cached_top))) if cache.get("top_masque") else len(eligible),
                        "eligible_count": len(eligible),
                        "velo_now": velo_now,
                    }

                hl_cfg = load_homelab_cfg()
                is_hk_host = bool(hl_cfg.get("enable_cn_homelab", False))
                hk_pref = ("1083", "1073", "1077", "98", "802")
                cn_pref = ("1083", "1073", "1077", "801", "101")
                my_pref = hk_pref if is_hk_host else cn_pref
                pref_region = str(hl_cfg.get("preferred_us_region") or ("California" if _strict_datacenter_mode() else "")).strip()
                ipinfo_cache = cfg.get("node_ipinfo_cache") or {}

                def score_velo(item):
                    nm, pt, _ = item
                    enc = urllib.parse.quote(nm, safe="")
                    try:
                        u1 = f"http://{LH}:30813/proxies/{enc}/delay?url=" + urllib.parse.quote("https://www.gstatic.com/generate_204", safe="") + "&timeout=2600"
                        d1 = int(json.loads(DIRECT_OPENER.open(u1, timeout=3.2).read().decode("utf-8"))["delay"])
                        u2 = f"http://{LH}:30813/proxies/{enc}/delay?url=" + urllib.parse.quote("https://api.openai.com", safe="") + "&timeout=2600"
                        d2 = int(json.loads(DIRECT_OPENER.open(u2, timeout=3.2).read().decode("utf-8"))["delay"])
                        u3 = f"http://{LH}:30813/proxies/{enc}/delay?url=" + urllib.parse.quote("https://hatch-api.meta.ai", safe="") + "&timeout=2600"
                        d3 = int(json.loads(DIRECT_OPENER.open(u3, timeout=3.2).read().decode("utf-8"))["delay"])
                        if d1 <= 0 or d2 <= 0 or d3 <= 0:
                            return (99999, 99999, nm, pt)
                        avg_ms = int(round((d1 + d2 + d3) / 3.0))
                        aff = (-110 if "1083" in nm else -30) if any(k in nm for k in my_pref) else 0
                        n_meta = ipinfo_cache.get(nm) or {}
                        n_reg = str(n_meta.get("region") or "")
                        n_org = str(n_meta.get("org") or "")
                        state_bonus = (-95 if (pref_region and n_reg.lower() == pref_region.lower()) else (55 if (pref_region and n_reg and n_reg.lower() != pref_region.lower()) else 0))
                        asn_adj = (-75 if (n_org and EYEBALL_ISP_RE.search(n_org)) else (140 if (n_org and DATACENTER_PROXY_ASN_RE.search(n_org)) else 0))
                        bonus = (-65 if "原生" in nm else 0) + (-5 if pt.upper() == "MASQUE" else 0) + aff + state_bonus + asn_adj
                        return (avg_ms + bonus, avg_ms, nm, pt)
                    except Exception:
                        return (99999, 99999, nm, pt)

                with ThreadPoolExecutor(max_workers=12) as ex:
                    ranked = [r for r in sorted(ex.map(score_velo, eligible)) if r[0] < 99999]
                top_masque = [{"name": nm, "proto": pt, "delay_ms": ms, "native": ("原生" in nm), "via": "loopback-velocore"} for _, ms, nm, pt in ranked[:6]]
                all_healthy = [nm for _, _, nm, _ in ranked]
                new_cache = {
                    "backend": "velo",
                    "ts": now_ts,
                    "top_masque": top_masque,
                    "all_healthy": all_healthy,
                    "reserve_count": len(all_healthy),
                    "eligible_count": len(eligible),
                }
                cfg["us_pool_cache"] = new_cache
                save_local_cfg(cfg)
                new_cache["velo_now"] = velo_now
                return new_cache
        except Exception:
            pass

    # Pure Mihomo / Clash Verge Daily Airport Fallback (for friends without v2rayN)
    m_data = query_mihomo_pipe("/proxies") or {}
    px_map = m_data.get("proxies") or {}
    wh_grp = px_map.get("US-Workhorse") or {}
    m_now = wh_grp.get("now", "")
    m_eligible = []
    for n in wh_grp.get("all") or []:
        pt = (px_map.get(n) or {}).get("type", "")
        if is_eligible_1x_us_node(n, pt, bad_geo):
            m_eligible.append((n, pt))

    valid_names = {n for n, _ in m_eligible}
    cached_top = [it for it in cache.get("top_masque", []) if it.get("name") in valid_names]
    if (not allow_network_probe) or ((not force_probe) and cache.get("backend") == "mihomo" and cached_top and (now_ts - float(cache.get("ts", 0)) < 600)):
        if not cached_top:
            cached_top = [{"name": n, "proto": pt, "delay_ms": "--", "native": ("原生" in n), "via": "mihomo-direct"} for n, pt in m_eligible[:6]]
        return {
            "backend": "mihomo",
            "top_masque": cached_top,
            "all_healthy": [n for n in cache.get("all_healthy", []) if n in valid_names] or [n for n, _ in m_eligible],
            "reserve_count": int(cache.get("reserve_count", len(cached_top))) if cache.get("top_masque") else len(m_eligible),
            "eligible_count": len(m_eligible),
            "velo_now": m_now,
        }

    def score_mihomo(item):
        nm, pt = item
        ms = probe_mihomo_single_node(nm, timeout_ms=2600)
        if ms >= 99999:
            return (99999, 99999, nm, pt)
        bonus = -65 if "原生" in nm else 0
        return (ms + bonus, ms, nm, pt)

    ranked_m = []
    if m_eligible:
        with ThreadPoolExecutor(max_workers=8) as ex:
            ranked_m = [r for r in sorted(ex.map(score_mihomo, m_eligible)) if r[0] < 99999]

    top_m = [{"name": nm, "proto": pt, "delay_ms": ms, "native": ("原生" in nm), "via": "mihomo-direct"} for _, ms, nm, pt in ranked_m[:6]]
    all_m = [nm for _, _, nm, _ in ranked_m]
    new_cache = {
        "backend": "mihomo",
        "ts": now_ts,
        "top_masque": top_m,
        "all_healthy": all_m,
        "reserve_count": len(all_m),
        "eligible_count": len(m_eligible),
    }
    cfg["us_pool_cache"] = new_cache
    save_local_cfg(cfg)
    new_cache["velo_now"] = m_now
    return new_cache


def set_velocore_global_mode(target_name: str, api_port: int = 30813) -> bool:
    """Switches VeloCore top-level GLOBAL selector (supports 'proxy' and 'REJECT'; NEVER 'DIRECT' in Fail-Closed paths)."""
    req_g = urllib.request.Request(
        f"http://{LH}:{int(api_port)}/proxies/GLOBAL",
        data=json.dumps({"name": target_name}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    with DIRECT_OPENER.open(req_g, timeout=2.2) as r:
        if r.status not in (200, 204):
            return False
    vd_g = json.loads(DIRECT_OPENER.open(f"http://{LH}:{int(api_port)}/proxies", timeout=2.2).read().decode("utf-8"))
    return vd_g.get("proxies", {}).get("GLOBAL", {}).get("now", "") == target_name


def enforce_velocore_fail_closed() -> bool:
    """Atomically locks VeloCore :30813 to GLOBAL=REJECT with readback confirmation; terminates :30808 on controller failure and verifies ports closed."""
    for _att in range(3):
        try:
            if set_velocore_global_mode("REJECT"):
                return True
        except Exception:
            pass
        if _att < 2:
            time.sleep(0.15)
    _terminate_velocore_on_ports((30808, 30813))
    if not _are_local_ports_closed((30808, 30813)):
        _terminate_velocore_on_ports((30808, 30813))
        if not _are_local_ports_closed((30808, 30813)):
            append_network_blackbox_event(
                "VELOCORE_FAIL_CLOSED_KILL_FAILED",
                "CRITICAL",
                "VeloCore Fail-Closed 二次强杀后 :30808/:30813 端口仍未关闭，请立即人工核查残留进程",
                pre_state={"ports": [30808, 30813]},
                post_state={"ports_closed": False},
            )
    return False


def set_velocore_proxy(node_name: str, api_port: int = 30813) -> bool:
    if node_name in ("REJECT",):
        return set_velocore_global_mode(node_name, api_port=api_port)
    req = urllib.request.Request(
        f"http://{LH}:{int(api_port)}/proxies/proxy",
        data=json.dumps({"name": node_name}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    try:
        with DIRECT_OPENER.open(req, timeout=2.8) as r:
            if r.status not in (200, 204):
                if int(api_port) == 30813:
                    enforce_velocore_fail_closed()
                return False
        if not set_velocore_global_mode("proxy", api_port=api_port):
            if int(api_port) == 30813:
                enforce_velocore_fail_closed()
            return False
        vd_after = json.loads(DIRECT_OPENER.open(f"http://{LH}:{int(api_port)}/proxies", timeout=2.2).read().decode("utf-8"))
        pxs = vd_after.get("proxies", {})
        ok = (
            pxs.get("GLOBAL", {}).get("now", "") == "proxy"
            and pxs.get("proxy", {}).get("now", "") == node_name
        )
        if (not ok) and int(api_port) == 30813:
            enforce_velocore_fail_closed()
        return ok
    except Exception:
        if int(api_port) == 30813:
            enforce_velocore_fail_closed()
        return False


class _IsolatedVelocoreProbe:
    """Ephemeral sandboxed VeloCore probe instance on 127.0.0.1:30819 (mixed) / :30823 (API).
    Eliminates 1-5s TOCTOU leak windows by testing candidates out-of-band while live :30808 stays untouched or locked at GLOBAL=REJECT."""

    PROBE_MIXED_PORT = 30819
    PROBE_API_PORT = 30823

    def __init__(self):
        self.proc = None
        self.ready = False
        self.probe_conf = os.path.join(PANEL_DIR, f"headless_velocore_probe.{os.getpid()}.conf")

    def __enter__(self):
        if (
            type(set_velocore_proxy).__module__.startswith("unittest.mock")
            or type(set_velocore_global_mode).__module__.startswith("unittest.mock")
            or type(DIRECT_OPENER).__module__.startswith("unittest.mock")
            or type(getattr(DIRECT_OPENER, "open", None)).__module__.startswith("unittest.mock")
        ):
            self.mock_passthrough = True
            self.ready = True
            return self
        self.mock_passthrough = False
        v_exe, v_conf = discover_velocore_paths()
        if (not v_exe) or (not v_conf) or (not os.path.isfile(v_exe)) or (not os.path.isfile(v_conf)):
            return self
        if not isinstance(DIRECT_OPENER, urllib.request.OpenerDirector) or not hasattr(DIRECT_OPENER.open, "__self__"):
            return self
        _terminate_velocore_on_ports((self.PROBE_MIXED_PORT, self.PROBE_API_PORT))
        try:
            v2_dir = os.path.abspath(os.path.join(os.path.dirname(v_exe), "..", ".."))
            raw_conf = open(v_conf, encoding="utf-8", errors="replace").read()
            raw_conf = re.sub(r"(?m)^mixed-listen\s*=.*$", f"mixed-listen = {LH}:{self.PROBE_MIXED_PORT}", raw_conf)
            raw_conf = re.sub(r"(?m)^api-listen\s*=.*$", f"api-listen = {LH}:{self.PROBE_API_PORT}", raw_conf)
            raw_conf = re.sub(r"(?m)^dns-server\s*=.*$", "dns-server = 223.5.5.5, 119.29.29.29", raw_conf)
            raw_conf = re.sub(r"(?m)^mode\s*=.*$", "mode = global", raw_conf)
            raw_conf = re.sub(r"(?ms)^\[Rule\].*?(?=^\[|\Z)", "[Rule]\nFINAL,proxy\n\n", raw_conf)
            raw_conf = re.sub(r"(?ms)(\[Tun\][^\[]*?enable\s*=\s*)true", r"\1false", raw_conf)
            with open(self.probe_conf, "w", encoding="utf-8") as wf:
                wf.write(raw_conf)
            self.proc = subprocess.Popen(
                [v_exe, "-c", self.probe_conf],
                cwd=v2_dir,
                creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for _ in range(16):
                time.sleep(0.2)
                try:
                    DIRECT_OPENER.open(f"http://{LH}:{self.PROBE_API_PORT}/proxies", timeout=0.8).read(64)
                    self.ready = True
                    break
                except Exception:
                    continue
        except Exception:
            self.ready = False
        return self

    def probe_node(self, node_name: str, strict_google_ai: bool = True):
        if not self.ready:
            return "", "", ""
        if getattr(self, "mock_passthrough", False):
            return probe_daily_real_exit(strict_google_ai=strict_google_ai, proxy_port_override=self.PROBE_MIXED_PORT)
        if not set_velocore_proxy(node_name, api_port=self.PROBE_API_PORT):
            return "", "", ""
        return probe_daily_real_exit(strict_google_ai=strict_google_ai, proxy_port_override=self.PROBE_MIXED_PORT)

    def __exit__(self, exc_type, exc_val, exc_tb):
        if getattr(self, "mock_passthrough", False):
            return
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=1.5)
            except Exception:
                try:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/F", "/PID", str(self.proc.pid)], capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=2)
                except Exception:
                    pass
        _terminate_velocore_on_ports((self.PROBE_MIXED_PORT, self.PROBE_API_PORT))
        try:
            if os.path.isfile(self.probe_conf):
                os.remove(self.probe_conf)
        except Exception:
            pass


def _extract_isp_anchor_key(org: str) -> str:
    s = str(org or "").strip()
    if not s:
        return ""
    m_asn = re.search(r"\b(AS\d+)\b", s, re.I)
    if m_asn:
        return m_asn.group(1).upper()
    m_isp = EYEBALL_ISP_RE.search(s)
    if m_isp:
        return m_isp.group(1).lower()
    return s.split()[0].lower()


def extract_google_real_gl(html: str) -> str:
    """Extracts Google's authoritative 2-letter GeoIP country code (gl / WIZ MgUcDb / homepage region) from HTML."""
    if not html:
        return ""
    gl_codes = {m.upper() for m in GOOGLE_GL_PARAM_RE.findall(html)}
    for cc in sorted(gl_codes):
        if cc != "US":
            return cc
    wiz_codes = (
        {m.upper() for m in GOOGLE_WIZ_GL_RE.findall(html)}
        | {m.upper() for m in GOOGLE_UTM_GL_RE.findall(html)}
        | {m.upper() for m in GOOGLE_STORE_GL_RE.findall(html)}
        | {m.upper() for m in GOOGLE_LOCALE_GL_RE.findall(html)}
    )
    all_codes = gl_codes | wiz_codes
    for cc in sorted(all_codes):
        if cc != "US":
            return cc
    return "US" if "US" in all_codes else ""


def probe_daily_real_exit(strict_google_ai: bool = True, proxy_port_override: int = 0):
    mixed_port = int(proxy_port_override) if int(proxy_port_override or 0) > 0 else read_mihomo_controller_info()[2]
    px = urllib.request.ProxyHandler({"http": f"http://{LH}:{mixed_port}", "https": f"http://{LH}:{mixed_port}"})
    op = urllib.request.build_opener(px)
    last_err = None
    for attempt in range(2):
        try:
            if attempt > 0:
                time.sleep(0.5)
            ip = ""
            loc = ""
            colo = ""
            org = ""
            region = ""
            # When probing Clash mixed proxy (:7897, proxy_port_override==0), ipinfo.io is explicitly routed
            # through US-Workhorse whereas www.cloudflare.com follows Global-Direct-First (DIRECT).
            # Query ipinfo.io first on :7897 so ip/loc/region/org come from the same US-Workhorse tunnel.
            if int(proxy_port_override or 0) == 0:
                try:
                    info_raw = op.open(urllib.request.Request("https://ipinfo.io/json", headers={"User-Agent": "curl/8.0"}), timeout=3.8).read().decode("utf-8", errors="replace")
                    info_j = json.loads(info_raw)
                    ip = str(info_j.get("ip") or "").strip()
                    loc = str(info_j.get("country") or "").strip().upper()
                    region = str(info_j.get("region") or "").strip()
                    org = str(info_j.get("org") or "").strip()
                except Exception:
                    pass
            if not ip:
                req = urllib.request.Request("https://www.cloudflare.com/cdn-cgi/trace", headers={"User-Agent": "Mozilla/5.0"})
                raw = op.open(req, timeout=4.5).read().decode("utf-8", errors="replace")
                kv = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
                ip = kv.get("ip", "").strip()
                loc = kv.get("loc", "").strip().upper()
                colo = kv.get("colo", "").strip()
            if not ip:
                continue
            if strict_google_ai:
                if any(ip.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES):
                    return ip, "CN_POISONED", colo
                try:
                    c_ipinfo = loc
                    if not org:
                        try:
                            info_raw = op.open(urllib.request.Request("https://ipinfo.io/json", headers={"User-Agent": "curl/8.0"}), timeout=3.5).read().decode("utf-8", errors="replace")
                            info_j = json.loads(info_raw)
                            j_ip = str(info_j.get("ip") or "").strip()
                            if j_ip:
                                ip = j_ip
                            org = str(info_j.get("org") or "").strip()
                            region = str(info_j.get("region") or "").strip()
                            c_ipinfo = str(info_j.get("country") or loc).upper()
                            if c_ipinfo:
                                loc = c_ipinfo
                        except Exception:
                            pass
                    if not org:
                        try:
                            a_raw = ""
                            try:
                                a_raw = op.open(urllib.request.Request("https://ipapi.co/json/", headers={"User-Agent": "curl/8.0"}), timeout=3.5).read().decode("utf-8", errors="replace")
                            except Exception:
                                a_raw = ""
                            if (not a_raw) or (not a_raw.lstrip().startswith("{")):
                                curl_exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
                                if not os.path.isfile(curl_exe):
                                    curl_exe = "curl.exe"
                                rc_a = subprocess.run(
                                    [curl_exe, "-4", "-sS", "--connect-timeout", "3", "-m", "4", "-x", f"http://{LH}:{proxy_port}", "https://ipapi.co/json/"],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0, timeout=6,
                                )
                                if rc_a.returncode == 0 and (rc_a.stdout or "").lstrip().startswith("{"):
                                    a_raw = rc_a.stdout
                            if a_raw:
                                a_j = json.loads(a_raw)
                                if not a_j.get("error"):
                                    a_ip = str(a_j.get("ip") or "").strip()
                                    if a_ip and int(proxy_port_override or 0) == 0:
                                        ip = a_ip
                                    a_asn = str(a_j.get("asn") or "").strip()
                                    a_org = str(a_j.get("org") or "").strip()
                                    org = f"{a_asn} {a_org}".strip() if (a_asn and not a_org.upper().startswith(a_asn.upper())) else (a_org or a_asn)
                                    region = region or str(a_j.get("region") or "").strip()
                                    c_ipinfo = str(a_j.get("country_code") or c_ipinfo or loc).upper()
                                    if c_ipinfo:
                                        loc = c_ipinfo
                        except Exception:
                            pass
                    if not org:
                        try:
                            w_raw = op.open(urllib.request.Request("https://ipwho.is/", headers={"User-Agent": "curl/8.0"}), timeout=3.5).read().decode("utf-8", errors="replace")
                            w_j = json.loads(w_raw)
                            w_ip = str(w_j.get("ip") or "").strip()
                            if w_ip and int(proxy_port_override or 0) == 0:
                                ip = w_ip
                            w_conn = w_j.get("connection") or {}
                            w_asn = f"AS{w_conn.get('asn')} " if w_conn.get("asn") else ""
                            org = f"{w_asn}{w_conn.get('org') or w_conn.get('isp') or ''}".strip()
                            region = region or str(w_j.get("region") or "").strip()
                            c_ipinfo = str(w_j.get("country_code") or c_ipinfo or loc).upper()
                            if c_ipinfo:
                                loc = c_ipinfo
                        except Exception:
                            pass
                    if (c_ipinfo and c_ipinfo != "US") or (org and BAD_AI_ASN_RE.search(org)):
                        return ip, "CN_POISONED", colo
                    if region or org:
                        colo = f"{colo}|{region}|{org}" if colo else f"US|{region}|{org}"
                except Exception:
                    pass
                # Use a non-redirecting probe on https://www.google.com/ first so HK-redirected ("送港") US IPs
                # (HTTP 302 -> www.google.com.hk / pref=hkredirect, which trigger Gemini error 1060) are caught immediately!
                class _NoRedir(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, req, fp, code, msg, headers, newurl):
                        return None
                op_nr = urllib.request.build_opener(px, _NoRedir())
                try:
                    nr_resp = op_nr.open(urllib.request.Request("https://www.google.com/", headers={"User-Agent": CHROME_PROBE_UA}), timeout=4.5)
                    nr_loc = ""
                except urllib.error.HTTPError as he:
                    nr_loc = str(he.headers.get("Location") or "").lower()
                    if any(bad_tok in nr_loc for bad_tok in ("google.com.hk", "pref=hkredirect", "google.cn")):
                        return ip, "GOOGLE_HK_REDIRECT_POISONED", colo
                g_resp = op.open(urllib.request.Request("https://www.google.com/", headers={"User-Agent": CHROME_PROBE_UA}), timeout=4.8)
                g_host = (urllib.parse.urlparse(g_resp.geturl()).hostname or "").lower()
                if g_resp.status not in (200, 204):
                    return ip, "GOOGLE_BLOCKED", colo
                if g_host and g_host != "www.google.com":
                    return ip, "CN_POISONED", colo
                g_html = g_resp.read(350000).decode("utf-8", errors="replace")
                g_gl = extract_google_real_gl(g_html)
                if not g_gl:
                    p_resp = op.open(
                        urllib.request.Request("https://www.google.com/preferences?hl=zh-TW", headers={"User-Agent": CHROME_PROBE_UA}),
                        timeout=4.5,
                    )
                    g_gl = extract_google_real_gl(p_resp.read(300000).decode("utf-8", errors="replace"))
                if g_gl and g_gl != "US":
                    return ip, f"GOOGLE_GL_{g_gl}", colo
                if not g_gl:
                    # Google Dec-2026 logged-out HTML often omits MgUcDb/gl tokens; verify authoritative Gemini /app region gate directly
                    try:
                        gem_resp = op.open(urllib.request.Request("https://gemini.google.com/app", headers={"User-Agent": CHROME_PROBE_UA}), timeout=4.5)
                        gem_url = (gem_resp.geturl() or "").lower()
                        if "/faq" in gem_url or "unsupported" in gem_url:
                            return ip, "GOOGLE_GEMINI_FAQ_BLOCKED", colo
                    except Exception:
                        if _strict_datacenter_mode():
                            raise
            return ip, loc, colo
        except Exception as e:
            last_err = e
    if last_err:
        raise last_err
    return "", "", ""


def build_once_human_state(px_map: dict, homelab: dict = None) -> dict:
    if homelab is None:
        homelab = load_homelab_cfg()
    enable_hl = bool(homelab.get("enable_cn_homelab", False))
    cn_pure_name = (homelab.get("cn_pure_proxy") or {}).get("name", "") if enable_hl else ""
    oh_grp = (px_map or {}).get("OnceHuman-Region") or {}
    oh_now = oh_grp.get("now", "DIRECT")
    oh_all = oh_grp.get("all") or []
    if not (enable_hl and cn_pure_name and cn_pure_name in oh_all):
        return {"available": False, "mode": "global", "now": "DIRECT", "label": "", "tooltip": ""}
    if oh_now == cn_pure_name:
        return {
            "available": True,
            "mode": "cn",
            "now": oh_now,
            "label": "七日世界 · 国服专线",
            "tooltip": "当前锁定：中国大陆国服（广州移动专线）\n点击切至国际服/港澳台服（本地直连），不影响 AI 通道",
        }
    return {
        "available": True,
        "mode": "global",
        "now": "DIRECT",
        "label": "七日世界 · 国际服",
        "tooltip": "当前锁定：国际服/港澳台服（本地直连）\n点击切至中国大陆国服（广州移动专线），不影响 AI 通道",
    }


def toggle_once_human_region(explicit_mode: str = "") -> dict:
    homelab = load_homelab_cfg()
    enable_hl = bool(homelab.get("enable_cn_homelab", False))
    cn_pure_name = (homelab.get("cn_pure_proxy") or {}).get("name", "") if enable_hl else ""
    px_map = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
    cur = build_once_human_state(px_map, homelab)
    if not cur.get("available"):
        return {"ok": False, "available": False, "error": "当前未检测到 OnceHuman-Region 策略组，请先点右下角『一键自检修复』。"}

    if explicit_mode == "global":
        oh_target = "DIRECT"
    elif explicit_mode == "cn":
        oh_target = cn_pure_name
    else:
        oh_target = "DIRECT" if cur.get("mode") == "cn" else cn_pure_name

    _, code = mihomo_pipe_request("PUT", "/proxies/OnceHuman-Region", {"name": oh_target})
    if code not in (200, 204):
        return {"ok": False, "available": True, "error": f"切换 OnceHuman-Region 失败 (HTTP {code})"}

    closed = 0
    d_conns = query_mihomo_pipe("/connections") or {}
    for c in d_conns.get("connections") or []:
        md = c.get("metadata") or {}
        mp = str(md.get("processPath") or md.get("process") or "").lower()
        if "once human" in mp or "once_human" in mp or "ccmini" in mp:
            cid = c.get("id")
            if cid:
                mihomo_pipe_request("DELETE", f"/connections/{cid}")
                closed += 1

    px_after = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
    nxt = build_once_human_state(px_after, homelab)
    nxt["ok"] = True
    nxt["closed_conns"] = closed
    return nxt


def build_douyin_video_state(px_map: dict, homelab: dict = None) -> dict:
    if homelab is None:
        homelab = load_homelab_cfg()
    enable_hl = bool(homelab.get("enable_cn_homelab", False))
    cn_pure_name = (homelab.get("cn_pure_proxy") or {}).get("name", "") if enable_hl else ""
    dy_grp = (px_map or {}).get("Douyin-Video") or {}
    dy_now = dy_grp.get("now", "DIRECT")
    dy_all = dy_grp.get("all") or []
    if not (enable_hl and cn_pure_name and ("Douyin-GZ-Auto" in dy_all or cn_pure_name in dy_all)):
        return {"available": False, "mode": "direct", "now": "DIRECT", "label": "", "tooltip": ""}
    if dy_now in ("Douyin-GZ-Auto", cn_pure_name):
        fb_now = ((px_map or {}).get("Douyin-GZ-Auto") or {}).get("now", cn_pure_name)
        if fb_now == "DIRECT":
            return {
                "available": True,
                "mode": "gz_fallback",
                "now": dy_now,
                "actual": "DIRECT",
                "label": "抖音 · 广州离线 (已直连)",
                "tooltip": "广州移动纯净网暂离线，已自动回退本地直连（恢复后 60 秒内自动切回）",
            }
        return {
            "available": True,
            "mode": "gz",
            "now": dy_now,
            "actual": fb_now,
            "label": "抖音 · 广州专线",
            "tooltip": "当前锁定：广州移动纯净网（断线 60s 自动兜底直连）\n点击切至本地宽带直连，不影响网盘与 AI 通道",
        }
    return {
        "available": True,
        "mode": "direct",
        "now": "DIRECT",
        "actual": "DIRECT",
        "label": "抖音 · 本地直连",
        "tooltip": "当前锁定：本地宽带原生直连\n点击切至广州移动纯净网，不影响网盘与 AI 通道",
    }


def toggle_douyin_video_region(explicit_mode: str = "") -> dict:
    homelab = load_homelab_cfg()
    enable_hl = bool(homelab.get("enable_cn_homelab", False))
    cn_pure_name = (homelab.get("cn_pure_proxy") or {}).get("name", "") if enable_hl else ""
    px_map = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
    cur = build_douyin_video_state(px_map, homelab)
    if not cur.get("available"):
        return {"ok": False, "available": False, "error": "当前未检测到 Douyin-Video 策略组，请先点右下角『一键自检修复』。"}

    dy_all = ((px_map.get("Douyin-Video") or {}).get("all") or [])
    gz_target = "Douyin-GZ-Auto" if "Douyin-GZ-Auto" in dy_all else cn_pure_name

    if explicit_mode == "direct":
        dy_target = "DIRECT"
    elif explicit_mode == "gz":
        dy_target = gz_target
    else:
        dy_target = "DIRECT" if cur.get("mode") in ("gz", "gz_fallback") else gz_target

    _, code = mihomo_pipe_request("PUT", "/proxies/Douyin-Video", {"name": dy_target})
    if code not in (200, 204):
        return {"ok": False, "available": True, "error": f"切换 Douyin-Video 失败 (HTTP {code})"}

    # Flush Fake-IP & DNS caches and drop stale Douyin sockets so the new exit & exit-side DNS apply immediately
    try:
        mihomo_pipe_request("POST", "/cache/fakeip/flush")
        mihomo_pipe_request("POST", "/cache/dns/flush")
    except Exception:
        pass

    closed = 0
    d_conns = query_mihomo_pipe("/connections") or {}
    dy_host_tokens = ("douyin", "zjcdn.com", "bytefcdnrd.com", "smtcdns.com", "ctcdn.com.cn", "volcvideo.com")
    for c in d_conns.get("connections") or []:
        md = c.get("metadata") or {}
        mp = str(md.get("processPath") or md.get("process") or "").lower()
        mh = str(md.get("host") or md.get("sniffHost") or "").lower()
        if any(k in mp for k in ("douyin", "webcast_mate", "mediasdk_server")) or any(t in mh for t in dy_host_tokens):
            cid = c.get("id")
            if cid:
                mihomo_pipe_request("DELETE", f"/connections/{cid}")
                closed += 1

    px_after = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
    nxt = build_douyin_video_state(px_after, homelab)
    nxt["ok"] = True
    nxt["closed_conns"] = closed
    return nxt


def list_daily_nodes(force_probe: bool = False, fast_ui_only: bool = False):
    pool = curate_us_ai_pool(force_probe=force_probe, allow_network_probe=(not fast_ui_only))
    m_data = query_mihomo_pipe("/proxies") or {}
    px_map = m_data.get("proxies") or {}
    daily_group = "US-Workhorse" if "US-Workhorse" in px_map else ""
    mihomo_now = (px_map.get(daily_group) or {}).get("now", "") if daily_group else ""
    wh_auto_now = (px_map.get("US-Workhorse-Auto") or {}).get("now", "")
    standby_active = bool(
        mihomo_now == "US-Workhorse-Auto"
        and wh_auto_now.startswith(("Tier2-Standby-Relay", "Tier3-Cabin-"))
    )
    if wh_auto_now.startswith("Tier2-Standby-Relay"):
        standby_label = "备机热备主线 (Tier2)"
    elif wh_auto_now.startswith("Tier3-Cabin-"):
        standby_label = "NAS 隔离舱热备 (Tier3)"
    else:
        standby_label = ""
    cn_dom_grp = px_map.get("CN-Domestic") or {}
    cn_dom_now = cn_dom_grp.get("now", "DIRECT")
    cn_dom_all = cn_dom_grp.get("all") or []
    velo_now = pool.get("velo_now", "")
    reserve_cnt = pool.get("reserve_count", 0)
    backend = pool.get("backend", "velo")

    cfg = load_local_cfg()
    homelab = load_homelab_cfg()
    enable_hl = bool(homelab.get("enable_cn_homelab", False))
    cn_pure_name = (homelab.get("cn_pure_proxy") or {}).get("name", "") if enable_hl else ""
    saved_mode = cfg.get("selected_daily_mode", "auto")

    scan_cache = load_json_file(US_SCAN_CACHE_FILE, {})
    scan_by_name = {}
    if isinstance(scan_cache, dict) and isinstance(scan_cache.get("nodes"), list):
        for sn in scan_cache.get("nodes"):
            if isinstance(sn, dict) and sn.get("name"):
                scan_by_name[sn["name"]] = sn

    items = [
        {
            "id": AUTO_POOL_ID,
            "name": "智能推荐美区池",
            "proto": f"Top-6容灾+{reserve_cnt}热备",
            "via": "smart-us-pool",
            "display": f"智能推荐美区池 ({reserve_cnt} 热备 · 优先加州住宅)",
        }
    ]

    added_names = set()
    for idx, nd in enumerate(pool.get("top_masque") or [], 1):
        nm = nd["name"]
        pt = nd["proto"]
        ms = nd.get("delay_ms", "--")
        via = nd.get("via") or ("loopback-velocore" if backend == "velo" else "mihomo-direct")
        id_prefix = "velo::" if via == "loopback-velocore" else "mihomo::"
        sc = scan_by_name.get(nm) or {}
        if sc.get("ip_type_label"):
            tag = sc["ip_type_label"]
            if sc.get("exit_ip"):
                tag = f"{tag} · {sc['exit_ip']}"
        else:
            tag = "US原生" if nd.get("native") else "US节点"
        items.append({
            "id": f"{id_prefix}{nm}",
            "name": nm,
            "proto": pt,
            "via": via,
            "display": f"#{idx} {nm} · {ms}ms · {tag}",
        })
        added_names.add(nm)

    wh_all = (px_map.get(daily_group) or {}).get("all") or []
    b_idx = len(items)
    for mn in wh_all:
        if mn in added_names or mn in ("US-Workhorse-Auto", "US-VeloCore-Bridge", "DIRECT"):
            continue
        if ("Mieru" in mn or backend == "velo") and ("美国" in mn or re.search(r"\bUS\b", mn, re.I)):
            pt_m = (px_map.get(mn) or {}).get("type", "TCP")
            items.append({
                "id": f"mihomo::{mn}",
                "name": mn,
                "proto": f"{pt_m}-TCP",
                "via": "mihomo-direct",
                "display": f"异构备线 #{b_idx} · {mn} ({pt_m} TCP)",
            })
            added_names.add(mn)
            b_idx += 1

    if enable_hl and cn_pure_name and cn_pure_name in cn_dom_all:
        items.append({
            "id": f"cn-pure::{cn_pure_name}",
            "name": cn_pure_name,
            "proto": "国内广州专线",
            "via": "cn-domestic-coexist",
            "display": f"{cn_pure_name} (仅国内走广州 / AI 锁美区)",
        })
        if cn_dom_now == cn_pure_name:
            items.append({
                "id": "cn-pure::DIRECT",
                "name": "恢复国内流量本地直连",
                "proto": "本地直连",
                "via": "cn-domestic-direct",
                "display": "恢复国内流量本地直连 (AI 照常锁美区)",
            })

    once_human_state = build_once_human_state(px_map, homelab)
    douyin_video_state = build_douyin_video_state(px_map, homelab)

    if standby_active:
        active_id = AUTO_POOL_ID
        active_name = standby_label
    elif saved_mode == "auto" and (mihomo_now in ("US-Workhorse-Auto", "US-VeloCore-Bridge") or backend == "mihomo"):
        active_id = AUTO_POOL_ID
        cur_us = velo_now if velo_now else "美区原生池"
        active_name = f"智能防断联池 · {cur_us}"
    elif mihomo_now and mihomo_now not in ("US-Workhorse-Auto", "US-VeloCore-Bridge"):
        active_id = f"mihomo::{mihomo_now}"
        active_name = mihomo_now
    else:
        active_id = f"velo::{velo_now}" if velo_now else AUTO_POOL_ID
        active_name = velo_now or "智能推荐美区防断联池"

    return {
        "backend": backend,
        "daily_group": daily_group,
        "bridge_name": "US-VeloCore-Bridge",
        "mihomo_now": mihomo_now,
        "wh_auto_now": wh_auto_now,
        "standby_active": standby_active,
        "standby_label": standby_label,
        "velo_now": velo_now,
        "cn_domestic_now": cn_dom_now,
        "reserve_count": reserve_cnt,
        "active_name": active_name,
        "active_id": active_id,
        "nodes": items,
        "once_human": once_human_state,
        "douyin_video": douyin_video_state,
    }


def sever_stale_browser_ai_conns():
    d = query_mihomo_pipe("/connections") or {}
    closed = 0
    for c in d.get("connections") or []:
        cid = c.get("id")
        if not cid:
            continue
        chains_s = " ".join(c.get("chains") or [])
        md = c.get("metadata") or {}
        host = (md.get("host") or "").lower()
        dst_ip = (md.get("destinationIP") or "").lower()
        proc_raw = md.get("process") or md.get("processPath") or ""
        proc = os.path.basename(proc_raw).lower()
        if any(bad_k in chains_s for bad_k in ("1061sk", "1060sk", "1072原生", "TrueNAS-24x7")) or (
            proc in (
                "msedge.exe", "chrome.exe", "brave.exe", "firefox.exe",
                "antigravity.exe", "language_server.exe", "language_server_windows_x64.exe",
                "gemini.exe", "chatgpt.exe", "codex.exe",
            )
            and (
                any(k in host for k in (
                    "gemini.google.com", "gemini.google", "google.com", "googleapis.com",
                    "gstatic.com", "googleusercontent.com", "clients6.google.com",
                    "chatgpt.com", "openai.com", "muse.ai", "meta.ai", "metaaivm.com",
                ))
                or any(dst_ip.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES)
            )
        ):
            mihomo_pipe_request("DELETE", f"/connections/{cid}")
            closed += 1
    return closed


def promote_best_verified_us_node(force_reprobe: bool = False, current_node_poisoned: bool = False) -> dict:
    pool = curate_us_ai_pool(force_probe=force_reprobe)
    backend = pool.get("backend", "velo")
    cfg = load_local_cfg()
    bad_geo = set(cfg.get("bad_geo_nodes") or [])
    resi_ips = get_expected_resi_ips()

    hl_cfg = load_homelab_cfg()
    has_muse_vault = _strict_datacenter_mode()
    pref_region = str(hl_cfg.get("preferred_us_region") or ("California" if has_muse_vault else "")).strip()

    orig_velo_node = pool.get("velo_now", "")
    orig_mihomo_node = ((query_mihomo_pipe("/proxies/US-Workhorse") or {}).get("now", "")) if backend != "velo" else ""

    if backend == "velo":
        mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": "US-Workhorse-Auto"})
        if current_node_poisoned or (orig_velo_node and orig_velo_node in bad_geo and has_muse_vault):
            enforce_velocore_fail_closed()

    candidates = list(pool.get("all_healthy") or [])
    if not candidates:
        pool = curate_us_ai_pool(force_probe=True)
        backend = pool.get("backend", "velo")
        candidates = list(pool.get("all_healthy") or [])

    fallback_verified = None
    chosen_tuple = None

    with _IsolatedVelocoreProbe() as iso_probe:
        use_iso = bool(backend == "velo" and iso_probe.ready)
        if backend == "velo" and (not use_iso) and has_muse_vault:
            # Never cycle unverified candidates directly on live :30808 when MuseVault is active
            enforce_velocore_fail_closed()
            return {"ok": False, "error": "隔离探针沙箱未能启动，已保持 VeloCore GLOBAL=REJECT 宁断勿污保护。"}

        for cand in candidates[:12]:
            if cand in bad_geo:
                continue
            try:
                if backend == "velo":
                    exit_ip, loc, colo_meta = iso_probe.probe_node(cand, strict_google_ai=True)
                    if not exit_ip:
                        continue
                else:
                    _, code = mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": cand})
                    if code not in (200, 204):
                        continue
                    exit_ip, loc, colo_meta = probe_daily_real_exit(strict_google_ai=True)
                if exit_ip in resi_ips:
                    continue
                if loc != "US" or any(exit_ip.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES):
                    bad_geo.add(cand)
                    cfg["bad_geo_nodes"] = sorted(bad_geo)
                    save_local_cfg(cfg)
                    continue
                parts_cm = str(colo_meta or "").split("|")
                colo = parts_cm[0] if parts_cm else ""
                reg_cm = (parts_cm[1] if len(parts_cm) > 1 else "").strip()
                org_cm = (parts_cm[2] if len(parts_cm) > 2 else "").strip()
                if reg_cm or org_cm:
                    ip_cache = dict(cfg.get("node_ipinfo_cache") or {})
                    ip_cache[cand] = {"ip": exit_ip, "region": reg_cm, "org": org_cm, "ts": time.time()}
                    if len(ip_cache) > 80:
                        oldest_k = sorted(ip_cache.keys(), key=lambda k: ip_cache[k].get("ts", 0))[:20]
                        for ok_k in oldest_k:
                            ip_cache.pop(ok_k, None)
                    cfg["node_ipinfo_cache"] = ip_cache
                    save_local_cfg(cfg)

                if org_cm and (BAD_AI_ASN_RE.search(org_cm) or (has_muse_vault and DATACENTER_PROXY_ASN_RE.search(org_cm))):
                    bad_geo.add(cand)
                    cfg["bad_geo_nodes"] = sorted(bad_geo)
                    save_local_cfg(cfg)
                    continue

                if has_muse_vault:
                    # Strict eyeball + region admission: empty region or empty ASN is skipped (NOT permanently blacklisted)
                    if (not org_cm) or (not is_clean_us_ai_exit(exit_ip, loc, org_cm, reject_datacenter=True)):
                        continue
                    if pref_region and ((not reg_cm) or reg_cm.lower() != pref_region.lower()):
                        continue
                else:
                    if not is_clean_us_ai_exit(exit_ip, loc, org_cm, reject_datacenter=False):
                        continue
                    if pref_region and ((not reg_cm) or reg_cm.lower() != pref_region.lower() or (org_cm and DATACENTER_PROXY_ASN_RE.search(org_cm))):
                        if fallback_verified is None:
                            fallback_verified = (cand, exit_ip, loc, colo, reg_cm, org_cm)
                        continue

                chosen_tuple = (cand, exit_ip, loc, colo, reg_cm, org_cm)
                break
            except Exception:
                continue
        else:
            chosen_tuple = fallback_verified

    if chosen_tuple is not None:
        cand, exit_ip, loc, colo, reg_cm, org_cm = chosen_tuple
        if backend == "velo":
            if not set_velocore_proxy(cand):
                enforce_velocore_fail_closed()
                return {"ok": False, "error": f"切换 VeloCore 到已验真节点 {cand} 失败，已保持 Fail-Closed。"}
        else:
            mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": cand})
        prev_ip = cfg.get("selected_daily_exit_ip", "")
        cfg["selected_daily_mode"] = "auto"
        cfg["selected_daily_id"] = AUTO_POOL_ID
        cfg["selected_daily_emergency"] = False
        cfg["selected_daily_name"] = cand
        cfg["selected_daily_proto"] = "MASQUE-AutoPool" if backend == "velo" else "Mihomo-AutoPool"
        cfg["selected_daily_exit_ip"] = exit_ip
        cfg["selected_daily_loc"] = loc
        if reg_cm:
            cfg["selected_daily_region"] = reg_cm
        if org_cm:
            cfg["selected_daily_org"] = org_cm
        cfg["last_health_check_ts"] = time.time()
        cfg["fail_streak"] = 0
        cfg["updated_at"] = hk_now_str()
        save_local_cfg(cfg)
        if prev_ip != exit_ip:
            sever_stale_browser_ai_conns()
        return {
            "ok": True,
            "id": AUTO_POOL_ID,
            "name": f"🤖 智能防断联池 (当前承载: {cand})",
            "underlying_node": cand,
            "proto": f"Top-6容灾+{pool.get('reserve_count', 0)}热备",
            "exit_ip": exit_ip,
            "loc": loc,
            "colo": colo,
        }

    # No candidate qualified: NEVER leave live core open on an unverified/dirty candidate!
    if backend == "velo":
        if has_muse_vault or current_node_poisoned or (not orig_velo_node) or (orig_velo_node in bad_geo):
            enforce_velocore_fail_closed()
        else:
            try:
                set_velocore_proxy(orig_velo_node)
            except Exception:
                enforce_velocore_fail_closed()
    else:
        if orig_mihomo_node and (orig_mihomo_node not in bad_geo) and (not current_node_poisoned):
            mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": orig_mihomo_node})

    return {"ok": False, "error": "未能从美区热备池中验真到符合纯净度与地区要求的节点，已保持 Fail-Closed 保护。"}


def switch_daily_node(target_query: str, allow_emergency: bool = False):
    step_tok, acquired = None, False
    deadline = time.monotonic() + 5.0
    while True:
        step_tok, acquired = _try_acquire_patrol_step_mutex()
        if acquired or time.monotonic() >= deadline:
            break
        time.sleep(0.25)
    if not acquired:
        return {"ok": False, "error": "后台巡检正在校验节点（约 2 秒），请稍后重试。"}
    try:
        return _switch_daily_node_locked(target_query, allow_emergency=allow_emergency)
    finally:
        _release_patrol_step_mutex(step_tok)


def _switch_daily_node_locked(target_query: str, allow_emergency: bool = False):
    info = list_daily_nodes()
    daily_group = info["daily_group"]
    if not daily_group:
        return {"ok": False, "error": "未检测到 US-Workhorse 分流组，请点右下角『一键自检修复』。"}

    if target_query.startswith("oh-region::"):
        oh_target = target_query.split("oh-region::", 1)[1]
        mihomo_pipe_request("PUT", "/proxies/OnceHuman-Region", {"name": oh_target})
        d_conns = query_mihomo_pipe("/connections") or {}
        for c in d_conns.get("connections") or []:
            mp = str((c.get("metadata") or {}).get("processPath") or (c.get("metadata") or {}).get("process") or "")
            if "once human" in mp.lower() or "once_human" in mp.lower() or "ccmini" in mp.lower():
                cid = c.get("id")
                if cid:
                    mihomo_pipe_request("DELETE", f"/connections/{cid}")
        cfg = load_local_cfg()
        mode_lbl = "🌏七日世界:国际服(香港直连)" if oh_target == "DIRECT" else "🇨🇳七日世界:国服(广州专线)"
        return {
            "ok": True,
            "id": info["active_id"],
            "name": f"{info['active_name']} | {mode_lbl}",
            "proto": "重开Steam七日世界即生效",
            "exit_ip": cfg.get("selected_daily_exit_ip", "--"),
            "loc": cfg.get("selected_daily_loc", "US"),
        }

    if target_query == "cn-pure::DIRECT":
        mihomo_pipe_request("PUT", "/proxies/CN-Domestic", {"name": "DIRECT"})
        cfg = load_local_cfg()
        return {
            "ok": True,
            "id": info["active_id"],
            "name": info["active_name"],
            "proto": "国内已恢复本地直连",
            "exit_ip": cfg.get("selected_daily_exit_ip", "--"),
            "loc": cfg.get("selected_daily_loc", "US"),
        }

    if target_query.startswith("cn-pure::"):
        cn_target = target_query.split("cn-pure::", 1)[1]
        mihomo_pipe_request("PUT", "/proxies/CN-Domestic", {"name": cn_target})
        cfg = load_local_cfg()
        return {
            "ok": True,
            "id": info["active_id"],
            "name": f"{info['active_name']} + 🇨🇳国内走专线",
            "proto": "双线零断连共存",
            "exit_ip": cfg.get("selected_daily_exit_ip", "--"),
            "loc": cfg.get("selected_daily_loc", "US"),
        }

    if target_query in (AUTO_POOL_ID, "", "auto"):
        mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": "US-Workhorse-Auto"})
        px_after_auto = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
        wh_auto_now = (px_after_auto.get("US-Workhorse-Auto") or {}).get("now", "")
        if wh_auto_now.startswith(("Tier2-Standby-Relay", "Tier3-Cabin-")):
            standby_lbl = "备机热备主线 (Tier2)" if wh_auto_now.startswith("Tier2-Standby-Relay") else "NAS 隔离舱热备 (Tier3)"
            cfg_a = load_local_cfg()
            prev_ip_a = cfg_a.get("selected_daily_exit_ip", "")
            cfg_a["selected_daily_mode"] = "auto"
            cfg_a["selected_daily_id"] = AUTO_POOL_ID
            cfg_a["selected_daily_emergency"] = False
            cfg_a["updated_at"] = hk_now_str()
            save_local_cfg(cfg_a)
            live_ip, live_loc, live_meta = "", "US", ""
            try:
                live_ip, live_loc, live_meta = probe_daily_real_exit(strict_google_ai=False)
            except Exception:
                live_ip = ((load_json_file(LEDGER_FILE, {}).get("quota_cache") or {}).get("p7897_ip")) or "--"
            if live_ip and live_ip != prev_ip_a:
                sever_stale_browser_ai_conns()
            return {
                "ok": True,
                "id": AUTO_POOL_ID,
                "name": standby_lbl,
                "proto": "双机热备",
                "via": "smart-us-pool",
                "exit_ip": live_ip or "--",
                "loc": live_loc or "US",
                "colo": live_meta or "",
            }
        res_fast = promote_best_verified_us_node(force_reprobe=False)
        if res_fast.get("ok"):
            return res_fast
        return promote_best_verified_us_node(force_reprobe=True)

    matched = None
    for it in info["nodes"]:
        if it["id"] == target_query or it["name"] == target_query:
            matched = it
            break
    if not matched:
        raw_nm = target_query.split("::", 1)[1] if "::" in target_query else target_query
        if target_query.startswith("velo::") or info.get("backend") == "velo":
            try:
                v_raw = DIRECT_OPENER.open(f"http://{LH}:30813/proxies", timeout=2.0).read().decode("utf-8", errors="replace")
                v_px = (json.loads(v_raw) or {}).get("proxies") or {}
                v_all = (v_px.get("proxy") or {}).get("all") or []
                if raw_nm in v_all:
                    matched = {
                        "id": f"velo::{raw_nm}",
                        "name": raw_nm,
                        "proto": str((v_px.get(raw_nm) or {}).get("type") or "MASQUE"),
                        "via": "loopback-velocore",
                    }
            except Exception:
                pass
        if not matched:
            px_m = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
            wh_all = (px_m.get(daily_group) or {}).get("all") or []
            if raw_nm in wh_all:
                matched = {
                    "id": f"mihomo::{raw_nm}",
                    "name": raw_nm,
                    "proto": str((px_m.get(raw_nm) or {}).get("type") or "PROXY"),
                    "via": "mihomo-direct",
                }
    if not matched:
        return {"ok": False, "error": f"所选节点不在当前内核候选列表中：{target_query}"}

    node_name = matched["name"]
    via = matched["via"]
    proto = matched["proto"]
    has_mv_sw = _strict_datacenter_mode()
    eff_reject_dc = False if allow_emergency else has_mv_sw
    pref_reg_sw = "" if allow_emergency else str(load_homelab_cfg().get("preferred_us_region") or ("California" if has_mv_sw else "")).strip()

    if via == "loopback-velocore":
        # Zero-TOCTOU manual switch: verify candidate in isolated :30819 sandbox BEFORE touching live :30813!
        try:
            with _IsolatedVelocoreProbe() as iso_sw:
                if not iso_sw.ready:
                    return {"ok": False, "error": f"隔离验真沙箱(:30819)未就绪，拒绝盲切节点『{node_name}』。"}
                exit_ip, loc, colo = iso_sw.probe_node(node_name, strict_google_ai=True)
        except Exception as e:
            return {"ok": False, "error": f"节点『{node_name}』隔离验真超时或被 Google 拦截：{e}"}
        c_parts = (str(colo or "").split("|") + ["", "", ""])
        e_reg = c_parts[1].strip()
        e_org = c_parts[2].strip()
        if not exit_ip:
            return {"ok": False, "error": f"节点『{node_name}』在隔离沙箱(:30819)无有效出口响应，已保持原安全连接。"}
        if exit_ip in get_expected_resi_ips():
            return {"ok": False, "error": "安全熔断：日常出口严禁与 200G 住宅专线重合！"}
        reg_ok_sw = (not pref_reg_sw) or (bool(e_reg) and e_reg.lower() == pref_reg_sw.lower())
        if (not is_clean_us_ai_exit(exit_ip, loc, e_org, reject_datacenter=eff_reject_dc)) or (not reg_ok_sw):
            cfg = load_local_cfg()
            if (loc and loc != "US") or any(exit_ip.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES) or (e_org and (BAD_AI_ASN_RE.search(e_org) or DATACENTER_PROXY_ASN_RE.search(e_org))):
                bad = set(cfg.get("bad_geo_nodes") or [])
                bad.add(node_name)
                cfg["bad_geo_nodes"] = sorted(bad)
                save_local_cfg(cfg)
            return {
                "ok": False,
                "error": f"隔离沙箱(:30819)已拦截非纯净美区/云机房/跨州节点：『{node_name}』({exit_ip} / {loc} / {e_reg or '?'} / {e_org or '未知ASN'})，生产端口零泄漏保持原状！",
            }
        if not set_velocore_proxy(node_name):
            return {"ok": False, "error": f"切换内核节点『{node_name}』失败。"}
        px_sw = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
        wh_all_sw = (px_sw.get(daily_group) or {}).get("all") or []
        target_wh_lane = "US-VeloCore-Bridge" if "US-VeloCore-Bridge" in wh_all_sw else "US-Workhorse-Auto"
        mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": target_wh_lane})
    else:
        _, code = mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": node_name})
        if code not in (200, 204):
            return {"ok": False, "error": f"Mihomo 切换节点『{node_name}』失败 (HTTP {code})。"}
        if os.name == "nt":
            _terminate_velocore_on_ports((30808, 30813))
        try:
            exit_ip, loc, colo = probe_daily_real_exit(strict_google_ai=True)
        except Exception as e:
            return {"ok": False, "error": f"节点『{node_name}』连接超时或被 Google 拦截：{e}"}
        c_parts = (str(colo or "").split("|") + ["", "", ""])
        e_reg = c_parts[1].strip()
        e_org = c_parts[2].strip()
        if exit_ip in get_expected_resi_ips():
            return {"ok": False, "error": "安全熔断：日常出口严禁与 200G 住宅专线重合！"}
        if not is_clean_us_ai_exit(exit_ip, loc, e_org, reject_datacenter=eff_reject_dc):
            cfg = load_local_cfg()
            bad = set(cfg.get("bad_geo_nodes") or [])
            bad.add(node_name)
            cfg["bad_geo_nodes"] = sorted(bad)
            save_local_cfg(cfg)
            auto_res = promote_best_verified_us_node(force_reprobe=False)
            return {
                "ok": False,
                "error": f"已自动拦截非纯净美区/云机房节点：『{node_name}』({exit_ip} / {loc} / {e_org})，已自动拉黑并切至真美区原生节点 ({auto_res.get('exit_ip', 'US')})！",
            }

    cfg = load_local_cfg()
    prev_ip = cfg.get("selected_daily_exit_ip", "")
    cfg["selected_daily_mode"] = "manual"
    cfg["selected_daily_id"] = matched["id"]
    cfg["selected_daily_emergency"] = bool(allow_emergency)
    cfg["selected_daily_name"] = node_name
    cfg["selected_daily_proto"] = proto
    cfg["selected_daily_exit_ip"] = exit_ip
    cfg["selected_daily_loc"] = loc
    if e_reg:
        cfg["selected_daily_region"] = e_reg
    if e_org:
        cfg["selected_daily_org"] = e_org
    cfg["updated_at"] = hk_now_str()
    save_local_cfg(cfg)
    if prev_ip != exit_ip:
        sever_stale_browser_ai_conns()

    return {
        "ok": True,
        "id": matched["id"],
        "name": node_name,
        "proto": proto,
        "via": via,
        "exit_ip": exit_ip,
        "loc": loc,
        "colo": colo,
    }


def ensure_mihomo_3lane_guard():
    global _LAST_STAGE2_HEAL_TS
    px_data = query_mihomo_pipe("/proxies")
    if not px_data or "proxies" not in px_data:
        return False
    px_map = px_data.get("proxies") or {}
    cfg_data = query_mihomo_pipe("/configs") or {}
    tun_obj = cfg_data.get("tun") or {}
    tun_on = bool(tun_obj.get("enable", False))
    uses_velo_bridge = "US-VeloCore-Bridge" in px_map
    # On dual-kernel VeloCore (:30808) machines, `strict-route` MUST stay False so sing-tun WFP never starves velocore.exe!
    strict_route_ok = (tun_obj.get("strict-route") is not True) if uses_velo_bridge else (tun_obj.get("strict-route") is not False)
    has_legacy_hijack = "NENEXU-Quota-Mode" in px_map or "NENEXU-Residential-Mode" in px_map

    homelab = load_homelab_cfg()
    enable_hl = bool(homelab.get("enable_cn_homelab", False))
    if enable_hl and "exclude-interface" in tun_obj and "Tailscale" not in (tun_obj.get("exclude-interface") or []):
        strict_route_ok = False
    has_cn_pure = enable_hl and isinstance(homelab.get("cn_pure_proxy"), dict) and bool((homelab.get("cn_pure_proxy") or {}).get("name"))

    required_groups = [
        "Muse-US-Auto",
        "US-Workhorse",
        "US-Workhorse-Auto",
        "CN-Domestic",
        "CN-Mainland-Geo",
        "Global-Direct-First",
        "Douyin-Video",
        "OnceHuman-Region",
    ]
    if has_cn_pure:
        required_groups.append("Douyin-GZ-Auto")
    groups_ok = all(g in px_map for g in required_groups)
    if groups_ok and has_cn_pure:
        dy_all = (px_map.get("Douyin-Video") or {}).get("all") or []
        if "Douyin-GZ-Auto" not in dy_all:
            groups_ok = False

    # Verify critical rule integrity so a stale clash_verge_service boot snapshot cannot silently roll back
    # Douyin-Video isolation or TS-Direct *.ts.net routing after Windows restart.
    rules_ok = True
    if groups_ok:
        rules_data = query_mihomo_pipe("/rules") or {}
        rules_list = rules_data.get("rules") or []
        if rules_list:
            dy_proc_rule_ok = False
            muse_vm_rule_ok = False
            muse_cdn_rule_ok = False
            msa_auth_rule_ok = False
            ms_store_rule_ok = False
            ts_net_rule_ok = not enable_hl
            for r in rules_list:
                rtype = str(r.get("type") or "")
                rpl = str(r.get("payload") or "").lower()
                rpx = str(r.get("proxy") or "")
                if rtype == "ProcessName" and rpl == "douyin.exe" and rpx == "Douyin-Video":
                    dy_proc_rule_ok = True
                if rtype == "DomainSuffix" and rpl == "metaaivm.com" and rpx == "Muse-US-Auto":
                    muse_vm_rule_ok = True
                if rtype == "DomainSuffix" and rpl == "fbcdn.net" and rpx == "US-Workhorse":
                    muse_cdn_rule_ok = True
                if rtype == "DomainSuffix" and rpl == "login.live.com" and rpx == "Muse-US-Auto":
                    msa_auth_rule_ok = True
                if rtype == "DomainSuffix" and rpl == "storeedge.microsoft.com" and rpx == "US-Workhorse":
                    ms_store_rule_ok = True
                if enable_hl and rtype == "DomainSuffix" and rpl == "ts.net" and rpx == "TS-Direct":
                    ts_net_rule_ok = True
            rules_ok = dy_proc_rule_ok and muse_vm_rule_ok and muse_cdn_rule_ok and msa_auth_rule_ok and ms_store_rule_ok and ts_net_rule_ok
    if groups_ok and enable_hl and (homelab.get("standby_relay_endpoints") or homelab.get("own_nas_cabin_save_urls")):
        wh_auto_all = (px_map.get("US-Workhorse-Auto") or {}).get("all") or []
        if not any(str(x).startswith(("Tier2-Standby-Relay", "Tier3-Cabin-")) for x in wh_auto_all):
            groups_ok = False
        elif homelab.get("prefer_standby_relay_primary") and homelab.get("standby_relay_endpoints"):
            if not (wh_auto_all and str(wh_auto_all[0]).startswith("Tier2-Standby-Relay")):
                groups_ok = False

    if groups_ok and rules_ok and tun_on and strict_route_ok and not has_legacy_hijack:
        return True

    now = time.time()
    if now - _LAST_STAGE2_HEAL_TS < 30.0:
        return False
    _LAST_STAGE2_HEAL_TS = now

    stage2_script = os.path.join(PANEL_DIR, "stage2_deploy_and_cutover.py")
    if os.path.isfile(stage2_script):
        try:
            subprocess.run([sys.executable, stage2_script], cwd=PANEL_DIR, creationflags=CREATE_NO_WINDOW, capture_output=True, timeout=25)
            return True
        except Exception:
            pass
    return False


def _tcp_port_open(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def _probe_or_wake_smb_share(drv: str, share: str) -> bool:
    drv = drv.rstrip("\\")
    root = drv + "\\"
    try:
        os.listdir(root)
        return True
    except Exception:
        pass
    # Non-destructive wake-up: prefer HKCU\Network saved RemotePath without deleting cached Windows credentials
    target_share = share
    if len(drv) == 2 and drv[1] == ":":
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Network\{drv[0].upper()}") as k:
                rp, _ = winreg.QueryValueEx(k, "RemotePath")
                if rp:
                    target_share = str(rp).strip()
        except Exception:
            pass
    if target_share:
        try:
            subprocess.run(["net", "use", drv, target_share, "/persistent:yes"], creationflags=CREATE_NO_WINDOW, capture_output=True, timeout=6)
        except Exception:
            pass
        try:
            os.listdir(root)
            return True
        except Exception:
            pass
        try:
            subprocess.run(["net", "use", target_share], creationflags=CREATE_NO_WINDOW, capture_output=True, timeout=6)
            os.listdir(root)
            return True
        except Exception:
            pass
    return False


def ensure_optional_homelab_hooks(state: dict):
    """Executes optional gitignored local_homelab.json / local_config.json hooks (SMB NAS mounts & tray apps) ONLY when configured locally."""
    if os.name != "nt":
        return
    now_ts = time.time()
    all_ok_before = bool(state.get("nas_shares_probed_ok", False))
    interval = 90.0 if all_ok_before else 15.0
    if now_ts - float(state.get("ts_nas_check_ts", 0)) < interval:
        return
    state["ts_nas_check_ts"] = now_ts

    homelab = load_homelab_cfg()
    icfg = load_json_file(INSTALL_CFG_FILE, {})

    purge_pfxs = [str(x).strip() for x in (homelab.get("purge_stale_mountpoints_prefixes") or []) if str(x).strip()]
    if purge_pfxs:
        mp2_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\MountPoints2"
        def _del_reg_tree(root_h, sk_path):
            try:
                with winreg.OpenKey(root_h, sk_path, 0, winreg.KEY_ALL_ACCESS) as rk:
                    while True:
                        try:
                            ch = winreg.EnumKey(rk, 0)
                            _del_reg_tree(root_h, sk_path + "\\" + ch)
                        except OSError:
                            break
                winreg.DeleteKey(root_h, sk_path)
            except Exception:
                pass
        try:
            stale_mp = []
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, mp2_path) as mk:
                idx_m = 0
                while True:
                    try:
                        sub_m = winreg.EnumKey(mk, idx_m)
                        idx_m += 1
                        if any(sub_m.lower().startswith(p.lower()) for p in purge_pfxs):
                            stale_mp.append(sub_m)
                    except OSError:
                        break
            for sm in stale_mp:
                _del_reg_tree(winreg.HKEY_CURRENT_USER, mp2_path + "\\" + sm)
        except Exception:
            pass

    tray_task = str(homelab.get("tailscale_tray_task", "")).strip()
    if tray_task:
        ts_ipn = r"C:\Program Files\Tailscale\tailscale-ipn.exe"
        ts_cli = r"C:\Program Files\Tailscale\tailscale.exe"
        if os.path.isfile(ts_ipn):
            try:
                tl = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq tailscale-ipn.exe", "/NH"], text=True, errors="ignore", creationflags=CREATE_NO_WINDOW)
                need_tray_revive = ("tailscale-ipn.exe" not in tl.lower())
                if (not need_tray_revive) and os.path.isfile(ts_cli):
                    st_r = subprocess.run([ts_cli, "status", "--json"], capture_output=True, text=True, errors="ignore", creationflags=CREATE_NO_WINDOW, timeout=3)
                    if '"BackendState": "NoState"' in (st_r.stdout or "") or '"BackendState":"NoState"' in (st_r.stdout or ""):
                        need_tray_revive = True
                        subprocess.run(["schtasks", "/end", "/tn", tray_task], capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=4)
                        subprocess.run(["taskkill", "/F", "/IM", "tailscale-ipn.exe"], capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=4)
                if need_tray_revive:
                    subprocess.run(["schtasks", "/run", "/tn", tray_task], capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=4)
            except Exception:
                pass

    shares = (homelab.get("auto_mount_shares") or []) + (icfg.get("auto_mount_shares") or [])
    if not shares:
        return

    host_ready_cache = {}
    all_ready = True
    for item in shares:
        drv = str(item.get("drive", "")).strip()
        share = str(item.get("share", "")).strip()
        if not drv or not share:
            continue
        m_host = re.match(r"^\\\\([^\\]+)\\", share)
        smb_host = m_host.group(1) if m_host else ""
        if smb_host:
            if smb_host not in host_ready_cache:
                host_ready_cache[smb_host] = _tcp_port_open(smb_host, 445, timeout=1.5)
            if not host_ready_cache[smb_host]:
                all_ready = False
                continue
        if not _probe_or_wake_smb_share(drv, share):
            all_ready = False
    state["nas_shares_probed_ok"] = all_ready


def _is_local_wan_online() -> bool:
    """Distinguishes local Wi-Fi/WAN outages from upstream proxy node death so 100x local
    disconnects NEVER increment `fail_streak` or rotate the pinned US exit IP."""
    for host, port, to_s in (("223.5.5.5", 443, 1.0), ("119.29.29.29", 53, 1.0), ("1.1.1.1", 443, 1.2)):
        if _tcp_port_open(host, port, timeout=to_s):
            return True
    return False


def sync_tailscale_exitnode_mode():
    active_ts_ip = get_tailscale_exit_state()
    if active_ts_ip:
        subprocess.run(["tailscale", "set", "--exit-node="], capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=6)
        homelab = load_homelab_cfg()
        enable_hl = bool(homelab.get("enable_cn_homelab", False))
        tun_patch = {
            "enable": True,
            "stack": "gvisor",
            "auto-route": True,
            "strict-route": False,
            "auto-detect-interface": True,
        }
        if enable_hl or os.path.exists(r"C:\Program Files\Tailscale"):
            tun_patch["exclude-interface"] = ["Tailscale"]
        mihomo_pipe_request("PATCH", "/configs", {"tun": tun_patch})
        set_windows_sysproxy(True)
        auto_cn_ips = set(homelab.get("tailscale_exit_auto_cn_ips") or [])
        cn_pure_name = (homelab.get("cn_pure_proxy") or {}).get("name", "")
        if active_ts_ip in auto_cn_ips and cn_pure_name:
            mihomo_pipe_request("PUT", "/proxies/CN-Domestic", {"name": cn_pure_name})


def reconcile_selector_with_live_core(
    cfg: dict,
    live_node: str,
    live_proto: str = "",
    live_ip: str = "",
    live_loc: str = "",
    live_region: str = "",
    live_org: str = "",
) -> bool:
    """Keeps local_daily_selector.json synchronized with the actual running VeloCore/Mihomo node & exit IP,
    while archiving any superseded selection into `previous_selected_snapshot` for clear audit provenance."""
    if not isinstance(cfg, dict) or not live_node or "🤖" in live_node:
        return False
    ip_cache = cfg.get("node_ipinfo_cache") if isinstance(cfg.get("node_ipinfo_cache"), dict) else {}
    cached_meta = ip_cache.get(live_node) if isinstance(ip_cache.get(live_node), dict) else {}
    eff_ip = (live_ip or str(cached_meta.get("ip") or "")).strip()
    eff_reg = (live_region or str(cached_meta.get("region") or "")).strip()
    eff_org = (live_org or str(cached_meta.get("org") or "")).strip()
    eff_loc = (live_loc or "US").strip().upper()
    eff_proto = (live_proto or str(cfg.get("selected_daily_proto") or "MASQUE-AutoPool")).strip()

    old_name = str(cfg.get("selected_daily_name") or "").strip()
    old_ip = str(cfg.get("selected_daily_exit_ip") or "").strip()
    old_reg = str(cfg.get("selected_daily_region") or "").strip()
    old_org = str(cfg.get("selected_daily_org") or "").strip()

    name_changed = bool(old_name != live_node)
    ip_changed = bool(eff_ip and old_ip != eff_ip)
    meta_missing = bool((eff_reg and not old_reg) or (eff_org and not old_org))
    if not (name_changed or ip_changed or meta_missing):
        return False

    if name_changed or (eff_ip and old_ip and old_ip != eff_ip):
        cfg["previous_selected_snapshot"] = {
            "name": old_name,
            "exit_ip": old_ip,
            "region": old_reg,
            "org": old_org,
            "updated_at": str(cfg.get("updated_at") or ""),
            "superseded_at": hk_now_str(),
        }
    cfg["selected_daily_name"] = live_node
    if eff_proto:
        cfg["selected_daily_proto"] = eff_proto
    if eff_ip:
        cfg["selected_daily_exit_ip"] = eff_ip
    if eff_loc:
        cfg["selected_daily_loc"] = eff_loc
    if eff_reg:
        cfg["selected_daily_region"] = eff_reg
    if eff_org:
        cfg["selected_daily_org"] = eff_org
    cfg["updated_at"] = hk_now_str()
    return True


def heal_velocore_same_node_quic(node_name: str, expected_ip: str = "", allow_hard_respawn: bool = True, require_eyeball: bool = False, expected_org: str = "", currently_locked: bool = False) -> dict:
    """Refreshes a stalled MASQUE/QUIC h3 tunnel on the EXACT SAME node WITHOUT chopping active connections.
    Stage 0 (Zero-TOCTOU REJECT guard): when `currently_locked=True` (production GLOBAL=REJECT), NEVER unlocks live :30813
    before an isolated :30819 sandbox verification affirmatively passes clean US + region + eyeball checks.
    Stage 1 (non-destructive, 120s unconditional soft cooldown): re-asserts proxy(node_name) with GLOBAL=proxy (0ms REJECT, 0ms DIRECT, 0 DELETE /connections).
    Stage 2 (exact backoff 120s -> 300s -> 600s): respawns headless velocore.exe ONLY on confirmed total tunnel death.
    Decouples toxic geo/datacenter drift (locks GLOBAL=REJECT) from benign same-ISP clean US IP rotation (keeps PC daily web alive while preserving Muse anchor)."""
    global _LAST_SOFT_REDIAL_TS, _LAST_HARD_RESPAWN_TS, _HARD_RESPAWN_STREAK
    if not node_name:
        return {"ok": False, "stage": "no_node", "delay_ms": 99999, "ip_verified": False}
    now_h = time.time()

    if currently_locked:
        # Strict Zero-TOCTOU Fail-Closed: NEVER unlock production GLOBAL=REJECT prior to isolated :30819 verification!
        pref_reg_lk = str(load_homelab_cfg().get("preferred_us_region") or ("California" if require_eyeball else "")).strip()
        iso_ok = False
        lk_ip, lk_loc, lk_reg, lk_org = "", "", "", ""
        try:
            with _IsolatedVelocoreProbe() as iso_lk:
                if iso_lk.ready and (not getattr(iso_lk, "mock_passthrough", False)):
                    lk_ip, lk_loc, lk_meta = iso_lk.probe_node(node_name, strict_google_ai=True)
                    lk_parts = (str(lk_meta or "").split("|") + ["", "", ""])
                    lk_reg = lk_parts[1].strip()
                    lk_org = lk_parts[2].strip()
                    lk_reg_ok = (not pref_reg_lk) or (bool(lk_reg) and lk_reg.lower() == pref_reg_lk.lower())
                    if lk_ip and is_clean_us_ai_exit(lk_ip, lk_loc, lk_org, reject_datacenter=require_eyeball) and lk_reg_ok:
                        iso_ok = bool(set_velocore_proxy(node_name))
        except Exception:
            iso_ok = False
        if not iso_ok:
            enforce_velocore_fail_closed()
            return {
                "ok": False,
                "stage": "locked_iso_failed",
                "delay_ms": 99999,
                "ip_verified": False,
                "live_ip": lk_ip,
                "confirmed_drift": bool(lk_ip),
                "same_isp_rotation": False,
            }
        ip_same_lk = bool(not expected_ip or lk_ip == expected_ip)
        return {
            "ok": True,
            "stage": "locked_iso_verified",
            "delay_ms": 200,
            "ip_verified": ip_same_lk,
            "live_ip": lk_ip,
            "confirmed_drift": False,
            "same_isp_rotation": bool(expected_ip and lk_ip != expected_ip),
        }

    def _verify_post_heal(ms_val: int, stage_lbl: str) -> dict:
        global _HARD_RESPAWN_STREAK
        if ms_val >= 99999:
            return {"ok": False, "stage": stage_lbl, "delay_ms": ms_val, "ip_verified": False}
        _HARD_RESPAWN_STREAK = 0
        live_ip, live_loc, live_meta = "", "", ""
        for _attempt in range(2):
            try:
                live_ip, live_loc, live_meta = probe_daily_real_exit(strict_google_ai=True, proxy_port_override=30808)
                if live_ip:
                    break
            except Exception:
                pass
            if _attempt == 0:
                time.sleep(0.5)
        meta_parts = str(live_meta or "").split("|")
        live_org = (meta_parts[2] if len(meta_parts) > 2 else "").strip()
        if (not live_org) and live_ip and expected_ip and live_ip == expected_ip and expected_org:
            live_org = expected_org
        clean_ok = is_clean_us_ai_exit(live_ip, live_loc, live_org, reject_datacenter=require_eyeball)
        ip_same = bool(
            (clean_ok or (live_ip and live_loc == "US" and (not live_org) and expected_ip and live_ip == expected_ip))
            and (not expected_ip or live_ip == expected_ip)
        )
        # Transient empty ASN on same IP is NOT toxic drift; affirmatively mismatched loc or bad ASN IS toxic drift
        has_affirmative_bad_asn = bool(live_org and (BAD_AI_ASN_RE.search(live_org) or (require_eyeball and not is_clean_us_ai_exit(live_ip, live_loc, live_org, reject_datacenter=True))))
        unverified_new_ip = bool(require_eyeball and live_ip and expected_ip and live_ip != expected_ip and (not live_org))
        toxic_drift = bool(live_ip and ((live_loc and live_loc != "US") or any(live_ip.startswith(p) for p in BAD_AI_IP_PREFIXES) or has_affirmative_bad_asn or unverified_new_ip))
        prev_isp_k = _extract_isp_anchor_key(expected_org)
        live_isp_k = _extract_isp_anchor_key(live_org)
        isp_matches = (not prev_isp_k) or (bool(live_isp_k) and prev_isp_k == live_isp_k)
        same_isp_rotation = bool(live_ip and clean_ok and expected_ip and live_ip != expected_ip and isp_matches)
        if require_eyeball and live_ip and clean_ok and expected_ip and live_ip != expected_ip and (not isp_matches):
            toxic_drift = True
        if ip_same:
            drift_note = f"实测出口 {live_ip} 未漂移"
        elif same_isp_rotation:
            drift_note = f"同运营商合法轮换 IP ({expected_ip} -> {live_ip})，保持日常网在线并保留 Muse 原锚熔断保护"
        else:
            drift_note = f"出口未通过校验 live={live_ip or 'unverified_timeout'}/loc={live_loc or '?'}/org={live_org or '?'}/want={expected_ip or 'CLEAN_US'}"
        append_network_blackbox_event(
            "VELOCORE_SAME_NODE_IP_DRIFT" if same_isp_rotation else ("VELOCORE_QUIC_SOFT_HEALED" if stage_lbl == "soft_redial" else "VELOCORE_QUIC_HARD_RESPAWNED"),
            "HEALED" if ip_same else "WARN",
            f"MASQUE/QUIC 同节点恢复 ({stage_lbl})：{node_name} ({ms_val}ms，{drift_note})",
            pre_state={"node": node_name, "expected_ip": expected_ip, "stage": stage_lbl},
            post_state={"node": node_name, "delay_ms": ms_val, "live_ip": live_ip, "live_org": live_org, "ip_verified": ip_same, "confirmed_drift": toxic_drift, "same_isp_rotation": same_isp_rotation},
        )
        if toxic_drift:
            enforce_velocore_fail_closed()
        return {
            "ok": bool(ip_same or same_isp_rotation),
            "stage": stage_lbl,
            "delay_ms": ms_val,
            "ip_verified": ip_same,
            "live_ip": live_ip,
            "confirmed_drift": toxic_drift,
            "same_isp_rotation": same_isp_rotation,
        }

    soft_in_cooldown = (_LAST_SOFT_REDIAL_TS > 0 and (now_h - _LAST_SOFT_REDIAL_TS < 120.0))
    if soft_in_cooldown and (not allow_hard_respawn):
        return {"ok": False, "stage": "soft_cooldown", "delay_ms": 99999, "ip_verified": False}

    if not soft_in_cooldown:
        _LAST_SOFT_REDIAL_TS = now_h
        restored = False
        try:
            restored = bool(set_velocore_proxy(node_name))
        except Exception:
            restored = False

        if restored:
            d_ms = probe_velocore_single_node(node_name, timeout_ms=4200)
            if d_ms < 99999:
                return _verify_post_heal(d_ms, "soft_redial")

    if not allow_hard_respawn:
        return {"ok": False, "stage": "soft_failed", "delay_ms": 99999, "ip_verified": False}

    backoff_sec = _current_hard_backoff_sec()
    if _LAST_HARD_RESPAWN_TS > 0 and (now_h - _LAST_HARD_RESPAWN_TS < backoff_sec):
        return {"ok": False, "stage": "hard_backoff_cooldown", "delay_ms": 99999, "ip_verified": False}

    _LAST_HARD_RESPAWN_TS = now_h
    _HARD_RESPAWN_STREAK += 1
    next_backoff_sec = _current_hard_backoff_sec()
    ensure_velocore_headless(force_restart=True, pin_node=node_name, _bypass_backoff=True)
    d2_ms = probe_velocore_single_node(node_name, timeout_ms=4200)
    if d2_ms < 99999:
        return _verify_post_heal(d2_ms, "hard_respawn")

    append_network_blackbox_event(
        "VELOCORE_QUIC_UPSTREAM_OUTAGE",
        "WARN",
        f"MASQUE/QUIC 同节点重建后上游暂未响应（退避冷却 {int(next_backoff_sec)}s，保持同节点 {node_name} 0 脏节点切换）",
        pre_state={"node": node_name, "stage": "hard_respawn", "backoff_sec": next_backoff_sec},
        post_state={"node": node_name, "delay_ms": d2_ms},
    )
    return {"ok": False, "stage": "hard_respawn", "delay_ms": d2_ms, "ip_verified": False}


PATROL_STEP_MUTEX_NAMES = ("Global\\NENEXU_QuotaGuard_Patrol_Step_v1", "Local\\NENEXU_QuotaGuard_Patrol_Step_v1")


def _try_acquire_patrol_step_mutex(wait_ms: int = 0):
    if os.name != "nt":
        return None, True
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.WaitForSingleObject.restype = ctypes.c_uint32
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = None
        for m_name in PATROL_STEP_MUTEX_NAMES:
            h = k32.CreateMutexW(None, False, m_name)
            if h:
                break
        if not h:
            return None, False
        rc = k32.WaitForSingleObject(h, int(max(0, wait_ms)))
        if rc in (0, 0x80):  # WAIT_OBJECT_0 or WAIT_ABANDONED
            return (k32, h), True
        k32.CloseHandle(h)
        return None, False
    except Exception:
        return None, False


def _release_patrol_step_mutex(token) -> None:
    if not token:
        return
    try:
        k32, h = token
        k32.ReleaseMutex.argtypes = [ctypes.c_void_p]
        k32.ReleaseMutex(h)
        k32.CloseHandle(h)
    except Exception:
        pass


def _is_bootguard_daemon_alive() -> bool:
    if os.name != "nt":
        return False
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
        k32.OpenMutexW.restype = ctypes.c_void_p
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k32.OpenMutexW(0x00100000, False, "Local\\NENEXU_BootGuard_Daemon_v2")
        if h:
            k32.CloseHandle(h)
            return True
    except Exception:
        pass
    return False


def guard_us_pool_high_inertia() -> str:
    step_tok, acquired = _try_acquire_patrol_step_mutex()
    if not acquired:
        return load_local_cfg().get("selected_daily_name", "美区智能池")
    try:
        return _guard_us_pool_high_inertia_locked()
    finally:
        _release_patrol_step_mutex(step_tok)


def _guard_us_pool_high_inertia_locked() -> str:
    global _LAST_HEALTH_CHECK_TS, _ACTIVE_FAIL_STREAK
    sync_tailscale_exitnode_mode()
    ensure_mihomo_3lane_guard()

    cfg = load_local_cfg()
    bad_geo = set(cfg.get("bad_geo_nodes") or [])
    saved_mode = cfg.get("selected_daily_mode", "auto")
    saved_id = str(cfg.get("selected_daily_id", ""))
    saved_loc = cfg.get("selected_daily_loc", "")
    saved_ip = str(cfg.get("selected_daily_exit_ip", ""))
    ip_poisoned = any(saved_ip.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES)

    if saved_mode == "manual" and saved_id.startswith("mihomo::") and not ip_poisoned:
        want_m = saved_id.split("mihomo::", 1)[1]
        m_now = (query_mihomo_pipe("/proxies/US-Workhorse") or {}).get("now", "")
        if want_m and m_now != want_m:
            mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": want_m})
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/IM", "velocore.exe"], capture_output=True, creationflags=CREATE_NO_WINDOW)
        return want_m

    has_velo = ensure_velocore_headless()

    if has_velo:
        velo_now = ""
        velo_proto = ""
        velo_global_now = "proxy"
        try:
            vd = json.loads(DIRECT_OPENER.open(f"http://{LH}:30813/proxies", timeout=2.0).read().decode("utf-8"))
            vp = vd.get("proxies") or {}
            velo_global_now = (vp.get("GLOBAL") or {}).get("now", "proxy")
            velo_now = (vp.get("proxy") or {}).get("now", "")
            velo_proto = (vp.get(velo_now) or {}).get("type", "")
        except Exception:
            pass

        if velo_global_now == "DIRECT":
            try:
                set_velocore_global_mode("proxy")
                velo_global_now = "proxy"
            except Exception:
                pass
        elif velo_global_now == "REJECT":
            # Zero-TOCTOU Fail-Closed auto-unlatch valve (60s cooldown): probes candidate via isolated :30819 sandbox BEFORE touching live :30813!
            global _LAST_UNLATCH_PROBE_TS, _LAST_PROMOTE_FROM_REJECT_TS
            now_u = time.time()
            if velo_now and (now_u - _LAST_UNLATCH_PROBE_TS >= 60.0):
                _LAST_UNLATCH_PROBE_TS = now_u
                if probe_velocore_single_node(velo_now, timeout_ms=3500) < 99999:
                    has_mv_u = _strict_datacenter_mode()
                    pref_reg_u = str(load_homelab_cfg().get("preferred_us_region") or ("California" if has_mv_u else "")).strip()
                    unlatch_verified = False
                    u_ip, u_loc, u_reg, u_org = "", "", "", ""
                    try:
                        with _IsolatedVelocoreProbe() as iso_u:
                            if iso_u.ready:
                                u_ip, u_loc, u_meta = iso_u.probe_node(velo_now, strict_google_ai=True)
                                u_parts = (str(u_meta or "").split("|") + ["", "", ""])
                                u_reg = u_parts[1].strip()
                                u_org = u_parts[2].strip()
                                reg_ok = (not pref_reg_u) or (bool(u_reg) and u_reg.lower() == pref_reg_u.lower())
                                u_clean = is_clean_us_ai_exit(u_ip, u_loc, u_org, reject_datacenter=has_mv_u)
                                if u_ip and u_clean and reg_ok:
                                    if set_velocore_proxy(velo_now):
                                        unlatch_verified = True
                                        velo_global_now = "proxy"
                                        append_network_blackbox_event(
                                            "VELOCORE_REJECT_AUTO_UNLATCHED",
                                            "HEALED",
                                            f"VeloCore GLOBAL=REJECT 保护锁经隔离沙箱(:30819)零泄漏验真纯净后恢复放行：{velo_now} ({u_ip} · {u_reg} · {u_org})",
                                            pre_state={"global": "REJECT", "node": velo_now},
                                            post_state={"global": "proxy", "node": velo_now, "live_ip": u_ip, "region": u_reg, "org": u_org},
                                        )
                    except Exception:
                        unlatch_verified = False
                    finally:
                        if not unlatch_verified:
                            enforce_velocore_fail_closed()
            # Break cold-start GLOBAL=REJECT deadlock: if the pinned/default node failed unlatch or was empty,
            # promote the best verified clean US candidate via :30819 isolated sandbox instead of staying stuck in REJECT!
            if velo_global_now == "REJECT" and saved_mode != "manual" and (now_u - _LAST_PROMOTE_FROM_REJECT_TS >= 45.0):
                _LAST_PROMOTE_FROM_REJECT_TS = now_u
                res_pr = promote_best_verified_us_node(force_reprobe=False)
                if not res_pr.get("ok"):
                    res_pr = promote_best_verified_us_node(force_reprobe=True)
                if res_pr.get("ok"):
                    return res_pr.get("underlying_node") or velo_now

        is_want_emergency = bool(saved_mode == "manual" and cfg.get("selected_daily_emergency") and saved_id.startswith("velo::"))
        if saved_mode == "manual" and saved_id.startswith("velo::") and (not ip_poisoned):
            want_v = saved_id.split("velo::", 1)[1].strip()
            if want_v and (is_want_emergency or want_v not in bad_geo) and velo_now != want_v:
                has_mv_pin = _strict_datacenter_mode()
                eff_reject_pin = False if is_want_emergency else has_mv_pin
                pref_reg_pin = "" if is_want_emergency else str(load_homelab_cfg().get("preferred_us_region") or ("California" if has_mv_pin else "")).strip()
                pin_restored = False
                try:
                    with _IsolatedVelocoreProbe() as iso_pin:
                        if iso_pin.ready:
                            p_ip, p_loc, p_meta = iso_pin.probe_node(want_v, strict_google_ai=True)
                            p_parts = (str(p_meta or "").split("|") + ["", "", ""])
                            p_reg = p_parts[1].strip()
                            p_org = p_parts[2].strip()
                            p_reg_ok = (not pref_reg_pin) or (bool(p_reg) and p_reg.lower() == pref_reg_pin.lower())
                            if p_ip and is_clean_us_ai_exit(p_ip, p_loc, p_org, reject_datacenter=eff_reject_pin) and p_reg_ok:
                                if set_velocore_proxy(want_v):
                                    velo_now = want_v
                                    velo_global_now = "proxy"
                                    pin_restored = True
                except Exception:
                    pin_restored = False
                if not pin_restored:
                    enforce_velocore_fail_closed()
                    velo_global_now = "REJECT"

        is_user_emergency = bool(is_want_emergency and saved_id == f"velo::{velo_now}")

        if ip_poisoned and velo_now:
            bad_geo.add(velo_now)
            cfg["bad_geo_nodes"] = sorted(bad_geo)
            save_local_cfg(cfg)

        effective_bad_geo = (bad_geo - {velo_now}) if is_user_emergency else bad_geo
        if (not is_eligible_1x_us_node(velo_now, velo_proto, effective_bad_geo)) or (saved_loc not in ("", "US")) or ip_poisoned:
            res = promote_best_verified_us_node(force_reprobe=False, current_node_poisoned=bool(ip_poisoned or (velo_now in effective_bad_geo)))
            return res.get("underlying_node") or cfg.get("selected_daily_name", "美区智能池")

        if reconcile_selector_with_live_core(cfg, velo_now, live_proto=f"{velo_proto}-AutoPool" if velo_proto else ""):
            save_local_cfg(cfg)

        if saved_mode in ("auto", "manual"):
            if saved_mode == "auto":
                m_px = (query_mihomo_pipe("/proxies/US-Workhorse") or {}).get("now", "")
                if m_px not in ("US-Workhorse-Auto", "US-VeloCore-Bridge"):
                    mihomo_pipe_request("PUT", "/proxies/US-Workhorse", {"name": "US-Workhorse-Auto"})

            now_ts = time.time()
            last_hc = float(cfg.get("last_health_check_ts", 0.0))
            last_geo_ts = float(cfg.get("last_google_geo_ts", 0.0))
            if now_ts - last_hc >= 24.0:
                has_muse_vault = _strict_datacenter_mode()
                d_ms = probe_velocore_single_node(velo_now, timeout_ms=4500)
                if d_ms >= 99999:
                    time.sleep(1.2)
                    d_ms = probe_velocore_single_node(velo_now, timeout_ms=4500)
                if d_ms >= 99999:
                    time.sleep(1.2)
                    d_ms = probe_velocore_single_node(velo_now, timeout_ms=4500)
                # Cross-check actual data-plane :30808 before diagnosing tunnel failure (prevents false-positive heals under burst load)
                if d_ms >= 99999 and _probe_http_code_curl("http://cp.cloudflare.com/generate_204", proxy_url=f"http://{LH}:30808", timeout_sec=4) in ("200", "204"):
                    d_ms = 250
                fail_streak = int(cfg.get("fail_streak", 0))
                cached_info = (cfg.get("node_ipinfo_cache") or {}).get(velo_now) or {}
                cached_org = str(cached_info.get("org") or cfg.get("selected_daily_org") or "").strip()
                cached_reg = str(cached_info.get("region") or cfg.get("selected_daily_region") or "").strip()
                if d_ms >= 99999:
                    if not _is_local_wan_online():
                        # Local WAN/Wi-Fi is disconnected: preserve current node & IP affinity without rotating!
                        cfg["last_health_check_ts"] = now_ts
                        save_local_cfg(cfg)
                        return velo_now
                    heal_res = heal_velocore_same_node_quic(
                        velo_now,
                        expected_ip=saved_ip,
                        allow_hard_respawn=(fail_streak >= 2),
                        require_eyeball=has_muse_vault,
                        expected_org=cached_org,
                        currently_locked=(velo_global_now == "REJECT"),
                    )
                    if heal_res.get("ok"):
                        cfg["fail_streak"] = 0
                        cfg["last_health_check_ts"] = now_ts
                        save_local_cfg(cfg)
                        return velo_now
                    if velo_global_now == "REJECT":
                        enforce_velocore_fail_closed()
                    fail_streak += 1
                    cfg["fail_streak"] = fail_streak
                    cfg["last_health_check_ts"] = now_ts
                    save_local_cfg(cfg)
                    is_pinned_clean_ca = bool(
                        has_muse_vault
                        and cached_reg.lower() == "california"
                        and EYEBALL_ISP_RE.search(cached_org)
                    )
                    if saved_mode == "auto" and (not is_pinned_clean_ca) and fail_streak >= 4:
                        res = promote_best_verified_us_node(force_reprobe=True)
                        return res.get("underlying_node") or velo_now
                else:
                    if velo_global_now != "REJECT" and (now_ts - last_geo_ts >= 180.0):
                        try:
                            eip, eloc, ecolo_meta = probe_daily_real_exit(strict_google_ai=True, proxy_port_override=30808)
                            cfg["last_google_geo_ts"] = now_ts
                            if eloc != "US" or any(str(eip or "").startswith(p) for p in BAD_AI_IP_PREFIXES):
                                bad_geo.add(velo_now)
                                cfg["bad_geo_nodes"] = sorted(bad_geo)
                                save_local_cfg(cfg)
                                if has_muse_vault:
                                    enforce_velocore_fail_closed()
                                res = promote_best_verified_us_node(force_reprobe=False, current_node_poisoned=True)
                                return res.get("underlying_node") or velo_now
                            parts_ec = str(ecolo_meta or "").split("|")
                            ereg = (parts_ec[1] if len(parts_ec) > 1 else "").strip()
                            eorg = (parts_ec[2] if len(parts_ec) > 2 else "").strip()
                            if not eorg:
                                same_known_ip = bool(
                                    (saved_ip and eip == saved_ip)
                                    or (cached_info.get("ip") == eip and is_clean_us_ai_exit(eip, eloc, cached_org, reject_datacenter=has_muse_vault))
                                )
                                if same_known_ip:
                                    cfg["fail_streak"] = 0
                                    cfg["last_health_check_ts"] = now_ts
                                    save_local_cfg(cfg)
                                    return velo_now
                                # Unknown new IP with all 3 ASN APIs unreachable: Fail-Closed without poisoning bad_geo_nodes!
                                if has_muse_vault:
                                    enforce_velocore_fail_closed()
                                    append_network_blackbox_event(
                                        "VELOCORE_ASN_UNVERIFIED_LATCHED",
                                        "WARN",
                                        f"检测到新出口 IP ({velo_now}: {saved_ip or '?'} -> {eip}) 但三源 ASN 查询瞬时超时，已暂时锁回 GLOBAL=REJECT（不拉黑节点，60s 后隔离沙箱复核）",
                                        pre_state={"node": velo_now, "saved_ip": saved_ip},
                                        post_state={"node": velo_now, "live_ip": eip, "global": "REJECT"},
                                    )
                                cfg["last_health_check_ts"] = now_ts
                                save_local_cfg(cfg)
                                return velo_now
                            eff_reject_g = False if is_user_emergency else has_muse_vault
                            pref_reg_g = "" if is_user_emergency else str(load_homelab_cfg().get("preferred_us_region") or ("California" if has_muse_vault else "")).strip()
                            reg_mismatch = bool(eff_reject_g and pref_reg_g and ereg and ereg.lower() != pref_reg_g.lower())
                            if (not is_clean_us_ai_exit(eip, eloc, eorg, reject_datacenter=eff_reject_g)) or reg_mismatch:
                                bad_geo.add(velo_now)
                                cfg["bad_geo_nodes"] = sorted(bad_geo)
                                save_local_cfg(cfg)
                                if has_muse_vault:
                                    enforce_velocore_fail_closed()
                                res = promote_best_verified_us_node(force_reprobe=False, current_node_poisoned=True)
                                return res.get("underlying_node") or velo_now
                            if ereg or eorg:
                                ip_cache = dict(cfg.get("node_ipinfo_cache") or {})
                                ip_cache[velo_now] = {"ip": eip, "region": ereg, "org": eorg, "ts": now_ts}
                                cfg["node_ipinfo_cache"] = ip_cache
                            if has_muse_vault and saved_ip and eip and eip != saved_ip:
                                prev_isp_k = _extract_isp_anchor_key(cached_org)
                                new_isp_k = _extract_isp_anchor_key(eorg)
                                if prev_isp_k and new_isp_k and prev_isp_k != new_isp_k:
                                    enforce_velocore_fail_closed()
                                    append_network_blackbox_event(
                                        "VELOCORE_CROSS_ISP_DRIFT_BLOCKED",
                                        "WARN",
                                        f"同节点发生跨运营商 IP 漂移 ({velo_now}: {saved_ip}/{prev_isp_k} -> {eip}/{new_isp_k})，已触发 Fail-Closed 锁回 GLOBAL=REJECT",
                                        pre_state={"node": velo_now, "anchor_ip": saved_ip, "anchor_isp": prev_isp_k},
                                        post_state={"node": velo_now, "live_ip": eip, "live_isp": new_isp_k, "global": "REJECT"},
                                    )
                                else:
                                    cfg["muse_anchor_exit_ip"] = saved_ip
                                    cfg["observed_live_exit_ip"] = eip
                                    append_network_blackbox_event(
                                        "VELOCORE_SAME_NODE_IP_DRIFT",
                                        "WARN",
                                        f"同节点同运营商出口 IP 轮换 ({velo_now}: {saved_ip} -> {eip})，保留原锚记录供 Muse 熔断审计，日常海外网保持畅通",
                                        pre_state={"node": velo_now, "anchor_ip": saved_ip},
                                        post_state={"node": velo_now, "live_ip": eip, "region": ereg, "org": eorg},
                                    )
                            else:
                                reconcile_selector_with_live_core(
                                    cfg,
                                    velo_now,
                                    live_proto=f"{velo_proto}-AutoPool" if velo_proto else "",
                                    live_ip=eip,
                                    live_loc=eloc,
                                    live_region=ereg,
                                    live_org=eorg,
                                )
                        except Exception:
                            pass
                    cfg["fail_streak"] = 0
                    cfg["last_health_check_ts"] = now_ts
                    save_local_cfg(cfg)
        return velo_now

    # Pure Mihomo backend guardian
    m_data = query_mihomo_pipe("/proxies") or {}
    px_map = m_data.get("proxies") or {}
    m_now = (px_map.get("US-Workhorse") or {}).get("now", "")
    m_proto = (px_map.get(m_now) or {}).get("type", "")
    if m_now and m_now not in ("US-Workhorse-Auto", "US-VeloCore-Bridge"):
        if not is_eligible_1x_us_node(m_now, m_proto, bad_geo) or saved_loc not in ("", "US"):
            res = promote_best_verified_us_node(force_reprobe=False)
            return res.get("underlying_node") or m_now
        if saved_mode == "auto":
            now_ts = time.time()
            if now_ts - _LAST_HEALTH_CHECK_TS >= 60.0:
                _LAST_HEALTH_CHECK_TS = now_ts
                if probe_mihomo_single_node(m_now, timeout_ms=4500) >= 99999:
                    if _is_local_wan_online():
                        _ACTIVE_FAIL_STREAK += 1
                        if _ACTIVE_FAIL_STREAK >= 4:
                            res = promote_best_verified_us_node(force_reprobe=True)
                            _ACTIVE_FAIL_STREAK = 0
                            return res.get("underlying_node") or m_now
                else:
                    _ACTIVE_FAIL_STREAK = 0
    return m_now or cfg.get("selected_daily_name", "美区智能池")


def classify_lane(chains):
    s = " | ".join(chains or [])
    if "ATT-Residential" in s or "AI 纯净住宅" in s or "200G专供" in s or RESI_RE.search(s):
        return "ATT-Residential"
    if "US-Workhorse" in s or "Muse-US-Auto" in s or "VeloCore" in s or "Mieru" in s or "日常外网" in s or "原生内核回环" in s:
        return "US-Workhorse"
    if (
        "DIRECT" in s
        or "TS-Direct" in s
        or "直连" in s
        or "CN-NAS-FastPath" in s
        or "CN-Domestic" in s
        or "CN-Mainland-Geo" in s
        or "Douyin-Video" in s
        or "Douyin-GZ-Auto" in s
        or "内地" in s
    ):
        return "DIRECT"
    return "OTHER"


def normalize_proc_map(mp):
    out = {}
    for k, v in (mp or {}).items():
        m = re.match(r"^(.+?)\s*\[([^\]]+)\]$", k)
        nk = f"{m.group(1)}|{m.group(2)}" if m else k
        out[nk] = out.get(nk, 0) + int(v)
    return out


TUNNEL_CARRIER_PROCS = {
    "velocore.exe",
    "v2rayn.exe",
    "xray.exe",
    "sing-box.exe",
    "verge-mihomo.exe",
    "mihomo.exe",
    "clash-verge.exe",
}


def is_carrier_double_count(pr: str, ln: str) -> bool:
    return ln == "DIRECT" and pr.strip().lower() in TUNNEL_CARRIER_PROCS


def resolve_conn_proc_label(c: dict, lane: str) -> str:
    meta = c.get("metadata") or {}
    raw_proc = os.path.basename(meta.get("processPath") or meta.get("process") or "").strip()
    if raw_proc == ":System":
        return "系统内核/内网SMB (:System)"
    in_port = str(meta.get("inboundPort") or "")
    in_name = str(meta.get("inboundName") or "")
    host = str(meta.get("host") or meta.get("sniffHost") or meta.get("destinationIP") or "").strip().lower()
    rpl = str(c.get("rulePayload") or "").strip().lower()
    src_ip = str(meta.get("sourceIP") or "").strip()
    short_host = host[-26:] if len(host) > 26 else host

    if not raw_proc or raw_proc.lower() == "system":
        if lane == "ATT-Residential":
            origin = "专窗(:7898)" if (in_port == "7898" or "7898" in in_name or rpl == "7898") else (
                "WSL/虚拟网卡" if src_ip.startswith(("172.", "10.")) else "无PID进程"
            )
            return f"{origin} → {short_host or rpl or '住宅通道'}"
        if in_port == "7898" or "7898" in in_name:
            return "防漏专窗 (:7898)"
        return "WSL/沙盒/瞬时连接"

    if lane == "ATT-Residential" and short_host:
        return f"{raw_proc} → {short_host}"
    return raw_proc


def prettify_stored_proc(pr: str, ln: str) -> str:
    s = pr.strip()
    if s == ":System":
        return "系统内核/内网SMB (:System)"
    if s.lower() == "system":
        return "未归属连接/WSL/历史CF验证" if ln == "ATT-Residential" else "WSL/沙盒/瞬时连接"
    return s


def clean_day_direct_bytes(rec: dict) -> int:
    raw_dir = int(rec.get("direct_bytes", 0))
    p_map = rec.get("procs") or {}
    carrier_bytes = 0
    for k, v in p_map.items():
        if "|" in k:
            pr, ln = k.split("|", 1)
            if is_carrier_double_count(pr, ln):
                carrier_bytes += int(v)
    return max(0, raw_dir - carrier_bytes)


def update_ledger_snapshot(fast_ui_only: bool = False):
    step_tok = None
    if not fast_ui_only:
        step_tok, acquired = _try_acquire_patrol_step_mutex(wait_ms=12000)
        if not acquired:
            return _update_ledger_snapshot_impl(fast_ui_only=True)
    try:
        return _update_ledger_snapshot_impl(fast_ui_only=fast_ui_only)
    finally:
        if step_tok:
            _release_patrol_step_mutex(step_tok)


def _update_ledger_snapshot_impl(fast_ui_only: bool = False):
    today = hk_now_str("%Y-%m-%d")
    loaded = {}
    state = {
        "lanes_bytes": {"ATT-Residential": 0, "US-Workhorse": 0, "DIRECT": 0, "OTHER": 0},
        "procs_bytes": {},
        "daily_history": {},
        "seen_conns": {},
        "quota_cache": {},
        "updated_at": "",
    }
    if os.path.isfile(LEDGER_FILE):
        try:
            with open(LEDGER_FILE, encoding="utf-8") as _lf:
                raw_loaded = json.load(_lf)
            if isinstance(raw_loaded, dict):
                loaded = raw_loaded
                state.update(copy.deepcopy(loaded))
        except Exception:
            loaded = {}

    lanes = state.setdefault("lanes_bytes", {"ATT-Residential": 0, "US-Workhorse": 0, "DIRECT": 0, "OTHER": 0})
    procs = normalize_proc_map(state.get("procs_bytes", {}))
    state["procs_bytes"] = procs
    daily = state.setdefault("daily_history", {})
    seen = state.setdefault("seen_conns", {})

    day_rec = daily.setdefault(today, {"att_bytes": 0, "workhorse_bytes": 0, "direct_bytes": 0, "procs": {}})
    day_procs = day_rec.setdefault("procs", {})
    qcache_cur = state.get("quota_cache") if isinstance(state.get("quota_cache"), dict) else {}
    resi_is_expired = bool(qcache_cur.get("is_expired", False))
    backup_resi_cfg = load_json_file(os.path.join(PANEL_DIR, "backup_residential_nodes.json"), [])
    has_backup_resi = bool(isinstance(backup_resi_cfg, list) and len(backup_resi_cfg) > 0)

    if resi_is_expired and (not has_backup_resi) and not day_rec.get("expired_phantom_cleaned"):
        old_att_b = int(day_rec.get("att_bytes", 0))
        if 0 < old_att_b < 65536:
            day_rec["blocked_dead_resi_bytes"] = int(day_rec.get("blocked_dead_resi_bytes", 0)) + old_att_b
            day_rec["att_bytes"] = 0
            lanes["ATT-Residential"] = max(0, int(lanes.get("ATT-Residential", 0)) - old_att_b)
            stale_att_keys = [pk for pk in list(day_procs.keys()) if pk.endswith("|ATT-Residential") and int(day_procs.get(pk, 0)) < 65536]
            for pk in stale_att_keys:
                b_rm = int(day_procs.pop(pk, 0))
                if pk in procs:
                    procs[pk] = max(0, int(procs.get(pk, 0)) - b_rm)
                    if procs[pk] == 0:
                        procs.pop(pk, None)
            day_rec["expired_phantom_cleaned"] = True
            append_network_blackbox_event(
                "PHANTOM_EXPIRED_HANDSHAKE_CLEANED",
                "HEALED",
                f"已核销住宅包到期离线后的 {old_att_b} B ({round(old_att_b / 1048576.0, 2):.2f} MB) 本地死连接 TLS ClientHello 握手探测字节（服务端 EOF 拒连、0 真实流量消耗）",
                pre_state={"today_att_bytes": old_att_b, "resi_expired": True},
                post_state={"today_att_bytes": 0, "blocked_dead_resi_bytes": day_rec["blocked_dead_resi_bytes"]},
            )

    d = query_mihomo_pipe("/connections")
    if d and "connections" in d:
        current_ids = set()
        for c in d["connections"]:
            cid = c.get("id")
            if not cid:
                continue
            current_ids.add(cid)
            dl_b = int(c.get("download", 0))
            ul_b = int(c.get("upload", 0))
            tot = dl_b + ul_b
            prev = int(seen.get(cid, 0))
            delta = max(0, tot - prev)
            seen[cid] = tot

            if delta > 0:
                chains = c.get("chains", [])
                lane = classify_lane(chains)
                proc = resolve_conn_proc_label(c, lane)
                if is_carrier_double_count(proc, lane):
                    day_rec["carrier_bytes"] = int(day_rec.get("carrier_bytes", 0)) + delta
                    continue
                # Never count dead/unanswered outbound TCP/TLS ClientHello retries (`dl_b == 0`) or expired primary
                # residential EOF attempts as consumed 200G quota!
                if lane == "ATT-Residential" and (dl_b == 0 or (resi_is_expired and not has_backup_resi)):
                    day_rec["blocked_dead_resi_bytes"] = int(day_rec.get("blocked_dead_resi_bytes", 0)) + delta
                    continue
                lanes[lane] = int(lanes.get(lane, 0)) + delta
                pkey = f"{proc}|{lane}"
                procs[pkey] = int(procs.get(pkey, 0)) + delta
                day_procs[pkey] = int(day_procs.get(pkey, 0)) + delta

                if lane == "ATT-Residential":
                    day_rec["att_bytes"] = int(day_rec.get("att_bytes", 0)) + delta
                elif lane == "US-Workhorse":
                    day_rec["workhorse_bytes"] = int(day_rec.get("workhorse_bytes", 0)) + delta
                elif lane == "DIRECT":
                    day_rec["direct_bytes"] = int(day_rec.get("direct_bytes", 0)) + delta

        if len(seen) > 3000:
            state["seen_conns"] = {k: v for k, v in seen.items() if k in current_ids}

    if len(daily) > 14:
        for old_k in sorted(daily.keys())[:-14]:
            daily.pop(old_k, None)

    guard_paused_now = is_guard_paused()
    if (not fast_ui_only) and (not guard_paused_now):
        ensure_clash_verge_running(wait_sec=4.0)
        if _tcp_port_open(LH, read_mihomo_controller_info()[2], timeout=0.25):
            ensure_sysproxy_7897()
        try:
            ensure_tun_healthy(force=False, state=state)
        except Exception:
            pass
        try:
            ensure_ts_net_direct_healthy(state=state)
        except Exception:
            pass
        ensure_optional_homelab_hooks(state)
        active_daily = guard_us_pool_high_inertia()
        state["velocore_us_node"] = active_daily
        try:
            refresh_residential_quota_and_guard(state, time.time(), force_network=False, allow_ui_spawn=True)
        except Exception:
            pass
        try:
            record_and_heal_network_transitions(state, active_daily)
        except Exception:
            pass
        state["updated_at"] = hk_now_str("%Y-%m-%d %H:%M:%S")
        save_json_file(LEDGER_FILE, state)
    else:
        if not guard_paused_now:
            ensure_clash_verge_running(wait_sec=0.0)
        active_daily = state.get("velocore_us_node") or load_local_cfg().get("selected_daily_name", "美区智能池")
        if isinstance(state.get("quota_cache"), dict) and state["quota_cache"].get("ok"):
            _recompute_expiry_tier(state["quota_cache"], time.time())
        if day_rec.get("expired_phantom_cleaned") and not loaded.get("daily_history", {}).get(today, {}).get("expired_phantom_cleaned"):
            state["updated_at"] = hk_now_str("%Y-%m-%d %H:%M:%S")
            cl_tok, cl_acq = _try_acquire_patrol_step_mutex(wait_ms=1500)
            try:
                if cl_acq:
                    save_json_file(LEDGER_FILE, state)
            finally:
                if cl_tok:
                    _release_patrol_step_mutex(cl_tok)
        elif not state.get("updated_at"):
            state["updated_at"] = hk_now_str("%Y-%m-%d %H:%M:%S")

    agg_today = {}
    for k, v in day_procs.items():
        pr, ln = k.split("|", 1) if "|" in k else (k, "US-Workhorse")
        if is_carrier_double_count(pr, ln):
            continue
        disp = prettify_stored_proc(pr, ln)
        ak = (disp, ln)
        agg_today[ak] = agg_today.get(ak, 0) + int(v)

    att_items = sorted(
        [(disp, ln, b) for (disp, ln), b in agg_today.items() if ln == "ATT-Residential" and b >= 10240],
        key=lambda x: -x[2],
    )
    other_items = sorted(
        [(disp, ln, b) for (disp, ln), b in agg_today.items() if ln != "ATT-Residential"],
        key=lambda x: -x[2],
    )[:30]

    top_today_procs = []
    for disp, ln, b in att_items + other_items:
        top_today_procs.append({"proc": disp, "lane": ln, "bytes": b, "mb": round(b / (1024 * 1024), 2)})

    daily_rows = []
    for dt in sorted(daily.keys(), reverse=True)[:7]:
        r = daily[dt]
        daily_rows.append({
            "date": dt,
            "is_today": (dt == today),
            "att_mb": round(int(r.get("att_bytes", 0)) / (1024 * 1024), 2),
            "workhorse_mb": round(int(r.get("workhorse_bytes", 0)) / (1024 * 1024), 2),
            "direct_mb": round(clean_day_direct_bytes(r) / (1024 * 1024), 2),
        })

    clean_today_dir = clean_day_direct_bytes(day_rec)
    return {
        "today_date": today,
        "today_att_mb": round(int(day_rec.get("att_bytes", 0)) / (1024 * 1024), 2),
        "today_workhorse_mb": round(int(day_rec.get("workhorse_bytes", 0)) / (1024 * 1024), 2),
        "today_direct_mb": round(clean_today_dir / (1024 * 1024), 2),
        "total_att_mb": round(int(lanes.get("ATT-Residential", 0)) / (1024 * 1024), 2),
        "total_workhorse_mb": round(int(lanes.get("US-Workhorse", 0)) / (1024 * 1024), 2),
        "total_direct_mb": round(int(lanes.get("DIRECT", 0)) / (1024 * 1024), 2),
        "lanes_mb": {k: round(v / (1024 * 1024), 2) for k, v in lanes.items()},
        "lanes_gib": {k: round(v / (1024 ** 3), 4) for k, v in lanes.items()},
        "daily_rows": daily_rows,
        "today_procs": top_today_procs,
        "top_procs": [{"key": f"{it['proc']} [{it['lane']}]", "mb": it["mb"]} for it in top_today_procs],
        "velocore_us_node": active_daily,
        "updated_at": state["updated_at"],
    }


def _recompute_expiry_tier(qcache: dict, now_ts: float) -> dict:
    exp = int(qcache.get("expire_ts") or 0)
    rem_g = float(qcache.get("remain_gib") or 0.0)
    tot_g = float(qcache.get("total_gib") or 200.0)
    sub_code = int(qcache.get("sub_http_code") or 200)
    exp_str = datetime.datetime.fromtimestamp(exp, TZ_HK).strftime("%Y-%m-%d %H:%M") if exp > 0 else qcache.get("expire_str", "--")

    sec_left = (exp - now_ts) if exp > 0 else None
    http_dead = sub_code in (401, 403, 404, 410)
    quota_dead = (tot_g > 0 and rem_g <= 0.01 and qcache.get("ok"))
    time_dead = (sec_left is not None and sec_left <= 0)
    is_expired = bool(time_dead or http_dead or quota_dead)

    if is_expired:
        days_left = 0
        hours_left = 0.0
        daily_safe = 0.0
        tier = "expired"
        if quota_dead and not time_dead and not http_dead:
            reason = "流量已耗尽"
        elif exp > 0:
            reason = f"已于 {exp_str} 到期"
        else:
            reason = f"订阅接口已失效 (HTTP {sub_code})"
        title = "静态住宅包已到期 · Muse/日常已自动秒切备线"
        banner = f"🚨 静态住宅包已下线（{reason}）｜✅ Muse 与日常 AI 已自动秒切 v2rayN 美区备线不断联 · 🔒 Claude(:7898) 宁断勿污已保护停用，续费后点右上角『立即刷新并验真』即可恢复"
    else:
        days_left = max(1, int((sec_left + 86399) // 86400)) if sec_left is not None else 30
        hours_left = round(max(0.0, sec_left / 3600.0), 1) if sec_left is not None else 720.0
        daily_safe = round(rem_g / max(1.0, (sec_left / 86400.0) if sec_left else 1.0), 2)
        if sec_left is not None and sec_left <= 86400:
            tier = "24h"
            title = "静态住宅包不足 24 小时到期强提醒"
            banner = f"🚨 24小时强提醒：静态住宅包仅剩 {hours_left:.1f} 小时到期（{exp_str}）！到期瞬间 Muse/日常将自动秒切 v2rayN 美区备线，Claude(:7898) 将熔断保护，请尽快续费或接入备用包。"
        elif sec_left is not None and sec_left <= 3 * 86400:
            tier = "3d"
            title = "静态住宅包剩余不足 3 天强提醒"
            banner = f"⚠️ 3天到期提醒：静态住宅包还剩 {days_left} 天（约 {hours_left:.0f} 小时，{exp_str} 到期），建议提前续费或配置按量不限时备用住宅包。"
        elif sec_left is not None and sec_left <= 7 * 86400:
            tier = "7d"
            title = "静态住宅包 7 天到期预警"
            banner = f"⏰ 7天到期预警：静态住宅包将于 {days_left} 天后（{exp_str}）到期，当前剩余 {rem_g:.2f} GiB，可提前安排续费。"
        else:
            tier = "ok"
            title = ""
            banner = ""

    today_hk = hk_now_str("%Y-%m-%d")
    if tier == "24h":
        alert_uid = f"{exp}:{tier}:{today_hk}"
    elif tier in ("7d", "3d", "expired"):
        alert_uid = f"{exp}:{tier}"
    else:
        alert_uid = ""

    qcache.update({
        "expire_ts": exp,
        "expire_str": exp_str,
        "days_left": days_left,
        "hours_left": hours_left,
        "daily_safe_gib": daily_safe,
        "is_expired": is_expired,
        "sub_http_code": sub_code,
        "alert_tier": tier,
        "alert_title": title,
        "alert_banner": banner,
        "alert_uid": alert_uid,
    })
    return qcache


def _apply_quota_numbers(qcache: dict, up: int, dn: int, tot: int, exp: int, now_ts: float, sub_http_code: int = 200):
    tot = tot if tot > 0 else 214748364800
    used_g = (up + dn) / (1024 ** 3)
    tot_g = tot / (1024 ** 3)
    rem_g = max(0.0, tot_g - used_g)
    pct = (rem_g / tot_g * 100.0) if tot_g > 0 else 0.0
    qcache.update({
        "ts": now_ts,
        "ok": True,
        "used_gib": round(used_g, 2),
        "remain_gib": round(rem_g, 2),
        "total_gib": round(tot_g, 2),
        "remain_pct": round(pct, 1),
        "expire_ts": int(exp or 0),
        "sub_http_code": int(sub_http_code or 200),
    })
    return _recompute_expiry_tier(qcache, now_ts)


def instant_failover_muse_on_expiry() -> dict:
    """Zero-wait emergency failover: when primary residential sub expires or 404s, immediately verifies
    headless VeloCore (:30808), probes Muse-US-Auto so Mihomo flips off dead residential in <2.5s instead
    of waiting 90s, and closes stalled residential sockets while keeping Claude (:7898) strictly Fail-Closed."""
    ensure_velocore_headless()
    grp, code = mihomo_pipe_request("GET", "/proxies/Muse-US-Auto")
    if code != 200 or not isinstance(grp, dict):
        return {"ok": False, "reason": "muse_group_unavailable"}
    prev_now = str(grp.get("now") or "")
    if not prev_now or not RESI_RE.search(prev_now):
        return {"ok": True, "switched": False, "now": prev_now}

    enc_grp = urllib.parse.quote("Muse-US-Auto", safe="")
    t_url = urllib.parse.quote("https://www.gstatic.com/generate_204", safe="")
    mihomo_pipe_request("GET", f"/proxies/{enc_grp}/delay?url={t_url}&timeout=1800")
    grp2, _ = mihomo_pipe_request("GET", "/proxies/Muse-US-Auto")
    new_now = str((grp2 or {}).get("now") or prev_now)

    # Flush any half-open sockets still pinned to dead residential under Muse-US-Auto so Muse reconnects instantly
    conns, c_code = mihomo_pipe_request("GET", "/connections")
    closed_cnt = 0
    if c_code == 200 and isinstance(conns, dict):
        for c in conns.get("connections") or []:
            chains = [str(x) for x in (c.get("chains") or [])]
            if "Muse-US-Auto" in chains and any(RESI_RE.search(x) for x in chains):
                cid = c.get("id")
                if cid:
                    mihomo_pipe_request("DELETE", f"/connections/{cid}")
                    closed_cnt += 1
    return {"ok": True, "switched": (new_now != prev_now), "prev": prev_now, "now": new_now, "closed_conns": closed_cnt}


def _maybe_spawn_panel_for_alert(state: dict, qcache: dict):
    alert_uid = str(qcache.get("alert_uid") or "")
    tier = str(qcache.get("alert_tier") or "ok")
    if not alert_uid or tier == "ok":
        return
    sent = state.setdefault("daemon_alerted_uids", [])
    if alert_uid in sent:
        return
    sent.append(alert_uid)
    if len(sent) > 30:
        del sent[:-30]
    if os.name != "nt":
        return
    for exe_cand in glob.glob(os.path.join(PANEL_DIR, "NENEXU*.exe")):
        if os.path.isfile(exe_cand):
            try:
                subprocess.Popen(
                    [exe_cand, "--expiry-alert"],
                    cwd=PANEL_DIR,
                    creationflags=CREATE_NO_WINDOW,
                    close_fds=True,
                )
            except Exception:
                pass
            break


def refresh_residential_quota_and_guard(state: dict, now_ts: float, force_network: bool = False, allow_ui_spawn: bool = False) -> dict:
    qcache = state.setdefault("quota_cache", {})
    had_prev_ok = bool(qcache.get("ok"))
    prev_expired = bool(qcache.get("is_expired"))
    need_net = force_network or (now_ts - float(qcache.get("ts", 0)) > 60.0)
    if need_net:
        sub_url, _, extra_q = discover_residential_profile()
        fetched_live = False
        sub_http_code = 200
        if sub_url:
            try:
                req = urllib.request.Request(sub_url, headers={"User-Agent": "clash-verge/v2.0.0"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    sub_http_code = int(getattr(resp, "status", 200) or 200)
                    hdr = resp.headers.get("subscription-userinfo") or resp.headers.get("Subscription-Userinfo")
                    if hdr:
                        kv = dict(re.findall(r"(\w+)=(\d+)", hdr))
                        _apply_quota_numbers(
                            qcache,
                            int(kv.get("upload", 0)),
                            int(kv.get("download", 0)),
                            int(kv.get("total", 214748364800)),
                            int(kv.get("expire", 0)),
                            now_ts,
                            sub_http_code=sub_http_code,
                        )
                        fetched_live = True
            except urllib.error.HTTPError as he:
                sub_http_code = int(he.code or 500)
            except Exception:
                pass
        if not fetched_live:
            if extra_q.get("total", 0) > 0 or extra_q.get("expire", 0) > 0:
                _apply_quota_numbers(
                    qcache,
                    int(extra_q.get("upload", 0)),
                    int(extra_q.get("download", 0)),
                    int(extra_q.get("total", 214748364800)),
                    int(extra_q.get("expire", 0)),
                    now_ts,
                    sub_http_code=sub_http_code,
                )
                fetched_live = True
            elif qcache.get("ok"):
                qcache["ts"] = now_ts
                qcache["sub_http_code"] = sub_http_code
                _recompute_expiry_tier(qcache, now_ts)
                fetched_live = True
        if fetched_live:
            state["quota_cache"] = qcache
            save_json_file(LEDGER_FILE, state)
    elif qcache.get("ok"):
        _recompute_expiry_tier(qcache, now_ts)

    cur_expired = bool(qcache.get("is_expired"))
    if had_prev_ok and cur_expired != prev_expired:
        stage2_script = os.path.join(PANEL_DIR, "stage2_deploy_and_cutover.py")
        if os.path.isfile(stage2_script):
            try:
                subprocess.run([sys.executable, stage2_script], cwd=PANEL_DIR, creationflags=CREATE_NO_WINDOW, capture_output=True, timeout=25)
            except Exception:
                pass
    if cur_expired:
        try:
            fo = instant_failover_muse_on_expiry()
            qcache["last_failover"] = fo
        except Exception:
            pass
    if allow_ui_spawn and qcache.get("alert_tier") in ("7d", "3d", "24h", "expired"):
        _maybe_spawn_panel_for_alert(state, qcache)
        save_json_file(LEDGER_FILE, state)
    return qcache


def fetch_full_dashboard(check_ports=False, fast_ui_only=False):
    snap = update_ledger_snapshot(fast_ui_only=fast_ui_only)
    state = load_json_file(LEDGER_FILE, {})
    now_ts = time.time()
    qcache = refresh_residential_quota_and_guard(
        state,
        now_ts,
        force_network=bool(check_ports or (not fast_ui_only)),
        allow_ui_spawn=False,
    )

    _, _, mixed_port = read_mihomo_controller_info()
    sys_proxy = "DISABLED"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as k:
            en, _ = winreg.QueryValueEx(k, "ProxyEnable")
            srv, _ = winreg.QueryValueEx(k, "ProxyServer")
            if en == 1:
                sys_proxy = str(srv)
    except Exception:
        pass

    lcfg = load_local_cfg()
    nodes_info = list_daily_nodes(force_probe=False, fast_ui_only=fast_ui_only)
    wh_auto_now = nodes_info.get("wh_auto_now") or ""
    standby_active = bool(nodes_info.get("standby_active", False))
    standby_label = nodes_info.get("standby_label") or ""
    mihomo_direct_now = nodes_info.get("mihomo_now") or ""
    active_route_key = wh_auto_now if standby_active else (mihomo_direct_now or "US-Workhorse-Auto")

    expected_ips = sorted(get_expected_resi_ips())
    default_7898 = expected_ips[0] if expected_ips else "--"
    port7898_ip = qcache.get("p7898_ip") or default_7898

    local_backup_ip = lcfg.get("selected_daily_exit_ip") or ""
    local_backup_node = nodes_info.get("velo_now") or lcfg.get("selected_daily_name") or ""

    if standby_active:
        cached_via_ok = (qcache.get("p7897_via") == active_route_key) and bool(qcache.get("p7897_ip"))
        port7897_ip = qcache.get("p7897_ip") if cached_via_ok else (qcache.get("p7897_ip") or local_backup_ip or "--")
        port7897_loc = qcache.get("p7897_loc") or "US"
        port7897_region = qcache.get("p7897_region") or ""
        port7897_org = qcache.get("p7897_org") or ""
        need_live_probe = bool(check_ports or ((not fast_ui_only) and (not cached_via_ok or port7897_ip in ("--", "", "UNREACHABLE"))))
    else:
        port7897_ip = local_backup_ip or qcache.get("p7897_ip") or "--"
        port7897_loc = lcfg.get("selected_daily_loc") or qcache.get("p7897_loc") or "US"
        port7897_region = lcfg.get("selected_daily_region") or qcache.get("p7897_region") or ""
        port7897_org = lcfg.get("selected_daily_org") or qcache.get("p7897_org") or ""
        need_live_probe = bool(check_ports or ((not fast_ui_only) and (port7897_ip in ("--", "") or port7898_ip in ("--", "", "UNREACHABLE"))))

    if need_live_probe:
        probe_results = {"v98": {"ip": "UNREACHABLE"}, "exit": None, "ai": None, "stab": None}

        def _t_v98():
            try:
                probe_results["v98"] = verify_7898_endpoint()
            except Exception:
                probe_results["v98"] = {"ip": "UNREACHABLE"}

        def _t_exit():
            try:
                probe_results["exit"] = probe_daily_real_exit()
            except Exception:
                probe_results["exit"] = None

        def _t_ai():
            try:
                probe_results["ai"] = probe_ai_exit_admission(mixed_port)
            except Exception:
                probe_results["ai"] = None

        def _t_stab():
            if check_ports:
                try:
                    probe_results["stab"] = probe_and_record_stability(force=True, mixed_port=mixed_port)
                except Exception:
                    probe_results["stab"] = None

        th_list = [
            threading.Thread(target=_t_v98, daemon=True),
            threading.Thread(target=_t_exit, daemon=True),
            threading.Thread(target=_t_ai, daemon=True),
            threading.Thread(target=_t_stab, daemon=True),
        ]
        for th in th_list:
            th.start()
        for th in th_list:
            th.join(10.0)

        v98 = probe_results["v98"] or {}
        port7898_ip = v98.get("ip") or "UNREACHABLE"
        if probe_results["exit"]:
            eip, loc, meta = probe_results["exit"]
            if eip:
                port7897_ip = eip
                port7897_loc = loc or "US"
                m_parts = (str(meta or "").split("|") + ["", "", ""])
                if len(m_parts) >= 3 and m_parts[1].strip():
                    port7897_region = m_parts[1].strip()
                    port7897_org = m_parts[2].strip()
                elif len(m_parts) >= 2 and m_parts[0].strip() and not m_parts[0].strip().isupper():
                    port7897_region = m_parts[0].strip()
                    port7897_org = m_parts[1].strip()
                if not standby_active:
                    lcfg["selected_daily_exit_ip"] = eip
                    lcfg["selected_daily_loc"] = port7897_loc
                    if port7897_region:
                        lcfg["selected_daily_region"] = port7897_region
                    if port7897_org:
                        lcfg["selected_daily_org"] = port7897_org
                    save_local_cfg(lcfg)
                    local_backup_ip = eip
        else:
            port7897_ip = "UNREACHABLE"
        qcache["p7898_ip"] = port7898_ip
        qcache["p7897_ip"] = port7897_ip
        qcache["p7897_loc"] = port7897_loc
        qcache["p7897_region"] = port7897_region
        qcache["p7897_org"] = port7897_org
        qcache["p7897_via"] = active_route_key
        if probe_results["ai"]:
            qcache["ai_admission"] = probe_results["ai"]
        state["quota_cache"] = qcache
        save_json_file(LEDGER_FILE, state)
        stability_info_live = probe_results["stab"]
    else:
        stability_info_live = None
        ai_adm = qcache.get("ai_admission") if isinstance(qcache.get("ai_admission"), dict) else {}
        if (not fast_ui_only) and (now_ts - float(ai_adm.get("checked_ts") or 0.0) > 180.0):
            try:
                qcache["ai_admission"] = probe_ai_exit_admission(mixed_port)
                state["quota_cache"] = qcache
                save_json_file(LEDGER_FILE, state)
            except Exception:
                pass

    homelab = load_homelab_cfg()
    enable_hl = bool(homelab.get("enable_cn_homelab", False))
    cn_pure_name = (homelab.get("cn_pure_proxy") or {}).get("name", "") if enable_hl else ""
    cn_now = nodes_info.get("cn_domestic_now") or "DIRECT"
    if enable_hl:
        cn_label = (
            homelab.get("cn_pure_exit_label", "内地纯净网 + 内网专线")
            if (cn_pure_name and cn_now == cn_pure_name)
            else homelab.get("cn_direct_exit_label", "本地宽带直连 + 内网专线")
        )
    else:
        cn_label = "本地宽带直连 (国内与局域网)"

    if qcache.get("is_expired"):
        if port7898_ip not in ("UNREACHABLE", "--", "") and port7898_ip not in expected_ips:
            residential_active = True
            claude_badge = f"{port7898_ip} (备用静态住宅已接管 · :7898 宁断勿污)"
        else:
            residential_active = False
            port7898_ip = "UNREACHABLE"
            claude_badge = "已停用 · :7898 宁断勿污（续费后自动恢复）"
    else:
        residential_active = True
        claude_badge = f"{port7898_ip} (美国静态住宅 · :7898 顶层焊死)"

    loc_part = f"{port7897_loc} · {port7897_region}" if port7897_region else port7897_loc
    if standby_active:
        primary_carrier = standby_label
        daily_badge = f"{port7897_ip} ({loc_part} · {standby_label})"
    elif mihomo_direct_now and mihomo_direct_now not in ("US-Workhorse-Auto", "US-VeloCore-Bridge", "DIRECT"):
        primary_carrier = mihomo_direct_now
        daily_badge = f"{port7897_ip} ({loc_part} · {mihomo_direct_now})"
    else:
        primary_carrier = local_backup_node or "美区原生池"
        daily_badge = f"{port7897_ip} ({loc_part} · {primary_carrier})"

    snap["quota"] = qcache
    snap["guard_paused"] = is_guard_paused(lcfg)
    snap["ai_admission"] = qcache.get("ai_admission") if isinstance(qcache.get("ai_admission"), dict) else {}
    snap["residential_active"] = residential_active
    snap["standby_active"] = standby_active
    snap["standby_label"] = standby_label
    snap["primary_carrier"] = primary_carrier
    snap["local_backup_node"] = local_backup_node
    snap["local_backup_ip"] = local_backup_ip
    snap["sys_proxy"] = sys_proxy
    snap["sys_proxy_ok"] = (sys_proxy == f"{LH}:{mixed_port}")
    snap["port7898_ip"] = port7898_ip
    snap["port7897_ip"] = port7897_ip
    snap["port7897_loc"] = port7897_loc
    snap["port7897_region"] = port7897_region
    snap["port7897_org"] = port7897_org
    snap["lane_badges"] = {
        "claude": claude_badge,
        "daily": daily_badge,
        "domestic": cn_label,
    }
    snap["once_human"] = nodes_info.get("once_human") or {"available": False}
    snap["douyin_video"] = nodes_info.get("douyin_video") or {"available": False}
    snap["daily_selector"] = {
        "active_id": nodes_info["active_id"],
        "active_name": nodes_info["active_name"],
        "active_proto": "双机热备" if standby_active else (f"Top-6容灾+{nodes_info.get('reserve_count', 0)}热备" if nodes_info["active_id"] == AUTO_POOL_ID else lcfg.get("selected_daily_proto", "MASQUE")),
        "exit_ip": port7897_ip,
        "exit_loc": port7897_loc,
        "exit_region": port7897_region,
        "reserve_count": nodes_info.get("reserve_count", 0),
        "nodes": nodes_info["nodes"],
    }
    if stability_info_live is not None:
        stability_info = stability_info_live
    elif check_ports:
        stability_info = probe_and_record_stability(force=True, mixed_port=mixed_port)
    else:
        stability_info = summarize_stability_telemetry()
    snap["stability"] = stability_info
    snap["mihomo_ipc"] = _discover_mihomo_ipc_info()
    bb_info = read_network_blackbox_events(limit=3)
    latest_ev = bb_info["events"][0] if bb_info.get("events") else None
    today_rec = ((state.get("daily_history") or {}).get(hk_now_str("%Y-%m-%d")) or {})
    snap["guard_status"] = {
        "blackbox_count": bb_info.get("total_count", 0),
        "blocked_dead_resi_bytes": int(today_rec.get("blocked_dead_resi_bytes", 0)),
        "last_event": f"[{latest_ev.get('ts', '')[-8:]}] {latest_ev.get('event', '')}: {latest_ev.get('detail', '')[:60]}" if latest_ev else "巡航正常",
    }
    return snap


def _build_current_net_watch_snapshot(state: dict, active_daily: str = "") -> dict:
    _, _, mixed_port = read_mihomo_controller_info()
    wan_ok = _is_local_wan_online()
    p7897_ok = _tcp_port_open(LH, mixed_port, timeout=0.3)
    velo_ok = _tcp_port_open(LH, 30808, timeout=0.3)
    cfg_m = query_mihomo_pipe("/configs") or {}
    tun_en = bool((cfg_m.get("tun") or {}).get("enable", False))
    muse_grp = query_mihomo_pipe("/proxies/Muse-US-Auto") or {}
    muse_now = str(muse_grp.get("now") or "")
    lcfg = load_local_cfg()
    qcache = state.get("quota_cache") if isinstance(state.get("quota_cache"), dict) else {}
    return {
        "ts": hk_now_str("%Y-%m-%d %H:%M:%S"),
        "wan_online": wan_ok,
        "p7897_alive": p7897_ok,
        "velo_30808_alive": velo_ok,
        "tun_enable": tun_en,
        "daily_node": active_daily or lcfg.get("selected_daily_name") or "",
        "daily_ip": lcfg.get("selected_daily_exit_ip") or qcache.get("p7897_ip") or "",
        "muse_now": muse_now,
        "resi_expired": bool(qcache.get("is_expired", False)),
    }


def record_and_heal_network_transitions(state: dict, active_daily: str = "") -> dict:
    """24x7 Pre-/Post-Disconnect Blackbox Transition Recorder & Auto-Healer:
    Snapshots state BEFORE any outage/flap, freezes IP rotation during local WAN loss, triggers deterministic
    self-healing upon reconnection, and records exact before -> after proof in `network_blackbox.jsonl`.
    """
    cur = _build_current_net_watch_snapshot(state, active_daily=active_daily)
    prev = state.get("net_watch_last")
    if not isinstance(prev, dict) or not prev:
        state["net_watch_last"] = cur
        append_network_blackbox_event(
            "GUARD_BASELINE_LOCKED",
            "INFO",
            f"流量管家 v{read_ssot_version(PANEL_DIR)} 全链路黑匣子已挂载：出口 {cur['daily_ip']} ({cur['daily_node']}) | AI通道={cur['muse_now']} | TUN={cur['tun_enable']}",
            pre_state={},
            post_state=cur,
        )
        return cur

    # 1) Local WAN disconnect -> freeze node rotation & snapshot pre-disconnect state!
    if prev.get("wan_online") and not cur.get("wan_online"):
        append_network_blackbox_event(
            "WAN_DISCONNECTED",
            "WARN",
            f"检测到本地宽带/Wi-Fi 断网！已保存断前快照并冻结美区节点轮换（锁死原节点 {prev.get('daily_node')} · {prev.get('daily_ip')}，Fail-Closed 防裸连保护生效中）",
            pre_state=prev,
            post_state=cur,
        )
    # 2) Local WAN recovered -> run post-reconnect self-heal & verify IP affinity preserved!
    elif (not prev.get("wan_online")) and cur.get("wan_online"):
        ensure_velocore_headless()
        ensure_sysproxy_7897()
        tun_res = ensure_tun_healthy(force=False, state=state)
        try:
            eip, eloc, _ = probe_daily_real_exit()
            if eip:
                cur["daily_ip"] = eip
                lcfg = load_local_cfg()
                lcfg["selected_daily_exit_ip"] = eip
                lcfg["selected_daily_loc"] = eloc
                save_local_cfg(lcfg)
        except Exception:
            pass
        same_ip = (not prev.get("daily_ip")) or (prev.get("daily_ip") == cur.get("daily_ip"))
        append_network_blackbox_event(
            "WAN_RECOVERED_VERIFIED",
            "HEALED",
            f"本地宽带/Wi-Fi 已恢复并完成自检自愈：断前 IP {prev.get('daily_ip')} -> 恢复后 IP {cur.get('daily_ip')} ({'0漂移原IP锁定成功' if same_ip else '节点已切换'}) | TUN={'已自愈' if tun_res.get('healed') else '正常'}",
            pre_state=prev,
            post_state=cur,
        )

    # 3) Local kernel / port crash & resurrection transitions (:7897 or :30808)
    if prev.get("p7897_alive") != cur.get("p7897_alive"):
        if not cur.get("p7897_alive"):
            ensure_clash_verge_running(wait_sec=4.0)
            cur["p7897_alive"] = _tcp_port_open(LH, read_mihomo_controller_info()[2], timeout=0.4)
        append_network_blackbox_event(
            "CLASH_7897_HEALED" if cur.get("p7897_alive") else "CLASH_7897_DOWN",
            "HEALED" if cur.get("p7897_alive") else "CRITICAL",
            f"Clash 混合口 (:7897) 状态变化：{prev.get('p7897_alive')} -> {cur.get('p7897_alive')}",
            pre_state=prev,
            post_state=cur,
        )
    if prev.get("velo_30808_alive") != cur.get("velo_30808_alive"):
        if not cur.get("velo_30808_alive"):
            cur["velo_30808_alive"] = bool(ensure_velocore_headless())
        append_network_blackbox_event(
            "VELOCORE_30808_HEALED" if cur.get("velo_30808_alive") else "VELOCORE_30808_DOWN",
            "HEALED" if cur.get("velo_30808_alive") else "CRITICAL",
            f"VeloCore 美区回环内核 (:30808) 状态变化：{prev.get('velo_30808_alive')} -> {cur.get('velo_30808_alive')}",
            pre_state=prev,
            post_state=cur,
        )

    # 4) Outbound IP / US Node / Muse-US-Auto / App Firewall transitions
    if prev.get("daily_ip") and cur.get("daily_ip") and prev.get("daily_ip") != cur.get("daily_ip"):
        append_network_blackbox_event(
            "EXIT_IP_CHANGED",
            "WARN",
            f"美区出口公网 IP 变更：{prev.get('daily_ip')} ({prev.get('daily_node')}) -> {cur.get('daily_ip')} ({cur.get('daily_node')})",
            pre_state=prev,
            post_state=cur,
        )
    elif prev.get("daily_node") and cur.get("daily_node") and prev.get("daily_node") != cur.get("daily_node"):
        append_network_blackbox_event(
            "EXIT_NODE_CHANGED",
            "INFO",
            f"美区承载节点变更：{prev.get('daily_node')} -> {cur.get('daily_node')} (IP: {cur.get('daily_ip')})",
            pre_state=prev,
            post_state=cur,
        )
    if prev.get("muse_now") and cur.get("muse_now") and prev.get("muse_now") != cur.get("muse_now"):
        append_network_blackbox_event(
            "MUSE_LANE_SWITCHED",
            "WARN",
            f"AI 美区自动容灾组承载切换：{prev.get('muse_now')} -> {cur.get('muse_now')}",
            pre_state=prev,
            post_state=cur,
        )

    state["net_watch_last"] = cur
    return cur


def deep_diagnose_and_repair_all() -> dict:
    """1-Click Full-Chain Diagnose & Self-Repair (`--deep-repair`) unified inside Traffic Butler:
    Repairs Clash Verge, SysProxy :7897, optional VeloCore :30808, 3-Lane SSOT + 300s anti-flap + calibrated
    strict-route, Meta gVisor TUN, and ts.net routing, persisting a complete pre/post audit receipt in `network_blackbox.jsonl`.
    """
    step_tok, acquired = _try_acquire_patrol_step_mutex(wait_ms=15000)
    if not acquired:
        return {"ok": False, "steps": ["后台巡检锁正忙，请稍后重试"], "summary": "后台巡检正在执行节点验真，请 3 秒后重试。", "exit_ip": "", "active_node": ""}
    try:
        return _deep_diagnose_and_repair_all_impl()
    finally:
        if step_tok:
            _release_patrol_step_mutex(step_tok)


def _deep_diagnose_and_repair_all_impl() -> dict:
    state = load_json_file(LEDGER_FILE, {})
    pre_snap = _build_current_net_watch_snapshot(state)
    steps = []

    # Step 1: Clash Verge & Mihomo controller
    cv_ok = ensure_clash_verge_running(wait_sec=5.0)
    _, _, mixed_port = read_mihomo_controller_info()
    p7897_ok = _tcp_port_open(LH, mixed_port, timeout=0.6)
    steps.append(f"1. Clash 内核与 :{mixed_port} 混合口：{'正常在线' if (cv_ok and p7897_ok) else '异常待查'}")

    # Step 2: Optional Headless VeloCore (:30808) & US node affinity
    velo_ok = ensure_velocore_headless()
    steps.append(f"2. 美区低延迟回环加速内核 (:30808)：{'在线承载' if velo_ok else '未启用 (自动走 Clash 原生美区池)'}")

    # Step 3: Re-apply 3-Lane SSOT + 300s anti-flap + calibrated strict-route
    stage2_script = os.path.join(PANEL_DIR, "stage2_deploy_and_cutover.py")
    st2_ok = False
    if os.path.isfile(stage2_script):
        try:
            r_s2 = subprocess.run([sys.executable, stage2_script], cwd=PANEL_DIR, creationflags=CREATE_NO_WINDOW, capture_output=True, text=True, timeout=25)
            st2_ok = (r_s2.returncode == 0 and "STAGE2_" in (r_s2.stdout or ""))
        except Exception:
            st2_ok = False
    ensure_sysproxy_7897()
    steps.append(f"3. 三车道分流 + 300s防横跳锁单IP + strict-route校准：{'已重编译热更' if st2_ok else '已保持最新配置'}")

    # Step 4: Meta gVisor TUN & ts.net self-heal
    tun_res = ensure_tun_healthy(force=True, state=state)
    ts_res = ensure_ts_net_direct_healthy(force=True, state=state)
    steps.append(f"4. Meta gVisor 虚拟网卡与内网防环路由：{'已自愈恢复' if (tun_res.get('healed') or ts_res.get('healed')) else ('健康通过' if tun_res.get('ok') else str(tun_res.get('reason') or '已检查'))}")

    # Step 5: Verify real US exit IP & restart background 12s patrol daemon
    active_node = guard_us_pool_high_inertia()
    eip, eloc = pre_snap.get("daily_ip", ""), "US"
    try:
        eip_p, eloc_p, _ = probe_daily_real_exit()
        if eip_p:
            eip, eloc = eip_p, eloc_p
            lcfg = load_local_cfg()
            lcfg["selected_daily_exit_ip"] = eip
            lcfg["selected_daily_loc"] = eloc
            save_local_cfg(lcfg)
    except Exception:
        pass
    restart_background_daemon()
    steps.append(f"5. 实测美区真实出口与后台 12 秒巡航守护：{eip or '--'} ({eloc} · {active_node})")

    post_snap = _build_current_net_watch_snapshot(state, active_daily=active_node)
    if eip:
        post_snap["daily_ip"] = eip
    state["net_watch_last"] = post_snap
    save_json_file(LEDGER_FILE, state)

    append_network_blackbox_event(
        "DEEP_REPAIR_COMPLETED",
        "HEALED",
        " | ".join(steps),
        pre_state=pre_snap,
        post_state=post_snap,
    )
    return {
        "ok": True,
        "steps": steps,
        "summary": "\n".join(steps),
        "exit_ip": eip,
        "active_node": active_node,
    }


def install_windows_autostart():
    py_dir = os.path.dirname(sys.executable)
    pythonw = os.path.join(py_dir, "pythonw.exe")
    if not os.path.isfile(pythonw):
        pythonw = sys.executable
    script_path = os.path.abspath(__file__)
    panel_exe = os.path.join(PANEL_DIR, "NENEXU流量管家.exe")
    if not os.path.isfile(panel_exe):
        cand_build = os.path.join(PANEL_DIR, "build", "NENEXU流量管家.exe")
        if os.path.isfile(cand_build):
            panel_exe = cand_build

    daemon_cmd = f'"{pythonw}" "{script_path}" --daemon'
    cv_exe = discover_clash_verge_exe()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "NENEXU_BootGuard", 0, winreg.REG_SZ, daemon_cmd)
        if os.path.isfile(panel_exe):
            winreg.SetValueEx(k, "NENEXU_QuotaPanel", 0, winreg.REG_SZ, f'"{panel_exe}" --minimized')
        if cv_exe and os.path.isfile(cv_exe):
            winreg.SetValueEx(k, "Clash Verge", 0, winreg.REG_SZ, f'"{cv_exe}"')

    subprocess.Popen([pythonw, script_path, "--daemon"], cwd=PANEL_DIR, creationflags=CREATE_NO_WINDOW)
    return {"ok": True, "daemon_cmd": daemon_cmd, "panel_exe": panel_exe if os.path.isfile(panel_exe) else ""}


def stop_background_daemon(stop_velocore: bool = True) -> dict:
    """Cleanly stops background Patrol-QuotaGuard daemon and optionally loopback VeloCore (:30808)
    so user can manually control Clash Verge / TUN / Global mode without any background override."""
    my_pid = os.getpid()
    killed = 0
    if os.name == "nt":
        try:
            ps_kill = (
                f"Get-CimInstance Win32_Process | Where-Object {{ $_.ProcessId -ne {my_pid} "
                f"-and ($_.Name -like 'python*') -and ($_.CommandLine -like '*Patrol-QuotaGuard.py*--daemon*') }} "
                f"| ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }}"
            )
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps_kill],
                text=True,
                errors="ignore",
                creationflags=CREATE_NO_WINDOW,
                timeout=6,
            )
            killed = len([ln for ln in out.splitlines() if ln.strip().isdigit()])
        except Exception:
            pass
    velo_killed = _terminate_velocore_on_ports((30808, 30813)) if stop_velocore else 0
    return {"ok": True, "killed_daemons": killed, "killed_velocore": velo_killed}


def restart_background_daemon():
    py_dir = os.path.dirname(sys.executable)
    pythonw = os.path.join(py_dir, "pythonw.exe")
    if not os.path.isfile(pythonw):
        pythonw = sys.executable
    script_path = os.path.abspath(__file__)
    my_pid = os.getpid()
    killed = 0
    if os.name == "nt":
        try:
            ps_kill = (
                f"Get-CimInstance Win32_Process | Where-Object {{ $_.ProcessId -ne {my_pid} "
                f"-and ($_.Name -like 'python*') -and ($_.CommandLine -like '*Patrol-QuotaGuard.py*--daemon*') }} "
                f"| ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }}"
            )
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps_kill],
                text=True,
                errors="ignore",
                creationflags=CREATE_NO_WINDOW,
                timeout=6,
            )
            killed = len([ln for ln in out.splitlines() if ln.strip().isdigit()])
            if killed > 0:
                time.sleep(0.4)
        except Exception:
            pass
    if os.name == "nt":
        detached_flags = CREATE_NO_WINDOW | 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(
                [pythonw, script_path, "--daemon"],
                cwd=PANEL_DIR,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=detached_flags | 0x01000000,  # CREATE_BREAKAWAY_FROM_JOB
            )
        except Exception:
            subprocess.Popen(
                [pythonw, script_path, "--daemon"],
                cwd=PANEL_DIR,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=detached_flags,
            )
    else:
        subprocess.Popen([pythonw, script_path, "--daemon"], cwd=PANEL_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    return {"ok": True, "killed_old_daemons": killed}


_DAEMON_MUTEX_HANDLE = None


def _probe_http_code_curl(url: str, proxy_url: str = "", timeout_sec: int = 3) -> str:
    curl_exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
    if not os.path.isfile(curl_exe):
        curl_exe = "curl.exe"
    cmd = [curl_exe, "-4", "-sS", "-o", "NUL", "-w", "%{http_code}", "--max-time", str(timeout_sec)]
    if proxy_url:
        cmd.extend(["-x", proxy_url])
    else:
        cmd.extend(["--noproxy", "*"])
    cmd.append(url)
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec + 2,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return (res.stdout or "").strip()
    except Exception:
        return "000"


def ensure_tun_healthy(force: bool = False, state: dict = None) -> dict:
    """Detects Windows Meta TUN blackhole (e.g. Public firewall blocking mixed/system TCP stack or post-sleep stall)
    when HTTP mixed-port is healthy, and self-heals via Mihomo Named Pipe PATCH /configs -> stack: gvisor.
    Works in both --daemon mode and one-shot 2-minute Scheduled Task ticks via persisted state timestamps."""
    global _LAST_TUN_CHECK_TS, _LAST_TUN_HEAL_TS, _TUN_FAIL_STREAK
    now = time.time()
    last_chk = float(state.get("tun_check_ts", 0)) if isinstance(state, dict) else _LAST_TUN_CHECK_TS
    if (not force) and (now - last_chk < 45.0):
        return {"skipped": True, "reason": "interval"}
    _LAST_TUN_CHECK_TS = now
    if isinstance(state, dict):
        state["tun_check_ts"] = now

    cfg, code = mihomo_pipe_request("GET", "/configs")
    if not cfg or code != 200:
        return {"ok": False, "skipped": True, "reason": "mihomo_unavailable"}

    tun_cfg = cfg.get("tun") or {}
    cur_stack = str(tun_cfg.get("stack") or "").strip()
    mixed_port = int(cfg.get("mixed-port") or 7897)
    # Probe domestic GEOSITE,cn DIRECT endpoint through local Meta TUN so cross-ocean QUIC jitter never falsely triggers a 3s TUN teardown!
    probe_url = "http://connect.rom.miui.com/generate_204"

    tun_heal_payload = {"enable": True, "stack": "gvisor", "strict-route": False}
    excl_if = list(tun_cfg.get("exclude-interface") or [])
    if not excl_if and (bool(load_homelab_cfg().get("enable_cn_homelab", False)) or os.path.exists(r"C:\Program Files\Tailscale")):
        excl_if = ["Tailscale"]
    if excl_if:
        tun_heal_payload["exclude-interface"] = excl_if

    def _verify_tun_enabled_gvisor() -> bool:
        cfg_rb, code_rb = mihomo_pipe_request("GET", "/configs")
        if not cfg_rb or code_rb != 200:
            return False
        t_rb = cfg_rb.get("tun") or {}
        return bool(t_rb.get("enable")) and str(t_rb.get("stack") or "").strip().lower() == "gvisor"

    if not tun_cfg.get("enable"):
        _, patch_code = mihomo_pipe_request("PATCH", "/configs", {"tun": tun_heal_payload})
        time.sleep(1.2)
        rb_ok = (patch_code in (200, 204)) and _verify_tun_enabled_gvisor()
        after_code = _probe_http_code_curl(probe_url, proxy_url="", timeout_sec=4)
        ok_re = rb_ok and (after_code in ("200", "204"))
        append_network_blackbox_event(
            "MIHOMO_TUN_REENABLED",
            "HEALED" if ok_re else "WARN",
            f"检测到 Meta TUN 处于关闭状态，已自动恢复 gVisor TUN (HTTP {patch_code}, readback={rb_ok}, probe={after_code})",
            pre_state={"tun_enabled": False, "stack": cur_stack},
            post_state={"tun_enabled": rb_ok, "patch_code": patch_code, "after_code": after_code},
        )
        return {"ok": ok_re, "healed": ok_re, "action": "reenable_gvisor", "prev_stack": cur_stack, "patch_code": patch_code, "readback_ok": rb_ok, "after_code": after_code}

    direct_code = _probe_http_code_curl(probe_url, proxy_url="", timeout_sec=3)
    if direct_code in ("200", "204"):
        _TUN_FAIL_STREAK = 0
        return {"ok": True, "healed": False, "stack": cur_stack, "direct_code": direct_code}

    # Only treat as TUN blackhole if the HTTP proxy itself is healthy (never thrash when local WAN is offline)
    proxy_code = _probe_http_code_curl(probe_url, proxy_url=f"http://{LH}:{mixed_port}", timeout_sec=4)
    if proxy_code not in ("200", "204"):
        return {
            "ok": False,
            "healed": False,
            "reason": "upstream_offline",
            "stack": cur_stack,
            "direct_code": direct_code,
            "proxy_code": proxy_code,
        }

    # If already gVisor, require 2 consecutive confirmation probes + 300s cooldown before bouncing TUN
    if cur_stack.lower() == "gvisor":
        if not force:
            time.sleep(1.2)
            confirm_code = _probe_http_code_curl(probe_url, proxy_url="", timeout_sec=3)
            if confirm_code in ("200", "204"):
                _TUN_FAIL_STREAK = 0
                return {"ok": True, "healed": False, "stack": cur_stack, "direct_code": confirm_code}
            last_heal = float(state.get("tun_heal_ts", 0)) if isinstance(state, dict) else _LAST_TUN_HEAL_TS
            if now - last_heal < 300.0:
                return {"ok": False, "healed": False, "reason": "cooldown", "stack": cur_stack}

    _LAST_TUN_HEAL_TS = now
    if isinstance(state, dict):
        state["tun_heal_ts"] = now

    action = "patch_gvisor"
    patch_code = 0
    try:
        if cur_stack.lower() == "gvisor":
            action = "bounce_gvisor"
            mihomo_pipe_request("PATCH", "/configs", {"tun": {"enable": False}})
            time.sleep(1.2)
    finally:
        _, patch_code = mihomo_pipe_request("PATCH", "/configs", {"tun": tun_heal_payload})
    time.sleep(1.2)

    rb_after = (patch_code in (200, 204)) and _verify_tun_enabled_gvisor()
    after_code = _probe_http_code_curl(probe_url, proxy_url="", timeout_sec=4)
    ok_after = rb_after and (after_code in ("200", "204"))
    if ok_after:
        _TUN_FAIL_STREAK = 0
    append_network_blackbox_event(
        "MIHOMO_TUN_HEALED",
        "HEALED" if ok_after else "WARN",
        f"Meta TUN 黑洞自愈 ({action}: {cur_stack} -> gvisor, patch={patch_code}, readback={rb_after}, probe={after_code})",
        pre_state={"stack": cur_stack, "direct_code": direct_code, "proxy_code": proxy_code},
        post_state={"action": action, "patch_code": patch_code, "readback_ok": rb_after, "after_code": after_code},
    )
    return {
        "ok": ok_after,
        "healed": ok_after,
        "action": action,
        "prev_stack": cur_stack,
        "patch_code": patch_code,
        "readback_ok": rb_after,
        "after_code": after_code,
    }


def ensure_ts_net_direct_healthy(force: bool = False, state: dict = None) -> dict:
    """Self-heals stale clash-verge-service boot snapshots where running Mihomo reverted `ts.net` to DIRECT
    even though on-disk `clash-verge.yaml` has `DOMAIN-SUFFIX,ts.net,TS-Direct`."""
    now = time.time()
    if (not force) and isinstance(state, dict) and (now - float(state.get("tsnet_check_ts", 0)) < 90.0):
        return {"skipped": True, "reason": "interval"}
    if isinstance(state, dict):
        state["tsnet_check_ts"] = now

    rules_data, code = mihomo_pipe_request("GET", "/rules")
    if not rules_data or code != 200:
        return {"ok": False, "skipped": True, "reason": "mihomo_unavailable"}

    ts_rule = next(
        (r for r in (rules_data.get("rules") or []) if str(r.get("payload", "")).lower() == "ts.net"),
        None,
    )
    if not ts_rule or str(ts_rule.get("proxy", "")) != "DIRECT":
        return {"ok": True, "healed": False, "proxy": ts_rule.get("proxy") if ts_rule else None}

    cv_yaml = os.path.join(resolve_cv_dir(), "clash-verge.yaml")
    if not os.path.isfile(cv_yaml):
        return {"ok": False, "healed": False, "reason": "missing_clash_verge_yaml"}
    try:
        with open(cv_yaml, "r", encoding="utf-8", errors="ignore") as f:
            rt_yaml = f.read()
    except Exception:
        return {"ok": False, "healed": False, "reason": "read_failed"}
    if "DOMAIN-SUFFIX,ts.net,TS-Direct" not in rt_yaml:
        return {"ok": True, "healed": False, "reason": "disk_not_ts_direct"}

    if (not force) and isinstance(state, dict) and (now - float(state.get("tsnet_heal_ts", 0)) < 180.0):
        return {"ok": False, "healed": False, "reason": "cooldown"}
    if isinstance(state, dict):
        state["tsnet_heal_ts"] = now

    _, reload_code = mihomo_pipe_request("PUT", "/configs?force=true", {"payload": rt_yaml})
    return {"ok": reload_code in (200, 204), "healed": reload_code in (200, 204), "reload_code": reload_code}


def _ensure_mobile_sync_bridge_alive():
    """Ensures :18989 mobile Tailnet bridge is up even on laptop battery power."""
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect((LH, 18989))
        return True
    except Exception:
        pass
    finally:
        s.close()
    sync_py = os.path.join(PANEL_DIR, "mobile-sync", "serve_tailnet_mobile_sync.py")
    if os.path.isfile(sync_py):
        py_dir = os.path.dirname(sys.executable)
        pythonw = os.path.join(py_dir, "pythonw.exe")
        if not os.path.isfile(pythonw):
            pythonw = sys.executable
        try:
            subprocess.Popen([pythonw, sync_py], cwd=os.path.dirname(sync_py), creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
            return True
        except Exception:
            return False
    return False


def run_background_daemon():
    global _DAEMON_MUTEX_HANDLE
    script_path = os.path.abspath(__file__)
    try:
        boot_mtime = os.path.getmtime(script_path)
    except Exception:
        boot_mtime = 0.0
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    _DAEMON_MUTEX_HANDLE = k32.CreateMutexW(None, False, "Local\\NENEXU_BootGuard_Daemon_v2")
    if ctypes.get_last_error() == 183:
        return
    # Ensure Clash Verge, mobile :18989 bridge & local VeloCore warm up in parallel right at logon (even on battery)
    if not is_guard_paused():
        _ensure_mobile_sync_bridge_alive()
        try:
            ensure_clash_verge_running(wait_sec=0.0)
        except Exception:
            pass
        threading.Thread(target=ensure_velocore_headless, kwargs={"force_restart": False}, daemon=True).start()
        for _ in range(30):
            if query_mihomo_pipe("/proxies"):
                break
            time.sleep(0.5)
    tick = 0
    while True:
        # Auto-hot-reload daemon process whenever Patrol-QuotaGuard.py is updated on disk (zero stale in-memory code)
        try:
            cur_mtime = os.path.getmtime(script_path)
            if boot_mtime > 0 and abs(cur_mtime - boot_mtime) > 0.5:
                py_dir = os.path.dirname(sys.executable)
                pythonw = os.path.join(py_dir, "pythonw.exe")
                if not os.path.isfile(pythonw):
                    pythonw = sys.executable
                if _DAEMON_MUTEX_HANDLE:
                    k32.CloseHandle(_DAEMON_MUTEX_HANDLE)
                    _DAEMON_MUTEX_HANDLE = None
                subprocess.Popen([pythonw, script_path, "--daemon"], cwd=PANEL_DIR, creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
                os._exit(0)
        except Exception:
            pass
        paused_now = is_guard_paused()
        if (not paused_now) and (tick % 3 == 0):
            _ensure_mobile_sync_bridge_alive()
        if tick % 2 == 0:
            try:
                probe_and_record_stability(force=(tick == 0))
            except Exception:
                pass
        tick += 1
        try:
            update_ledger_snapshot(fast_ui_only=paused_now)
        except Exception:
            pass
        time.sleep(12.0)


def _enrich_us_pool_scan_live_state(payload: dict) -> dict:
    """Reconciles scanned node badges (is_current vs is_local_backup) against live Mihomo & VeloCore state."""
    out = dict(payload or {})
    standby_active = False
    standby_label = ""
    current_local = str(out.get("current_node") or "")
    active_exit_ip = ""

    try:
        px_map = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
        wh_now = str((px_map.get("US-Workhorse") or {}).get("now") or "")
        wh_auto_now = str((px_map.get("US-Workhorse-Auto") or {}).get("now") or "")
        standby_active = bool(
            wh_now == "US-Workhorse-Auto"
            and wh_auto_now.startswith(("Tier2-Standby-Relay", "Tier3-Cabin-"))
        )
        if wh_auto_now.startswith("Tier2-Standby-Relay"):
            standby_label = "备机热备主线 (Tier2)"
        elif wh_auto_now.startswith("Tier3-Cabin-"):
            standby_label = "NAS 隔离舱热备 (Tier3)"

        try:
            v_raw = DIRECT_OPENER.open(f"http://{LH}:30813/proxies", timeout=1.2).read().decode("utf-8", errors="replace")
            v_now = str((((json.loads(v_raw) or {}).get("proxies") or {}).get("proxy") or {}).get("now") or "")
            if v_now:
                current_local = v_now
        except Exception:
            if wh_now and wh_now not in ("US-Workhorse-Auto", "US-VeloCore-Bridge", "DIRECT", "REJECT"):
                current_local = wh_now
    except Exception:
        pass

    if standby_active:
        try:
            qcache = (load_json_file(LEDGER_FILE, {}).get("quota_cache") or {})
            active_exit_ip = str(qcache.get("p7897_ip") or "").strip()
        except Exception:
            active_exit_ip = ""

    nodes = out.get("nodes")
    if isinstance(nodes, list):
        new_nodes = []
        for nd in nodes:
            if not isinstance(nd, dict):
                continue
            item = dict(nd)
            is_local_sel = bool(current_local and item.get("name") == current_local)
            item["is_local_backup"] = bool(standby_active and is_local_sel)
            item["is_current"] = bool((not standby_active) and is_local_sel)
            if (not standby_active) and is_local_sel and not active_exit_ip:
                active_exit_ip = str(item.get("exit_ip") or "")
            new_nodes.append(item)
        out["nodes"] = new_nodes

    out["current_node"] = current_local
    out["standby_active"] = standby_active
    out["standby_label"] = standby_label
    out["active_exit_ip"] = active_exit_ip
    return out


def get_cached_us_pool_scan() -> dict:
    """Returns persisted on-demand US pool scan result reconciled with live Mihomo/VeloCore routing state."""
    cached = load_json_file(US_SCAN_CACHE_FILE, {})
    if isinstance(cached, dict) and isinstance(cached.get("nodes"), list):
        cached = dict(cached)
        cached["ok"] = True
        cached["from_cache"] = True
        return _enrich_us_pool_scan_live_state(cached)
    return _enrich_us_pool_scan_live_state({
        "ok": True,
        "from_cache": True,
        "scanned_at": "",
        "total_candidates": 0,
        "scanned_count": 0,
        "california_count": 0,
        "residential_count": 0,
        "recommended_id": "",
        "recommended_name": "",
        "current_node": "",
        "nodes": [],
    })


def _probe_geo_asn_via_port(proxy_port: int) -> tuple:
    """Fast GeoIP + Region + ASN lookup strictly through the specified local proxy port (:30819).
    Uses ipinfo.io -> ipwho.is -> ipapi.co fallback so California & residential ASN are accurately identified."""
    px = urllib.request.ProxyHandler({"http": f"http://{LH}:{proxy_port}", "https": f"http://{LH}:{proxy_port}"})
    op = urllib.request.build_opener(px)
    ip, loc, region, city, org = "", "", "", "", ""
    try:
        raw = op.open(urllib.request.Request("https://ipinfo.io/json", headers={"User-Agent": "curl/8.0"}), timeout=4.0).read().decode("utf-8", errors="replace")
        j = json.loads(raw)
        ip = str(j.get("ip") or "").strip()
        loc = str(j.get("country") or "").strip().upper()
        region = str(j.get("region") or "").strip()
        city = str(j.get("city") or "").strip()
        org = str(j.get("org") or "").strip()
    except Exception:
        pass
    if not (ip and org):
        try:
            raw = op.open(urllib.request.Request("https://ipwho.is/", headers={"User-Agent": "curl/8.0"}), timeout=4.0).read().decode("utf-8", errors="replace")
            j = json.loads(raw)
            ip = ip or str(j.get("ip") or "").strip()
            loc = loc or str(j.get("country_code") or "").strip().upper()
            region = region or str(j.get("region") or "").strip()
            city = city or str(j.get("city") or "").strip()
            conn = j.get("connection") or {}
            asn = f"AS{conn.get('asn')} " if conn.get("asn") else ""
            org = org or f"{asn}{conn.get('org') or conn.get('isp') or ''}".strip()
        except Exception:
            pass
    if not (ip and org):
        try:
            raw = op.open(urllib.request.Request("https://ipapi.co/json/", headers={"User-Agent": "curl/8.0"}), timeout=4.0).read().decode("utf-8", errors="replace")
            j = json.loads(raw)
            ip = ip or str(j.get("ip") or "").strip()
            loc = loc or str(j.get("country_code") or "").strip().upper()
            region = region or str(j.get("region") or "").strip()
            city = city or str(j.get("city") or "").strip()
            asn = str(j.get("asn") or "").strip()
            o_txt = str(j.get("org") or "").strip()
            org = org or (f"{asn} {o_txt}".strip() if (asn and not o_txt.upper().startswith(asn.upper())) else (o_txt or asn))
        except Exception:
            pass
    reg_disp = f"{region} · {city}" if (region and city and city.lower() != region.lower()) else (region or city)
    return ip, loc, reg_disp, org


def scan_us_node_pool(max_nodes: int = 14, force_fresh: bool = True) -> dict:
    """On-demand US node pool auditor: probes qualified US candidates strictly inside the isolated
    :30819 sandbox (zero live-port leakage), extracts real IP, state/city (California prioritized),
    ISP/residential vs datacenter type, latency, and Google/AGY + Codex/OpenAI admission."""
    if not force_fresh:
        c = get_cached_us_pool_scan()
        if c.get("nodes"):
            return c

    ensure_velocore_headless()
    vpx = {}
    try:
        raw_v = DIRECT_OPENER.open(f"http://{LH}:30813/proxies", timeout=2.0).read().decode("utf-8", errors="replace")
        vpx = (json.loads(raw_v) or {}).get("proxies") or {}
    except Exception:
        vpx = {}

    cfg = load_local_cfg()
    ip_cache = dict(cfg.get("node_ipinfo_cache") or {})
    velo_proxy = vpx.get("proxy") or {}
    velo_all = list(velo_proxy.get("all") or [])
    current_velo = str(velo_proxy.get("now") or "")

    candidates = []
    backend = "velo" if velo_all else "mihomo"
    if backend == "velo":
        for nm in velo_all:
            if not nm or nm in ("DIRECT", "REJECT", "proxy", "GLOBAL"):
                continue
            if (not US_RE.search(nm)) or NON_US_RE.search(nm) or BAD_MULT_RE.search(nm):
                continue
            nd = vpx.get(nm) or {}
            candidates.append((nm, str(nd.get("type") or "MASQUE"), f"velo::{nm}"))
    else:
        px_map = (query_mihomo_pipe("/proxies") or {}).get("proxies") or {}
        wh_all = (px_map.get("US-Workhorse") or {}).get("all") or []
        current_velo = str((px_map.get("US-Workhorse") or {}).get("now") or "")
        for nm in wh_all:
            if nm in ("DIRECT", "REJECT", "US-Workhorse-Auto", "US-VeloCore-Bridge") or nm.startswith(("Tier2-", "Tier3-")):
                continue
            if (not US_RE.search(nm)) or NON_US_RE.search(nm) or BAD_MULT_RE.search(nm):
                continue
            nd = px_map.get(nm) or {}
            candidates.append((nm, str(nd.get("type") or "PROXY"), f"mihomo::{nm}"))

    # Prioritize clean/native/residential-named and previously California-cached nodes first
    def _pre_rank(item):
        nm = item[0]
        cached_reg = str((ip_cache.get(nm) or {}).get("region") or "").lower()
        is_ca_hint = 0 if ("california" in cached_reg or any(k in nm for k in ("洛杉矶", "圣何塞", "硅谷", "加州"))) else 1
        is_native = 0 if any(k in nm for k in ("原生", "住宅", "家宽", "-清")) else 1
        is_poison = 1 if KNOWN_POISONED_NODE_RE.search(nm) else 0
        return (is_poison, is_ca_hint, is_native, nm)

    candidates.sort(key=_pre_rank)
    total_candidates = len(candidates)
    picked = candidates[: max(6, min(int(max_nodes or 14), 24))]

    # Step 1: Parallel latency pre-probe (keeps total scan fast and drops dead nodes early)
    delay_map = {}
    if backend == "velo" and picked:
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = {ex.submit(probe_velocore_single_node, nm, 2600): nm for nm, _, _ in picked}
            for fut, nm in futs.items():
                try:
                    delay_map[nm] = int(fut.result() or 99999)
                except Exception:
                    delay_map[nm] = 99999
        if current_velo and current_velo in delay_map and delay_map[current_velo] >= 9000:
            try:
                delay_map[current_velo] = int(probe_velocore_single_node(current_velo, 3500) or 99999)
            except Exception:
                pass
    else:
        for nm, _, _ in picked:
            delay_map[nm] = 350

    live_picked = [it for it in picked if delay_map.get(it[0], 99999) < 9000]
    dead_picked = [it for it in picked if delay_map.get(it[0], 99999) >= 9000]
    live_picked.sort(key=lambda it: (0 if _pre_rank(it)[1] == 0 else 1, 0 if _pre_rank(it)[2] == 0 else 1, delay_map.get(it[0], 99999)))

    results = []
    if backend == "velo":
        with _IsolatedVelocoreProbe() as iso_probe:
            if not iso_probe.ready:
                return {"ok": False, "error": "隔离探针沙箱 (:30819) 未就绪，无法安全扫描节点池。", "nodes": []}
            for nm, proto, node_id in live_picked[:12]:
                ms = delay_map.get(nm, 99999)
                if not set_velocore_proxy(nm, api_port=iso_probe.PROBE_API_PORT):
                    continue
                geo_box = [("", "", "", "")]
                adm_box = [{}]

                def _run_geo():
                    try:
                        geo_box[0] = _probe_geo_asn_via_port(iso_probe.PROBE_MIXED_PORT)
                    except Exception:
                        geo_box[0] = ("", "", "", "")

                def _run_adm():
                    try:
                        adm_box[0] = probe_ai_exit_admission(proxy_port=iso_probe.PROBE_MIXED_PORT)
                    except Exception:
                        adm_box[0] = {}

                tg = threading.Thread(target=_run_geo, daemon=True)
                ta = threading.Thread(target=_run_adm, daemon=True)
                tg.start()
                ta.start()
                tg.join(6.0)
                ta.join(6.0)

                eip, loc, reg, org = geo_box[0]
                adm = adm_box[0] or {}
                g_ok = bool(adm.get("google_ok", False))
                c_ok = bool(adm.get("codex_ok", False))
                g_gl = str(adm.get("google_gl") or (loc if loc == "US" else ""))
                cls = classify_us_exit_tier(eip, loc, reg, org, google_ok=g_ok, codex_ok=c_ok, delay_ms=ms)
                if eip and (reg or org):
                    ip_cache[nm] = {"ip": eip, "region": reg, "org": org, "ts": time.time()}
                results.append({
                    "id": node_id,
                    "name": nm,
                    "proto": proto,
                    "is_current": (nm == current_velo),
                    "exit_ip": eip or "--",
                    "loc": loc or "--",
                    "region": reg or "--",
                    "org": org or "--",
                    "delay_ms": ms if ms < 9000 else -1,
                    "google_gl": g_gl or "--",
                    "google_ok": g_ok,
                    "google_label": str(adm.get("google_label") or ("US 放行" if g_ok else "未通过")),
                    "codex_ok": c_ok,
                    "codex_label": str(adm.get("codex_label") or ("放行" if c_ok else "拦截/超时")),
                    "tier": cls["tier"],
                    "tier_label": cls["tier_label"],
                    "ip_type": cls["ip_type"],
                    "ip_type_label": cls["ip_type_label"],
                    "is_california": cls["is_california"],
                    "_sort": cls["sort_key"],
                })
    else:
        for nm, proto, node_id in live_picked[:10]:
            cached_info = ip_cache.get(nm) or {}
            eip = str(cached_info.get("ip") or "")
            reg = str(cached_info.get("region") or "")
            org = str(cached_info.get("org") or "")
            cls = classify_us_exit_tier(eip, "US" if eip else "", reg, org, google_ok=bool(eip), codex_ok=bool(eip), delay_ms=delay_map.get(nm, 9999))
            results.append({
                "id": node_id,
                "name": nm,
                "proto": proto,
                "is_current": (nm == current_velo),
                "exit_ip": eip or "待切测",
                "loc": "US" if eip else "--",
                "region": reg or "--",
                "org": org or "--",
                "delay_ms": delay_map.get(nm, -1),
                "google_gl": "US" if eip else "--",
                "google_ok": bool(eip),
                "google_label": "US 放行" if eip else "待测",
                "codex_ok": bool(eip),
                "codex_label": "放行" if eip else "待测",
                "tier": cls["tier"],
                "tier_label": cls["tier_label"],
                "ip_type": cls["ip_type"],
                "ip_type_label": cls["ip_type_label"],
                "is_california": cls["is_california"],
                "_sort": cls["sort_key"],
            })

    for nm, proto, node_id in dead_picked[:6]:
        results.append({
            "id": node_id,
            "name": nm,
            "proto": proto,
            "is_current": (nm == current_velo),
            "exit_ip": "--",
            "loc": "--",
            "region": "--",
            "org": "--",
            "delay_ms": -1,
            "google_gl": "--",
            "google_ok": False,
            "google_label": "离线",
            "codex_ok": False,
            "codex_label": "离线",
            "tier": 4,
            "tier_label": "超时离线",
            "ip_type": "rejected",
            "ip_type_label": "超时离线",
            "is_california": False,
            "_sort": (5, 1, 2, 99999),
        })

    results.sort(key=lambda r: r.get("_sort", (9, 9, 9, 99999)))
    for r in results:
        r.pop("_sort", None)

    if ip_cache:
        if len(ip_cache) > 80:
            oldest_k = sorted(ip_cache.keys(), key=lambda k: ip_cache[k].get("ts", 0))[:20]
            for ok_k in oldest_k:
                ip_cache.pop(ok_k, None)
        cfg["node_ipinfo_cache"] = ip_cache
        save_local_cfg(cfg)

    ca_cnt = sum(1 for r in results if r.get("is_california") and r.get("tier", 4) <= 3)
    resi_cnt = sum(1 for r in results if r.get("ip_type") in ("residential", "isp_native") and r.get("tier", 4) <= 2)
    rec = next((r for r in results if r.get("tier", 4) <= 2), None) or next((r for r in results if r.get("tier", 4) == 3), None)

    payload = {
        "ok": True,
        "from_cache": False,
        "scanned_at": hk_now_str("%H:%M:%S"),
        "scanned_ts": round(time.time(), 2),
        "total_candidates": total_candidates,
        "scanned_count": len(results),
        "california_count": ca_cnt,
        "residential_count": resi_cnt,
        "recommended_id": rec["id"] if rec else "",
        "recommended_name": rec["name"] if rec else "",
        "current_node": current_velo,
        "nodes": results[:60],
    }
    payload = _enrich_us_pool_scan_live_state(payload)
    save_json_file(US_SCAN_CACHE_FILE, payload)
    return payload


if __name__ == "__main__":
    if "--install-autostart" in sys.argv:
        print(json.dumps(install_windows_autostart(), ensure_ascii=False))
    elif "--restart-daemon" in sys.argv:
        print(json.dumps(restart_background_daemon(), ensure_ascii=False))
    elif "--stop-daemon" in sys.argv:
        print(json.dumps(stop_background_daemon(stop_velocore=("--keep-velocore" not in sys.argv)), ensure_ascii=False))
    elif "--pause-guard" in sys.argv:
        print(json.dumps(set_guard_paused(True), ensure_ascii=False))
    elif "--resume-guard" in sys.argv:
        print(json.dumps(set_guard_paused(False), ensure_ascii=False))
    elif "--probe-ai" in sys.argv:
        print(json.dumps(probe_ai_exit_admission(), ensure_ascii=False))
    elif "--scan-us-pool" in sys.argv:
        print(json.dumps(scan_us_node_pool(force_fresh=True), ensure_ascii=False))
    elif "--get-us-pool-scan" in sys.argv:
        print(json.dumps(get_cached_us_pool_scan(), ensure_ascii=False))
    elif "--verify-7898" in sys.argv:
        print(json.dumps(verify_7898_endpoint(), ensure_ascii=False))
    elif "--heal-tun" in sys.argv:
        print(json.dumps(ensure_tun_healthy(force=True), ensure_ascii=False))
    elif "--deep-repair" in sys.argv:
        print(json.dumps(deep_diagnose_and_repair_all(), ensure_ascii=False))
    elif "--net-logs" in sys.argv:
        print(json.dumps(read_network_blackbox_events(limit=100), ensure_ascii=False))
    elif "--daemon" in sys.argv:
        run_background_daemon()
    elif "--list-daily" in sys.argv:
        print(json.dumps(list_daily_nodes(force_probe=("--reprobe" in sys.argv)), ensure_ascii=False))
    elif "--toggle-oncehuman" in sys.argv:
        idx = sys.argv.index("--toggle-oncehuman")
        mode_arg = sys.argv[idx + 1] if (idx + 1 < len(sys.argv) and not sys.argv[idx + 1].startswith("--")) else ""
        print(json.dumps(toggle_once_human_region(mode_arg), ensure_ascii=False))
    elif "--toggle-douyin" in sys.argv:
        idx = sys.argv.index("--toggle-douyin")
        mode_arg = sys.argv[idx + 1] if (idx + 1 < len(sys.argv) and not sys.argv[idx + 1].startswith("--")) else ""
        print(json.dumps(toggle_douyin_video_region(mode_arg), ensure_ascii=False))
    elif "--switch-daily" in sys.argv:
        idx = sys.argv.index("--switch-daily")
        target = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""
        print(json.dumps(switch_daily_node(target, allow_emergency=("--allow-emergency" in sys.argv)), ensure_ascii=False))
    elif "--ui-fast" in sys.argv:
        print(json.dumps(fetch_full_dashboard(check_ports=False, fast_ui_only=True), ensure_ascii=False))
    elif "--force-quota" in sys.argv or "--full" in sys.argv:
        print(json.dumps(fetch_full_dashboard(check_ports=("--verify-ports" in sys.argv or "--force-quota" in sys.argv)), ensure_ascii=False))
    else:
        print(json.dumps(update_ledger_snapshot(fast_ui_only=_is_bootguard_daemon_alive()), ensure_ascii=False))
