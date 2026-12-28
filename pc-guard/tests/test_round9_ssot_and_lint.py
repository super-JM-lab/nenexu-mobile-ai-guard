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

    def test_architecture_lint_gates_zero_violations(self):
        self.assertEqual(lint_architecture_gates.run_all_lint_gates(), [])


if __name__ == "__main__":
    unittest.main()
