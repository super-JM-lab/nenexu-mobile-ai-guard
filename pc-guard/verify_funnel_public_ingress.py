#!/usr/bin/env python3
"""External Tailscale Funnel & Official HomeDERP Reachability Guard.

Prevents "local MagicDNS green, external public Funnel blackhole" regressions:
1. Verifies Funnel-enabled nodes do NOT use a custom private DERP (RegionID >= 900)
   as their HomeDERP (`Self.Relay`), because Tailscale's public `funnel-ingress-node`
   fleet cannot route through user-defined custom DERP regions.
2. Resolves real public A records via `dns.google` (rejecting 100.64.0.0/10 Tailnet IPs)
   and probes public Funnel ingress IPs from an external host (bypassing local Clash TUN).
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any


CUSTOM_DERP_MIN_REGION_ID = 900
TAILSCALE_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")


def build_region_code_map(derp_map: dict[str, Any]) -> dict[str, int]:
    """Return mapping of RegionCode -> RegionID from `tailscale debug derp-map`."""
    mapping: dict[str, int] = {}
    regions = derp_map.get("Regions") or {}
    if not isinstance(regions, dict):
        return mapping
    for key, region in regions.items():
        if not isinstance(region, dict):
            continue
        code = str(region.get("RegionCode") or "").strip()
        rid = region.get("RegionID")
        if rid is None:
            try:
                rid = int(key)
            except (TypeError, ValueError):
                continue
        if code:
            mapping[code] = int(rid)
    return mapping


def is_funnel_active(status_json: dict[str, Any], funnel_status_text: str = "") -> bool:
    """Detect whether Funnel is actively enabled on this node."""
    if "Funnel on" in (funnel_status_text or ""):
        return True
    self_info = status_json.get("Self") or {}
    caps = self_info.get("Capabilities") or []
    has_cap = any(str(c) == "funnel" for c in caps)
    peers = status_json.get("Peer") or {}
    has_ingress_peer = any(
        isinstance(p, dict) and "funnel-ingress" in str(p.get("HostName") or "")
        for p in peers.values()
    )
    return has_cap and has_ingress_peer


def evaluate_funnel_home_derp(
    status_json: dict[str, Any],
    derp_map: dict[str, Any],
    funnel_status_text: str = "",
) -> tuple[bool, str]:
    """Validate that a Funnel-enabled node is anchored on an official DERP (RegionID < 900)."""
    self_info = status_json.get("Self") or {}
    host = str(self_info.get("HostName") or self_info.get("DNSName") or "unknown")
    relay = str(self_info.get("Relay") or "").strip()

    if not is_funnel_active(status_json, funnel_status_text):
        return True, f"SKIP: {host} has no active Funnel (Relay={relay or 'none'})"

    if not relay:
        return False, f"FAIL: {host} has Funnel enabled but Self.Relay is empty"

    code_to_id = build_region_code_map(derp_map)
    region_id = code_to_id.get(relay)
    if region_id is None:
        return False, f"FAIL: {host} Relay='{relay}' not found in derpMap"

    if region_id >= CUSTOM_DERP_MIN_REGION_ID:
        return (
            False,
            f"FAIL [CUSTOM_DERP_BREAKS_FUNNEL]: {host} has Funnel enabled but HomeDERP "
            f"is custom Region {region_id} ('{relay}'). Official funnel-ingress-node peers "
            f"cannot reach custom DERP regions (>=900), causing external 20s TLS timeouts.",
        )

    return True, f"OK: {host} Funnel anchored on official DERP '{relay}' (RegionID={region_id})"


def parse_public_a_records(doh_json: dict[str, Any]) -> list[str]:
    """Extract only public IPv4 A records from a DoH JSON response (rejects CGNAT/private)."""
    ips: list[str] = []
    for ans in doh_json.get("Answer") or []:
        if not isinstance(ans, dict) or ans.get("type") != 1:
            continue
        raw = str(ans.get("data") or "").strip()
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if addr.version != 4:
            continue
        if addr in TAILSCALE_CGNAT_NET or addr.is_private or addr.is_loopback:
            continue
        if raw not in ips:
            ips.append(raw)
    return ips


def parse_target_spec(spec: str) -> tuple[str, str, tuple[int, ...]]:
    """Parse '<fqdn>|<path>|<code1,code2>' target string."""
    parts = [p.strip() for p in spec.split("|")]
    if len(parts) != 3 or not parts[0] or not parts[1] or not parts[2]:
        raise ValueError(f"Invalid target spec '{spec}'; expected 'fqdn|/path|200,401'")
    codes = tuple(int(c.strip()) for c in parts[2].split(",") if c.strip())
    if not codes:
        raise ValueError(f"Invalid status codes in target spec '{spec}'")
    return parts[0], parts[1], codes


def evaluate_endpoint_probe_results(
    results: list[tuple[bool, str]],
    require_all_ips: bool = True,
) -> tuple[bool, list[str]]:
    """Evaluate per-IP probe results for a single endpoint."""
    if not results:
        return False, ["[FAIL] no public Funnel IPs probed"]
    lines: list[str] = []
    passed = sum(1 for ok, _ in results if ok)
    endpoint_ok = (passed == len(results)) if require_all_ips else (passed > 0)
    for ok, detail in results:
        tag = "PASS" if ok else ("FAIL" if require_all_ips or not endpoint_ok else "WARN")
        lines.append(f"[{tag}] {detail}")
    return endpoint_ok, lines


def _run_cmd(args: list[str], timeout_s: int = 15) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
    )


def fetch_public_a_records(fqdn: str, proxy_url: str | None = None) -> list[str]:
    url = f"https://dns.google/resolve?name={fqdn}&type=A"
    cmd = ["curl.exe" if sys.platform == "win32" else "curl", "-sS", "--max-time", "10"]
    if proxy_url:
        cmd.extend(["-x", proxy_url])
    cmd.append(url)
    proc = _run_cmd(cmd, timeout_s=15)
    if proc.returncode != 0:
        raise RuntimeError(f"DoH query failed for {fqdn}: {proc.stderr.strip()}")
    return parse_public_a_records(json.loads(proc.stdout))


def probe_external_funnel(
    ssh_host: str,
    fqdn: str,
    public_ip: str,
    path: str,
    expected_codes: tuple[int, ...],
    timeout_s: int = 10,
) -> tuple[bool, str]:
    """Probe a Funnel endpoint from an external host (bypassing local Clash TUN)."""
    resolve_arg = shlex.quote(f"{fqdn}:443:{public_ip}")
    url_arg = shlex.quote(f"https://{fqdn}{path}")
    fmt_arg = shlex.quote("HTTP=%{http_code} TOTAL=%{time_total}s")
    remote_cmd = (
        f"curl -sS -o /dev/null --max-time {int(timeout_s)} "
        f"--resolve {resolve_arg} -w {fmt_arg} {url_arg}"
    )
    proc = _run_cmd(["ssh", "-o", "ConnectTimeout=8", ssh_host, remote_cmd], timeout_s=timeout_s + 10)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    code = 0
    for token in out.split():
        if token.startswith("HTTP="):
            try:
                code = int(token.split("=", 1)[1])
            except ValueError:
                code = 0
    ok = proc.returncode == 0 and code in expected_codes
    detail = f"{ssh_host} -> {public_ip} https://{fqdn}{path} | {out or 'no-output'}"
    if not ok and err:
        detail += f" | err={err.splitlines()[-1]}"
    return ok, detail


def load_config_file(config_path: str) -> dict[str, Any]:
    with Path(config_path).open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("Config file root must be a JSON object")
    return data


def run_live_checks(
    remote_ssh_hosts: list[str],
    ssh_probe_host: str | None,
    targets: list[tuple[str, str, tuple[int, ...]]],
    proxy_url: str | None,
    require_all_ips: bool,
) -> int:
    failures = 0

    print("=== 1. Local & Remote HomeDERP vs Funnel Guard ===")
    derp_proc = _run_cmd(["tailscale", "debug", "derp-map"])
    if derp_proc.returncode != 0:
        print(f"FAIL: tailscale debug derp-map error: {derp_proc.stderr.strip()}")
        return 1
    derp_map = json.loads(derp_proc.stdout)

    st_proc = _run_cmd(["tailscale", "status", "--json"])
    if st_proc.returncode != 0:
        print(f"FAIL: tailscale status --json error: {st_proc.stderr.strip()}")
        return 1
    local_st = json.loads(st_proc.stdout)
    local_fn = _run_cmd(["tailscale", "funnel", "status"]).stdout
    ok, msg = evaluate_funnel_home_derp(local_st, derp_map, local_fn)
    print(msg)
    if not ok:
        failures += 1

    for alias in remote_ssh_hosts:
        st_p = _run_cmd(["ssh", "-o", "ConnectTimeout=6", alias, "tailscale status --json"], timeout_s=15)
        fn_p = _run_cmd(["ssh", "-o", "ConnectTimeout=6", alias, "tailscale funnel status"], timeout_s=15)
        if st_p.returncode != 0:
            print(f"FAIL: could not inspect {alias}: {st_p.stderr.strip()}")
            failures += 1
            continue
        ok, msg = evaluate_funnel_home_derp(json.loads(st_p.stdout), derp_map, fn_p.stdout)
        print(msg)
        if not ok:
            failures += 1

    if ssh_probe_host and targets:
        print("\n=== 2. External Public Funnel Blackbox Probe (via dns.google A records) ===")
        ip_cache: dict[str, list[str]] = {}
        for fqdn, path, expected in targets:
            if fqdn not in ip_cache:
                ips = fetch_public_a_records(fqdn, proxy_url=proxy_url)
                if not ips:
                    print(f"[FAIL] no public Funnel A records found for {fqdn}")
                    failures += 1
                    ip_cache[fqdn] = []
                    continue
                ip_cache[fqdn] = ips
            per_ip_results = [
                probe_external_funnel(ssh_probe_host, fqdn, pub_ip, path, expected)
                for pub_ip in ip_cache[fqdn]
            ]
            ep_ok, lines = evaluate_endpoint_probe_results(per_ip_results, require_all_ips=require_all_ips)
            for line in lines:
                print(line)
            if not ep_ok:
                failures += 1

    print(f"\nSUMMARY: failures={failures}")
    return 0 if failures == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Tailscale Funnel public ingress & official HomeDERP")
    parser.add_argument("--live", action="store_true", help="Run live Tailnet + optional external Funnel probes")
    parser.add_argument("--config", default="", help="Optional JSON config file (e.g. pc-guard/local_funnel_targets.json)")
    parser.add_argument("--remote-ssh", action="append", default=[], help="Remote Funnel SSH alias to audit HomeDERP")
    parser.add_argument("--ssh-probe-host", default="", help="External SSH host without Clash TUN for blackbox probes")
    parser.add_argument("--target", action="append", default=[], help="Target spec: 'fqdn|/path|200,401'")
    parser.add_argument("--doh-proxy", default="", help="Optional HTTP proxy URL for dns.google")
    parser.add_argument("--quorum", action="store_true", help="Pass endpoint if >=1 public Funnel IP succeeds")
    args = parser.parse_args()

    if not args.live:
        parser.print_help()
        return 0

    remote_hosts = list(args.remote_ssh)
    ssh_probe_host = args.ssh_probe_host.strip() or None
    proxy_url = args.doh_proxy.strip() or None
    targets = [parse_target_spec(t) for t in args.target]
    require_all_ips = not args.quorum

    if args.config:
        cfg = load_config_file(args.config)
        remote_hosts = list(cfg.get("remote_ssh_hosts") or remote_hosts)
        ssh_probe_host = ssh_probe_host or (str(cfg.get("ssh_probe_host") or "").strip() or None)
        proxy_url = proxy_url or (str(cfg.get("doh_proxy") or "").strip() or None)
        for item in cfg.get("targets") or []:
            targets.append((str(item["fqdn"]), str(item["path"]), tuple(int(c) for c in item["expected_codes"])))

    return run_live_checks(remote_hosts, ssh_probe_host, targets, proxy_url, require_all_ips=require_all_ips)


if __name__ == "__main__":
    sys.exit(main())
