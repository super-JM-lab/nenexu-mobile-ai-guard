import importlib.util
import os
import unittest
from unittest import mock

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PATROL_PATH = os.path.join(REPO_ROOT, "pc-guard", "Patrol-QuotaGuard.py")


def _load_patrol():
    spec = importlib.util.spec_from_file_location("patrol_quota_guard", PATROL_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestBootDriftGuard(unittest.TestCase):
    def setUp(self):
        self.mod = _load_patrol()
        self.mod._LAST_STAGE2_HEAL_TS = 0.0

    def _base_proxies(self, include_douyin=True, include_gz_auto=True, include_muse=True):
        px = {
            "US-Workhorse": {"now": "US-Workhorse-Auto", "all": ["US-Workhorse-Auto"]},
            "US-Workhorse-Auto": {"now": "US-VeloCore-Bridge", "all": ["US-VeloCore-Bridge"]},
            "CN-Domestic": {"now": "DIRECT", "all": ["DIRECT"]},
            "CN-Mainland-Geo": {"now": "DIRECT", "all": ["DIRECT"]},
            "Global-Direct-First": {"now": "DIRECT", "all": ["DIRECT"]},
            "OnceHuman-Region": {"now": "DIRECT", "all": ["DIRECT"]},
        }
        if include_muse:
            px["Muse-US-Auto"] = {"now": "ATT-Main", "all": ["ATT-Main", "US-VeloCore-Bridge"]}
        if include_douyin:
            dy_all = ["Douyin-GZ-Auto", "DIRECT"] if include_gz_auto else ["DIRECT"]
            px["Douyin-Video"] = {"now": dy_all[0], "all": dy_all}
        if include_gz_auto:
            px["Douyin-GZ-Auto"] = {"now": "GZ-Pure", "all": ["GZ-Pure", "DIRECT"]}
        return {"proxies": px}

    def _base_rules(self, dy_proxy="Douyin-Video", ts_proxy="TS-Direct", muse_proxy="Muse-US-Auto"):
        return {
            "rules": [
                {"type": "DomainSuffix", "payload": "ts.net", "proxy": ts_proxy},
                {"type": "ProcessName", "payload": "douyin.exe", "proxy": dy_proxy},
                {"type": "DomainSuffix", "payload": "metaaivm.com", "proxy": muse_proxy},
                {"type": "DomainSuffix", "payload": "login.live.com", "proxy": muse_proxy},
                {"type": "DomainSuffix", "payload": "storeedge.microsoft.com", "proxy": "US-Workhorse" if muse_proxy == "Muse-US-Auto" else "ATT-Residential"},
                {"type": "DomainSuffix", "payload": "fbcdn.net", "proxy": "US-Workhorse" if muse_proxy == "Muse-US-Auto" else "ATT-Residential"},
            ]
        }

    def test_stale_snapshot_missing_douyin_triggers_stage2_heal(self):
        homelab = {"enable_cn_homelab": True, "cn_pure_proxy": {"name": "GZ-Pure"}}

        def fake_query(path):
            if path == "/proxies":
                return self._base_proxies(include_douyin=False, include_gz_auto=False)
            if path == "/configs":
                return {"tun": {"enable": True}}
            if path == "/rules":
                return self._base_rules(dy_proxy="CN-Domestic", ts_proxy="DIRECT")
            return {}

        with mock.patch.object(self.mod, "query_mihomo_pipe", side_effect=fake_query), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value=homelab), \
             mock.patch("os.path.isfile", return_value=True), \
             mock.patch("subprocess.run") as run_mock:
            ok = self.mod.ensure_mihomo_3lane_guard()
            self.assertTrue(ok)
            self.assertEqual(run_mock.call_count, 1)

    def test_stale_ts_net_rule_drift_triggers_stage2_heal(self):
        homelab = {"enable_cn_homelab": True, "cn_pure_proxy": {"name": "GZ-Pure"}}

        def fake_query(path):
            if path == "/proxies":
                return self._base_proxies(include_douyin=True, include_gz_auto=True)
            if path == "/configs":
                return {"tun": {"enable": True}}
            if path == "/rules":
                return self._base_rules(dy_proxy="Douyin-Video", ts_proxy="DIRECT")
            return {}

        with mock.patch.object(self.mod, "query_mihomo_pipe", side_effect=fake_query), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value=homelab), \
             mock.patch("os.path.isfile", return_value=True), \
             mock.patch("subprocess.run") as run_mock:
            ok = self.mod.ensure_mihomo_3lane_guard()
            self.assertTrue(ok)
            self.assertEqual(run_mock.call_count, 1)

    def test_stale_snapshot_missing_muse_us_auto_triggers_stage2_heal(self):
        homelab = {"enable_cn_homelab": False}

        def fake_query(path):
            if path == "/proxies":
                return self._base_proxies(include_douyin=True, include_gz_auto=False, include_muse=False)
            if path == "/configs":
                return {"tun": {"enable": True}}
            if path == "/rules":
                return self._base_rules(dy_proxy="Douyin-Video", ts_proxy="DIRECT", muse_proxy="US-Workhorse")
            return {}

        with mock.patch.object(self.mod, "query_mihomo_pipe", side_effect=fake_query), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value=homelab), \
             mock.patch("os.path.isfile", return_value=True), \
             mock.patch("subprocess.run") as run_mock:
            ok = self.mod.ensure_mihomo_3lane_guard()
            self.assertTrue(ok)
            self.assertEqual(run_mock.call_count, 1)

    def test_healthy_runtime_does_not_reinvoke_stage2(self):
        homelab = {"enable_cn_homelab": True, "cn_pure_proxy": {"name": "GZ-Pure"}}

        def fake_query(path):
            if path == "/proxies":
                return self._base_proxies(include_douyin=True, include_gz_auto=True)
            if path == "/configs":
                return {"tun": {"enable": True}}
            if path == "/rules":
                return self._base_rules(dy_proxy="Douyin-Video", ts_proxy="TS-Direct")
            return {}

        with mock.patch.object(self.mod, "query_mihomo_pipe", side_effect=fake_query), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value=homelab), \
             mock.patch("os.path.isfile", return_value=True), \
             mock.patch("subprocess.run") as run_mock:
            ok = self.mod.ensure_mihomo_3lane_guard()
            self.assertTrue(ok)
            self.assertEqual(run_mock.call_count, 0)


if __name__ == "__main__":
    unittest.main()
