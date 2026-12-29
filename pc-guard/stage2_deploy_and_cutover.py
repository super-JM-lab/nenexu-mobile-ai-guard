#!/usr/bin/env python3
"""
NENEXU PC 3-Lane SSOT Compiler & Live Hot-Reload Engine (Universal Cleanroom Edition)
- Zero hardcoded Windows usernames, profile UIDs, personal airport passwords, or private homelab IPs.
- Auto-discovers `%APPDATA%\\io.github.clash-verge-rev.clash-verge-rev\\profiles.yaml` residential & daily profiles, plus headless `NetGuard` mihomo config.yaml.
- Supports optional gitignored `us_workhorse_nodes.json` / `local_workhorse_nodes.json` and `local_homelab.json`.
- Locks `:7898` (Claude) at top priority above all domestic rules, decouples Mainland-GeoIP signaling (`xiaohongshu.com` / `xhslink.com` -> `CN-Mainland-Geo` fail-closed without `HK_DIRECT` fallback) from high-bandwidth domestic CDNs (`xhscdn.com` / `douyin.com` / `taobao.com` -> `CN-Domestic`), locks HK banking/gov/life (`*.hk` -> `HK-Finance-Lock`), and routes developer/SaaS/camera/gaming bookmarks (`github.com` / `canva.com` / `nikonimglib.com`) via GFW-aware `Global-Direct-First`.
"""
import ctypes
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import winreg

PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
if PANEL_DIR not in sys.path:
    sys.path.insert(0, PANEL_DIR)
from ai_exit_policy import (  # noqa: E402
    BAD_MULT_RE,
    NON_US_RE,
    POISONED_NODE_RE,
    RESI_RE,
    US_RE,
    US_RESI_BRAND_RE,
    export_js_regex_declarations,
    is_qualified_1x_us_proxy_name,
    is_qualified_us_resi_proxy_name,
    read_ssot_version,
)

