#!/usr/bin/env python3
"""
NENEXU Single Source of Truth (SSOT) Exit Policy, ASN Classifier & Version Registry.
100% Python Standard Library — Shared across Patrol-QuotaGuard, stage2_deploy_and_cutover,
serve_standby_18989_relay, and local mobile-sync (:18989) to eliminate multi-file regex drift.
"""
import ipaddress
import json
import os
import re

POLICY_DIR = os.path.dirname(os.path.abspath(__file__))


def read_ssot_version(base_dir: str = "") -> str:
    candidates = []
    if base_dir:
        candidates.append(os.path.join(base_dir, "VERSION"))
    candidates.append(os.path.join(POLICY_DIR, "VERSION"))
    candidates.append(os.path.abspath(os.path.join(POLICY_DIR, "..", "VERSION")))
    for p in candidates:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as rf:
                    v = rf.read().strip().lstrip("\ufeff")
                if v:
                    return v
            except Exception:
                pass
    return "0.0.0"


SSOT_VERSION = read_ssot_version()

RESI_PATTERN = r"resip|vimovox|att|at&t|住宅|static|isp|200g"
US_RESI_BRAND_PATTERN = r"resip|vimovox|(?<![A-Za-z])att(?![A-Za-z])|at&t"
US_PATTERN = (
    r"美国|美西|美东|洛杉矶|圣何塞|西雅图|硅谷|达拉斯|芝加哥|纽约|"
    r"(?<![A-Za-z])(?:US|USA)(?![A-Za-z])|United\s+States"
)
NON_US_PATTERN = (
    r"香港|台湾|新加坡|日本|韩国|英国|德国|土耳其|印度|马来|亚洲|俄罗斯|法国|加拿大|澳大利亚|爱沙尼亚|"
    r"(?<![A-Za-z])(?:HK|HKG|SG|SGP|TW|TWN|JP|JPN|KR|KOR|UK|GBR|DE|DEU|FR|FRA|CA|CAN|AU|AUS|RU|RUS|IN|IND|MY|MYS|TR|TUR|EE|EST)(?![A-Za-z])"
)
BAD_MULT_PATTERN = r"(?:[2-9]|\d{2,})(?:\.\d+)?\s*(?:x|倍)|1\.[1-9]\d*\s*(?:x|倍)|高倍率|倍率"
POISONED_NODE_PATTERN = (
    r"1060sk|1061sk|100\d优化|101\d优化|1020优化|1070原生|1071原生|1072原生|"
    r"1075原生|1078原生|1079原生|1080原生|1081原生"
)

RESI_RE = re.compile(rf"({RESI_PATTERN})", re.I)
US_RESI_BRAND_RE = re.compile(rf"({US_RESI_BRAND_PATTERN})", re.I)
US_RE = re.compile(rf"({US_PATTERN})", re.I)
NON_US_RE = re.compile(rf"({NON_US_PATTERN})", re.I)
BAD_MULT_RE = re.compile(rf"({BAD_MULT_PATTERN})", re.I)
POISONED_NODE_RE = re.compile(rf"({POISONED_NODE_PATTERN})", re.I)

BAD_AI_ASN_RE = re.compile(r"(akile|as61112\b|n963|as963\b|bluevps|as62005\b)", re.I)
EYEBALL_ISP_RE = re.compile(
    r"(at&t|as7018\b|sbcglobal|verizon|as701\b|comcast|as7922\b|charter|spectrum|t-mobile|cox|frontier|centurylink|lumen)",
    re.I,
)
DATACENTER_PROXY_ASN_RE = re.compile(
    r"(baxet|as26383\b|interserver|as19318\b|colocrossing|as36352\b|psychz|as40676\b|sharktech|as46844\b|"
    r"multacom|as35916\b|zenlayer|as21859\b|choopa|vultr|as20473\b|cogent|as174\b|leaseweb|as60781\b|"
    r"hostinger|as47583\b|contabo|as51167\b|amazon|aws|as16509\b|as14618\b|oracle|as31898\b|enzu|as18978\b|"
    r"m247|as9009\b|datacamp|as60068\b|as212238\b|hostpapa|digitalocean|as14061\b|linode|as63949\b|"
    r"akamai|as20940\b|hetzner|as24940\b|ovh|as16276\b|cloudflare|as13335\b|as209242\b|google\s*cloud|"
    r"google\s*llc|as15169\b|as396982\b|microsoft|azure|as8075\b|as8068\b|fastly|as54113\b|scaleway|as12876\b|"
    r"upcloud|as202053\b|kamatera|as36007\b|ionos|as8560\b|racknerd|as397630\b|dmit|as54574\b|bandwagon|"
    r"it7|as25820\b|xtom|as3214\b|hurricane|as6939\b|gcore|as199524\b|tzulo|as11878\b|clouvider|as62240\b|"
    r"frantech|buyvm|as53667\b|softlayer|as36351\b|unified\s*layer|as46606\b|servermania|as55286\b|"
    r"voxility|as3223\b|i3d|as49544\b|tefincom|as136787\b|alibaba|aliyun|as45102\b|as37963\b|tencent|"
    r"as132203\b|newserverlife|as49791\b)",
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

_BLOCKED_IPV4_NETS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
)


