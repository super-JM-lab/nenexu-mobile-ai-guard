#!/usr/bin/env python3
"""
NENEXU Layer-2 Architectural Hard Lint Gates (Executed automatically by .githooks/pre-commit & unit tests).
Every violation prints the exact offending file:line and the canonical SSOT function to use instead.
"""
import os
import re
import sys

PC_GUARD_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(PC_GUARD_DIR, ".."))

FORBIDDEN_DUPLICATE_REGEX_ASSIGN_RE = re.compile(
    r"^\s*(?:DATACENTER_PROXY_ASN_RE|BAD_PROXY_ASN_RE|_BAD_WORKHORSE_ASN_RE|NON_US_RE|EYEBALL_ISP_RE|RESI_RE|US_RESI_BRAND_RE)\s*=\s*re\.compile\b"
)
STALE_PC_VER_RE = re.compile(r"\bv?2\.(?:4\.\d+|5\.[0-3])\b", re.I)


def _read_utf8(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def run_all_lint_gates(repo_root: str = REPO_ROOT) -> list:
    errors = []
    root_ver_p = os.path.join(repo_root, "VERSION")
    pc_ver_p = os.path.join(repo_root, "pc-guard", "VERSION")
    if not (os.path.isfile(root_ver_p) and os.path.isfile(pc_ver_p)):
        errors.append("[ARCH-VER-00] Missing VERSION or pc-guard/VERSION file.")
        return errors

    root_ver = _read_utf8(root_ver_p).strip().lstrip("\ufeff")
    pc_ver = _read_utf8(pc_ver_p).strip().lstrip("\ufeff")
    if root_ver != pc_ver or not re.match(r"^\d+\.\d+\.\d+$", root_ver):
        errors.append(
            f"[ARCH-VER-01] VERSION ({root_ver}) != pc-guard/VERSION ({pc_ver}). Keep both identical and read dynamically via ai_exit_policy.read_ssot_version()."
        )

    fossil_js = os.path.join(repo_root, "config", "NENEXU-PC-ClashVerge-StopBleed.js")
    if os.path.exists(fossil_js):
        errors.append(
            "[ARCH-SSOT-00] config/NENEXU-PC-ClashVerge-StopBleed.js must remain deleted; runtime Script.js is compiled exclusively by pc-guard/stage2_deploy_and_cutover.py."
        )

    pc_dir = os.path.join(repo_root, "pc-guard")
    for fn in sorted(os.listdir(pc_dir)):
        fp = os.path.join(pc_dir, fn)
        if not os.path.isfile(fp):
            continue
        txt = _read_utf8(fp)
        lines = txt.splitlines()
        if fn.endswith(".py") and fn not in ("ai_exit_policy.py", "lint_architecture_gates.py"):
            for idx, ln in enumerate(lines, 1):
                if FORBIDDEN_DUPLICATE_REGEX_ASSIGN_RE.search(ln):
                    errors.append(
                        f"[ARCH-SSOT-01] pc-guard/{fn}:L{idx} duplicates exit/ASN regex ({ln.strip()[:60]}). Import from ai_exit_policy (is_clean_us_ai_exit / is_qualified_us_resi_proxy_name) instead!"
                    )
        if fn.endswith((".py", ".cs")) and fn != "lint_architecture_gates.py":
            for idx, ln in enumerate(lines, 1):
                m_st = STALE_PC_VER_RE.search(ln)
                if m_st and m_st.group(0).lstrip("vV") != root_ver:
                    errors.append(
                        f"[ARCH-VER-02] pc-guard/{fn}:L{idx} contains stale hardcoded PC version '{m_st.group(0)}'. Read dynamically via ai_exit_policy.read_ssot_version() or DesktopReleaseBusUpdater.ReadVersionFile()!"
                    )

    for rel in ("README.md", "一键安装流量管家.cmd", "Publish-QuotaGuardRelease.ps1"):
        fp = os.path.join(repo_root, rel)
        if os.path.isfile(fp):
            lines = _read_utf8(fp).splitlines()
            for idx, ln in enumerate(lines, 1):
                m_st = STALE_PC_VER_RE.search(ln)
                if m_st and m_st.group(0).lstrip("vV") != root_ver:
                    errors.append(
                        f"[ARCH-VER-03] {rel}:L{idx} contains stale PC version '{m_st.group(0)}'. Align with VERSION ({root_ver}) or omit historical version numbers!"
                    )

    patrol_p = os.path.join(pc_dir, "Patrol-QuotaGuard.py")
    if os.path.isfile(patrol_p):
        p_txt = _read_utf8(patrol_p)
        global_puts = re.findall(r"/proxies/GLOBAL", p_txt)
        if len(global_puts) != 1:
            errors.append(
                f"[ARCH-TOCTOU-01] pc-guard/Patrol-QuotaGuard.py contains {len(global_puts)} direct '/proxies/GLOBAL' endpoints (expected 1 inside set_velocore_global_mode). Always verify via _IsolatedVelocoreProbe (:30819) and commit via set_velocore_proxy() / enforce_velocore_fail_closed()!"
            )

    return errors


def main() -> int:
    errs = run_all_lint_gates(REPO_ROOT)
    if errs:
        for e in errs:
            print(e, file=sys.stderr)
        return 1
    print(f"[ARCH-LINT] ALL 4 ARCHITECTURAL HARD GATES PASSED (SSOT v{_read_utf8(os.path.join(REPO_ROOT, 'VERSION')).strip()}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