LH = "127." + "0.0.1"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _read_utf8(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as rf:
        return rf.read()


def _write_utf8(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as wf:
        wf.write(text)


DEFAULT_TUN_EXCLUDES = [
    "100.64.0.0/10",
    "192.168.0.0/16",
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "223.5.5.5/32",
    "119.29.29.29/32",
]

PROBE_ECHO_DOMAINS = (
    "ip138.com",
    "ip.cn",
    "ipw.cn",
    "ipip.net",
    "cip.cc",
    "ping0.cc",
    "ipchaxun.com",
    "speedtest.cn",
    "realip.cc",
    "vore.top",
    "ip.sb",
    "ipwho.is",
    "net.coffee",
    "cleanip.io",
)

PC_CORE_AI_DNS_DOMAINS = (
    "openai.com", "chatgpt.com", "oaistatic.com", "oaiusercontent.com", "sora.com",
    "auth0.com", "arkoselabs.com", "statsig.com", "statsigapi.net", "featuregates.org",
    "gemini.google.com", "gemini.google", "bard.google.com", "aistudio.google.com",
    "makersuite.google.com", "generativeai.google", "ai.google.dev",
    "notebooklm.google.com", "notebooklm.google", "antigravity.google",
    "jules.google.com", "labs.google", "deepmind.com", "deepmind.google",
    "generativelanguage.googleapis.com", "proactivebackend-pa.googleapis.com",
    "signaler-pa.googleapis.com", "robin-pa.googleapis.com", "robinfrontend-pa.googleapis.com",
    "clients6.google.com", "alkalimakersuite-pa.googleapis.com", "gemini-pa.googleapis.com",
    "googleapis.com", "google.com", "google.com.hk", "gstatic.com", "googleusercontent.com",
    "accounts.google.com", "oauth2.googleapis.com", "ogs.google.com",
    "x.ai", "grok.com", "perplexity.ai", "pplx.ai",
    "cursor.com", "cursor.sh", "cursorapi.com", "windsurf.com", "codeium.com",
    "githubcopilot.com", "copilot-proxy.githubusercontent.com",
    "notion.so", "notion.site", "ai",
)

MAINLAND_GEO_DOMAINS = (
    # Mainland-only original web & shortlinks (image/video CDN xhscdn.com stays local CN-Domestic DIRECT)
    "xiaohongshu.com",
    "xiaohongshu.net",
    "xhslink.com",
    # Mainland Government, E-Tax (etax.*.chinatax.gov.cn), Enterprise Credit, Copyright & Statutory Portals
    # Prevents overseas/HK Geo-WAF blocks (e.g. HTTP 521 / 403 / slider loops) while traveling globally
    "gov.cn",
    "chinatax.gov.cn",
    "gdzwfw.gov.cn",
    "gsxt.gov.cn",
    "creditchina.gov.cn",
    "ccopyright.com.cn",
    "ccopyright.com",
    "pbccrc.org.cn",
    "singlewindow.cn",
    "12306.cn",
    "12306.com",
    "chsi.com.cn",
    "chsi.cn",
    "neea.edu.cn",
    "chinacourt.org",
    # Mainland-only SafeLine WAF game-card storefronts (blocks both US & HK IPs with 403 Access Forbidden; requires Mainland exit + chaitin.cn/com challenge IP affinity)
    "xlkshop.com",
    "xyys.com",
    "bjyouzhixin.cn",
    "chaitin.cn",
    "chaitin.com",
    "222sim.com",
    "lanlanfaka.com",
    "xyigame.com",
)

MAINLAND_GEO_PROCS = (
    # Mainland Natural-Person / Corporate E-Tax & Customs Desktop Clients
    "Servyoubgup.exe",
    "ntax.exe",
    "etax.exe",
    "ChinaportClient.exe",
)

HK_FINANCE_LOCK_DOMAINS = (
    # Hong Kong Banking, Virtual Banks, e-Wallets, Brokerages, Crypto, Gov (*.hk / gov.hk), Jobs & Local Life
    # Placed AFTER CN_DOMESTIC_EXTRA_DOMAINS (jd.hk) and explicit google.com.hk -> US-Workhorse guard
    "hsbc.com.hk",
    "hsbc.com",
    "payme.hsbc",
    "bochk.com",
    "hangseng.com",
    "sc.com",
    "dbs.com",
    "za.group",
    "welab.bank",
    "mox.com",
    "livi.com",
    "airstarbank.com",
    "fusionbank.com",
    "alipayhk.com",
    "octopuscards.com",
    "binance.com",
    "bnbstatic.com",
    "okx.com",
    "okex.com",
    "coinmarketcap.com",
    "futunn.com",
    "futuhk.com",
    "longbridge.hk",
    "longportapp.com",
    "jobsdb.com",
    "hkstp.org",
    "hkslash.com",
    "hktvmall.com",
    "openrice.com",
    "28hse.com",
    "lihkg.com",
    "hk01.com",
    "scmp.com",
    "ifabu.vip",
    "libfabu.com",
    "gov.hk",
    "hk",
)

YOUTUBE_GLOBAL_DOMAINS = (
    "youtube.com",
    "googlevideo.com",
    "ytimg.com",
    "youtu.be",
    "gvt1.com",
    "gvt2.com",
    "gvt3.com",
    "ggpht.com",
    "youtubei.googleapis.com",
    # Overseas Gaming Platforms, Storefronts & Cloudflare-Protected Game Wiki Databases
    # (0ms local residential ISP direct in HK/Overseas avoids AWS datacenter 403/Turnstile & preserves HKD store region; auto-failovers to HK Home / US inside Mainland)
    "steampowered.com",
    "steamcommunity.com",
    "steamstatic.com",
    "steamdb.info",
    "epicgames.com",
    "unrealengine.com",
    "itch.io",
    "itch.zone",
    "onstove.com",
    "mangot5.com",
    "twitch.tv",
    "ttvnw.net",
    "jtvnw.net",
    "escapefromtarkov.com",
    "icy-veins.com",
    "mobalytics.gg",
    "maxroll.gg",
    "wowhead.com",
    "light.gg",
    "diablo.trade",
    "diablobuilds.com",
    "d2core.com",
    "d2gunsmith.com",
    "bungie.net",
    "poe.ninja",
    "pathofexile.com",
    "battle.net",
    "blizzard.com",
    # Developer, Cloud, Design, Camera/Optics & Overseas Social Bookmarks
    # (Probed via youtube.com/generate_204: 1000Mbps HK fiber direct in HK/Overseas -> 3x faster GitHub/Canva, auto-failovers to HK Home / US inside Mainland)
    "github.com",
    "githubusercontent.com",
    "githubassets.com",
    "npmjs.com",
    "git-scm.com",
    "docker.com",
    "docker.io",
    "ghcr.io",
    "quay.io",
    "cloudflare.com",
    "dynadot.com",
    "vercel.com",
    "vercel.app",
    "nodeseek.com",
    "v2ex.com",
    "stackoverflow.com",
    "ollama.com",
    "chat.qwen.ai",
    "canva.com",
    "figma.com",
    "nikonimglib.com",
    "nikon.com",
    "nikonpc.com",
    "photo-toolbox.com",
    "photosynthesis.co.nz",
    "lenstip.com",
    "petapixel.com",
    "photographylife.com",
    "wikipedia.org",
    "wikimedia.org",
    "investopedia.com",
    "linkedin.com",
    "meetup.com",
    "f6s.com",
    "carousell.sg",
    "speedtest.net",
    "whatsapp.com",
    "whatsapp.net",
    "wa.me",
    "telegram.org",
    "t.me",
    "discord.com",
    "discordapp.com",
    "discordapp.net",
    # Orca AI coding workbench cloud relay / mobile push / auth (0ms HK direct, auto-failover in Mainland)
    "orca.dev",
    "onorca.dev",
)

DOUYIN_VIDEO_DOMAINS = (
    # Dedicated Douyin video/live/PCDN lane (decoupled from CN-Domestic so HK peak can route via GZ pure exit without affecting Netdisk/Qianniu/WeChat)
    "douyin.com", "iesdouyin.com", "douyinvod.com", "douyincdn.com", "douyinpic.com", "douyinstatic.com",
    "douyinliving.com", "douyinec.com", "douyinact.com", "douyinfe.com", "idouyinvod.com",
    "zjcdn.com", "bytefcdnrd.com", "smtcdns.com", "ctcdn.com.cn", "jomodns.com",
    "toutiaovod.com", "huoshanvod.com", "ixiguavod.com", "bdxiguavod.com", "volcvideo.com",
)

DOUYIN_VIDEO_PROCS = (
    "douyin.exe", "douyin_tray.exe", "douyin_guard.exe", "webcast_mate.exe", "MediaSDK_Server.exe",
)

CN_DOMESTIC_EXTRA_DOMAINS = (
    # Domestic E-Commerce, Cross-Border Settlement, E-Contract & Qianniu Seller Ecosystem (prevents WebView2 child frames from leaking to US IP)
    "taobao.com", "tmall.com", "alicdn.com", "alibaba.com", "1688.com",
    "aliyun.com", "aliyuncs.com", "alibabacloud.com", "mmstat.com", "tbcache.com",
    "alipay.com", "alipayobjects.com", "dingtalk.com",
    "jd.com", "360buyimg.com", "jd.hk", "pinduoduo.com", "yangkeduo.com",
    "pingpongx.com", "esign.cn", "fadada.com",
    # Domestic Office, University, Social & Shared ByteDance Non-Douyin CDNs (Douyin itself routes via dedicated Douyin-Video lane)
    "feishu.cn", "feishu.net", "larksuite.com", "larkoffice.com",
    "kdocs.cn", "wps.cn", "wps.com", "jnu.edu.cn", "pkmer.cn", "baicizhan.com",
    "zijieapi.com", "amemv.com", "bdurl.net", "snssdk.com", "pstatp.com", "searchpstatp.com",
    "byteimg.com", "bytedance.com", "bytegecko.com", "bytegoofy.com", "bytescm.com", "bytetos.com",
    "bytecdntp.com", "bytedcdn.com", "byted-static.com", "byteeffecttos.com",
    "bytehwm.com", "bytetcc.com", "bytednsdoc.com", "bytevcloudapi.com", "ibytedapm.com",
    "yhgfb-cn-static.com", "applogcdn.com",
    "ecombdimg.com", "ecombdstatic.com", "ecombdapi.com",
    "toutiaostatic.com", "toutiaoimg.com",
    "huoshanimg.com", "huoshanstatic.com",
    "ixigua.com", "bdxiguastatic.com", "bdxiguaimg.com",
    "volccdn.com", "volcimagex.com", "ndcpp.com", "feelgood.cn", "jianying.com",
    "xhscdn.com", "kuaishou.com", "yximgs.com",
    "qq.com", "foxmail.com", "gtimg.com", "myqcloud.com", "qpic.cn", "weibo.com", "zhihu.com", "baidu.com", "bdstatic.com",
    # Domestic Chinese LLM & Creator Platforms (zero 250ms US detour)
    "deepseek.com", "kimi.com", "doubao.com", "volces.com", "volcengine.com",
    "tongyi.com", "qianwen.com", "minimaxi.com", "hailuoai.com", "baichuan-ai.com", "stepfun.com",
    "coze.cn", "trae.cn", "bochaai.com", "xiaomimimo.com", "vidu.com",
    # Domestic Email, Game Trading Platforms & Official Mainland Game Portals using .com/.net (prevents US-IP connection drop & account-trading fraud risk control)
    "163.com", "126.com", "126.net", "yeah.net", "netease.com",
    "pxb7.com", "pzds.com", "dd373.com", "5173.com", "7881.com", "huanhaoba.com", "jiaoyimao.com",
    "cunxin.com", "diufeng.cn", "mengmianren.com", "cehaoma.com",
    "xd.com", "mihoyo.com", "miyoushe.com", "gamersky.com", "3dmgame.com", "ali213.net", "ngabbs.com",
)

CN_DOMESTIC_EXTRA_PROCS = (
    # Qianniu Seller Workbench & Alibaba Guard Suite
    "AliWorkbench.exe", "AliRender.exe", "AliApp.exe", "Qianniu.exe",
    "AlibabaProtect.exe", "AlibabaProtectCon.exe", "AliProtectUpdate.exe",
    # Domestic Office, IM, Media, Input, Hardware Peripherals & Cloud Drives (Douyin procs route via DOUYIN_VIDEO_PROCS)
    "Feishu.exe", "Lark.exe", "DingTalk.exe", "wps.exe", "wpscloudsvr.exe",
    "Doubao.exe", "ImeService.exe", "jimeng-novel.exe", "JianyingPro.exe",
    "qianwen.exe", "yuanbao.exe", "stepfun-desktop.exe", "WXRead.exe",
    "BaiduNetdisk.exe", "BaiduNetdiskHost.exe", "baidunetdiskhost.exe", "BaiduNetdiskUnite.exe", "YunDetectService.exe",
    "NetdiskAIPhoto.exe", "Billfish.exe", "PotPlayerMini64.exe",
    "WeChat.exe", "WeChatAppEx.exe", "Weixin.exe",
    "WXWork.exe", "WXWorkWeb.exe", "WXDrive.exe", "wecom-agent.exe", "WeMail.exe", "WeMailNode.exe",
    "wetype_renderer.exe", "wetype_server.exe", "wetype_update.exe",
    "QQ.exe", "TIM.exe", "cloudmusic.exe",
    "quark.exe", "quark_swap_util.exe", "Thunder.exe",
    "HnOfficeCenterTray.exe", "HnCloudService.exe", "HonorConnect.exe", "MagicRingService.exe",
    "Godox.exe",
)

HTTPDNS_BLOCK_RULES = (
    "DOMAIN,httpdns.baishancloud.com,REJECT",
    "DOMAIN,httpdns-sc.aliyuncs.com,REJECT",
    "IP-CIDR,119.29.29.98/32,REJECT,no-resolve",
    "IP-CIDR,119.29.29.99/32,REJECT,no-resolve",
)

# Prevents 300-400MB Claude Desktop MSIX/BITS auto-updates (svchost.exe -> downloads.claude.ai) & telemetry from burning 200G residential quota
CLAUDE_QUOTA_SHIELD_RULES = (
    "DOMAIN,downloads.claude.ai,US-Workhorse",
    "DOMAIN,downloads.anthropic.com,US-Workhorse",
    "DOMAIN,a-cdn.anthropic.com,US-Workhorse",
    "DOMAIN-SUFFIX,sentry.io,REJECT",
    "DOMAIN-SUFFIX,datadoghq.com,REJECT",
)

# Rule 0 anti-deadlock bypass so Clash Verge TUN/Fake-IP never traps Tailscale control plane or 100.64.0.0/10 at boot
TAILSCALE_FAKE_IP_FILTER = (
    "+.tailscale.com",
    "+.tailscale.io",
    "+.ts.net",
    "controlplane.tailscale.com",
    "log.tailscale.io",
    "login.tailscale.com",
)

TAILSCALE_RULE0_DIRECT = (
    "PROCESS-NAME,tailscaled.exe,DIRECT",
    "PROCESS-NAME,tailscale.exe,DIRECT",
    "PROCESS-NAME,tailscale-ipn.exe,DIRECT",
    "DOMAIN-SUFFIX,tailscale.com,DIRECT",
    "DOMAIN-SUFFIX,tailscale.io,DIRECT",
)


def load_json_opt(path, default):
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def resolve_cv_dir() -> str:
    appdata = os.environ.get("APPDATA", "")
    candidates = [
        os.path.join(appdata, "io.github.clash-verge-rev.clash-verge-rev"),
        os.path.join(appdata, "io.github.clash-verge-rev"),
    ]
    for c in candidates:
        if c and os.path.isdir(c):
            return c
    return candidates[0]


def parse_clash_verge_profiles(cv_dir: str) -> dict:
    pfile = os.path.join(cv_dir, "profiles.yaml")
    result = {
        "current_uid": "",
        "resi_item": None,
        "other_remote_items": [],
        "script_files": ["Script.js"],
    }
    if not os.path.isfile(pfile):
        return result

    raw = _read_utf8(pfile)
    m_cur = re.search(r"(?m)^current:\s*(\S+)", raw)
    if m_cur:
        result["current_uid"] = m_cur.group(1).strip("'\"")

    blocks = re.split(r"(?m)^-\s+uid:\s*", raw)
    items = []
    for blk in blocks[1:]:
        lines = blk.splitlines()
        uid = lines[0].strip().strip("'\"")
        body = "\n".join(lines[1:])
        def _field(key):
            m = re.search(rf"(?m)^\s*{key}:\s*(.+)$", body)
            if not m:
                return ""
            val = m.group(1).strip().strip("'\"")
            return "" if val == "null" else val
        it = {
            "uid": uid,
            "type": _field("type"),
            "name": _field("name"),
            "desc": _field("desc"),
            "file": _field("file"),
            "url": _field("url"),
            "script_uid": "",
        }
        m_sc = re.search(r"(?ms)^\s*option:\s*\n(?:^\s+\S.*\n)*?^\s+script:\s*(\S+)", body)
        if m_sc:
            sc_val = m_sc.group(1).strip().strip("'\"")
            if sc_val and sc_val != "null":
                it["script_uid"] = sc_val
        items.append(it)

    uid_to_item = {it["uid"]: it for it in items}
    remotes = [it for it in items if it["type"] in ("remote", "local") and it["file"].endswith((".yaml", ".yml"))]

    resi = None
    for it in remotes:
        hay = f"{it['name']} {it['desc']} {it['url']}"
        if RESI_RE.search(hay):
            resi = it
            break
    if not resi and result["current_uid"] in uid_to_item:
        cand = uid_to_item[result["current_uid"]]
        if cand in remotes:
            resi = cand
    if not resi and remotes:
        resi = remotes[0]

    result["resi_item"] = resi
    if resi:
        result["other_remote_items"] = [it for it in remotes if it["uid"] != resi["uid"]]
        sc_uid = resi.get("script_uid", "")
        if sc_uid:
            sc_file = uid_to_item.get(sc_uid, {}).get("file") or f"{sc_uid}.js"
            if sc_file not in result["script_files"]:
                result["script_files"].append(sc_file)

    return result


def _unquote_yaml_scalar_str(val: str) -> str:
    s = str(val or "").strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        return s[1:-1].strip()
    if " #" in s:
        s = s.split(" #", 1)[0].strip()
    return s


def extract_inline_proxy_lines(yaml_text: str):
    """Losslessly extracts proxy blocks from BOTH inline `- { name: ... }` and arbitrary multi-line Clash YAML
    (preserving 0-indent items, `alpn:` YAML slices, inline `{...}` flow maps, and deep `ws-opts.headers.Host` blocks)."""
    out = []
    lines = yaml_text.splitlines()
    in_proxies = False
    item_indent = None
    cur_raw_lines = []

    def _flush_raw_item(raw_lines, base_indent):
        if not raw_lines:
            return
        first_s = raw_lines[0].strip()
        if len(raw_lines) == 1 and (first_s.startswith("- {") or first_s.startswith("-{")):
            m_nm = re.search(r"(?:^|[{,\s])name\s*:\s*(?:\"([^\"]+)\"|'([^']+)'|([^,'\"\}]+))", first_s)
            m_tp = re.search(r"(?:^|[{,\s])type\s*:\s*(?:\"([^\"]+)\"|'([^']+)'|([^,'\"\}]+))", first_s)
            m_sv = re.search(r"(?:^|[{,\s])server\s*:\s*(?:\"([^\"]+)\"|'([^']+)'|([^,'\"\}]+))", first_s)
            if m_nm and m_tp and m_sv:
                nm = (m_nm.group(1) or m_nm.group(2) or m_nm.group(3) or "").strip()
                if nm:
                    norm_inline = "- " + first_s[1:].lstrip()
                    out.append((nm, "  " + norm_inline))
            return

        top_fields = {}
        key_indent = None
        for idx, rl in enumerate(raw_lines):
            rs = rl.strip()
            if not rs or rs.startswith("#"):
                continue
            r_ind = len(rl) - len(rl.lstrip(" "))
            if idx == 0 and rs.startswith("-"):
                after_dash = rs[1:].strip()
                if ":" in after_dash and not after_dash.startswith("{"):
                    k0, v0 = after_dash.split(":", 1)
                    top_fields[k0.strip()] = _unquote_yaml_scalar_str(v0)
                continue
            if key_indent is None:
                key_indent = r_ind
            if r_ind == key_indent and ":" in rs and not rs.startswith("-"):
                k1, v1 = rs.split(":", 1)
                top_fields[k1.strip()] = _unquote_yaml_scalar_str(v1)

        nm = top_fields.get("name", "")
        tp = top_fields.get("type", "")
        sv = top_fields.get("server", "")
        if not (nm and tp and sv):
            return

        eff_base = 0 if base_indent is None else int(base_indent)
        shift = 2 - eff_base
        reindented = []
        for idx, rl in enumerate(raw_lines):
            rs = rl.strip()
            if not rs:
                continue
            r_ind = len(rl) - len(rl.lstrip(" "))
            if idx == 0 and rs.startswith("-") and not rs.startswith("- "):
                rl = (" " * r_ind) + "- " + rs[1:].lstrip()
            new_ind = max(2 if idx == 0 else 3, r_ind + shift)
            reindented.append((" " * new_ind) + rl.lstrip(" "))
        out.append((nm, "\n".join(reindented)))

    for raw_line in lines:
        line = raw_line.replace("\t", "  ").rstrip("\r")
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))

        if not in_proxies:
            if indent == 0 and (s == "proxies:" or s.startswith("proxies:")):
                rest_p = s[len("proxies:"):].strip()
                if rest_p in ("", "[]"):
                    in_proxies = (rest_p == "")
                    item_indent = None
                    cur_raw_lines = []
                continue
            if (s.startswith("- {") or s.startswith("-{")) and ("name:" in s) and ("type:" in s) and ("server:" in s):
                _flush_raw_item([line], indent)
            continue

        # Inside `proxies:` section: check if a new top-level YAML section began (indent == 0 and not a `-` sequence item)
        if indent == 0 and not s.startswith("-"):
            _flush_raw_item(cur_raw_lines, item_indent)
            cur_raw_lines = []
            item_indent = None
            in_proxies = (s == "proxies:")
            continue

        is_seq_dash = (s == "-" or s.startswith("- ") or s.startswith("-{"))
        if is_seq_dash and (item_indent is None or indent == item_indent):
            _flush_raw_item(cur_raw_lines, item_indent)
            item_indent = indent
            cur_raw_lines = [line]
            if len(cur_raw_lines) == 1 and (s.startswith("- {") or s.startswith("-{")):
                _flush_raw_item(cur_raw_lines, item_indent)
                cur_raw_lines = []
            continue

        if item_indent is not None and indent < item_indent:
            _flush_raw_item(cur_raw_lines, item_indent)
            cur_raw_lines = []
            item_indent = None
            in_proxies = False
            continue

        if cur_raw_lines:
            cur_raw_lines.append(line)

    if cur_raw_lines:
        _flush_raw_item(cur_raw_lines, item_indent)
    return out


def deduplicate_proxy_pairs(pairs) -> list:
    """Preserves first-seen proxy definition order while guaranteeing 100% unique proxy names for Mihomo."""
    seen = set()
    deduped = []
    for nm, yblock in pairs:
        key = str(nm or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append((key, yblock))
    return deduped


def _has_local_velocore_available() -> bool:
    for p in (30808, 30813):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.3)
        try:
            s.connect((LH, p))
            return True
        except Exception:
            pass
        finally:
            s.close()
    if os.path.isfile(os.path.join(PANEL_DIR, "headless_velocore_loopback.conf")) and os.path.isfile(os.path.join(PANEL_DIR, "velocore.exe")):
        return True
    local_app = os.environ.get("LOCALAPPDATA", "")
    for v2_root in (
        os.path.join(local_app, "v2rayN") if local_app else "",
        r"C:\Program Files\v2rayN",
        r"D:\v2rayN",
    ):
        if v2_root:
            v_exe = os.path.join(v2_root, "bin", "velocore", "velocore.exe")
            v_nodes = os.path.join(v2_root, "binConfigs", "velo-nodes.conf")
            if os.path.isfile(v_exe) and os.path.isfile(v_nodes) and os.path.getsize(v_nodes) > 0:
                return True
    return False