def is_routable_exit_ipv4(ip_s: str) -> bool:
    s = str(ip_s or "").strip()
    if not s:
        return False
    try:
        addr = ipaddress.IPv4Address(s)
    except Exception:
        return False
    return not any(addr in net for net in _BLOCKED_IPV4_NETS)


def inspect_public_asn_tokens(org_s: str) -> tuple:
    """Returns (has_explicit_asn, all_tokens_valid_public).
    Any RFC 5398 doc ASN (64496-64511, 65536-65551), RFC 6996/7300 private/reserved ASN (64512-65535, 65552-131071, 4200000000+), or AS0 vetoes immediately."""
    matches = re.findall(r"\bAS(\d+)\b", str(org_s or ""), re.I)
    if not matches:
        return (False, False)
    for tok in matches:
        n = int(tok)
        if n <= 0 or (64496 <= n <= 131071) or n >= 4200000000:
            return (True, False)
    return (True, True)


def has_valid_public_asn(org_s: str) -> bool:
    has_asn, all_valid = inspect_public_asn_tokens(org_s)
    return bool(has_asn and all_valid)


def is_clean_us_ai_exit(ip: str, loc: str, org: str = "", reject_datacenter: bool = False) -> bool:
    ip_s = str(ip or "").strip()
    if (not is_routable_exit_ipv4(ip_s)) or str(loc or "").strip().upper() != "US":
        return False
    if any(ip_s.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES):
        return False
    org_s = str(org or "").strip()
    if org_s:
        has_asn, all_valid = inspect_public_asn_tokens(org_s)
        if has_asn and (not all_valid):
            return False
        if BAD_AI_ASN_RE.search(org_s):
            return False
    if reject_datacenter:
        if not org_s:
            return False
        if DATACENTER_PROXY_ASN_RE.search(org_s):
            return False
        has_asn, all_valid = inspect_public_asn_tokens(org_s)
        if has_asn:
            if not all_valid:
                return False
        elif not EYEBALL_ISP_RE.search(org_s):
            return False
    return True


def should_reject_datacenter(panel_dir: str = "") -> bool:
    base = panel_dir or POLICY_DIR
    for fn in ("local_config.json", "local_homelab.json"):
        fp = os.path.join(base, fn)
        if os.path.isfile(fp):
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as rf:
                    d = json.load(rf)
                if isinstance(d, dict):
                    for k in ("strict_residential_only", "reject_datacenter"):
                        if k in d and isinstance(d[k], bool):
                            return bool(d[k])
            except Exception:
                pass
    if os.path.isdir(os.path.expandvars(r"%LOCALAPPDATA%\NENEXU\MuseVault")):
        return True
    return False


def is_qualified_us_resi_proxy_name(nm: str) -> bool:
    s = str(nm or "").strip()
    return bool(
        s
        and RESI_RE.search(s)
        and (US_RE.search(s) or US_RESI_BRAND_RE.search(s))
        and (not NON_US_RE.search(s))
        and (not BAD_MULT_RE.search(s))
        and (not POISONED_NODE_RE.search(s))
    )


def is_qualified_1x_us_proxy_name(nm: str) -> bool:
    s = str(nm or "").strip()
    return bool(
        s
        and US_RE.search(s)
        and (not NON_US_RE.search(s))
        and (not BAD_MULT_RE.search(s))
        and (not POISONED_NODE_RE.search(s))
    )


