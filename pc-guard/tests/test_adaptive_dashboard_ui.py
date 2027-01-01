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

    def test_stability_telemetry_ring_buffer_metrics_and_blackbox_alerts(self):
        self.mod.TELEMETRY_FILE = os.path.join(self._tmp.name, "network_telemetry.json")
        self.mod.BLACKBOX_LOG_FILE = os.path.join(self._tmp.name, "network_blackbox.jsonl")

        # 1. Seed 125 healthy samples -> ring buffer must stay capped at MAX_TELEMETRY_SAMPLES (120)
        base_ts = 1800000000.0
        seed_samples = [{"ts": base_ts + i * 24, "ok": True, "rtt_ms": 500 + (i % 4) * 20} for i in range(125)]
        with open(self.mod.TELEMETRY_FILE, "w", encoding="utf-8") as f:
            json.dump({"samples": seed_samples, "streak_since_ts": base_ts, "last_probe_ts": base_ts}, f)

        summary = self.mod.summarize_stability_telemetry(now_ts=base_ts + 3600)
        self.assertEqual(summary["sample_count"], self.mod.MAX_TELEMETRY_SAMPLES)
        self.assertEqual(summary["success_rate_pct"], 100.0)
        self.assertEqual(summary["loss_pct"], 0.0)
        self.assertGreaterEqual(summary["health_score"], 95)
        self.assertEqual(summary["health_grade"], "稳如磐石")
        self.assertGreater(summary["jitter_ms"], 0)
        self.assertEqual(len(summary["recent_bars"]), 30)

        # 2. Simulate 2 consecutive probe failures -> must emit STABILITY_DEGRADED into blackbox log
        class _FailOpener:
            def open(self, req, timeout=5):
                raise OSError("timeout")

        with mock.patch.object(self.mod, "read_mihomo_controller_info", return_value=("", "", 7897)), \
             mock.patch.object(self.mod.urllib.request, "build_opener", return_value=_FailOpener()):
            self.mod.probe_and_record_stability(force=True, mixed_port=7897)
            self.mod.probe_and_record_stability(force=True, mixed_port=7897)

        bb = self.mod.read_network_blackbox_events(limit=10, log_path=self.mod.BLACKBOX_LOG_FILE)
        ev_names = [e["event"] for e in bb["events"]]
        self.assertIn("STABILITY_DEGRADED", ev_names)
        self.assertIn("stability", bb)

        # 3. Verify 3 consecutive healthy probes emit STABILITY_RECOVERED
        class _OkResp:
            status = 204
            def __enter__(self): return self
            def __exit__(self, *a): return False

        class _OkOpener:
            def open(self, req, timeout=5):
                return _OkResp()

        with mock.patch.object(self.mod, "read_mihomo_controller_info", return_value=("", "", 7897)), \
             mock.patch.object(self.mod.urllib.request, "build_opener", return_value=_OkOpener()):
            for _ in range(3):
                self.mod.probe_and_record_stability(force=True, mixed_port=7897)

        bb2 = self.mod.read_network_blackbox_events(limit=10, log_path=self.mod.BLACKBOX_LOG_FILE)
        ev_names2 = [e["event"] for e in bb2["events"]]
        self.assertIn("STABILITY_RECOVERED", ev_names2)

    def test_sanitization_no_private_ips_or_personal_hostnames_in_public_pc_guard(self):
        import re
        bad_patterns = [
            re.compile(r"\b100\.(?:6[5-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+\b"),
            re.compile(r"\b192\.168\.\d+\.\d+\b"),
        ]
        for fn in ("NenexuQuotaApp.cs", "Patrol-QuotaGuard.py", "install_pc_guard.py"):
            with open(os.path.join(PC_GUARD_DIR, fn), encoding="utf-8") as rf:
                txt = rf.read()
            for pat in bad_patterns:
                self.assertIsNone(pat.search(txt), f"Privacy leak {pat.pattern} found in pc-guard/{fn}")

    def test_reject_cold_start_deadlock_auto_promotes_via_isolated_sandbox(self):
        """Regression for v2.5.8: when VeloCore starts locked in GLOBAL=REJECT and current node fails unlatch,
        _guard_us_pool_high_inertia_locked MUST break the deadlock by promoting a verified US node via :30819."""
        self.mod._LAST_UNLATCH_PROBE_TS = 0.0
        self.mod._LAST_PROMOTE_FROM_REJECT_TS = 0.0

        fake_vd = {
            "proxies": {
                "GLOBAL": {"now": "REJECT"},
                "proxy": {"now": "美国01优化", "all": ["美国01优化", "美国02原生"]},
                "美国01优化": {"type": "MASQUE"},
                "美国02原生": {"type": "MASQUE"},
            }
        }

        class _FakeResp:
            def __init__(self, payload):
                self._b = json.dumps(payload).encode("utf-8")
            def read(self):
                return self._b

        class _FakeOpener:
            def open(self, url, timeout=5):
                return _FakeResp(fake_vd)

        with mock.patch.object(self.mod, "ensure_velocore_headless", return_value=True), \
             mock.patch.object(self.mod, "DIRECT_OPENER", _FakeOpener()), \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=99999), \
             mock.patch.object(self.mod, "promote_best_verified_us_node", return_value={"ok": True, "underlying_node": "美国02原生"}) as m_prom:
            chosen = self.mod._guard_us_pool_high_inertia_locked()

        self.assertEqual(chosen, "美国02原生")
        self.assertGreaterEqual(m_prom.call_count, 1)

    def test_should_reject_datacenter_honors_explicit_false_override(self):
        import ai_exit_policy
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "local_config.json"), "w", encoding="utf-8") as wf:
                json.dump({"strict_residential_only": False}, wf)
            with mock.patch("os.path.isdir", return_value=True):
                self.assertFalse(ai_exit_policy.should_reject_datacenter(panel_dir=td))

    def test_guard_pause_toggle_skips_active_overrides(self):
        import importlib.util
        pq_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Patrol-QuotaGuard.py")
        spec = importlib.util.spec_from_file_location("pq_v259_pause", pq_path)
        pq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pq)

        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "local_config.json")
            bb_path = os.path.join(td, "network_blackbox.jsonl")
            with mock.patch.object(pq, "LOCAL_CFG_FILE", cfg_path), \
                 mock.patch.object(pq, "BLACKBOX_LOG_FILE", bb_path):
                self.assertFalse(pq.is_guard_paused())
                res_p = pq.set_guard_paused(True)
                self.assertTrue(res_p["ok"] and res_p["guard_paused"])
                self.assertTrue(pq.is_guard_paused())
                res_r = pq.set_guard_paused(False)
                self.assertTrue(res_r["ok"] and not res_r["guard_paused"])
                self.assertFalse(pq.is_guard_paused())

    def test_probe_ai_exit_admission_us_401_vs_hk_403(self):
        import io
        import urllib.error
        import importlib.util
        pq_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Patrol-QuotaGuard.py")
        spec = importlib.util.spec_from_file_location("pq_v259_probe", pq_path)
        pq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pq)

        class _FakeResp:
            def __init__(self, status, body_bytes):
                self.status = status
                self._body = body_bytes
            def read(self, n=-1):
                return self._body[:n] if n > 0 else self._body

        class _FakeOpenerUs:
            def open(self, req, timeout=4.0):
                u = req.full_url
                if "preferences" in u:
                    return _FakeResp(200, b'{"MgUcDb":"US"}')
                if "api.openai.com" in u:
                    raise urllib.error.HTTPError(u, 401, "Unauthorized", {}, io.BytesIO(b'{"error":{"message":"Missing bearer"}}'))
                if "chatgpt.com" in u:
                    raise urllib.error.HTTPError(u, 401, "Unauthorized", {}, io.BytesIO(b'{"detail":"Unauthorized"}'))
                return _FakeResp(200, b"ok")

        class _FakeOpenerHk:
            def open(self, req, timeout=4.0):
                u = req.full_url
                if "preferences" in u:
                    return _FakeResp(200, b'{"MgUcDb":"HK"}')
                if "api.openai.com" in u:
                    raise urllib.error.HTTPError(u, 403, "Forbidden", {}, io.BytesIO(b'{"error":{"code":"unsupported_country_region_territory"}}'))
                return _FakeResp(200, b"ok")

        with mock.patch("urllib.request.build_opener", return_value=_FakeOpenerUs()):
            r_us = pq.probe_ai_exit_admission(proxy_port=7897)
            self.assertTrue(r_us["google_ok"])
            self.assertEqual(r_us["google_gl"], "US")
            self.assertTrue(r_us["codex_ok"])

        with mock.patch("urllib.request.build_opener", return_value=_FakeOpenerHk()):
            r_hk = pq.probe_ai_exit_admission(proxy_port=7897)
            self.assertFalse(r_hk["google_ok"])
            self.assertEqual(r_hk["google_gl"], "HK")
            self.assertFalse(r_hk["codex_ok"])

    def test_v259_ui_has_24_full_slots_pause_and_stop_daemon(self):
        cs_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "NenexuQuotaApp.cs")
        with open(cs_path, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("int slots = 24;", src)
        self.assertIn('Background = BrushHex("#242429")', src)
        self.assertIn("BtnPauseGuard", src)
        self.assertIn("--stop-daemon", src)
        self.assertIn("TxtAiAdmission", src)

    def test_classify_us_exit_tier_prioritizes_california_residential(self):
        import ai_exit_policy
        ca_resi = ai_exit_policy.classify_us_exit_tier(
            "198.51.100.10", "US", "California", "AS7018 AT&T Enterprises, LLC", True, True, 180
        )
        tx_resi = ai_exit_policy.classify_us_exit_tier(
            "198.51.100.20", "US", "Texas", "AS7922 Comcast Cable", True, True, 150
        )
        ca_dc = ai_exit_policy.classify_us_exit_tier(
            "203.0.113.30", "US", "California", "AS20473 Vultr Holdings", True, True, 120
        )
        hk_bad = ai_exit_policy.classify_us_exit_tier(
            "192.0.2.40", "HK", "Hong Kong", "AS4760 HKT", False, False, 40
        )
        self.assertEqual(ca_resi["tier"], 1)
        self.assertTrue(ca_resi["is_california"])
        self.assertEqual(ca_resi["ip_type"], "residential")
        self.assertEqual(tx_resi["tier"], 2)
        self.assertEqual(ca_dc["tier"], 3)
        self.assertEqual(ca_dc["ip_type"], "datacenter")
        self.assertEqual(hk_bad["tier"], 4)
        self.assertLess(ca_resi["sort_key"], tx_resi["sort_key"])
        self.assertLess(tx_resi["sort_key"], ca_dc["sort_key"])
        self.assertLess(ca_dc["sort_key"], hk_bad["sort_key"])

    def test_v260_de_ai_ui_neutral_charcoal_tabular_and_scanner(self):
        cs_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "NenexuQuotaApp.cs")
        with open(cs_path, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("Background='#0C0C0E'", src)
        self.assertIn("Background='#151518'", src)
        self.assertIn("Typography.NumeralAlignment='Tabular'", src)
        self.assertIn("FontNumeralAlignment.Tabular", src)
        self.assertIn("BtnScanPool", src)
        self.assertIn("OpenUsPoolScannerModal", src)
        self.assertIn("--scan-us-pool", src)
        self.assertIn("EnableDarkTitleBar", src)
        self.assertIn('win.TryFindResource("GhostBtn")', src)
        self.assertIn('Text = "当前使用"', src)
        self.assertIn('Text = "已排雷"', src)
        self.assertIn("--allow-emergency", src)
        self.assertIn("应急切换", src)
        relay_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "serve_standby_18989_relay.py")
        with open(relay_path, "r", encoding="utf-8") as rf:
            rsrc = rf.read()
        self.assertIn('("https://ipinfo.io/json", "https://ipapi.co/json/", "https://ipwho.is/")', rsrc)
        for bad_emoji in ("🤖", "🏠", "🎵", "🎮", "📜", "🛠️", "⏸", "▶", "🔄", "⭐", "🛡️", "🔒"):
            self.assertNotIn(bad_emoji, src, f"De-AI UI violation: decorative emoji {bad_emoji} still in NenexuQuotaApp.cs")

    def test_get_cached_us_pool_scan_empty_fallback(self):
        import importlib.util
        pq_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Patrol-QuotaGuard.py")
        spec = importlib.util.spec_from_file_location("pq_v260_scan", pq_path)
        pq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pq)
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(pq, "US_SCAN_CACHE_FILE", os.path.join(td, "missing_scan.json")):
                res = pq.get_cached_us_pool_scan()
                self.assertTrue(res["ok"])
                self.assertEqual(res["nodes"], [])
                self.assertTrue(res["from_cache"])

    def test_standby_active_overrides_manual_mode_display_and_marks_local_backup(self):
        with open(self.mod.LOCAL_CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "selected_daily_mode": "manual",
                    "selected_daily_id": "velo::美国1083原生优化-清",
                    "selected_daily_name": "美国1083原生优化-清",
                    "selected_daily_exit_ip": "198.51.100.22",
                    "selected_daily_loc": "US",
                },
                f,
            )
        scan_path = os.path.join(self._tmp.name, "us_pool_scan_cache.json")
        with open(scan_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "ok": True,
                    "scanned_at": "14:27:39",
                    "current_node": "美国1083原生优化-清",
                    "nodes": [
                        {"id": "velo::美国1083原生优化-清", "name": "美国1083原生优化-清", "is_current": True, "exit_ip": "198.51.100.22", "tier": 1},
                        {"id": "velo::美国1086优化-清", "name": "美国1086优化-清", "is_current": False, "exit_ip": "203.0.113.10", "tier": 3},
                    ],
                },
                f,
            )
        with open(self.mod.LEDGER_FILE, "w", encoding="utf-8") as f:
            json.dump({"quota_cache": {"p7897_ip": "203.0.113.75"}}, f)

        fake_proxies_standby = {
            "proxies": {
                "US-Workhorse": {"now": "US-Workhorse-Auto", "all": ["US-Workhorse-Auto", "Tier2-Standby-Relay", "US-VeloCore-Bridge"]},
                "US-Workhorse-Auto": {"now": "Tier2-Standby-Relay", "all": ["Tier2-Standby-Relay", "US-VeloCore-Bridge"]},
                "CN-Domestic": {"now": "DIRECT", "all": ["DIRECT"]},
            }
        }
        fake_pool = {"backend": "velo", "velo_now": "美国1083原生优化-清", "reserve_count": 1, "top_masque": []}

        class _FakeVeloResp:
            def read(self):
                return json.dumps({"proxies": {"proxy": {"now": "美国1083原生优化-清"}}}).encode("utf-8")

        class _FakeVeloOpener:
            def open(self, url, timeout=2.0):
                return _FakeVeloResp()

        with mock.patch.object(self.mod, "US_SCAN_CACHE_FILE", scan_path), \
             mock.patch.object(self.mod, "curate_us_ai_pool", return_value=fake_pool), \
             mock.patch.object(self.mod, "query_mihomo_pipe", return_value=fake_proxies_standby), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value={"enable_cn_homelab": False}), \
             mock.patch.object(self.mod, "DIRECT_OPENER", _FakeVeloOpener()):
            daily = self.mod.list_daily_nodes()
            self.assertTrue(daily["standby_active"])
            self.assertEqual(daily["active_id"], self.mod.AUTO_POOL_ID)
            self.assertEqual(daily["active_name"], "备机热备主线 (Tier2)")

            scan = self.mod.get_cached_us_pool_scan()
            self.assertTrue(scan["standby_active"])
            self.assertEqual(scan["standby_label"], "备机热备主线 (Tier2)")
            self.assertEqual(scan["active_exit_ip"], "203.0.113.75")
            n0 = scan["nodes"][0]
            self.assertFalse(n0["is_current"])
            self.assertTrue(n0["is_local_backup"])

        fake_proxies_bridge = {
            "proxies": {
                "US-Workhorse": {"now": "US-VeloCore-Bridge", "all": ["US-Workhorse-Auto", "Tier2-Standby-Relay", "US-VeloCore-Bridge"]},
                "US-Workhorse-Auto": {"now": "Tier2-Standby-Relay", "all": ["Tier2-Standby-Relay", "US-VeloCore-Bridge"]},
                "CN-Domestic": {"now": "DIRECT", "all": ["DIRECT"]},
            }
        }
        with mock.patch.object(self.mod, "US_SCAN_CACHE_FILE", scan_path), \
             mock.patch.object(self.mod, "curate_us_ai_pool", return_value=fake_pool), \
             mock.patch.object(self.mod, "query_mihomo_pipe", return_value=fake_proxies_bridge), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value={"enable_cn_homelab": False}), \
             mock.patch.object(self.mod, "DIRECT_OPENER", _FakeVeloOpener()):
            daily2 = self.mod.list_daily_nodes()
            self.assertFalse(daily2["standby_active"])
            self.assertEqual(daily2["active_id"], "velo::美国1083原生优化-清")
            self.assertEqual(daily2["active_name"], "美国1083原生优化-清")

            scan2 = self.mod.get_cached_us_pool_scan()
            self.assertFalse(scan2["standby_active"])
            self.assertTrue(scan2["nodes"][0]["is_current"])
            self.assertFalse(scan2["nodes"][0]["is_local_backup"])

    def test_manual_velocore_switch_routes_via_bridge_and_auto_restores_hot_standby(self):
        fake_proxies = {
            "proxies": {
                "US-Workhorse": {"now": "US-Workhorse-Auto", "all": ["US-Workhorse-Auto", "Tier2-Standby-Relay", "US-VeloCore-Bridge"]},
                "US-Workhorse-Auto": {"now": "Tier2-Standby-Relay", "all": ["Tier2-Standby-Relay", "US-VeloCore-Bridge"]},
                "CN-Domestic": {"now": "DIRECT", "all": ["DIRECT"]},
            }
        }
        fake_info = {
            "backend": "velo",
            "daily_group": "US-Workhorse",
            "active_id": self.mod.AUTO_POOL_ID,
            "active_name": "备机热备主线 (Tier2)",
            "nodes": [
                {"id": "velo::美国1083原生优化-清", "name": "美国1083原生优化-清", "proto": "MASQUE", "via": "loopback-velocore"}
            ],
        }

        class _FakeIso:
            ready = True
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def probe_node(self, node_name, strict_google_ai=True):
                return ("198.51.100.22", "US", "LAX|California|AS7018 AT&T Enterprises, LLC")

        mihomo_puts = []
        def _fake_put(method, path, body=None):
            if method == "PUT":
                mihomo_puts.append((path, body))
            return ({}, 204)

        with mock.patch.object(self.mod, "list_daily_nodes", return_value=fake_info), \
             mock.patch.object(self.mod, "query_mihomo_pipe", return_value=fake_proxies), \
             mock.patch.object(self.mod, "mihomo_pipe_request", side_effect=_fake_put), \
             mock.patch.object(self.mod, "_IsolatedVelocoreProbe", return_value=_FakeIso()), \
             mock.patch.object(self.mod, "set_velocore_proxy", return_value=True), \
             mock.patch.object(self.mod, "get_expected_resi_ips", return_value=set()), \
             mock.patch.object(self.mod, "_strict_datacenter_mode", return_value=True), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value={"preferred_us_region": "California"}), \
             mock.patch.object(self.mod, "sever_stale_browser_ai_conns", return_value=0):
            res = self.mod._switch_daily_node_locked("velo::美国1083原生优化-清")

        self.assertTrue(res["ok"], res)
        self.assertIn(("/proxies/US-Workhorse", {"name": "US-VeloCore-Bridge"}), mihomo_puts)

        # Now switching back to AUTO_POOL_ID restores US-Workhorse-Auto (dual-machine hot-standby)
        mihomo_puts.clear()
        with mock.patch.object(self.mod, "list_daily_nodes", return_value=fake_info), \
             mock.patch.object(self.mod, "query_mihomo_pipe", return_value=fake_proxies), \
             mock.patch.object(self.mod, "mihomo_pipe_request", side_effect=_fake_put), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("203.0.113.75", "US", "LAX|California|AS41564 Orion")), \
             mock.patch.object(self.mod, "sever_stale_browser_ai_conns", return_value=0):
            res_auto = self.mod._switch_daily_node_locked(self.mod.AUTO_POOL_ID)

        self.assertTrue(res_auto["ok"], res_auto)
        self.assertIn(("/proxies/US-Workhorse", {"name": "US-Workhorse-Auto"}), mihomo_puts)
        self.assertEqual(res_auto["exit_ip"], "203.0.113.75")
        with open(self.mod.LOCAL_CFG_FILE, encoding="utf-8") as f:
            cfg_after = json.load(f)
        self.assertEqual(cfg_after["selected_daily_mode"], "auto")
        self.assertEqual(cfg_after["selected_daily_id"], self.mod.AUTO_POOL_ID)

    def test_v264_ui_shows_local_backup_badge_and_refreshes_modal_after_switch(self):
        cs_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "NenexuQuotaApp.cs")
        with open(cs_path, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("is_local_backup", src)
        self.assertIn('Text = "本机备线"', src)
        self.assertIn("standby_label", src)

    def test_v265_standby_relay_caches_geo_by_ip_and_survives_ipinfo_429(self):
        import io
        import urllib.error
        import importlib.util
        relay_path = os.path.join(PC_GUARD_DIR, "serve_standby_18989_relay.py")
        spec = importlib.util.spec_from_file_location("relay_v265_test", relay_path)
        relay = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(relay)

        geo_calls = []

        class _FakeSock:
            def settimeout(self, t): pass
            def connect(self, addr): pass
            def close(self): pass

        class _FakeResp:
            def __init__(self, body: str):
                self._b = body.encode("utf-8")
            def read(self):
                return self._b

        class _FakeOpener:
            def open(self, req, timeout=5.0):
                u = req.full_url if hasattr(req, "full_url") else str(req)
                if "ipify.org" in u:
                    return _FakeResp(json.dumps({"ip": "203.0.113.18"}))
                geo_calls.append(u)
                if "ipinfo.io" in u:
                    raise urllib.error.HTTPError(u, 429, "Too Many Requests", {}, io.BytesIO(b'{"status":429}'))
                if "ipapi.co" in u:
                    return _FakeResp(json.dumps({
                        "ip": "203.0.113.18",
                        "country_code": "US",
                        "region": "California",
                        "asn": "AS41564",
                        "org": "Orion Network Limited",
                    }))
                if "ipwho.is" in u:
                    return _FakeResp(json.dumps({
                        "ip": "203.0.113.18",
                        "success": True,
                        "country_code": "US",
                        "region": "District of Columbia",
                        "connection": {"asn": 41564, "org": "Orion Network Limited"},
                    }))
                return _FakeResp("{}")

        class _FakeRun:
            returncode = 0
            stdout = "HTTP/2 200\r\ncontent-type: text/html\r\n"

        with mock.patch.object(relay.socket, "socket", return_value=_FakeSock()), \
             mock.patch.object(relay, "load_standby_cfg", return_value={"preferred_us_region": "California"}), \
             mock.patch.object(relay.urllib.request, "build_opener", return_value=_FakeOpener()), \
             mock.patch.object(relay.subprocess, "run", return_value=_FakeRun()):
            r1 = relay.audit_local_upstream(force=True)
            self.assertTrue(r1["admitted"], r1)
            self.assertEqual(r1["quality"], "clean_us")
            self.assertEqual(r1["region"], "California")
            first_geo_count = len(geo_calls)
            self.assertGreaterEqual(first_geo_count, 1)

            # Second audit for same IP must reuse per-IP GeoIP cache with ZERO new GeoIP calls
            r2 = relay.audit_local_upstream(force=True)
            self.assertTrue(r2["admitted"], r2)
            self.assertEqual(len(geo_calls), first_geo_count)

    def test_v265_emergency_switch_persists_and_daemon_does_not_evict_it(self):
        with open(self.mod.LOCAL_CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "selected_daily_mode": "manual",
                    "selected_daily_id": "velo::美国1086优化-清",
                    "selected_daily_name": "美国1086优化-清",
                    "selected_daily_exit_ip": "198.51.100.86",
                    "selected_daily_loc": "US",
                    "selected_daily_region": "Georgia",
                    "selected_daily_org": "AS26383 Baxet Group Inc.",
                    "selected_daily_emergency": True,
                    "bad_geo_nodes": ["美国1086优化-清"],
                    "last_health_check_ts": 0.0,
                    "last_google_geo_ts": 0.0,
                },
                f,
            )

        fake_vd = {
            "proxies": {
                "GLOBAL": {"now": "proxy"},
                "proxy": {"now": "美国1086优化-清", "all": ["美国1086优化-清", "美国1083原生优化-清"]},
                "美国1086优化-清": {"type": "MASQUE"},
            }
        }

        class _FakeResp:
            def read(self):
                return json.dumps(fake_vd).encode("utf-8")

        class _FakeOpener:
            def open(self, url, timeout=5):
                return _FakeResp()

        with mock.patch.object(self.mod, "sync_tailscale_exitnode_mode"), \
             mock.patch.object(self.mod, "ensure_mihomo_3lane_guard"), \
             mock.patch.object(self.mod, "ensure_velocore_headless", return_value=True), \
             mock.patch.object(self.mod, "DIRECT_OPENER", _FakeOpener()), \
             mock.patch.object(self.mod, "_strict_datacenter_mode", return_value=True), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value={"preferred_us_region": "California"}), \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=198), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("198.51.100.86", "US", "ATL|Georgia|AS26383 Baxet Group Inc.")), \
             mock.patch.object(self.mod, "promote_best_verified_us_node") as m_prom:
            chosen = self.mod._guard_us_pool_high_inertia_locked()

        self.assertEqual(chosen, "美国1086优化-清")
        self.assertEqual(m_prom.call_count, 0)

    def test_v265_ui_queues_refresh_when_busy_and_updates_immediately_on_switch(self):
        cs_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "NenexuQuotaApp.cs")
        with open(cs_path, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("pendingRefresh", src)
        self.assertIn("pendingVerifyPorts", src)

    def test_v267_ui_fast_never_runs_live_multi_node_pool_probe(self):
        with open(self.mod.LOCAL_CFG_FILE, "w", encoding="utf-8") as f:
            json.dump({"selected_daily_mode": "auto"}, f)
        fake_proxies = {
            "proxies": {
                "US-Workhorse": {"now": "美国96备用", "all": ["US-Workhorse-Auto", "美国96备用", "美国101优化"]},
                "US-Workhorse-Auto": {"now": "美国96备用", "all": ["美国96备用", "美国101优化"]},
                "美国96备用": {"type": "Trojan"},
                "美国101优化": {"type": "Trojan"},
                "CN-Domestic": {"now": "DIRECT", "all": ["DIRECT"]},
            }
        }
        with mock.patch.object(self.mod, "ensure_velocore_headless", return_value=False), \
             mock.patch.object(self.mod, "query_mihomo_pipe", return_value=fake_proxies), \
             mock.patch.object(self.mod, "mihomo_pipe_request", side_effect=AssertionError("fast_ui_only must not probe nodes")), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value={"enable_cn_homelab": False}):
            info = self.mod.list_daily_nodes(force_probe=False, fast_ui_only=True)
        self.assertEqual(info["backend"], "mihomo")
        names = [n["name"] for n in info["nodes"]]
        self.assertIn("美国96备用", names)

    def test_v267_stability_streak_and_recent_window_never_contradict(self):
        now = 1800040000.0
        old_fails = [{"ts": now - 36000 + i * 30, "ok": False, "rtt_ms": 4500} for i in range(60)]
        recent_oks = [{"ts": now - 600 + i * 24, "ok": True, "rtt_ms": 480 + (i % 3) * 15} for i in range(24)]
        telem = {"samples": old_fails + recent_oks, "streak_since_ts": now - 36000}
        summary = self.mod.summarize_stability_telemetry(telem, bb_events=[], now_ts=now)
        self.assertEqual(summary["success_rate_pct"], 100.0)
        self.assertEqual(summary["health_grade"], "稳如磐石")
        self.assertLessEqual(summary["uptime_streak_sec"], 700)
        self.assertGreaterEqual(summary["uptime_streak_sec"], 550)
        self.assertTrue(summary["window_start_hhmm"])
        self.assertTrue(summary["window_end_hhmm"])
        self.assertTrue(summary["recent_bars"][-1]["hhmm"])

    def test_v267_ui_dual_lane_throughput_time_axis_and_shortcut_rename(self):
        cs_path = os.path.join(PC_GUARD_DIR, "NenexuQuotaApp.cs")
        with open(cs_path, "r", encoding="utf-8") as f:
            src = f.read()
        for tok in ("TxtTrafficAiRate", "TxtTrafficDirRate", "TxtTrafficActive", "TxtStabWinLeft", "TxtStabWinRight", "migrateLegacyShortcuts", "NENEXU 流量管家.lnk"):
            self.assertIn(tok, src)
        inst_path = os.path.join(PC_GUARD_DIR, "install_pc_guard.py")
        with open(inst_path, "r", encoding="utf-8") as f:
            isrc = f.read()
        self.assertIn("NENEXU 流量管家.lnk", isrc)


if __name__ == "__main__":
    unittest.main()