def build_workhorse_nodes(cv_dir: str, prof_info: dict):
    default_bridge = {
        "name": "US-VeloCore-Bridge",
        "type": "socks5",
        "server": LH,
        "port": 30808,
        "udp": False,
    }
    nodes = []
    explicit_cfg = False
    for fn in ("local_workhorse_nodes.json", "us_workhorse_nodes.json"):
        loaded = load_json_opt(os.path.join(PANEL_DIR, fn), None)
        if isinstance(loaded, list) and loaded:
            nodes = [n for n in loaded if isinstance(n, dict) and not POISONED_NODE_RE.search(str(n.get("name", "")))]
            explicit_cfg = bool(nodes)
            break

    has_velo = explicit_cfg or _has_local_velocore_available()
    if has_velo:
        if not nodes:
            nodes = [default_bridge]
        elif not any(isinstance(x, dict) and x.get("name") == "US-VeloCore-Bridge" for x in nodes):
            nodes.insert(0, default_bridge)

    known_names = {n["name"] for n in nodes if isinstance(n, dict) and n.get("name")}
    extra_yaml_lines = []
    extra_names = []

    candidate_items = list(prof_info.get("other_remote_items") or [])
    # Single-subscription friend fallback: extract strictly qualified US 1x nodes (NEVER cross-region HK/SG/JP backfill!)
    if (not candidate_items) and (not nodes) and prof_info.get("resi_item"):
        candidate_items = [prof_info["resi_item"]]

    for it in candidate_items:
        yp = os.path.join(cv_dir, "profiles", it["file"])
        if not os.path.isfile(yp):
            continue
        with open(yp, "r", encoding="utf-8", errors="replace") as _yf:
            raw = _yf.read()
        for nm, yline in extract_inline_proxy_lines(raw):
            if nm in known_names:
                continue
            if (not RESI_RE.search(nm)) and is_qualified_1x_us_proxy_name(nm):
                known_names.add(nm)
                extra_names.append(nm)
                extra_yaml_lines.append(yline)

    return nodes, extra_names, extra_yaml_lines


def _collect_local_ipv4s() -> set:
    addrs = {LH, "localhost", "0.0.0.0"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip_s = str((info[4] or ("",))[0]).strip()
            if ip_s:
                addrs.add(ip_s)
    except Exception:
        pass
    for probe_dst in ("100.100.100.100", "119.29.29.29"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe_dst, 80))
            ip_s = str((s.getsockname() or ("",))[0]).strip()
            if ip_s:
                addrs.add(ip_s)
        except Exception:
            pass
        finally:
            s.close()
    return addrs


def build_elastic_standby_relays(homelab: dict, has_ts_iface: bool = True) -> list:
    """Builds zero-loopback Tier-2 (standby PC) & Tier-3 (24x7 NAS dual-cabin) SOCKS5 fallback relays
    from local_homelab.json so PC Clash fails over elastically whenever local VeloCore (:30808) stalls
    or when future clean standard-TCP US nodes are hot-plugged into Tier-3 cabins."""
    if not isinstance(homelab, dict):
        return []
    local_ips = _collect_local_ipv4s()
    cgnat_net = ipaddress.ip_network("100.64.0.0/10")
    seen_hp = set()
    relays = []

    def _make_relay_dict(nm: str, host: str, port: int) -> dict:
        item = {"name": nm, "type": "socks5", "server": host, "port": port, "udp": False}
        if has_ts_iface:
            try:
                if ipaddress.ip_address(host) in cgnat_net:
                    item["interface-name"] = "Tailscale"
            except ValueError:
                if host.lower().endswith(".ts.net"):
                    item["interface-name"] = "Tailscale"
        return item

    t2_idx = 0
    for ep in (homelab.get("standby_relay_endpoints") or []):
        raw = str(ep or "").strip()
        if not raw:
            continue
        if "://" in raw:
            pu = urllib.parse.urlparse(raw)
            host = str(pu.hostname or "").strip()
            port = int(pu.port or 18989)
        elif ":" in raw:
            h_part, p_part = raw.rsplit(":", 1)
            host = h_part.strip()
            port = int(p_part) if p_part.strip().isdigit() else 18989
        else:
            host, port = raw, 18989
        if not host or host in local_ips or (host, port) in seen_hp:
            continue
        seen_hp.add((host, port))
        t2_idx += 1
        nm = "Tier2-Standby-Relay" if t2_idx == 1 else f"Tier2-Standby-Relay-{t2_idx}"
        relays.append(_make_relay_dict(nm, host, port))

    t3_idx = 0
    for u in (homelab.get("own_nas_cabin_save_urls") or []):
        raw_u = str(u or "").strip()
        if not raw_u:
            continue
        pu = urllib.parse.urlparse(raw_u if "://" in raw_u else f"http://{raw_u}")
        host = str(pu.hostname or "").strip()
        port = 18989
        if not host or host in local_ips or (host, port) in seen_hp:
            continue
        seen_hp.add((host, port))
        t3_idx += 1
        relays.append(_make_relay_dict(f"Tier3-Cabin-{t3_idx}-Relay", host, port))

    return relays


def mihomo_control_call(method: str, path: str, secret: str, ec_http: str = "", body_bytes: bytes = b"") -> str:
    pipes = []
    try:
        pipes = [p for p in os.listdir("//./pipe") if "mihomo" in p.lower()]
    except Exception:
        pipes = []

    if pipes:
        hdr = (
            f"{method} {path} HTTP/1.1\r\n"
            f"Host: localhost\r\n"
            f"Authorization: Bearer {secret}\r\n"
            + (f"Content-Type: application/json\r\nContent-Length: {len(body_bytes)}\r\n" if body_bytes else "")
            + "Connection: close\r\n\r\n"
        ).encode("utf-8") + body_bytes
        with open("//./pipe/" + pipes[0], "r+b", buffering=0) as f:
            f.write(hdr)
            chunks = []
            while True:
                b = f.read(65536)
                if not b:
                    break
                chunks.append(b)
        return b"".join(chunks).decode("utf-8", errors="replace")

    for addr in ([ec_http] if ec_http else []) + [f"{LH}:9097", f"{LH}:9090"]:
        if not addr:
            continue
        try:
            url = f"http://{addr}{path}"
            headers = {"Authorization": f"Bearer {secret}"} if secret else {}
            if body_bytes:
                headers["Content-Type"] = "application/json"
            req = urllib.request.Request(url, data=(body_bytes if body_bytes else None), headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=4.0) as r:
                return f"HTTP/1.1 {r.status} OK\r\n\r\n" + r.read().decode("utf-8", errors="replace")
        except Exception:
            continue
    return ""


def upgrade_headless_netguard() -> bool:
    cfg_p = r"C:\ProgramData\NENEXU\NetGuard\mihomo\config.yaml"
    if not os.path.isfile(cfg_p):
        return False
    txt = open(cfg_p, "r", encoding="utf-8", errors="replace").read()
    m_sec = re.search(r"(?m)^secret:\s*(.+)$", txt)
    m_ec = re.search(r"(?m)^external-controller:\s*['\"]?([0-9.:]+)['\"]?$", txt)
    secret = m_sec.group(1).strip().strip("'\"") if m_sec else ""
    ec_http = m_ec.group(1).strip() if m_ec else f"{LH}:9097"

    # 1) Strip legacy DIRECT rules on IP-echo probes, global CF challenge burn & Google-CN-poisoned Mieru nodes
    cleaned_lines = []
    for line in txt.splitlines():
        s = line.strip()
        if s.startswith("-") and ("US-Mieru-美国1060sk" in s or "US-Mieru-美国1061sk" in s):
            continue
        if "challenges.cloudflare.com,ATT-Residential" in s:
            continue
        if any(f",{d},DIRECT" in s or f",{d},CN-Domestic" in s for d in PROBE_ECHO_DOMAINS):
            continue
        for bad_m in ("US-Mieru-美国1060sk", "US-Mieru-美国1061sk"):
            line = re.sub(rf',\s*["\']?{re.escape(bad_m)}["\']?', "", line)
            line = re.sub(rf'["\']?{re.escape(bad_m)}["\']?\s*,\s*', "", line)
        cleaned_lines.append(line)
    txt = "\n".join(cleaned_lines) + "\n"

    # 1.5) Enforce find-process-mode: always, allow-lan: false & loopback-only DNS listen 127.0.0.1:1053
    if re.search(r"(?m)^allow-lan:\s*\S+", txt):
        txt = re.sub(r"(?m)^allow-lan:\s*\S+", "allow-lan: false", txt)
    if re.search(r"(?m)^\s*listen:\s*0\.0\.0\.0:1053\b", txt):
        txt = re.sub(r"(?m)^(\s*listen:\s*)0\.0\.0\.0:1053\b", rf"\g<1>{LH}:1053", txt)
    if re.search(r"(?m)^find-process-mode:\s*\S+", txt):
        txt = re.sub(r"(?m)^find-process-mode:\s*\S+", "find-process-mode: always", txt)
    elif "mode: rule\n" in txt:
        txt = txt.replace("mode: rule\n", "mode: rule\nfind-process-mode: always\n", 1)

    # 2) Ensure proxy-side DoH in nameserver-policy for PROBE_ECHO_DOMAINS + PC_CORE_AI_DNS_DOMAINS
    probe_ns_lines = []
    for d in (*PROBE_ECHO_DOMAINS, *PC_CORE_AI_DNS_DOMAINS):
        key = f'"+.{d}"'
        if f"+.{d}" not in txt.split("nameserver-policy:", 1)[-1].split("proxies:", 1)[0]:
            probe_ns_lines.append(f'    {key}: ["https://1.1.1.1/dns-query#US-Workhorse", "https://8.8.8.8/dns-query#US-Workhorse"]')
    if probe_ns_lines:
        txt = txt.replace("  nameserver-policy:\n", "  nameserver-policy:\n" + "\n".join(probe_ns_lines) + "\n")

    # 3) Insert Rule 0 Tailscale anti-deadlock, local_homelab top_priority_rules, HTTPDNS_BLOCK_RULES, seller/domestic guards & US-AI rules
    dom_target = "CN-Domestic" if "name: CN-Domestic" in txt else "DIRECT"
    homelab = load_json_opt(os.path.join(PANEL_DIR, "local_homelab.json"), {})
    top_inject = []
    for r_ts in TAILSCALE_RULE0_DIRECT:
        if r_ts not in txt:
            top_inject.append(f'  - "{r_ts}"')
    for r_top in (homelab.get("top_priority_rules") or []):
        if r_top not in txt:
            top_inject.append(f'  - "{r_top}"')
    if "IP-CIDR,100.64.0.0/10," not in txt:
        top_inject.append('  - "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve"')
    for r_qs in CLAUDE_QUOTA_SHIELD_RULES:
        if r_qs not in txt:
            top_inject.append(f'  - "{r_qs}"')
    for r_hd in HTTPDNS_BLOCK_RULES:
        if r_hd not in txt:
            top_inject.append(f'  - "{r_hd}"')
    if top_inject:
        txt = txt.replace("rules:\n", "rules:\n" + "\n".join(top_inject) + "\n", 1)

    inject_rules = []
    for p_cn in CN_DOMESTIC_EXTRA_PROCS:
        if f"PROCESS-NAME,{p_cn}," not in txt:
            inject_rules.append(f'  - "PROCESS-NAME,{p_cn},{dom_target}"')
    for p_us in ("Antigravity.exe", "agy.exe", "language_server.exe", "language_server_windows_x64.exe", "Gemini.exe", "GeminiAppLauncher.exe", "GeminiConnector.exe", "GeminiCrashpadHandler.exe", "ChatGPT.exe", "Codex.exe", "codex.exe", "opencode.exe", "openclaw.exe", "amp.exe", "omp.exe", "Cursor.exe", "Windsurf.exe"):
        if f"PROCESS-NAME,{p_us}," not in txt:
            inject_rules.append(f'  - "PROCESS-NAME,{p_us},US-Workhorse"')
    muse_target = "Muse-US-Auto" if "name: Muse-US-Auto" in txt else "US-Workhorse"
    for d_m in ("muse.ai", "metaaivm.com", "meta.ai", "hatch-api.meta.ai", "api.meta.ai", "auth.meta.com", "accountscenter.meta.com", "graph.meta.com", "shortwave.facebook.com", "rupload.facebook.com", "fbcdn.net", "fbsbx.com", "cdninstagram.com", "outlook.live.com", "login.live.com", "account.live.com", "fpt.live.com", "signup.live.com", "login.microsoftonline.com", "account.microsoft.com", "msauth.net", "msftauth.net", "sfx.ms", "gfx.ms"):
        if f"DOMAIN-SUFFIX,{d_m}," not in txt:
            inject_rules.append(f'  - "DOMAIN-SUFFIX,{d_m},{muse_target}"')
    if "DOMAIN,ai.meta.com," not in txt:
        inject_rules.append(f'  - "DOMAIN,ai.meta.com,{muse_target}"')
    for d in PROBE_ECHO_DOMAINS:
        r_str = f'  - "DOMAIN-SUFFIX,{d},US-Workhorse"'
        if f"DOMAIN-SUFFIX,{d},US-Workhorse" not in txt:
            inject_rules.append(r_str)
    for d_cn in CN_DOMESTIC_EXTRA_DOMAINS:
        if f"DOMAIN-SUFFIX,{d_cn}," not in txt:
            inject_rules.append(f'  - "DOMAIN-SUFFIX,{d_cn},{dom_target}"')
    for g_exe in ("ONCE_HUMAN.exe", "OnceHuman.exe"):
        if f"PROCESS-NAME,{g_exe}," not in txt:
            inject_rules.append(f'  - "PROCESS-NAME,{g_exe},DIRECT"')
    if inject_rules:
        anchor = f'  - "DOMAIN-SUFFIX,cn,{dom_target}"'
        if anchor not in txt:
            anchor = '  - "DOMAIN-SUFFIX,cn,DIRECT"'
        if anchor in txt:
            txt = txt.replace(anchor, "\n".join(inject_rules) + "\n" + anchor, 1)
        else:
            txt = txt.replace("rules:\n", "rules:\n" + "\n".join(inject_rules) + "\n", 1)
    if "DOMAIN-SUFFIX,ai,US-Workhorse" not in txt and '  - "MATCH,' in txt:
        txt = txt.replace('  - "MATCH,', '  - "DOMAIN-SUFFIX,ai,US-Workhorse"\n  - "MATCH,', 1)

    open(cfg_p, "w", encoding="utf-8").write(txt)
    resp = mihomo_control_call("PUT", "/configs?force=true", secret, ec_http, json.dumps({"path": cfg_p}).encode("utf-8"))
    mihomo_control_call("PUT", "/proxies/US-Workhorse", secret, ec_http, json.dumps({"name": "US-Workhorse-Auto"}).encode("utf-8"))
    mihomo_control_call("POST", "/cache/fakeip/flush", secret, ec_http)
    mihomo_control_call("DELETE", "/connections", secret, ec_http)
    print("NETGUARD_SSOT_RELOAD:", resp.splitlines()[0] if resp else "OK")
    return True


