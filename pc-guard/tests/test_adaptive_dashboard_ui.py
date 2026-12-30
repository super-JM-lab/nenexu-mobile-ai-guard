import importlib.util
import json
import os
import tempfile
import unittest
from unittest import mock

PC_GUARD_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _load_patrol():
    spec = importlib.util.spec_from_file_location("patrol_ui_test", os.path.join(PC_GUARD_DIR, "Patrol-QuotaGuard.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestAdaptiveDashboardSnapshot(unittest.TestCase):
    def setUp(self):
        self.mod = _load_patrol()
        self._tmp = tempfile.TemporaryDirectory()
        self.mod.PANEL_DIR = self._tmp.name
        self.mod.LEDGER_FILE = os.path.join(self._tmp.name, "pc_lane_ledger.json")
        self.mod.LOCAL_CFG_FILE = os.path.join(self._tmp.name, "local_daily_selector.json")
        with open(self.mod.LOCAL_CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "selected_daily_mode": "auto",
                    "selected_daily_name": "LocalBackupNode",
                    "selected_daily_exit_ip": "198.51.100.22",
                    "selected_daily_loc": "US",
                    "selected_daily_region": "California",
                    "selected_daily_org": "AS7018 AT&T Enterprises, LLC",
                },
                f,
            )

    def tearDown(self):
        self._tmp.cleanup()

    def test_standby_primary_reports_true_7897_ip_without_clobbering_local_backup(self):
        fake_proxies = {
            "proxies": {
                "US-Workhorse": {"now": "US-Workhorse-Auto", "all": ["US-Workhorse-Auto", "US-VeloCore-Bridge"]},
                "US-Workhorse-Auto": {"now": "Tier2-Standby-Relay-1", "all": ["Tier2-Standby-Relay-1", "US-VeloCore-Bridge"]},
                "CN-Domestic": {"now": "DIRECT", "all": ["DIRECT"]},
            }
        }
        fake_pool = {
            "backend": "velo",
            "velo_now": "LocalBackupNode",
            "reserve_count": 1,
            "top_masque": [],
        }
        fake_qcache = {
            "ok": True,
            "is_expired": True,
            "expire_ts": 1700000000,
            "expire_str": "2026-12-25 15:43",
            "alert_tier": "expired",
            "p7898_ip": "UNREACHABLE",
            "p7897_ip": "198.51.100.22",
        }
        with mock.patch.object(self.mod, "update_ledger_snapshot", return_value={"updated_at": "2026-12-30 14:20:00", "today_workhorse_mb": 100.0, "today_direct_mb": 50.0}), \
             mock.patch.object(self.mod, "refresh_residential_quota_and_guard", return_value=dict(fake_qcache)), \
             mock.patch.object(self.mod, "curate_us_ai_pool", return_value=fake_pool), \
             mock.patch.object(self.mod, "query_mihomo_pipe", return_value=fake_proxies), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value={"enable_cn_homelab": False}), \
             mock.patch.object(self.mod, "verify_7898_endpoint", return_value={"ok": False, "ip": "UNREACHABLE"}), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("203.0.113.75", "US", "LAX|California|AS7018 AT&T Enterprises, LLC")), \
             mock.patch.object(self.mod, "read_mihomo_controller_info", return_value=("", "", 7897)):
            snap = self.mod.fetch_full_dashboard(check_ports=True, fast_ui_only=False)

        self.assertEqual(snap["port7897_ip"], "203.0.113.75")
        self.assertEqual(snap["port7897_region"], "California")
        self.assertTrue(snap["standby_active"])
        self.assertFalse(snap["residential_active"])
        self.assertEqual(snap["local_backup_ip"], "198.51.100.22")
        self.assertIn("203.0.113.75", snap["lane_badges"]["daily"])
        self.assertNotIn("198.51.100.22", snap["lane_badges"]["daily"])

        # Local backup selector file must retain its own VeloCore backup IP
        with open(self.mod.LOCAL_CFG_FILE, encoding="utf-8") as f:
            lcfg_after = json.load(f)
        self.assertEqual(lcfg_after["selected_daily_exit_ip"], "198.51.100.22")

    def test_expired_alert_uid_is_stable_across_days_and_active_resi_sets_flag(self):
        q_exp = {"ok": True, "expire_ts": 1700000000, "remain_gib": 0.0, "total_gib": 200.0, "sub_http_code": 404}
        self.mod._recompute_expiry_tier(q_exp, 1700100000.0)
        self.assertEqual(q_exp["alert_tier"], "expired")
        self.assertEqual(q_exp["alert_uid"], "1700000000:expired")

        q_ok = {"ok": True, "expire_ts": 1900000000, "remain_gib": 120.0, "total_gib": 200.0, "sub_http_code": 200}
        self.mod._recompute_expiry_tier(q_ok, 1700100000.0)
        self.assertFalse(q_ok["is_expired"])
        self.assertEqual(q_ok["alert_tier"], "ok")

    def test_probe_daily_real_exit_prefers_ipinfo_on_mixed_port_7897(self):
        class _FakeResp:
            def __init__(self, body: str, url: str = "https://www.google.com/", status: int = 200):
                self._body = body.encode("utf-8")
                self._url = url
                self.status = status

            def read(self, n=-1):
                return self._body if n < 0 else self._body[:n]

            def geturl(self):
                return self._url

        class _FakeOpener:
            def open(self, req, timeout=5):
                url = req.full_url if hasattr(req, "full_url") else str(req)
                if "ipinfo.io" in url:
                    return _FakeResp(json.dumps({"ip": "203.0.113.75", "country": "US", "region": "California", "org": "AS7018 AT&T Enterprises, LLC"}))
                if "cloudflare.com" in url:
                    return _FakeResp("ip=198.51.100.99\nloc=HK\ncolo=HKG\n")
                if "google.com" in url:
                    return _FakeResp('<html>"gl":"US"</html>', url="https://www.google.com/")
                return _FakeResp("", url=url)

        with mock.patch.object(self.mod, "read_mihomo_controller_info", return_value=("", "", 7897)), \
             mock.patch.object(self.mod.urllib.request, "build_opener", return_value=_FakeOpener()):
            ip, loc, meta = self.mod.probe_daily_real_exit(strict_google_ai=True, proxy_port_override=0)

        self.assertEqual(ip, "203.0.113.75")
        self.assertEqual(loc, "US")
        self.assertIn("California", meta)
        self.assertIn("AS7018", meta)


if __name__ == "__main__":
    unittest.main()