def classify_us_exit_tier(
    ip: str,
    loc: str,
    region: str = "",
    org: str = "",
    google_ok: bool = False,
    codex_ok: bool = False,
    delay_ms: int = 9999,
) -> dict:
    """Deterministic tier classifier for US AI pool scanning:
    Tier 1: California residential / clean eyeball ISP + Google US + Codex pass
    Tier 2: Other US residential / clean native ISP + Google US + Codex pass
    Tier 3: US usable (datacenter or partial AI admission, fallback/manual only)
    Tier 4: Rejected (non-US, poisoned ASN/IP, Google HK/CN, or unreachable)
    """
    ip_s = str(ip or "").strip()
    loc_u = str(loc or "").strip().upper()
    reg_s = str(region or "").strip()
    org_s = str(org or "").strip()
    ms = int(delay_ms) if isinstance(delay_ms, (int, float)) and int(delay_ms) > 0 else 9999

    is_ca = bool(
        re.search(r"\bcalifornia\b|^ca$", reg_s, re.I)
        or any(tok in reg_s.lower() for tok in ("los angeles", "san jose", "irvine", "san francisco", "silicon valley"))
    )
    has_asn, all_valid_asn = inspect_public_asn_tokens(org_s)
    is_bad_asn = bool(
        (org_s and BAD_AI_ASN_RE.search(org_s))
        or (has_asn and not all_valid_asn)
        or any(ip_s.startswith(pfx) for pfx in BAD_AI_IP_PREFIXES)
    )
    is_eyeball = bool(org_s and EYEBALL_ISP_RE.search(org_s))
    is_dc = bool(org_s and DATACENTER_PROXY_ASN_RE.search(org_s))

    if (not is_routable_exit_ipv4(ip_s)) or loc_u != "US" or is_bad_asn:
        ip_type = "rejected"
        ip_type_label = "非美区/已排雷" if loc_u != "US" else "高风险段/已排雷"
        return {
            "tier": 4,
            "tier_label": "已排雷",
            "ip_type": ip_type,
            "ip_type_label": ip_type_label,
            "is_california": is_ca,
            "sort_key": (4, 1, 1, ms),
        }

    if is_eyeball and (not is_dc):
        ip_type = "residential"
        ip_type_label = "加州住宅" if is_ca else "美区住宅"
    elif is_dc:
        ip_type = "datacenter"
        ip_type_label = "加州机房" if is_ca else "美区机房"
    else:
        ip_type = "isp_native"
        ip_type_label = "加州原生" if is_ca else "美区原生"

    both_ai = bool(google_ok and codex_ok)
    any_ai = bool(google_ok or codex_ok)

    if both_ai and ip_type in ("residential", "isp_native") and is_ca:
        tier, tier_label = 1, "加州首选"
    elif both_ai and ip_type in ("residential", "isp_native"):
        tier, tier_label = 2, "美区纯净"
    elif any_ai and is_ca and ip_type == "residential":
        tier, tier_label = 2, "加州住宅"
    elif any_ai:
        tier, tier_label = 3, ("机房备选" if ip_type == "datacenter" else "部分可用")
    else:
        tier, tier_label = 4, "AI 拦截"

    type_pri = 0 if ip_type == "residential" else (1 if ip_type == "isp_native" else 2)
    return {
        "tier": tier,
        "tier_label": tier_label,
        "ip_type": ip_type,
        "ip_type_label": ip_type_label,
        "is_california": is_ca,
        "sort_key": (tier, 0 if is_ca else 1, type_pri, ms),
    }


def export_js_regex_declarations(indent: str = "  ") -> str:
    lines = [
        f"{indent}const resiRegex = /{RESI_PATTERN}/i;",
        f"{indent}const usResiBrandRegex = /{US_RESI_BRAND_PATTERN}/i;",
        f"{indent}const usRegex = /{US_PATTERN}/i;",
        f"{indent}const nonUsRegex = /{NON_US_PATTERN}/i;",
        f"{indent}const badMultRegex = /{BAD_MULT_PATTERN}/i;",
        f"{indent}const poisonedRegex = /{POISONED_NODE_PATTERN}/i;",
    ]
    return "\n".join(lines)