def _discover_verge_mihomo_exe() -> str:
    if os.name != "nt":
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            val, _ = winreg.QueryValueEx(k, "Clash Verge")
            cv_exe = str(val or "").strip().strip('"')
            if cv_exe:
                cand_reg = os.path.join(os.path.dirname(cv_exe), "verge-mihomo.exe")
                if os.path.isfile(cand_reg):
                    return cand_reg
    except Exception:
        pass
    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    cands = [
        os.path.join(prog_files, "Clash Verge", "verge-mihomo.exe"),
        os.path.join(local_app, "Programs", "Clash Verge", "verge-mihomo.exe") if local_app else "",
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    try:
        ps_q = "foreach ($n in @('clash-verge','verge-mihomo')) { $p = (Get-Process -Name $n -ErrorAction SilentlyContinue | Select-Object -First 1).Path; if ($p) { Join-Path (Split-Path -Parent $p) 'verge-mihomo.exe'; break } }"
        p_out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_q],
            capture_output=True,
            text=True,
            errors="ignore",
            creationflags=CREATE_NO_WINDOW,
            timeout=4,
        ).stdout.strip()
        if p_out and os.path.isfile(p_out):
            return p_out
    except Exception:
        pass
    return ""


def preflight_validate_mihomo_yaml(yaml_text: str, cv_dir: str) -> tuple:
    """Validates generated clash-verge.yaml with `verge-mihomo.exe -t` when binary & geodata exist in cv_dir."""
    mihomo_exe = _discover_verge_mihomo_exe()
    if not mihomo_exe or not os.path.isdir(cv_dir):
        return True, "SKIPPED_NO_BINARY"
    has_geodata = any(
        os.path.isfile(os.path.join(cv_dir, gf))
        for gf in ("geosite.dat", "Country.mmdb", "geoip.metadb", "geoip.dat")
    )
    if not has_geodata:
        return True, "SKIPPED_NO_GEODATA"
    tmp_cfg = os.path.join(cv_dir, f".nenexu_stage2_preflight_{os.getpid()}.yaml")
    try:
        with open(tmp_cfg, "w", encoding="utf-8") as wf:
            wf.write(yaml_text)
        res = subprocess.run(
            [mihomo_exe, "-d", cv_dir, "-t", "-f", tmp_cfg],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=10,
        )
        combined = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
        return (res.returncode == 0), combined
    except Exception as e:
        return False, str(e)
    finally:
        try:
            if os.path.isfile(tmp_cfg):
                os.remove(tmp_cfg)
        except Exception:
            pass


