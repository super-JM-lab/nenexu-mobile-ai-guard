#!/usr/bin/env python3
"""
NENEXU Mobile Profile Rule Upgrader (SSOT V5.13)
Idempotently upgrades config/NENEXU-3Lane-Template.yaml and local device-specific
Clash Meta profiles (e.g. mobile-sync/NENEXU-{PAD,M8P,GT7P}-Mobile.yaml) to V5.13:
- Tailscale *.ts.net MagicDNS suffix -> Tailscale Direct Lane (placed before 100.64.0.0/10 portal fallback)
- Orca Mobile cloud relay / push / login (orca.dev, onorca.dev) -> Global Daily Lane (0ms HK direct, auto-proxy in Mainland)
- Google FCM (mtalk.google.com:5228) & Google RCS push -> Global Daily Lane (0ms direct in HK, auto-proxy in Mainland)
- International Email Apps & IMAP/SMTP (Outlook, Gmail, iCloud, Proton, Thunderbird/K-9) -> Global Daily Lane
- Full *.hk & HK banking/gov/brokerage/jobs/life web lock -> HK Finance Lock (with jd.hk & google.com.hk placed above)
- Newly installed domestic & self-hosted Android apps + domestic email/e-contract domains -> Local/Domestic Direct
Preserves device-specific `hosts:`, `proxies:`, and proxy-group definitions untouched.
"""
import argparse
import os
import re
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_TEMPLATE = os.path.join(REPO_ROOT, "config", "NENEXU-3Lane-Template.yaml")

LANE_GLOBAL = "\U0001f30f 全球日常出海仓"
LANE_HK = "\U0001fa99 加密与港区铁锁仓"
LANE_DOMESTIC = "\U0001f3e0 本地与国内直连仓"
LANE_TAILSCALE = "\U0001f517 Tailscale 内网直通仓"
GRP_GLOBAL_AUTO = "\u26a1 港陆全球智能无感切换"

