import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PC_GUARD_DIR = os.path.join(REPO_ROOT, "pc-guard")
if PC_GUARD_DIR not in sys.path:
    sys.path.insert(0, PC_GUARD_DIR)

import ai_exit_policy
import lint_architecture_gates
import stage2_deploy_and_cutover as stage2


def _load_patrol():
    p = os.path.join(PC_GUARD_DIR, "Patrol-QuotaGuard.py")
    spec = importlib.util.spec_from_file_location("patrol_quotaguard_r9", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestRound9SsotAndArchitectureLint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patrol = _load_patrol()

    def test_private_doc_asn_veto_even_with_carrier_keyword(self):
        for forged_org in (
            "AS64512 AT&T Enterprises, LLC",
            "AS64496 Comcast Cable",
            "AS65535 Charter Spectrum",
            "AS4200000001 Verizon Business",
            "AS0 AT&T Mobility",
        ):
            self.assertFalse(
                ai_exit_policy.is_clean_us_ai_exit("203.0.113.38", "US", forged_org, reject_datacenter=True),
                forged_org,
            )

    def test_cogent_as174_word_boundary_without_false_positive(self):
        self.assertFalse(
            ai_exit_policy.is_clean_us_ai_exit("203.0.113.38", "US", "AS174 Cogent Communications", reject_datacenter=True)
        )
        self.assertTrue(
            ai_exit_policy.is_clean_us_ai_exit("203.0.113.38", "US", "AS17451 Comcast Regional Eyeball", reject_datacenter=True)
        )

    def test_non_routable_ipv4_rejected_fail_closed(self):
        for bad_ip in ("", "127.0.0.1", "10.0.0.8", "192.168.1.1", "100.64.0.12", "not-an-ip"):
            self.assertFalse(
                ai_exit_policy.is_clean_us_ai_exit(bad_ip, "US", "AS7018 AT&T Enterprises, LLC", reject_datacenter=True),
                bad_ip,
            )

    def test_friend_strict_residential_only_flag_without_muse_vault(self):
        with tempfile.TemporaryDirectory() as td, mock.patch("os.path.isdir", return_value=False):
            self.assertFalse(ai_exit_policy.should_reject_datacenter(panel_dir=td))
            with open(os.path.join(td, "local_config.json"), "w", encoding="utf-8") as wf:
                json.dump({"strict_residential_only": True}, wf)
            self.assertTrue(ai_exit_policy.should_reject_datacenter(panel_dir=td))
            os.remove(os.path.join(td, "local_config.json"))
            with open(os.path.join(td, "local_homelab.json"), "w", encoding="utf-8") as wf:
                json.dump({"reject_datacenter": True}, wf)
            self.assertTrue(ai_exit_policy.should_reject_datacenter(panel_dir=td))

    def test_set_velocore_proxy_failure_invokes_fail_closed(self):
        with mock.patch.object(self.patrol.DIRECT_OPENER, "open", side_effect=OSError("controller timeout")), \
             mock.patch.object(self.patrol, "enforce_velocore_fail_closed", return_value=True) as m_fc:
            ok = self.patrol.set_velocore_proxy("美国1083原生优化-清")
            self.assertFalse(ok)
            self.assertEqual(m_fc.call_count, 1)

    def test_v255_personal_habit_routing_boundaries_and_precedence(self):
        for d_hk in ("hk", "gov.hk", "hsbc.com", "bochk.com", "za.group", "mox.com", "futunn.com", "jobsdb.com", "hktvmall.com"):
            self.assertIn(d_hk, stage2.HK_FINANCE_LOCK_DOMAINS)
        for d_gl in ("github.com", "githubusercontent.com", "docker.com", "canva.com", "nikonimglib.com", "d2gunsmith.com"):
            self.assertIn(d_gl, stage2.YOUTUBE_GLOBAL_DOMAINS)
        for d_cn in ("jd.hk", "126.com", "yeah.net", "pingpongx.com", "esign.cn", "fadada.com", "jnu.edu.cn", "kdocs.cn"):
            self.assertIn(d_cn, stage2.CN_DOMESTIC_EXTRA_DOMAINS)
        for p_cn in ("HonorConnect.exe", "Godox.exe", "wps.exe"):
            self.assertIn(p_cn, stage2.CN_DOMESTIC_EXTRA_PROCS)
        with open(os.path.join(PC_GUARD_DIR, "stage2_deploy_and_cutover.py"), encoding="utf-8") as rf:
            s2_src = rf.read()
        idx_cn = s2_src.index('*[f"DOMAIN-SUFFIX,{d},CN-Domestic" for d in CN_DOMESTIC_EXTRA_DOMAINS]')
        idx_ghk = s2_src.index('"DOMAIN-SUFFIX,google.com.hk,US-Workhorse"')
        idx_cop = s2_src.index('"DOMAIN-SUFFIX,copilot-proxy.githubusercontent.com,US-Workhorse"')
        idx_not = s2_src.index('"DOMAIN-SUFFIX,notion.so,US-Workhorse"')
        idx_hk = s2_src.index('*[f"DOMAIN-SUFFIX,{d},HK-Finance-Lock" for d in HK_FINANCE_LOCK_DOMAINS]')
        idx_gl = s2_src.index('*[f"DOMAIN-SUFFIX,{d},Global-Direct-First" for d in YOUTUBE_GLOBAL_DOMAINS]')
        self.assertLess(idx_cn, idx_hk, "jd.hk in CN-Domestic must precede *.hk in HK-Finance-Lock")
        self.assertLess(idx_ghk, idx_hk, "google.com.hk -> US-Workhorse must precede *.hk in HK-Finance-Lock")
        self.assertLess(idx_cop, idx_gl, "copilot-proxy.githubusercontent.com -> US-Workhorse must precede githubusercontent.com")
        self.assertLess(idx_not, idx_gl, "notion.so -> US-Workhorse must precede Global-Direct-First")
        self.assertIn('"DOMAIN-SUFFIX,outlook.live.com,Muse-US-Auto"', s2_src)
        self.assertNotIn('"DOMAIN-SUFFIX,github.com,US-Workhorse"', s2_src)

    def test_mobile_v512_fcm_push_intl_email_and_hk_precedence(self):
        tpl_p = os.path.join(REPO_ROOT, "config", "NENEXU-3Lane-Template.yaml")
        with open(tpl_p, encoding="utf-8") as rf:
            tpl = rf.read()
        for must_have in (
            "DOMAIN-SUFFIX,mtalk.google.com,",
            "DOMAIN,fcm.googleapis.com,",
            "DOMAIN-SUFFIX,jibecloud.net,",
            "PROCESS-NAME,com.microsoft.office.outlook,",
            "DOMAIN-SUFFIX,outlook.com,",
            "DOMAIN,imap.mail.me.com,",
            "DOMAIN-SUFFIX,proton.me,",
            "PROCESS-NAME,app.jm.sovereign.bookorbit,",
            "PROCESS-NAME,com.nenexu.photo.uploader,",
            "DOMAIN-SUFFIX,pingpongx.com,",
        ):
            self.assertIn(must_have, tpl)
        self.assertLess(tpl.index("DOMAIN-SUFFIX,jd.hk,"), tpl.index("DOMAIN-SUFFIX,hk,"))
        self.assertLess(tpl.index("DOMAIN-SUFFIX,google.com.hk,"), tpl.index("DOMAIN-SUFFIX,hk,"))

    def test_v256_orca_adaptation_ts_net_mobile_and_fast_boot(self):
        for d_orca in ("orca.dev", "onorca.dev"):
            self.assertIn(d_orca, stage2.YOUTUBE_GLOBAL_DOMAINS)
        with open(os.path.join(PC_GUARD_DIR, "stage2_deploy_and_cutover.py"), encoding="utf-8") as rf:
            s2_src = rf.read()
        self.assertIn('"PROCESS-NAME,agy.exe,US-Workhorse"', s2_src)
        # Ensure Orca.exe is never forced above ATT-Residential (so Claude remains Fail-Closed)
        self.assertNotIn('"PROCESS-NAME,Orca.exe,US-Workhorse"', s2_src)

        tpl_p = os.path.join(REPO_ROOT, "config", "NENEXU-3Lane-Template.yaml")
        with open(tpl_p, encoding="utf-8") as rf:
            tpl = rf.read()
        for must_have in (
            "DOMAIN-SUFFIX,ts.net,\U0001f517 Tailscale \u5185\u7f51\u76f4\u901a\u4ed3",
            "DOMAIN-SUFFIX,orca.dev,",
            "DOMAIN-SUFFIX,onorca.dev,",
        ):
            self.assertIn(must_have, tpl)
        self.assertLess(
            tpl.index("DOMAIN-SUFFIX,ts.net,"),
            tpl.index("IP-CIDR,100.64.0.0/10,DIRECT,no-resolve"),
            "*.ts.net must precede 100.64.0.0/10 portal fallback",
        )

        with open(os.path.join(PC_GUARD_DIR, "install_pc_guard.py"), encoding="utf-8") as rf:
            inst_src = rf.read()
        self.assertIn("NENEXU-BootGuard-Daemon", inst_src)

    def test_us_workhorse_fast_gstatic_probe_and_standby_primary_order(self):
        with open(os.path.join(PC_GUARD_DIR, "stage2_deploy_and_cutover.py"), encoding="utf-8") as rf:
            s2_src = rf.read()
        self.assertIn('url: "https://www.gstatic.com/generate_204", interval: 30, timeout: 3500, "max-failed-times": 2', s2_src)
        self.assertIn("url: https://www.gstatic.com/generate_204\n    interval: 30\n    timeout: 3500\n    max-failed-times: 2", s2_src)
        self.assertIn('("US-Workhorse-Auto", "https://www.gstatic.com/generate_204")', s2_src)
        self.assertIn("prefer_standby_relay_primary", s2_src)

    def test_round10_p0_01_claude_att_residential_strict_reject_without_resi_nodes(self):
        """P0-01: When 0 qualified US residential nodes exist, ATT-Residential MUST be ['REJECT'] in BOTH YAML and JS replay."""
        import shutil, subprocess
        sub_txt = (
            "proxies:\n"
            "  - { name: US-LA-Ordinary-01, type: trojan, server: 198.51.100.11, port: 443, password: p1 }\n"
            "  - { name: US-SJ-Ordinary-02, type: trojan, server: 198.51.100.12, port: 443, password: p2 }\n"
        )
        with tempfile.TemporaryDirectory() as td:
            prof_d = os.path.join(td, "profiles")
            os.makedirs(prof_d, exist_ok=True)
            with open(os.path.join(td, "profiles.yaml"), "w", encoding="utf-8") as wf:
                wf.write("current: u1\nitems:\n- uid: u1\n  type: remote\n  name: OrdinarySub\n  file: sub.yaml\n")
            with open(os.path.join(prof_d, "sub.yaml"), "w", encoding="utf-8") as wf:
                wf.write(sub_txt)
            with open(os.path.join(td, "clash-verge.yaml"), "w", encoding="utf-8") as wf:
                wf.write("mixed-port: 7897\nsecret: s\nexternal-controller: ''\n")
            with open(os.path.join(td, "local_config.json"), "w", encoding="utf-8") as wf:
                json.dump({"strict_residential_only": True}, wf)
            with mock.patch.object(stage2, "PANEL_DIR", td), \
                 mock.patch.object(stage2, "resolve_cv_dir", return_value=td), \
                 mock.patch.object(stage2, "_has_local_velocore_available", return_value=False), \
                 mock.patch.object(stage2, "mihomo_control_call", return_value=""), \
                 mock.patch("os.name", "posix"):
                stage2.main()
            with open(os.path.join(td, "clash-verge.yaml"), encoding="utf-8") as rf_rt:
                gen_rt = rf_rt.read()
            att_blk = gen_rt.split("name: ATT-Residential", 1)[1].split("name: Muse-US-Auto", 1)[0]
            self.assertIn('proxies: ["REJECT"]', att_blk)
            self.assertNotIn("US-LA-Ordinary-01", att_blk)
            wh_blk = gen_rt.split("name: US-Workhorse-Auto", 1)[1].split("name: Global-Direct-First", 1)[0]
            self.assertIn("US-LA-Ordinary-01", wh_blk)
            node_bin = shutil.which("node")
            if node_bin:
                js_p = os.path.join(prof_d, "Script.js")
                runner = (
                    "const fs=require('fs'); eval(fs.readFileSync(process.argv[1],'utf8'));"
                    "const out=main({proxies:[{name:'US-LA-Ordinary-01',type:'trojan',server:'198.51.100.11',port:443,password:'p1'}]},'sub');"
                    "console.log(JSON.stringify({att:out['proxy-groups'].find(g=>g.name==='ATT-Residential').proxies,"
                    "wh:out['proxy-groups'].find(g=>g.name==='US-Workhorse-Auto').proxies}));"
                )
                r = subprocess.run([node_bin, "-e", runner, js_p], capture_output=True, text=True, encoding="utf-8", timeout=8)
                self.assertEqual(r.returncode, 0, r.stderr)
                jo = json.loads(r.stdout.strip())
                self.assertEqual(jo["att"], ["REJECT"])
                self.assertIn("US-LA-Ordinary-01", jo["wh"])

    def test_round10_p0_02_locked_soft_redial_never_unlocks_on_timeout_or_bad_asn(self):
        """P0-02: When currently_locked=True (GLOBAL=REJECT), heal_velocore_same_node_quic MUST use :30819 sandbox and never unlock :30813 on timeout/dirty ASN."""
        class _FakeIsoTimeout:
            ready = True
            mock_passthrough = False
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def probe_node(self, node, strict_google_ai=True):
                return ("", "", "")

        with mock.patch.object(self.patrol, "_IsolatedVelocoreProbe", _FakeIsoTimeout), \
             mock.patch.object(self.patrol, "set_velocore_proxy") as m_set, \
             mock.patch.object(self.patrol, "enforce_velocore_fail_closed", return_value=True) as m_fc:
            res = self.patrol.heal_velocore_same_node_quic(
                "美国1083原生优化-清", expected_ip="203.0.113.38", allow_hard_respawn=True, require_eyeball=True, currently_locked=True
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "locked_iso_failed")
            self.assertEqual(m_set.call_count, 0)
            self.assertEqual(m_fc.call_count, 1)

    def test_round10_p1_cold_start_reject_and_double_kill_critical_alert(self):
        """P1: Cold-start headless config writes FINAL,REJECT + GLOBAL=REJECT first; double-kill failure logs CRITICAL blackbox event."""
        with open(os.path.join(PC_GUARD_DIR, "Patrol-QuotaGuard.py"), encoding="utf-8") as rf:
            p_src = rf.read()
        self.assertIn("GLOBAL = select, REJECT, proxy, DIRECT", p_src)
        self.assertIn("[Rule]\\nFINAL,REJECT\\n\\n", p_src)
        with mock.patch.object(self.patrol, "set_velocore_global_mode", return_value=False), \
             mock.patch.object(self.patrol, "_terminate_velocore_on_ports") as m_kill, \
             mock.patch.object(self.patrol, "_are_local_ports_closed", return_value=False), \
             mock.patch.object(self.patrol, "append_network_blackbox_event") as m_bb:
            ok = self.patrol.enforce_velocore_fail_closed()
            self.assertFalse(ok)
            self.assertEqual(m_kill.call_count, 2)
            self.assertTrue(any(c.args[0] == "VELOCORE_FAIL_CLOSED_KILL_FAILED" and c.args[1] == "CRITICAL" for c in m_bb.call_args_list))

    def test_architecture_lint_gates_zero_violations(self):
        self.assertEqual(lint_architecture_gates.run_all_lint_gates(), [])


if __name__ == "__main__":
    unittest.main()