def main():
    cv_dir = resolve_cv_dir()
    if not os.path.isdir(cv_dir):
        if upgrade_headless_netguard():
            return
        print("ABORT: Clash Verge config directory not found:", cv_dir, file=sys.stderr)
        raise SystemExit(2)

    homelab = load_json_opt(os.path.join(PANEL_DIR, "local_homelab.json"), {})
    enable_hl = bool(homelab.get("enable_cn_homelab", False))

    prof_info = parse_clash_verge_profiles(cv_dir)
    resi_item = prof_info.get("resi_item")
    if not resi_item:
        print("ABORT: No remote subscription profile found in Clash Verge profiles.yaml yet.", file=sys.stderr)
        raise SystemExit(2)

    resi_yaml_path = os.path.join(cv_dir, "profiles", resi_item["file"])
    rt_path = os.path.join(cv_dir, "clash-verge.yaml")
    if not os.path.isfile(resi_yaml_path) or not os.path.isfile(rt_path):
        print("ABORT: Missing profile or clash-verge.yaml:", resi_yaml_path, file=sys.stderr)
        raise SystemExit(2)

    workhorse_nodes, extra_wh_names, extra_wh_yaml_lines = build_workhorse_nodes(cv_dir, prof_info)
    raw_backup_resi = load_json_opt(os.path.join(PANEL_DIR, "backup_residential_nodes.json"), [])
    backup_resi_nodes = [
        n for n in (raw_backup_resi if isinstance(raw_backup_resi, list) else [])
        if isinstance(n, dict) and n.get("name") and n.get("type") and n.get("server")
    ]
    backup_resi_names = [n["name"] for n in backup_resi_nodes]
    tun_excludes = list(homelab.get("tun_route_exclude_address") or []) if enable_hl else list(DEFAULT_TUN_EXCLUDES)
    if not tun_excludes:
        tun_excludes = list(DEFAULT_TUN_EXCLUDES)
    if "100.64.0.0/10" not in tun_excludes:
        tun_excludes.insert(0, "100.64.0.0/10")
    has_ts_iface = bool(enable_hl or os.path.exists(r"C:\Program Files\Tailscale"))
    tun_exclude_ifaces = ["Tailscale"] if has_ts_iface else []
    ledger_state = load_json_opt(os.path.join(PANEL_DIR, "pc_lane_ledger.json"), None)
    if not isinstance(ledger_state, dict) or not ledger_state:
        ledger_state = load_json_opt(os.path.join(PANEL_DIR, "quota_ledger_state.json"), {})
    primary_resi_expired = bool(((ledger_state if isinstance(ledger_state, dict) else {}).get("quota_cache") or {}).get("is_expired", False))
    # Calibrated strict-route: on dual-kernel hosts where headless VeloCore (:30808 MASQUE) runs alongside Mihomo TUN,
    # Mihomo sing-tun `strict-route: true` installs a process-blind WFP block on the physical NIC that starves
    # `velocore.exe`'s IP_UNICAST_IF sockets. Keep `strict-route: false` whenever VeloCore bridge is active and enforce
    # process-scoped physical-NIC leak blocking via Windows Defender Firewall (`NENEXU-Muse-KillSwitch`) instead.
    uses_velocore_bridge = any(isinstance(n, dict) and int(n.get("port") or 0) == 30808 for n in workhorse_nodes)
    calibrated_strict_route = (not uses_velocore_bridge)

    extra_proxies = []
    extra_groups = []
    standby_relays = build_elastic_standby_relays(homelab, has_ts_iface=has_ts_iface) if enable_hl else []
    standby_relay_names = [r["name"] for r in standby_relays]
    extra_proxies.extend(standby_relays)
    cn_dom_proxies = ["DIRECT"]
    cn_geo_proxies = ["DIRECT"]
    global_direct_proxies = ["DIRECT"]
    hk_fin_proxies = ["DIRECT", "US-Workhorse-Auto"]
    has_hk_home = False
    uu_target = "CN-Domestic"
    uu_proxies = ["DIRECT"]
    oh_proxies = ["DIRECT", "US-Workhorse"]
    dy_auto_proxies = ["DIRECT"]
    dy_select_proxies = ["DIRECT"]
    has_cn_pure = False
    ts_direct_target = "DIRECT"
    if enable_hl:
        extra_proxies.append({"name": "TS-Direct", "type": "direct", "interface-name": "Tailscale"})
        ts_direct_target = "TS-Direct"
        if isinstance(homelab.get("hk_home_proxy"), dict):
            has_hk_home = True
            extra_proxies.append(homelab["hk_home_proxy"])
            global_direct_proxies.append(homelab["hk_home_proxy"]["name"])
            hk_fin_proxies = [homelab["hk_home_proxy"]["name"], "DIRECT"]
        if isinstance(homelab.get("cn_nas_fastpath_proxy"), dict):
            raw_nas_px = dict(homelab["cn_nas_fastpath_proxy"])
            grp_name = raw_nas_px.get("name") or "CN-NAS-FastPath"
            raw_name = f"{grp_name}-Raw"
            raw_nas_px["name"] = raw_name
            extra_proxies.append(raw_nas_px)
            nas_hc_url = str(homelab.get("cn_nas_fastpath_health_url") or "http://connect.rom.miui.com/generate_204")
            nas_hc_host = str(urllib.parse.urlparse(nas_hc_url).hostname or "")
            nas_fb_tail = "DIRECT" if nas_hc_host.startswith(("192.168.", "10.", "172.")) else "TS-Direct"
            extra_groups.append({
                "name": grp_name,
                "type": "fallback",
                "url": nas_hc_url,
                "interval": 90,
                "lazy": True,
                "proxies": [raw_name, nas_fb_tail],
            })
        if isinstance(homelab.get("cn_pure_proxy"), dict):
            has_cn_pure = True
            extra_proxies.append(homelab["cn_pure_proxy"])
            cn_dom_proxies.append(homelab["cn_pure_proxy"]["name"])
            cn_geo_proxies = [homelab["cn_pure_proxy"]["name"], "DIRECT"]
            uu_target = "CN-UU-FastPath"
            uu_proxies = [homelab["cn_pure_proxy"]["name"], "DIRECT"]
            oh_proxies = ["DIRECT", homelab["cn_pure_proxy"]["name"]]
            dy_auto_proxies = [homelab["cn_pure_proxy"]["name"], "DIRECT"]
            dy_select_proxies = ["Douyin-GZ-Auto", "DIRECT"]
    global_direct_proxies.append("US-Workhorse-Auto")

    extra_hosts = homelab.get("extra_hosts") if (enable_hl and isinstance(homelab.get("extra_hosts"), dict)) else {}
    base_fif = [
        "*.lan", "*.local", "*.ts.net", *TAILSCALE_FAKE_IP_FILTER, "+.nenexu.com", "+.nip.io", "*.docker.internal",
        "+.pool.ntp.org", "time.*.com", "ntp.*.com",
        "+.msftconnecttest.com", "+.msftncsi.com", "localhost.ptlogin2.qq.com",
        "*.weixin.qq.com", "+.weixin.qq.com", "+.wechat.com", "+.wx.qq.com",
        "+.qpic.cn", "+.qlogo.cn", "+.servicewechat.com", "+.gtimg.cn", "+.tenpay.com",
        # High-bandwidth domestic non-Douyin static CDNs (real IP avoids Fake-IP latency)
        "+.zijieapi.com", "+.snssdk.com", "+.amemv.com",
        "+.byteimg.com", "+.bytedance.com", "+.bytegecko.com", "+.bytegoofy.com", "+.bytescm.com", "+.bytetos.com",
        "+.bytecdntp.com", "+.bytedcdn.com", "+.byted-static.com", "+.byteeffecttos.com",
        "+.bytehwm.com", "+.bytetcc.com", "+.bytednsdoc.com", "+.bytevcloudapi.com", "+.ibytedapm.com",
        "+.yhgfb-cn-static.com", "+.applogcdn.com",
        "+.ecombdimg.com", "+.ecombdstatic.com", "+.ecombdapi.com",
        "+.toutiaostatic.com", "+.toutiaoimg.com",
        "+.huoshanimg.com", "+.huoshanstatic.com",
        "+.ixigua.com", "+.bdxiguastatic.com", "+.bdxiguaimg.com",
        "+.volccdn.com", "+.volcimagex.com", "+.ndcpp.com", "+.feelgood.cn",
        "+.bdurl.net", "+.pstatp.com", "+.searchpstatp.com",
        "+.bilivideo.com", "+.hdslb.com", "+.xhscdn.com", "+.alicdn.com", "+.yximgs.com",
    ]
    # Only keep Douyin video/PCDN domains in fake-ip-filter when cn_pure_proxy is NOT configured (direct-only friends).
    # When cn_pure_proxy IS configured, keeping Douyin domains on Fake-IP + exit-side DoH (#Douyin-Video) eliminates
    # HK->GZ->HK DNS hairpinning on TUN sockets while keeping :7897 remote-DNS resolution clean.
    if not has_cn_pure:
        base_fif.extend([f"+.{d}" for d in DOUYIN_VIDEO_DOMAINS])
    # Deduplicate while preserving order
    base_fif = list(dict.fromkeys(base_fif))
    if enable_hl:
        for d in homelab.get("extra_fake_ip_filter") or []:
            if d not in base_fif:
                base_fif.append(d)
        for d in ("+.nrd.nie.163.com", "api.nrd.nie.163.com", "api-dcdn.nrd.nie.163.com", "api-event.nrd.nie.163.com",
                  "api-ipv4.nrd.nie.163.com", "uuyc.163.com", "uuyc.webapp.163.com", "nrd-ugc.fp.ps.netease.com",
                  "fcount-api.webapp.163.com", "feedback-web.webapp.163.com", "whoami-ipv4.nie.netease.com"):
            if d not in base_fif:
                base_fif.append(d)

    ns_policy = {
        "+.ts.net": [f"100.100.100.100#{ts_direct_target}" if enable_hl else "100.100.100.100"],
        "+.nenexu.com": ["119.29.29.29", "223.5.5.5"],
        "+.nip.io": ["119.29.29.29", "223.5.5.5"],
        "+.msftconnecttest.com": ["119.29.29.29", "223.5.5.5"],
        "+.msftncsi.com": ["119.29.29.29", "223.5.5.5"],
        "geosite:cn,private": ["119.29.29.29", "223.5.5.5"],
    }
    if has_hk_home:
        for d in (*HK_FINANCE_LOCK_DOMAINS, "libvio.host", "libvio.app", "libvio.to", "libvio.pw", "libviobd.com", "libviohd.com", "libviofabu.com", "libvio.link", "libvio.fun", "libvio.pro", "libvio.vip", "libvio.cloud", "libvio.cc", "libvio.me"):
            ns_policy[f"+.{d}"] = ["https://1.1.1.1/dns-query#HK-Finance-Lock", "https://8.8.8.8/dns-query#HK-Finance-Lock"]
    for d in YOUTUBE_GLOBAL_DOMAINS:
        ns_policy[f"+.{d}"] = ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"]
    for d in ("cdn.midjourney.com", "cdn1.suno.ai", "cdn2.suno.ai", "cdn-lfs.hf.co", "cdn-lfs-us-1.hf.co", "cas-bridge.xethub.hf.co", "objects.githubusercontent.com", "release-assets.githubusercontent.com", "codeload.github.com", "pypi.org", "pythonhosted.org", "npmjs.org", "xboxlive.com"):
        ns_policy[f"+.{d}"] = ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"]
    # More specific AI/Search/Domestic overrides placed AFTER broad +.hk / +.githubusercontent.com
    ns_policy["+.jd.hk"] = ["119.29.29.29", "223.5.5.5"]
    for d in (*PROBE_ECHO_DOMAINS, *PC_CORE_AI_DNS_DOMAINS):
        ns_policy[f"+.{d}"] = ["https://1.1.1.1/dns-query#US-Workhorse", "https://8.8.8.8/dns-query#US-Workhorse"]
    for d in ("claude.ai", "claude.com", "anthropic.com", "claudeusercontent.com"):
        ns_policy[f"+.{d}"] = ["https://1.1.1.1/dns-query#ATT-Residential", "https://8.8.8.8/dns-query#ATT-Residential"]
    for d in ("muse.ai", "auth.muse.ai", "metaaivm.com", "on.aws", "meta.ai", "shortwave.meta.ai", "hatch-api.meta.ai", "api.meta.ai", "auth.meta.com", "accountscenter.meta.com", "graph.meta.com", "shortwave.facebook.com", "rupload.facebook.com", "outlook.live.com", "login.live.com", "account.live.com", "fpt.live.com", "signup.live.com", "login.microsoftonline.com", "account.microsoft.com", "msauth.net", "msftauth.net", "sfx.ms", "gfx.ms"):
        ns_policy[f"+.{d}"] = ["https://1.1.1.1/dns-query#Muse-US-Auto", "https://8.8.8.8/dns-query#Muse-US-Auto"]
    for d in ("fbcdn.net", "fbsbx.com", "cdninstagram.com", "outlook.office.com", "outlook.office365.com", "substrate.office.com", "storeedge.microsoft.com", "mp.microsoft.com", "s-microsoft.com"):
        ns_policy[f"+.{d}"] = ["https://1.1.1.1/dns-query#US-Workhorse", "https://8.8.8.8/dns-query#US-Workhorse"]
    ns_policy["ai.meta.com"] = ["https://1.1.1.1/dns-query#Muse-US-Auto", "https://8.8.8.8/dns-query#Muse-US-Auto"]
    if enable_hl:
        for dom in ("+.163.com", "+.126.com", "+.yeah.net", "+.netease.com", "+.netease.im", "+.126.net", "+.laiqukankan.com"):
            ns_policy[dom] = ["https://223.5.5.5/dns-query#CN-Domestic"]
        if has_cn_pure:
            for dom in MAINLAND_GEO_DOMAINS:
                ns_policy[f"+.{dom}"] = [
                    "https://223.5.5.5/dns-query#CN-Mainland-Geo",
                    "https://doh.pub/dns-query#CN-Mainland-Geo",
                ]
            # Exit-side DNS for Douyin-Video: resolves via GZ Mobile when Douyin-GZ-Auto is active (zero HK->GZ->HK hairpin),
            # and seamlessly resolves via local ISP when user toggles Douyin-Video to DIRECT.
            for dom in DOUYIN_VIDEO_DOMAINS:
                ns_policy[f"+.{dom}"] = [
                    "https://223.5.5.5/dns-query#Douyin-Video",
                    "https://doh.pub/dns-query#Douyin-Video",
                ]

    rules_list = list(TAILSCALE_RULE0_DIRECT)
    if enable_hl:
        rules_list.extend(homelab.get("top_priority_rules") or [])

    rules_list.extend([
        f"IP-CIDR,100.64.0.0/10,{ts_direct_target},no-resolve",
        "PROCESS-NAME,velocore.exe,DIRECT",
        "PROCESS-NAME,v2rayN.exe,DIRECT",
        "PROCESS-NAME,xray.exe,DIRECT",
        "PROCESS-NAME,sing-box.exe,DIRECT",
        "DOMAIN,localhost,DIRECT",
        "DOMAIN-SUFFIX,lan,DIRECT",
        "DOMAIN-SUFFIX,local,DIRECT",
        f"DOMAIN-SUFFIX,ts.net,{ts_direct_target}",
        "DOMAIN-SUFFIX,nenexu.com,DIRECT",
        "DOMAIN-SUFFIX,nip.io,DIRECT",
        "DOMAIN-SUFFIX,msftconnecttest.com,DIRECT",
        "DOMAIN-SUFFIX,msftncsi.com,DIRECT",
    ])
    if enable_hl:
        rules_list.extend(homelab.get("extra_direct_rules") or [])

    rules_list.extend([
        "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
        "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
        "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
        *CLAUDE_QUOTA_SHIELD_RULES,
        "IN-PORT,7898,ATT-Residential",
        "PROCESS-NAME,Claude.exe,ATT-Residential",
        "PROCESS-NAME,claude.exe,ATT-Residential",
        "DOMAIN-SUFFIX,fbcdn.net,US-Workhorse",
        "DOMAIN-SUFFIX,fbsbx.com,US-Workhorse",
        "DOMAIN-SUFFIX,cdninstagram.com,US-Workhorse",
        "PROCESS-PATH-REGEX,(?i).*Facebook.*Muse.*,Muse-US-Auto",
        "PROCESS-NAME,Muse.Root.exe,Muse-US-Auto",
        "PROCESS-NAME,Muse.ChromeHost.exe,Muse-US-Auto",
        "PROCESS-NAME,Muse.FileWorker.exe,Muse-US-Auto",
        "PROCESS-NAME,Muse.exe,Muse-US-Auto",
        "PROCESS-NAME,MetaMuse.exe,Muse-US-Auto",
        "PROCESS-NAME,parsecd.exe,DIRECT",
        "PROCESS-NAME,pservice.exe,DIRECT",
        "PROCESS-NAME,ToDesk.exe,DIRECT",
        "DOMAIN-SUFFIX,todesk.com,DIRECT",
        "PROCESS-NAME,spacedeskService.exe,DIRECT",
        "PROCESS-NAME,spacedeskDriver.exe,DIRECT",
        "PROCESS-NAME,SuperDisplay.exe,DIRECT",
        "PROCESS-NAME,HonorWorkStation.exe,DIRECT",
        "PROCESS-NAME,HnTrustCircleService.exe,DIRECT",
        "PROCESS-NAME,Syncthing.exe,DIRECT",
        "PROCESS-NAME,MuMuPlayer.exe,DIRECT",
        "PROCESS-NAME,MuMuVMMHeadless.exe,DIRECT",
        "PROCESS-NAME,nn.exe,DIRECT",
        "PROCESS-NAME,leigod.exe,DIRECT",
        "PROCESS-PATH-REGEX,(?i).*Once Human.*,OnceHuman-Region",
        "PROCESS-NAME,ONCE_HUMAN.exe,OnceHuman-Region",
        "PROCESS-NAME,OnceHuman.exe,OnceHuman-Region",
        "PROCESS-NAME,CCMini.exe,OnceHuman-Region",
        # Block broken cross-border QUIC (UDP:443) specifically on Douyin/PCDN video & live streams so player uses instant multi-stream TCP TLS 1.3
        "AND,((OR,((PROCESS-NAME,douyin.exe),(PROCESS-NAME,douyin_tray.exe),(DOMAIN-SUFFIX,douyinvod.com),(DOMAIN-SUFFIX,douyincdn.com),(DOMAIN-SUFFIX,douyinliving.com),(DOMAIN-SUFFIX,bytefcdnrd.com),(DOMAIN-SUFFIX,smtcdns.com),(DOMAIN-SUFFIX,zjcdn.com),(DOMAIN-SUFFIX,ctcdn.com.cn))),(NETWORK,udp),(DST-PORT,443)),REJECT",
        # Domestic / Direct apps placed ABOVE shared-CDN UU rules & browser UDP:443/STUN/HTTPDNS REJECT
        # so Douyin (dedicated Douyin-Video lane), NetEase CloudMusic (163.com), WeChat/Feishu/Qianniu never get hijacked into UU DERP relay!
        "PROCESS-NAME,OneDrive.exe,DIRECT",
        "PROCESS-NAME,OneDrive.Sync.Service.exe,DIRECT",
        "PROCESS-NAME,steam.exe,DIRECT",
        "PROCESS-NAME,steamwebhelper.exe,DIRECT",
        *[f"PROCESS-NAME,{p},Douyin-Video" for p in DOUYIN_VIDEO_PROCS],
        *[f"PROCESS-NAME,{p},CN-Mainland-Geo" for p in MAINLAND_GEO_PROCS],
        *[f"PROCESS-NAME,{p},CN-Domestic" for p in CN_DOMESTIC_EXTRA_PROCS],
        f"PROCESS-NAME,GameViewer.exe,{uu_target}",
        f"PROCESS-NAME,GameViewerService.exe,{uu_target}",
        f"PROCESS-NAME,GameViewerServer.exe,{uu_target}",
        f"PROCESS-NAME,GameViewerLauncher.exe,{uu_target}",
        f"PROCESS-NAME,GameViewerHealthd.exe,{uu_target}",
        f"PROCESS-NAME,FeverGamesService.exe,{uu_target}",
        f"PROCESS-NAME,uuyc-mux.exe,{uu_target}",
        f"PROCESS-NAME,uuyc-cli.exe,{uu_target}",
        f"DOMAIN-SUFFIX,uuremote.com,{uu_target}",
    ])
    if enable_hl:
        uu_proc_or = "OR,((PROCESS-NAME,GameViewer.exe),(PROCESS-NAME,GameViewerService.exe),(PROCESS-NAME,GameViewerServer.exe),(PROCESS-NAME,GameViewerLauncher.exe),(PROCESS-NAME,GameViewerHealthd.exe),(PROCESS-NAME,FeverGamesService.exe),(PROCESS-NAME,uuyc-mux.exe),(PROCESS-NAME,uuyc-cli.exe))"
        rules_list.extend([
            f"DOMAIN-SUFFIX,nrd.nie.163.com,{uu_target}",
            f"DOMAIN-SUFFIX,laiqukankan.com,{uu_target}",
            f"AND,(({uu_proc_or}),(DOMAIN-SUFFIX,163.com)),{uu_target}",
            f"AND,(({uu_proc_or}),(DOMAIN-SUFFIX,netease.com)),{uu_target}",
            f"AND,(({uu_proc_or}),(DOMAIN-SUFFIX,netease.im)),{uu_target}",
            f"AND,(({uu_proc_or}),(DOMAIN-SUFFIX,126.net)),{uu_target}",
            f"AND,(({uu_proc_or}),(DOMAIN-SUFFIX,easebar.com)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,104.18.49.52/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,104.18.53.38/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,104.18.30.224/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,104.18.31.224/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,104.18.10.53/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,104.18.11.53/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,34.95.122.33/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,34.111.121.110/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,43.109.171.0/24,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,35.71.137.44/32,no-resolve)),{uu_target}",
            f"AND,(({uu_proc_or}),(IP-CIDR,75.2.58.19/32,no-resolve)),{uu_target}",
        ])

    rules_list.extend([
        "AND,((NETWORK,udp),(DST-PORT,443)),REJECT",
        "DOMAIN-KEYWORD,stun,REJECT",
        "AND,((NETWORK,udp),(DST-PORT,3478)),REJECT",
        "AND,((NETWORK,udp),(DST-PORT,19302)),REJECT",
        "AND,((NETWORK,udp),(DST-PORT,5349)),REJECT",
        "DOMAIN,play.googleapis.com,REJECT",
        "DOMAIN,firebaselogging-pa.googleapis.com,REJECT",
        "DOMAIN,clientmetrics-pa.googleapis.com,REJECT",
        "DOMAIN,crashlyticsreports-pa.googleapis.com,REJECT",
        *HTTPDNS_BLOCK_RULES,
        "PROCESS-NAME,Antigravity.exe,US-Workhorse",
        "PROCESS-NAME,agy.exe,US-Workhorse",
        "PROCESS-NAME,language_server.exe,US-Workhorse",
        "PROCESS-NAME,language_server_windows_x64.exe,US-Workhorse",
        "PROCESS-NAME,Gemini.exe,US-Workhorse",
        "PROCESS-NAME,GeminiAppLauncher.exe,US-Workhorse",
        "PROCESS-NAME,GeminiConnector.exe,US-Workhorse",
        "PROCESS-NAME,GeminiCrashpadHandler.exe,US-Workhorse",
        "PROCESS-NAME,ChatGPT.exe,US-Workhorse",
        "PROCESS-NAME,Codex.exe,US-Workhorse",
        "PROCESS-NAME,codex.exe,US-Workhorse",
        "PROCESS-NAME,opencode.exe,US-Workhorse",
        "PROCESS-NAME,openclaw.exe,US-Workhorse",
        "PROCESS-NAME,amp.exe,US-Workhorse",
        "PROCESS-NAME,omp.exe,US-Workhorse",
        "PROCESS-NAME,copilot-runtime.exe,US-Workhorse",
        "PROCESS-NAME,Cursor.exe,US-Workhorse",
        "PROCESS-NAME,Windsurf.exe,US-Workhorse",
        "PROCESS-NAME,Zed.exe,US-Workhorse",
        "DOMAIN-SUFFIX,anthropic.com,ATT-Residential",
        "DOMAIN-SUFFIX,claude.ai,ATT-Residential",
        "DOMAIN-SUFFIX,claude.com,ATT-Residential",
        "DOMAIN-SUFFIX,claudeusercontent.com,ATT-Residential",
        "DOMAIN-SUFFIX,usefathom.com,ATT-Residential",
        "IP-CIDR,160.79.104.0/21,ATT-Residential,no-resolve",
        "DOMAIN-SUFFIX,muse.ai,Muse-US-Auto",
        "DOMAIN-SUFFIX,shortwave.meta.ai,Muse-US-Auto",
        "DOMAIN-SUFFIX,metaaivm.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,on.aws,Muse-US-Auto",
        "DOMAIN-SUFFIX,hatch-api.meta.ai,Muse-US-Auto",
        "DOMAIN-SUFFIX,api.meta.ai,Muse-US-Auto",
        "DOMAIN-SUFFIX,auth.meta.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,accountscenter.meta.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,graph.meta.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,shortwave.facebook.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,rupload.facebook.com,Muse-US-Auto",
        "DOMAIN,ai.meta.com,Muse-US-Auto",
        # Keep Microsoft Live / Outlook personal recovery webmail on Muse-US-Auto on PC to prevent HK+US dual-IP cookie splits on 9-seat Matrix
        "DOMAIN-SUFFIX,login.live.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,account.live.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,fpt.live.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,signup.live.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,login.microsoftonline.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,account.microsoft.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,msauth.net,Muse-US-Auto",
        "DOMAIN-SUFFIX,msftauth.net,Muse-US-Auto",
        "DOMAIN-SUFFIX,sfx.ms,Muse-US-Auto",
        "DOMAIN-SUFFIX,gfx.ms,Muse-US-Auto",
        "DOMAIN-SUFFIX,outlook.live.com,Muse-US-Auto",
        "DOMAIN-SUFFIX,outlook.office.com,US-Workhorse",
        "DOMAIN-SUFFIX,outlook.office365.com,US-Workhorse",
        "DOMAIN-SUFFIX,substrate.office.com,US-Workhorse",
        *[f"DOMAIN-SUFFIX,{d},US-Workhorse" for d in PROBE_ECHO_DOMAINS],
        *[f"DOMAIN-SUFFIX,{d},Douyin-Video" for d in DOUYIN_VIDEO_DOMAINS],
        *[f"DOMAIN-SUFFIX,{d},CN-Mainland-Geo" for d in MAINLAND_GEO_DOMAINS],
        *[f"DOMAIN-SUFFIX,{d},CN-Domestic" for d in CN_DOMESTIC_EXTRA_DOMAINS],
        "DOMAIN-SUFFIX,bilibili.com,CN-Domestic",
        "DOMAIN-SUFFIX,bilivideo.com,CN-Domestic",
        "DOMAIN-SUFFIX,hdslb.com,CN-Domestic",
        "DOMAIN-SUFFIX,cn,CN-Domestic",
        "DOMAIN-SUFFIX,steamcontent.com,DIRECT",
        "DOMAIN-SUFFIX,windowsupdate.com,DIRECT",
        "DOMAIN-SUFFIX,delivery.mp.microsoft.com,DIRECT",
        "DOMAIN-SUFFIX,storeedge.microsoft.com,US-Workhorse",
        "DOMAIN-SUFFIX,mp.microsoft.com,US-Workhorse",
        "DOMAIN-SUFFIX,s-microsoft.com,US-Workhorse",
        # Keep Google .hk search, GitHub Copilot AI & Notion AI pinned to US-Workhorse ABOVE broad *.hk & Global-Direct-First
        "DOMAIN-SUFFIX,google.com.hk,US-Workhorse",
        "DOMAIN-SUFFIX,githubcopilot.com,US-Workhorse",
        "DOMAIN-SUFFIX,copilot-proxy.githubusercontent.com,US-Workhorse",
        "DOMAIN-SUFFIX,notion.so,US-Workhorse",
        "DOMAIN-SUFFIX,notion.site,US-Workhorse",
        # P1 Bulk-CDN Offload: divert large static model weights, package tarballs & media blobs to Global-Direct-First
        # (1000Mbps HK local fiber direct -> HK Home / US fallback) so PC background batches never saturate single :30808 MASQUE QUIC tunnel!
        "DOMAIN,cdn.midjourney.com,Global-Direct-First",
        "DOMAIN,cdn1.suno.ai,Global-Direct-First",
        "DOMAIN,cdn2.suno.ai,Global-Direct-First",
        "DOMAIN,cdn-lfs.hf.co,Global-Direct-First",
        "DOMAIN,cdn-lfs-us-1.hf.co,Global-Direct-First",
        "DOMAIN,cas-bridge.xethub.hf.co,Global-Direct-First",
        "DOMAIN,objects.githubusercontent.com,Global-Direct-First",
        "DOMAIN,release-assets.githubusercontent.com,Global-Direct-First",
        "DOMAIN,codeload.github.com,Global-Direct-First",
        "DOMAIN-SUFFIX,xboxlive.com,Global-Direct-First",
        # Hong Kong Banking, Gov (*.hk), Brokerages, Crypto, Jobs & Lifestyle -> HK-Finance-Lock
        *[f"DOMAIN-SUFFIX,{d},HK-Finance-Lock" for d in HK_FINANCE_LOCK_DOMAINS],
        "DOMAIN-KEYWORD,libvio,HK-Finance-Lock",
        "GEOSITE,cn,CN-Domestic",
        "GEOIP,CN,CN-Domestic,no-resolve",
        *[f"DOMAIN-SUFFIX,{d},Global-Direct-First" for d in YOUTUBE_GLOBAL_DOMAINS],
        "DOMAIN-SUFFIX,openai.com,US-Workhorse",
        "DOMAIN-SUFFIX,chatgpt.com,US-Workhorse",
        "DOMAIN-SUFFIX,oaistatic.com,US-Workhorse",
        "DOMAIN-SUFFIX,oaiusercontent.com,US-Workhorse",
        "DOMAIN-SUFFIX,sora.com,US-Workhorse",
        "DOMAIN-SUFFIX,auth0.com,US-Workhorse",
        "DOMAIN-SUFFIX,arkoselabs.com,US-Workhorse",
        "DOMAIN-KEYWORD,arkose,US-Workhorse",
        "DOMAIN-SUFFIX,gemini.google.com,US-Workhorse",
        "DOMAIN-SUFFIX,gemini.google,US-Workhorse",
        "DOMAIN-SUFFIX,aistudio.google.com,US-Workhorse",
        "DOMAIN-SUFFIX,makersuite.google.com,US-Workhorse",
        "DOMAIN-SUFFIX,generativeai.google,US-Workhorse",
        "DOMAIN-SUFFIX,ai.google.dev,US-Workhorse",
        "DOMAIN-SUFFIX,notebooklm.google.com,US-Workhorse",
        "DOMAIN-SUFFIX,notebooklm.google,US-Workhorse",
        "DOMAIN-SUFFIX,antigravity.google,US-Workhorse",
        "DOMAIN-SUFFIX,clients6.google.com,US-Workhorse",
        "DOMAIN-SUFFIX,generativelanguage.googleapis.com,US-Workhorse",
        "DOMAIN-SUFFIX,proactivebackend-pa.googleapis.com,US-Workhorse",
        "DOMAIN-SUFFIX,signaler-pa.googleapis.com,US-Workhorse",
        "DOMAIN-SUFFIX,robin-pa.googleapis.com,US-Workhorse",
        "DOMAIN-SUFFIX,robinfrontend-pa.googleapis.com,US-Workhorse",
        "DOMAIN-SUFFIX,google.com,US-Workhorse",
        "DOMAIN-SUFFIX,googleapis.com,US-Workhorse",
        "DOMAIN-SUFFIX,gstatic.com,US-Workhorse",
        "DOMAIN-SUFFIX,googleusercontent.com,US-Workhorse",
        "DOMAIN-SUFFIX,npmjs.org,Global-Direct-First",
        "DOMAIN-SUFFIX,pypi.org,Global-Direct-First",
        "DOMAIN-SUFFIX,pythonhosted.org,Global-Direct-First",
        "DOMAIN-SUFFIX,x.ai,US-Workhorse",
        "DOMAIN-SUFFIX,grok.com,US-Workhorse",
        "DOMAIN-SUFFIX,perplexity.ai,US-Workhorse",
        "DOMAIN-SUFFIX,meta.ai,Muse-US-Auto",
        "DOMAIN-SUFFIX,ai,US-Workhorse",
        "MATCH,US-Workhorse",
    ])

    resi_raw = _read_utf8(resi_yaml_path)
    rt_raw = _read_utf8(rt_path)

    resi_pairs = deduplicate_proxy_pairs(extract_inline_proxy_lines(resi_raw))
    dedicated_att_pairs = [
        (nm, yl) for nm, yl in resi_pairs
        if is_qualified_us_resi_proxy_name(nm)
    ]
    us_1x_from_primary = [(nm, yl) for nm, yl in resi_pairs if is_qualified_1x_us_proxy_name(nm)]
    # P0 Fail-Closed (DEC-MAG-022): ATT-Residential (Claude vault) MUST ONLY contain verified US residential nodes.
    # Never backfill ordinary 1x US nodes or US-Workhorse nodes into ATT-Residential; fall back strictly to ["REJECT"].
    att_pairs = list(dedicated_att_pairs)
    backup_resi_pairs = [(p["name"], "  - " + json.dumps(p, ensure_ascii=False)) for p in backup_resi_nodes]
    real_att_names = list(dict.fromkeys([nm for nm, _ in att_pairs] + backup_resi_names))
    att_names = list(real_att_names) if real_att_names else ["REJECT"]

    wh_node_pairs = [(p["name"], "  - " + json.dumps(p, ensure_ascii=False)) for p in workhorse_nodes]
    extra_wh_pairs = list(zip(extra_wh_names, extra_wh_yaml_lines))
    primary_1x_names = [nm for nm, _ in us_1x_from_primary]
    prefer_standby_primary = bool(enable_hl and homelab.get("prefer_standby_relay_primary", False))
    if prefer_standby_primary and standby_relay_names:
        t2_relay_names = [n for n in standby_relay_names if n.startswith("Tier2-Standby-Relay")]
        other_relay_names = [n for n in standby_relay_names if not n.startswith("Tier2-Standby-Relay")]
        wh_names = list(dict.fromkeys(t2_relay_names + [p["name"] for p in workhorse_nodes] + extra_wh_names + other_relay_names))
    else:
        wh_names = list(dict.fromkeys([p["name"] for p in workhorse_nodes] + extra_wh_names + standby_relay_names))
    if not wh_names:
        wh_names = list(dict.fromkeys(real_att_names + primary_1x_names))
    if not wh_names:
        print("ABORT: No qualified US 1x or US residential proxy nodes discovered in Clash Verge profiles; preserving existing Script.js and runtime config.", file=sys.stderr)
        raise SystemExit(2)

    ssot_ver = read_ssot_version(PANEL_DIR)
    js_regex_decl = export_js_regex_declarations("  ")
    injected_proxies = [*backup_resi_nodes, *workhorse_nodes, *extra_proxies]
    js_code = f"""// NENEXU 3-Lane Local Runtime Script v{ssot_ver} (Auto-compiled for local Clash Verge profile)
function main(config, profileName) {{
  const injectedProxies = {json.dumps(injected_proxies, ensure_ascii=False, indent=2)};
  const backupResiNames = {json.dumps(backup_resi_names, ensure_ascii=False)};
{js_regex_decl}
  const seenOrigNames = new Set();
  const origProxies = (Array.isArray(config.proxies) ? config.proxies : [])
    .filter(p => {{
      if (!p || !p.name || p.name.startsWith("NENEXU-Residential") || p.name.startsWith("NENEXU-Quota")) return false;
      if (seenOrigNames.has(p.name)) return false;
      seenOrigNames.add(p.name);
      return true;
    }});
  const attNodes = origProxies.filter(p => resiRegex.test(p.name) && (usRegex.test(p.name) || usResiBrandRegex.test(p.name)) && !nonUsRegex.test(p.name) && !badMultRegex.test(p.name) && !poisonedRegex.test(p.name)).map(p => p.name);
  const us1xOrigNodes = origProxies.filter(p => usRegex.test(p.name) && !nonUsRegex.test(p.name) && !badMultRegex.test(p.name) && !poisonedRegex.test(p.name)).map(p => p.name);
  const attFallbackList = Array.from(new Set([...attNodes, ...backupResiNames]));
  const safeAttList = attFallbackList.length > 0 ? attFallbackList : ["REJECT"];

  const existingNames = new Set(origProxies.map(p => p.name));
  for (const ipx of injectedProxies) {{
    if (ipx && ipx.name && !existingNames.has(ipx.name)) {{
      origProxies.push(ipx);
      existingNames.add(ipx.name);
    }}
  }}
  config.proxies = origProxies;
  delete config["sub-rules"];

  config.listeners = [{{ name: "claude-att-7898", type: "mixed", port: 7898, listen: "{LH}", udp: false }}];
  config["find-process-mode"] = "always";
  config["ipv6"] = false;
  config.tun = Object.assign({{}}, config.tun || {{}}, {{
    enable: true,
    stack: "gvisor",
    "auto-route": true,
    "strict-route": {'true' if calibrated_strict_route else 'false'},
    "auto-detect-interface": true,
    "dns-hijack": ["any:53", "tcp://any:53"],
    "route-exclude-address": {json.dumps(tun_excludes, ensure_ascii=False)}{f',\n    "exclude-interface": {json.dumps(tun_exclude_ifaces, ensure_ascii=False)}' if tun_exclude_ifaces else ''}
  }});
  config["hosts"] = Object.assign({{}}, config["hosts"] || {{}}, {json.dumps(extra_hosts, ensure_ascii=False)});

  if (config.dns) {{
    config.dns["use-hosts"] = true;
    config.dns["listen"] = "{LH}:1053";
    config.dns["ipv6"] = false;
    const fif = new Set((config.dns["fake-ip-filter"] || []).filter(d => !/xiaohongshu|xhslink|gov\\.cn|chinatax|gdzwfw|gsxt|ccopyright|xlkshop|xyys|chaitin|bjyouzhixin{('|douyin|zjcdn|bytefcdnrd|smtcdns|ctcdn\\.com\\.cn|jomodns|toutiaovod|huoshanvod|ixiguavod|bdxiguavod|volcvideo') if has_cn_pure else ''}/i.test(String(d))));
    {json.dumps(base_fif, ensure_ascii=False)}.forEach(d => fif.add(d));
    config.dns["fake-ip-filter"] = Array.from(fif);
    config.dns["respect-rules"] = true;
    config.dns["default-nameserver"] = ["119.29.29.29", "223.5.5.5"];
    config.dns["proxy-server-nameserver"] = ["https://223.5.5.5/dns-query", "https://doh.pub/dns-query"];
    config.dns["nameserver"] = ["119.29.29.29", "223.5.5.5", "https://doh.pub/dns-query"];
    config.dns["nameserver-policy"] = Object.assign({{}}, config["nameserver-policy"] || config.dns["nameserver-policy"] || {{}}, {json.dumps(ns_policy, ensure_ascii=False)});
  }}

  const whNames = {json.dumps(wh_names, ensure_ascii=False)};
  const safeWhNames = whNames.length > 0 ? whNames : (us1xOrigNodes.length > 0 ? us1xOrigNodes : safeAttList);
  const primaryResiExpired = {'true' if primary_resi_expired else 'false'};
  const realAttList = attFallbackList;
  const museActiveResi = (primaryResiExpired && (backupResiNames.length > 0 || safeWhNames.length > 0)) ? backupResiNames : realAttList;
  const museUsFallback = Array.from(new Set([...museActiveResi, "US-Workhorse-Auto"]));
  config["proxy-groups"] = [
    {{ name: "Proxy", type: "select", proxies: ["US-Workhorse", "ATT-Residential", "DIRECT"] }},
    {{ name: "ATT-Residential", type: "fallback", url: "https://cp.cloudflare.com/generate_204", interval: 90, timeout: 8000, "max-failed-times": 3, lazy: true, proxies: safeAttList }},
    {{ name: "Muse-US-Auto", type: "fallback", url: "https://cp.cloudflare.com/generate_204", interval: 120, timeout: 8000, "max-failed-times": 3, lazy: true, proxies: museUsFallback }},
    {{ name: "US-Workhorse", type: "select", proxies: ["US-Workhorse-Auto", ...safeWhNames] }},
    {{ name: "US-Workhorse-Auto", type: "fallback", url: "https://www.gstatic.com/generate_204", interval: 30, timeout: 3500, "max-failed-times": 2, lazy: false, proxies: safeWhNames }},
    {{ name: "Global-Direct-First", type: "fallback", url: "https://www.youtube.com/generate_204", interval: 90, lazy: false, proxies: {json.dumps(global_direct_proxies, ensure_ascii=False)} }},
    {{ name: "HK-Finance-Lock", type: "fallback", url: "https://www.gstatic.com/generate_204", interval: 60, lazy: false, proxies: {json.dumps(hk_fin_proxies, ensure_ascii=False)} }},
    {{ name: "CN-Domestic", type: "select", proxies: {json.dumps(cn_dom_proxies, ensure_ascii=False)} }},
    {{ name: "CN-Mainland-Geo", type: "fallback", url: "http://connect.rom.miui.com/generate_204", interval: 60, lazy: false, proxies: {json.dumps(cn_geo_proxies, ensure_ascii=False)} }},
    {{ name: "CN-UU-FastPath", type: "fallback", url: "http://connect.rom.miui.com/generate_204", interval: 60, lazy: false, proxies: {json.dumps(uu_proxies, ensure_ascii=False)} }},
    {{ name: "Douyin-GZ-Auto", type: "fallback", url: "http://connect.rom.miui.com/generate_204", interval: 60, lazy: false, proxies: {json.dumps(dy_auto_proxies, ensure_ascii=False)} }},
    {{ name: "Douyin-Video", type: "select", proxies: {json.dumps(dy_select_proxies, ensure_ascii=False)} }},
    {{ name: "OnceHuman-Region", type: "select", proxies: {json.dumps(oh_proxies, ensure_ascii=False)} }},
    ...{json.dumps(extra_groups, ensure_ascii=False)}
  ];
  config.rules = {json.dumps(rules_list, ensure_ascii=False, indent=2)};
  return config;
}}
"""

    pipe_m = re.search(r"(?m)^external-controller-pipe:\s*(.+)$", rt_raw)
    ec_m = re.search(r"(?m)^external-controller:\s*['\"]?([0-9.:]*)['\"]?$", rt_raw)
    sec_m = re.search(r"(?m)^secret:\s*(.+)$", rt_raw)
    mp_m = re.search(r"(?m)^mixed-port:\s*(\d+)$", rt_raw)
    ec_pipe_line = pipe_m.group(0) if pipe_m else ""
    ec_http = ec_m.group(1).strip() if ec_m else ""
    secret = sec_m.group(1).strip().strip("'\"") if sec_m else "set-your-secret"
    mixed_port = int(mp_m.group(1)) if mp_m else 7897

    prev_cn_choice = "DIRECT"
    prev_oh_choice = "DIRECT"
    prev_dy_choice = dy_select_proxies[0]
    try:
        raw_cn = mihomo_control_call("GET", "/proxies/CN-Domestic", secret, ec_http)
        body_cn = raw_cn.split("\r\n\r\n", 1)[-1]
        i, j = body_cn.find("{"), body_cn.rfind("}")
        if i != -1 and j != -1:
            cand_cn = json.loads(body_cn[i : j + 1]).get("now") or "DIRECT"
            if cand_cn in cn_dom_proxies:
                prev_cn_choice = cand_cn
    except Exception:
        pass
    try:
        raw_oh = mihomo_control_call("GET", "/proxies/OnceHuman-Region", secret, ec_http)
        body_oh = raw_oh.split("\r\n\r\n", 1)[-1]
        i, j = body_oh.find("{"), body_oh.rfind("}")
        if i != -1 and j != -1:
            cand_oh = json.loads(body_oh[i : j + 1]).get("now") or "DIRECT"
            if cand_oh in oh_proxies:
                prev_oh_choice = cand_oh
    except Exception:
        pass
    try:
        raw_dy = mihomo_control_call("GET", "/proxies/Douyin-Video", secret, ec_http)
        body_dy = raw_dy.split("\r\n\r\n", 1)[-1]
        i, j = body_dy.find("{"), body_dy.rfind("}")
        if i != -1 and j != -1:
            cand_dy = json.loads(body_dy[i : j + 1]).get("now") or dy_select_proxies[0]
            if cand_dy in dy_select_proxies:
                prev_dy_choice = cand_dy
    except Exception:
        pass

    if primary_resi_expired and (backup_resi_names or wh_names):
        muse_us_names = list(dict.fromkeys([*backup_resi_names, "US-Workhorse-Auto"]))
    else:
        muse_us_names = list(dict.fromkeys([*real_att_names, "US-Workhorse-Auto"]))
    ex_px_pairs = [(p["name"], "  - " + json.dumps(p, ensure_ascii=False)) for p in extra_proxies]
    deduped_all_proxies = deduplicate_proxy_pairs([
        *ex_px_pairs,
        *att_pairs,
        *us_1x_from_primary,
        *backup_resi_pairs,
        *wh_node_pairs,
        *extra_wh_pairs,
    ])
    deduped_proxy_lines = [yl for _, yl in deduped_all_proxies]
    ex_grp_yaml = ""
    for eg in extra_groups:
        ex_grp_yaml += (
            f"\n  - name: {eg['name']}\n"
            f"    type: {eg['type']}\n"
            f"    url: {eg['url']}\n"
            f"    interval: {eg['interval']}\n"
            f"    lazy: {'true' if eg.get('lazy') else 'false'}\n"
            f"    proxies: {json.dumps(eg['proxies'], ensure_ascii=False)}"
        )

    tun_excl_yaml = "\n".join(f"    - {c}" for c in tun_excludes)
    tun_excl_iface_block = ""
    if tun_exclude_ifaces:
        tun_excl_iface_block = "\n  exclude-interface:\n" + "\n".join(f"    - {ifc}" for ifc in tun_exclude_ifaces)
    fif_yaml = "\n".join(f'    - "{d}"' for d in base_fif)
    ns_pol_yaml = "\n".join(f"    '{k}': {json.dumps(v, ensure_ascii=False)}" for k, v in ns_policy.items())
    hosts_block = ""
    if extra_hosts:
        hosts_block = "hosts:\n" + "\n".join(f"  {k}: {v}" for k, v in extra_hosts.items()) + "\n"
    rules_yaml = "\n".join(f'  - "{r}"' for r in rules_list)
    ec_line = f"external-controller: '{ec_http}'" if ec_http else "external-controller: ''"

    rt_yaml = f"""# Generated by NENEXU v{ssot_ver} Universal 3-Lane SSOT Compiler
mode: rule
mixed-port: {mixed_port}
allow-lan: false
log-level: info
ipv6: false
{ec_line}
secret: {secret}
unified-delay: true
{ec_pipe_line}
tun:
  enable: true
  stack: gvisor
  auto-route: true
  strict-route: {'true' if calibrated_strict_route else 'false'}
  auto-detect-interface: true
  dns-hijack:
    - any:53
    - tcp://any:53
  route-exclude-address:
{tun_excl_yaml}{tun_excl_iface_block}
tcp-concurrent: true
find-process-mode: always
profile:
  store-selected: true
sniffer:
  enable: true
  parse-pure-ip: true
  override-destination: false
  force-dns-mapping: true
  sniff:
    TLS:
      ports: [443]
    HTTP:
      ports: [80, 8080, 8443]
geodata-mode: true
geo-auto-update: false
listeners:
  - name: claude-att-7898
    type: mixed
    port: 7898
    listen: {LH}
    udp: false
{hosts_block}dns:
  enable: true
  use-hosts: true
  listen: {LH}:1053
  ipv6: false
  enhanced-mode: fake-ip
  fake-ip-range: 198.18.0.1/16
  fake-ip-filter:
{fif_yaml}
  respect-rules: true
  default-nameserver: ['119.29.29.29', '223.5.5.5']
  nameserver: ['119.29.29.29', '223.5.5.5', 'https://doh.pub/dns-query']
  proxy-server-nameserver: ['https://223.5.5.5/dns-query', 'https://doh.pub/dns-query']
  nameserver-policy:
{ns_pol_yaml}
proxies:
{chr(10).join(deduped_proxy_lines)}
proxy-groups:
  - name: Proxy
    type: select
    proxies: ["US-Workhorse", "ATT-Residential", "DIRECT"]
  - name: ATT-Residential
    type: fallback
    url: https://cp.cloudflare.com/generate_204
    interval: 90
    timeout: 8000
    max-failed-times: 3
    lazy: true
    proxies: {json.dumps(att_names, ensure_ascii=False)}
  - name: Muse-US-Auto
    type: fallback
    url: https://cp.cloudflare.com/generate_204
    interval: 120
    timeout: 8000
    max-failed-times: 3
    lazy: true
    proxies: {json.dumps(muse_us_names, ensure_ascii=False)}
  - name: US-Workhorse
    type: select
    proxies: {json.dumps(["US-Workhorse-Auto", *wh_names], ensure_ascii=False)}
  - name: US-Workhorse-Auto
    type: fallback
    url: https://www.gstatic.com/generate_204
    interval: 30
    timeout: 3500
    max-failed-times: 2
    lazy: false
    proxies: {json.dumps(wh_names, ensure_ascii=False)}
  - name: Global-Direct-First
    type: fallback
    url: https://www.youtube.com/generate_204
    interval: 90
    lazy: false
    proxies: {json.dumps(global_direct_proxies, ensure_ascii=False)}
  - name: HK-Finance-Lock
    type: fallback
    url: https://www.gstatic.com/generate_204
    interval: 60
    lazy: false
    proxies: {json.dumps(hk_fin_proxies, ensure_ascii=False)}
  - name: CN-Domestic
    type: select
    proxies: {json.dumps(cn_dom_proxies, ensure_ascii=False)}
  - name: CN-Mainland-Geo
    type: fallback
    url: http://connect.rom.miui.com/generate_204
    interval: 60
    lazy: false
    proxies: {json.dumps(cn_geo_proxies, ensure_ascii=False)}
  - name: CN-UU-FastPath
    type: fallback
    url: http://connect.rom.miui.com/generate_204
    interval: 60
    lazy: false
    proxies: {json.dumps(uu_proxies, ensure_ascii=False)}
  - name: Douyin-GZ-Auto
    type: fallback
    url: http://connect.rom.miui.com/generate_204
    interval: 60
    lazy: false
    proxies: {json.dumps(dy_auto_proxies, ensure_ascii=False)}
  - name: Douyin-Video
    type: select
    proxies: {json.dumps(dy_select_proxies, ensure_ascii=False)}
  - name: OnceHuman-Region
    type: select
    proxies: {json.dumps(oh_proxies, ensure_ascii=False)}{ex_grp_yaml}
rules:
{rules_yaml}
"""
    pf_ok, pf_msg = preflight_validate_mihomo_yaml(rt_yaml, cv_dir)
    if not pf_ok:
        print(f"ABORT: Mihomo preflight validation (-t) rejected generated configuration:\n{pf_msg}", file=sys.stderr)
        raise SystemExit(3)

    prof_dir = os.path.join(cv_dir, "profiles")
    os.makedirs(prof_dir, exist_ok=True)
    for sc_file in prof_info.get("script_files") or ["Script.js"]:
        _write_utf8(os.path.join(prof_dir, sc_file), js_code)

    _write_utf8(rt_path, rt_yaml)

    # Auto-harden Clash Verge top-level config.yaml (stack: gvisor, ipv6: false) & profiles.yaml (update_interval >= 1440)
    # so fresh installs & friends never suffer Windows Public-firewall mixed-stack TUN blackholes or hourly reload churn.
    try:
        cv_cfg_path = os.path.join(cv_dir, "config.yaml")
        if os.path.isfile(cv_cfg_path):
            c_txt = _read_utf8(cv_cfg_path)
            c_new = re.sub(r"(?m)^(\s*stack:\s*)(?:mixed|system)\s*$", r"\1gvisor", c_txt, flags=re.I)
            c_new = re.sub(r"(?m)^ipv6:\s*true\s*$", "ipv6: false", c_new, flags=re.I)
            if c_new != c_txt:
                _write_utf8(cv_cfg_path, c_new)
        cv_prof_path = os.path.join(cv_dir, "profiles.yaml")
        if os.path.isfile(cv_prof_path):
            p_txt = _read_utf8(cv_prof_path)
            p_new = re.sub(
                r"(?m)^(\s*update_interval:\s*)(\d+)\s*$",
                lambda m: f"{m.group(1)}1440" if 0 < int(m.group(2)) < 720 else m.group(0),
                p_txt,
            )
            if primary_resi_expired:
                p_new = re.sub(r"(?m)^(\s*allow_auto_update:\s*)true\s*$", r"\1false", p_new, flags=re.I)
            if p_new != p_txt:
                _write_utf8(cv_prof_path, p_new)
    except Exception:
        pass

    resp = mihomo_control_call("PUT", "/configs?force=true", secret, ec_http, json.dumps({"payload": rt_yaml}).encode("utf-8"))
    first_hdr = resp.splitlines()[0] if resp else "NO_ACTIVE_CONTROLLER"
    print("HOT_RELOAD_RESP:", first_hdr)
    if resp:
        m_st = re.search(r"^HTTP/\d+(?:\.\d+)?\s+(\d{3})\b", first_hdr)
        if (not m_st) or (int(m_st.group(1)) not in (200, 204)):
            _write_utf8(rt_path, rt_raw)
            print(f"ABORT: Mihomo controller rejected hot-reload ({first_hdr}); rolled back clash-verge.yaml.", file=sys.stderr)
            raise SystemExit(4)
    mihomo_control_call("POST", "/cache/fakeip/flush", secret, ec_http)
    mihomo_control_call("POST", "/cache/dns/flush", secret, ec_http)
    time.sleep(0.5)
    try:
        raw_conns = mihomo_control_call("GET", "/connections", secret, ec_http)
        body_conns = raw_conns.split("\r\n\r\n", 1)[-1]
        ci, cj = body_conns.find("{"), body_conns.rfind("}")
        if ci != -1 and cj != -1:
            for c_item in (json.loads(body_conns[ci : cj + 1]).get("connections") or []):
                c_md = c_item.get("metadata") or {}
                c_mp = str(c_md.get("processPath") or c_md.get("process") or "").lower()
                c_mh = str(c_md.get("host") or c_md.get("sniffHost") or "").lower()
                if any(p_tok in c_mp for p_tok in ("muse", "olk.exe", "wwahost")) or any(tok in c_mh for tok in ("metaaivm", "meta.ai", "muse.ai", "live.com", "microsoftonline.com", "msauth.net", "msftauth.net")):
                    c_id = c_item.get("id")
                    if c_id:
                        mihomo_control_call("DELETE", f"/connections/{c_id}", secret, ec_http)
    except Exception:
        pass

    if prev_cn_choice in cn_dom_proxies:
        mihomo_control_call("PUT", "/proxies/CN-Domestic", secret, ec_http, json.dumps({"name": prev_cn_choice}).encode("utf-8"))
    if prev_oh_choice in oh_proxies:
        mihomo_control_call("PUT", "/proxies/OnceHuman-Region", secret, ec_http, json.dumps({"name": prev_oh_choice}).encode("utf-8"))
    if prev_dy_choice in dy_select_proxies:
        mihomo_control_call("PUT", "/proxies/Douyin-Video", secret, ec_http, json.dumps({"name": prev_dy_choice}).encode("utf-8"))
    mihomo_control_call("PUT", "/proxies/US-Workhorse", secret, ec_http, json.dumps({"name": "US-Workhorse-Auto"}).encode("utf-8"))
    # Immediately warm active non-lazy fallback groups so cold reload never leaves a 60s window on unprobed fallback index
    for fb_grp, fb_url in (
        ("US-Workhorse-Auto", "https://www.gstatic.com/generate_204"),
        ("Global-Direct-First", "https://www.youtube.com/generate_204"),
        ("HK-Finance-Lock", "https://www.gstatic.com/generate_204"),
        ("CN-Mainland-Geo", "http://connect.rom.miui.com/generate_204"),
        ("CN-UU-FastPath", "http://connect.rom.miui.com/generate_204"),
        ("Douyin-GZ-Auto", "http://connect.rom.miui.com/generate_204"),
    ):
        q_grp = urllib.parse.quote(fb_grp, safe="")
        q_url = urllib.parse.quote(fb_url, safe="")
        mihomo_control_call("GET", f"/proxies/{q_grp}/delay?timeout=4000&url={q_url}", secret, ec_http)

    if os.name == "nt":
        try:
            uwp_wam_bypass = [
                "*.msftconnecttest.com", "*.msftncsi.com",
                "*.live.com", "*.microsoftonline.com",
                "*.microsoft.com", "*.s-microsoft.com",
                "*.windows.com", "*.windows.net", "*.windowsupdate.com", "*.xboxlive.com",
                "*.msauth.net", "*.msftauth.net", "*.sfx.ms", "*.gfx.ms",
                "*.msecnd.net", "*.akamaihd.net", "*.akamaized.net", "*.digicert.com",
            ]
            rm_tokens = {str(t).strip().lower() for t in (homelab.get("sysproxy_remove_bypass_tokens") or []) if str(t).strip()}
            add_tokens = list(dict.fromkeys([*uwp_wam_bypass, *[str(t).strip() for t in (homelab.get("sysproxy_add_bypass_tokens") or []) if str(t).strip()]]))
            def _rewrite_bypass(raw_bp: str) -> str:
                base_bp = str(raw_bp).strip() or "localhost;127.*;10.*;172.16.*;192.168.*"
                parts = [p.strip() for p in base_bp.split(";") if p.strip() and p.strip().lower() not in rm_tokens]
                low_set = {p.lower() for p in parts}
                for at in add_tokens:
                    if at.lower() not in low_set:
                        parts.append(at)
                        low_set.add(at.lower())
                return ";".join(parts)

            if rm_tokens or add_tokens:
                vy_path = os.path.join(cv_dir, "verge.yaml")
                if os.path.isfile(vy_path):
                    vy_txt = open(vy_path, "r", encoding="utf-8", errors="replace").read()
                    vy_txt_new = re.sub(r"(?m)^use_default_bypass:\s*true\b", "use_default_bypass: false", vy_txt)
                    m_bp = re.search(r"(?m)^system_proxy_bypass:\s*['\"]?([^'\"\r\n]+)['\"]?$", vy_txt_new)
                    if m_bp:
                        vy_txt_new = vy_txt_new[:m_bp.start()] + f"system_proxy_bypass: '{_rewrite_bypass(m_bp.group(1))}'" + vy_txt_new[m_bp.end():]
                    if vy_txt_new != vy_txt:
                        open(vy_path, "w", encoding="utf-8").write(vy_txt_new)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, f"{LH}:{mixed_port}")
                if rm_tokens or add_tokens:
                    try:
                        cur_ov, _ = winreg.QueryValueEx(k, "ProxyOverride")
                    except Exception:
                        cur_ov = ""
                    new_ov = _rewrite_bypass(cur_ov)
                    if new_ov != cur_ov:
                        winreg.SetValueEx(k, "ProxyOverride", 0, winreg.REG_SZ, new_ov)
            wininet = ctypes.windll.Wininet
            wininet.InternetSetOptionW(0, 39, 0, 0)
            wininet.InternetSetOptionW(0, 37, 0, 0)
            subprocess.run(["ipconfig", "/flushdns"], capture_output=True, creationflags=0x08000000, timeout=5)
        except Exception:
            pass
    if resp:
        print(f"STAGE2_V{ssot_ver.replace('.', '')}_UNIVERSAL_RELOAD_OK")
    else:
        print(f"STAGE2_V{ssot_ver.replace('.', '')}_OFFLINE_COMPILE_OK")


if __name__ == "__main__":
    main()
