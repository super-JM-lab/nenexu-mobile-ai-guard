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
        self.assertIn("prefer_standby_relay_primary", s2_src)

    def test_architecture_lint_gates_zero_violations(self):
        self.assertEqual(lint_architecture_gates.run_all_lint_gates(), [])


if __name__ == "__main__":
    unittest.main()