NS_ADDITIONS = [
    ('"+.jd.hk"', '["https://223.5.5.5/dns-query", "https://doh.pub/dns-query"]'),
    ('"+.mtalk.google.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}", "https://8.8.8.8/dns-query#{LANE_GLOBAL}"]'),
    ('"+.fcm.googleapis.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.fcmconnection.googleapis.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.firebaseinstallations.googleapis.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.jibecloud.net"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.telephony.goog"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.gmail.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}", "https://8.8.8.8/dns-query#{LANE_GLOBAL}"]'),
    ('"+.outlook.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}", "https://8.8.8.8/dns-query#{LANE_GLOBAL}"]'),
    ('"+.office365.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.office.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.live.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.hotmail.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.microsoftonline.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.mail.me.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.proton.me"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.protonmail.com"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}"]'),
    ('"+.orca.dev"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}", "https://8.8.8.8/dns-query#{LANE_GLOBAL}"]'),
    ('"+.onorca.dev"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}", "https://8.8.8.8/dns-query#{LANE_GLOBAL}"]'),
    ('"+.google.com.hk"', f'["https://1.1.1.1/dns-query#{LANE_GLOBAL}", "https://8.8.8.8/dns-query#{LANE_GLOBAL}"]'),
    ('"+.hsbc.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.payme.hsbc"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.bochk.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.hangseng.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.za.group"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.welab.bank"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.mox.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.livi.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.airstarbank.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.fusionbank.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.alipayhk.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.octopuscards.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.futunn.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.futuhk.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.longportapp.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.jobsdb.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.hkstp.org"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.hkslash.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.hktvmall.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.openrice.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.28hse.com"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.gov.hk"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
    ('"+.hk"', f'["https://1.1.1.1/dns-query#{LANE_HK}"]'),
]

DOMESTIC_APPS = [
    f"PROCESS-NAME,com.nenexu.photo.uploader,{LANE_DOMESTIC}",
    f"PROCESS-NAME,app.jm.sovereign.bookorbit,{LANE_DOMESTIC}",
    f"PROCESS-NAME,com.nn.accelerator.box,{LANE_DOMESTIC}",
    f"PROCESS-NAME,com.nn.accelerator.community,{LANE_DOMESTIC}",
    f"PROCESS-NAME,com.shadowshark.quickfox,{LANE_DOMESTIC}",
    f"PROCESS-NAME,com.crgt.ilife,{LANE_DOMESTIC}",
    f"PROCESS-NAME,com.tencent.android.marvis,{LANE_DOMESTIC}",
    f"PROCESS-NAME,com.work.naiyou,{LANE_DOMESTIC}",
]

PRE_HK_EXCEPTION_RULES = [
    f"DOMAIN-SUFFIX,jd.hk,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,google.com.hk,{LANE_GLOBAL}",
]

HK_WEB_RULES = [
    f"DOMAIN-SUFFIX,hsbc.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,payme.hsbc,{LANE_HK}",
    f"DOMAIN-SUFFIX,bochk.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,hangseng.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,za.group,{LANE_HK}",
    f"DOMAIN-SUFFIX,welab.bank,{LANE_HK}",
    f"DOMAIN-SUFFIX,mox.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,livi.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,airstarbank.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,fusionbank.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,alipayhk.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,octopuscards.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,futunn.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,futuhk.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,longportapp.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,jobsdb.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,hkstp.org,{LANE_HK}",
    f"DOMAIN-SUFFIX,hkslash.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,hktvmall.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,openrice.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,28hse.com,{LANE_HK}",
    f"DOMAIN-SUFFIX,gov.hk,{LANE_HK}",
    f"DOMAIN-SUFFIX,hk,{LANE_HK}",
]

TAILSCALE_DOMAIN_RULES = [
    f"DOMAIN-SUFFIX,ts.net,{LANE_TAILSCALE}",
]

FCM_AND_INTL_MAIL_RULES = [
    f"DOMAIN-SUFFIX,orca.dev,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,onorca.dev,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,mtalk.google.com,{LANE_GLOBAL}",
    f"DOMAIN-KEYWORD,mtalk.google,{LANE_GLOBAL}",
    f"DOMAIN,fcm.googleapis.com,{LANE_GLOBAL}",
    f"DOMAIN,fcmconnection.googleapis.com,{LANE_GLOBAL}",
    f"DOMAIN,firebaseinstallations.googleapis.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,jibecloud.net,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,telephony.goog,{LANE_GLOBAL}",
    f"PROCESS-NAME,com.microsoft.office.outlook,{LANE_GLOBAL}",
    f"PROCESS-NAME,ch.protonmail.android,{LANE_GLOBAL}",
    f"PROCESS-NAME,net.thunderbird.android,{LANE_GLOBAL}",
    f"PROCESS-NAME,com.fsck.k9,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,gmail.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,outlook.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,office365.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,office.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,live.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,hotmail.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,microsoftonline.com,{LANE_GLOBAL}",
    f"DOMAIN,imap.mail.me.com,{LANE_GLOBAL}",
    f"DOMAIN,smtp.mail.me.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,mail.me.com,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,proton.me,{LANE_GLOBAL}",
    f"DOMAIN-SUFFIX,protonmail.com,{LANE_GLOBAL}",
]

DOMESTIC_EXTRA_DOMAINS = [
    f"DOMAIN-SUFFIX,126.com,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,yeah.net,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,foxmail.com,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,pingpongx.com,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,esign.cn,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,fadada.com,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,jnu.edu.cn,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,kdocs.cn,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,wps.cn,{LANE_DOMESTIC}",
    f"DOMAIN-SUFFIX,wps.com,{LANE_DOMESTIC}",
]


def upgrade_yaml_text(raw: str) -> tuple:
    newline = "\r\n" if "\r\n" in raw else "\n"
    txt = raw.replace("\r\n", "\n")

    # 1) Header version bump V5.8..V5.12 -> V5.13
    txt = re.sub(r"V5\.(?:8|9|10|11|12)\b", "V5.13", txt)

    # 2) Pre-warm GFW-aware & HK-aware fallback groups (lazy: false)
    for grp_nm in (GRP_GLOBAL_AUTO, LANE_HK):
        pat = re.compile(
            rf'(- name: "{re.escape(grp_nm)}"\n(?:    [^\n]+\n)*?    lazy: )true\b'
        )
        txt = pat.sub(r"\1false", txt)

    # 3) Inject missing nameserver-policy entries right before `  nameserver:`
    if "  nameserver-policy:\n" in txt and "\n  nameserver:\n" in txt:
        head, tail = txt.split("\n  nameserver:\n", 1)
        ns_sec = head.split("  nameserver-policy:\n", 1)[1]
        ns_to_add = []
        for k, v in NS_ADDITIONS:
            if f"    {k}:" not in ns_sec:
                ns_to_add.append(f"    {k}: {v}")
        if ns_to_add:
            head = head + "\n" + "\n".join(ns_to_add)
        txt = head + "\n  nameserver:\n" + tail

    # 4) Inject rules at deterministic anchors inside `rules:`
    if "\nrules:\n" in txt:
        pre_rules, rules_body = txt.split("\nrules:\n", 1)

        def _inject_after(body: str, anchor_rule: str, new_rules: list) -> str:
            anchor_ln = f'  - "{anchor_rule}"'
            if anchor_ln not in body:
                return body
            blk = "\n".join([anchor_ln, *[f'  - "{r}"' for r in new_rules]])
            return body.replace(anchor_ln, blk, 1)

        def _inject_before(body: str, anchor_rule: str, new_rules: list) -> str:
            anchor_ln = f'  - "{anchor_rule}"'
            if anchor_ln not in body:
                return body
            blk = "\n".join([*[f'  - "{r}"' for r in new_rules], anchor_ln])
            return body.replace(anchor_ln, blk, 1)

        rules_body = _inject_before(
            rules_body,
            "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",
            TAILSCALE_DOMAIN_RULES,
        )
        rules_body = _inject_after(
            rules_body,
            f"PROCESS-NAME,com.nenexu.map,{LANE_DOMESTIC}",
            DOMESTIC_APPS,
        )
        rules_body = _inject_before(
            rules_body,
            f"PROCESS-NAME,com.binance.dev,{LANE_HK}",
            PRE_HK_EXCEPTION_RULES,
        )
        rules_body = _inject_after(
            rules_body,
            f"DOMAIN,ident.me,{LANE_HK}",
            HK_WEB_RULES,
        )
        rules_body = _inject_before(
            rules_body,
            f"DOMAIN,cdn.midjourney.com,{LANE_GLOBAL}",
            FCM_AND_INTL_MAIL_RULES,
        )
        rules_body = _inject_before(
            rules_body,
            f"DOMAIN-SUFFIX,cn,{LANE_DOMESTIC}",
            DOMESTIC_EXTRA_DOMAINS,
        )

        # Deduplicate rule lines while preserving exact first-seen priority order
        seen_keys = set()
        deduped_lines = []
        rule_count = 0
        rule_re = re.compile(r'^\s*-\s*"([^"]+)"\s*$')
        for ln in rules_body.splitlines():
            m = rule_re.match(ln)
            if not m:
                deduped_lines.append(ln)
                continue
            r_str = m.group(1).strip()
            parts = [p.strip() for p in r_str.split(",")]
            # Deduplicate by (TYPE, PAYLOAD) except AND/OR composite rules which use full string
            if len(parts) >= 3 and parts[0] not in ("AND", "OR", "NOT"):
                dedup_k = (parts[0].upper(), parts[1].lower())
            else:
                dedup_k = ("RAW", r_str)
            if dedup_k in seen_keys:
                continue
            seen_keys.add(dedup_k)
            deduped_lines.append(f'  - "{r_str}"')
            rule_count += 1

        txt = pre_rules + "\nrules:\n" + "\n".join(deduped_lines) + "\n"
    else:
        rule_count = 0

    return txt.replace("\n", newline), rule_count


def main() -> int:
    ap = argparse.ArgumentParser(description="Upgrade NENEXU Mobile Clash Meta YAML profile(s) to V5.13.")
    ap.add_argument("--target", action="append", help="Target YAML file path (repeatable; defaults to config/NENEXU-3Lane-Template.yaml)")
    args = ap.parse_args()
    targets = args.target or [DEFAULT_TEMPLATE]
    for p in targets:
        ap_p = os.path.abspath(p)
        if not os.path.isfile(ap_p):
            print(f"[SKIP] Missing target: {ap_p}", file=sys.stderr)
            continue
        with open(ap_p, "r", encoding="utf-8") as rf:
            orig = rf.read()
        updated, r_cnt = upgrade_yaml_text(orig)
        if updated != orig:
            with open(ap_p, "w", encoding="utf-8", newline="") as wf:
                wf.write(updated)
            print(f"[UPGRADED] {ap_p} -> V5.13 (rules={r_cnt})")
        else:
            print(f"[ALREADY_V513] {ap_p} (rules={r_cnt})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
