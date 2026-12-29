import importlib.util
import os
import tempfile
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
        self._iso_tmp = tempfile.TemporaryDirectory()
        self.mod = _load_patrol()
        self.mod._LAST_STAGE2_HEAL_TS = 0.0
        self.mod.BLACKBOX_LOG_FILE = os.path.join(self._iso_tmp.name, "network_blackbox.jsonl")
        self.mod.LEDGER_FILE = os.path.join(self._iso_tmp.name, "pc_lane_ledger.json")
        self.mod.LOCAL_CFG_FILE = os.path.join(self._iso_tmp.name, "local_daily_selector.json")
        self.mod.PATROL_STEP_MUTEX_NAMES = (f"Local\\NENEXU_Test_Patrol_Step_{os.getpid()}",)

    def tearDown(self):
        self._iso_tmp.cleanup()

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

    def test_tiered_expiry_alerts_and_http_404_detection(self):
        now = 1800000000.0
        q_ok = {}
        self.mod._apply_quota_numbers(q_ok, 0, 50 * (1024 ** 3), 200 * (1024 ** 3), int(now + 12 * 86400), now, 200)
        self.assertEqual(q_ok["alert_tier"], "ok")
        self.assertFalse(q_ok["is_expired"])

        q_7d = {}
        self.mod._apply_quota_numbers(q_7d, 0, 50 * (1024 ** 3), 200 * (1024 ** 3), int(now + 6 * 86400), now, 200)
        self.assertEqual(q_7d["alert_tier"], "7d")
        self.assertFalse(q_7d["is_expired"])

        q_3d = {}
        self.mod._apply_quota_numbers(q_3d, 0, 50 * (1024 ** 3), 200 * (1024 ** 3), int(now + 2 * 86400), now, 200)
        self.assertEqual(q_3d["alert_tier"], "3d")
        self.assertFalse(q_3d["is_expired"])

        q_24h = {}
        self.mod._apply_quota_numbers(q_24h, 0, 50 * (1024 ** 3), 200 * (1024 ** 3), int(now + 10 * 3600), now, 200)
        self.assertEqual(q_24h["alert_tier"], "24h")
        self.assertFalse(q_24h["is_expired"])

        q_exp = {}
        self.mod._apply_quota_numbers(q_exp, 0, 141 * (1024 ** 3), 200 * (1024 ** 3), int(now - 300), now, 200)
        self.assertEqual(q_exp["alert_tier"], "expired")
        self.assertTrue(q_exp["is_expired"])
        self.assertEqual(q_exp["days_left"], 0)

        q_404 = {}
        self.mod._apply_quota_numbers(q_404, 0, 50 * (1024 ** 3), 200 * (1024 ** 3), int(now + 5 * 86400), now, 404)
        self.assertEqual(q_404["alert_tier"], "expired")
        self.assertTrue(q_404["is_expired"])

    def test_instant_failover_muse_on_expiry_flips_and_flushes_dead_resi_sockets(self):
        calls = []

        def fake_pipe(method, path, payload=None):
            calls.append((method, path))
            if method == "GET" and path == "/proxies/Muse-US-Auto":
                if any("/delay?" in p for _, p in calls):
                    return ({"now": "US-VeloCore-Bridge"}, 200)
                return ({"now": "美国 AT&T 住宅 · 主线"}, 200)
            if method == "GET" and "/delay?" in path:
                return ({"delay": 170}, 200)
            if method == "GET" and path == "/connections":
                return ({
                    "connections": [
                        {"id": "c-dead-muse", "chains": ["美国 AT&T 住宅 · 主线", "Muse-US-Auto"]},
                        {"id": "c-healthy-daily", "chains": ["US-VeloCore-Bridge", "US-Workhorse"]},
                    ]
                }, 200)
            if method == "DELETE":
                return ({}, 204)
            return ({}, 200)

        with mock.patch.object(self.mod, "ensure_velocore_headless", return_value=True), \
             mock.patch.object(self.mod, "mihomo_pipe_request", side_effect=fake_pipe):
            res = self.mod.instant_failover_muse_on_expiry()
            self.assertTrue(res["ok"])
            self.assertTrue(res["switched"])
            self.assertEqual(res["now"], "US-VeloCore-Bridge")
            self.assertEqual(res["closed_conns"], 1)
            self.assertIn(("DELETE", "/connections/c-dead-muse"), calls)
            self.assertNotIn(("DELETE", "/connections/c-healthy-daily"), calls)

    def test_strict_route_drift_triggers_stage2_heal(self):
        homelab = {"enable_cn_homelab": True, "cn_pure_proxy": {"name": "GZ-Pure"}}

        def fake_query(path):
            if path == "/proxies":
                return self._base_proxies(include_douyin=True, include_gz_auto=True)
            if path == "/configs":
                # On VeloCore (:30808) dual-kernel hosts, uncalibrated strict-route=True starves velocore.exe
                return {"tun": {"enable": True, "strict-route": True, "exclude-interface": []}}
            if path == "/rules":
                return self._base_rules(dy_proxy="Douyin-Video", ts_proxy="TS-Direct")
            return {}

        with mock.patch.object(self.mod, "query_mihomo_pipe", side_effect=fake_query), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value=homelab), \
             mock.patch("os.path.isfile", return_value=True), \
             mock.patch("subprocess.run") as run_mock:
            ok = self.mod.ensure_mihomo_3lane_guard()
            self.assertTrue(ok)
            self.assertEqual(run_mock.call_count, 1)

    def test_local_wan_disconnect_preserves_us_node_affinity_without_rotation(self):
        saved_cfgs = []
        base_cfg = {
            "selected_daily_mode": "auto",
            "selected_daily_name": "美国1083原生优化-清",
            "selected_daily_loc": "US",
            "selected_daily_exit_ip": "203.0.113.38",
            "last_health_check_ts": 0.0,
            "fail_streak": 0,
        }

        with mock.patch.object(self.mod, "sync_tailscale_exitnode_mode"), \
             mock.patch.object(self.mod, "ensure_mihomo_3lane_guard", return_value=True), \
             mock.patch.object(self.mod, "load_local_cfg", return_value=dict(base_cfg)), \
             mock.patch.object(self.mod, "save_local_cfg", side_effect=lambda c: saved_cfgs.append(dict(c))), \
             mock.patch.object(self.mod, "ensure_velocore_headless", return_value=True), \
             mock.patch.object(self.mod.DIRECT_OPENER, "open") as open_mock, \
             mock.patch.object(self.mod, "query_mihomo_pipe", return_value={"now": "US-Workhorse-Auto"}), \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=99999), \
             mock.patch.object(self.mod, "_is_local_wan_online", return_value=False), \
             mock.patch.object(self.mod, "promote_best_verified_us_node") as promote_mock, \
             mock.patch("time.sleep"):
            resp_m = mock.MagicMock()
            resp_m.read.return_value = b'{"proxies":{"proxy":{"now":"\xe7\xbe\x8e\xe5\x9b\xbd1083\xe5\x8e\x9f\xe7\x94\x9f\xe4\xbc\x98\xe5\x8c\x96-\xe6\xb8\x85"},"\xe7\xbe\x8e\xe5\x9b\xbd1083\xe5\x8e\x9f\xe7\x94\x9f\xe4\xbc\x98\xe5\x8c\x96-\xe6\xb8\x85":{"type":"Masque"}}}'
            open_mock.return_value = resp_m
            chosen = self.mod.guard_us_pool_high_inertia()
            self.assertEqual(chosen, "美国1083原生优化-清")
            self.assertEqual(promote_mock.call_count, 0)
            self.assertTrue(saved_cfgs and saved_cfgs[-1]["fail_streak"] == 0)

    def test_expired_residential_dead_handshake_bytes_not_counted_as_001mb_quota(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            ledger_p = os.path.join(td, "pc_lane_ledger.json")
            bb_p = os.path.join(td, "network_blackbox.jsonl")
            today = self.mod.hk_now_str("%Y-%m-%d")
            init_state = {
                "lanes_bytes": {"ATT-Residential": 13152, "US-Workhorse": 104857600, "DIRECT": 0, "OTHER": 0},
                "procs_bytes": {"Muse.Root.exe → hatch-api.meta.ai|ATT-Residential": 13152},
                "daily_history": {
                    today: {
                        "att_bytes": 13152,
                        "workhorse_bytes": 104857600,
                        "direct_bytes": 0,
                        "procs": {"Muse.Root.exe → hatch-api.meta.ai|ATT-Residential": 13152},
                    }
                },
                "seen_conns": {},
                "quota_cache": {"ok": True, "is_expired": True, "alert_tier": "expired", "sub_http_code": 404, "expire_ts": 1700000000},
            }
            with open(ledger_p, "w", encoding="utf-8") as wf:
                import json
                json.dump(init_state, wf)

            fake_conns = {
                "connections": [
                    {
                        "id": "dead-tls-clienthello",
                        "upload": 517,
                        "download": 0,
                        "chains": ["美国 AT&T 198.51.100.152 · 主线", "ATT-Residential"],
                        "metadata": {"process": "Claude.exe", "host": "claude.ai"},
                    }
                ]
            }
            with mock.patch.object(self.mod, "PANEL_DIR", td), \
                 mock.patch.object(self.mod, "LEDGER_FILE", ledger_p), \
                 mock.patch.object(self.mod, "BLACKBOX_LOG_FILE", bb_p), \
                 mock.patch.object(self.mod, "query_mihomo_pipe", return_value=fake_conns), \
                 mock.patch.object(self.mod, "ensure_clash_verge_running", return_value=True):
                snap = self.mod.update_ledger_snapshot(fast_ui_only=True)
                self.assertEqual(snap["today_att_mb"], 0.0)
                self.assertEqual(snap["total_att_mb"], 0.0)
                logs = self.mod.read_network_blackbox_events(limit=10, log_path=bb_p)
                self.assertGreaterEqual(logs["total_count"], 1)
                self.assertEqual(logs["events"][0]["event"], "PHANTOM_EXPIRED_HANDSHAKE_CLEANED")

    def test_blackbox_log_bounded_cap_and_wan_disconnect_recovery_recording(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            bb_p = os.path.join(td, "network_blackbox.jsonl")
            for i in range(510):
                self.mod.append_network_blackbox_event(f"EV_{i}", "INFO", f"msg {i}", log_path=bb_p)
            logs = self.mod.read_network_blackbox_events(limit=20, log_path=bb_p)
            self.assertLessEqual(logs["total_count"], 500)
            self.assertEqual(logs["events"][0]["event"], "EV_509")

    def test_v2rayn_account_change_auto_syncs_to_own_nas_cabins(self):
        import sqlite3
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as td:
            v2_dir = os.path.join(td, "v2rayN")
            os.makedirs(os.path.join(v2_dir, "guiConfigs"), exist_ok=True)
            db_p = os.path.join(v2_dir, "guiConfigs", "guiNDB.db")
            con = sqlite3.connect(db_p)
            con.execute("CREATE TABLE SubItem (Id TEXT, Url TEXT, Enabled INTEGER, AutoUpdateInterval INTEGER, UpdateTime INTEGER)")
            con.execute("INSERT INTO SubItem VALUES ('1', 'https://example.com/sub/old-acct', 1, 60, 100)")
            con.commit()
            con.close()

            cfg_p = os.path.join(td, "local_daily_selector.json")
            hl_p = os.path.join(td, "local_homelab.json")
            with open(hl_p, "w", encoding="utf-8") as f:
                f.write('{"own_nas_cabin_save_urls": ["http://100.64.0.10:18988/save"]}')

            pushed = []
            class _Resp:
                status = 200
            def _fake_open(req, timeout=4.0):
                pushed.append(req.data.decode("utf-8"))
                return _Resp()

            with mock.patch.object(self.mod, "LOCAL_CFG_FILE", cfg_p), \
                 mock.patch.object(self.mod, "HOMELAB_CFG_FILE", hl_p), \
                 mock.patch.object(self.mod.DIRECT_OPENER, "open", side_effect=_fake_open):
                u1 = self.mod.discover_daily_sub_url_in_v2rayn(v2_dir)
                self.assertEqual(u1, "https://example.com/sub/old-acct")
                self.assertEqual(len(pushed), 1)

                # Simulate user replacing or adding a newer account inside v2rayN
                con = sqlite3.connect(db_p)
                con.execute("INSERT INTO SubItem VALUES ('2', 'https://example.com/sub/new-acct', 1, 60, 200)")
                con.commit()
                con.close()
                os.utime(db_p, (os.path.getmtime(db_p) + 5, os.path.getmtime(db_p) + 5))

                u2 = self.mod.discover_daily_sub_url_in_v2rayn(v2_dir)
                self.assertEqual(u2, "https://example.com/sub/new-acct")
                self.assertEqual(len(pushed), 2)
                self.assertIn("new-acct", pushed[-1])

    def test_california_eyeball_isp_beats_out_of_state_datacenter_asn(self):
        self.assertIsNotNone(self.mod.EYEBALL_ISP_RE.search("AS7018 AT&T Enterprises, LLC"))
        self.assertIsNotNone(self.mod.DATACENTER_PROXY_ASN_RE.search("AS26383 Baxet Group Inc."))
        self.assertIsNotNone(self.mod.DATACENTER_PROXY_ASN_RE.search("AS19318 Interserver, Inc"))

    def test_unified_ai_safety_verifier_has_zero_private_ips(self):
        import re
        for rel in (
            os.path.join("pc-guard", "verify_unified_ai_safety.py"),
            os.path.join("pc-guard", "serve_standby_18989_relay.py"),
            os.path.join("config", "NENEXU-3Lane-Template.yaml"),
        ):
            p = os.path.join(REPO_ROOT, rel)
            with open(p, encoding="utf-8") as vf:
                src = vf.read()
            leaks = re.findall(r"\b100\.(?!64\.)\d{1,3}\.\d{1,3}\.\d{1,3}\b", src)
            self.assertEqual(leaks, [], f"Private Tailnet IP leaked in {rel}: {leaks}")

    def test_standby_18989_relay_fails_closed_when_upstream_offline(self):
        import importlib.util
        sb_path = os.path.join(REPO_ROOT, "pc-guard", "serve_standby_18989_relay.py")
        spec = importlib.util.spec_from_file_location("serve_standby_18989_relay", sb_path)
        sb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sb)
        with mock.patch("socket.socket.connect", side_effect=OSError("connection refused")):
            res = sb.audit_local_upstream(force=True)
            self.assertFalse(res["admitted"])
            self.assertEqual(res["quality"], "blocked_upstream_offline")

    def test_round3_verifier_eliminates_header_timeout_and_dns_false_greens(self):
        import importlib.util
        v_path = os.path.join(REPO_ROOT, "pc-guard", "verify_unified_ai_safety.py")
        spec = importlib.util.spec_from_file_location("verify_unified_ai_safety", v_path)
        vmod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vmod)

        # P1-01: Received HTTP 200 headers followed by curl transfer timeout (rc=28) MUST return "000", never "200"
        hdr_200 = "HTTP/1.1 200 Connection established\r\n\r\nHTTP/2 200 \r\ncontent-type: text/html\r\n\r\n"
        self.assertEqual(vmod._parse_origin_http_status(hdr_200, returncode=0), "200")
        self.assertEqual(vmod._parse_origin_http_status(hdr_200, returncode=28), "000")

        # P1-02a: TCP ESTABLISHED on 127.0.0.1:1053 without LISTENING MUST fail
        ns_estab = (
            "  TCP    127.0.0.1:1053         127.0.0.1:54321        ESTABLISHED     1234\n"
            "  UDP    127.0.0.1:1053         *:*                                    1234\n"
        )
        ok_est, _ = vmod.check_dns_1053_loopback_only(ns_estab)
        self.assertFalse(ok_est)

        # P1-02b: Valid loopback TCP+UDP PLUS extra specific NIC listener (e.g. 192.168.1.10:1053) MUST fail
        ns_extra_nic = (
            "  TCP    127.0.0.1:1053         0.0.0.0:0              LISTENING       1234\n"
            "  UDP    127.0.0.1:1053         *:*                                    1234\n"
            "  TCP    192.168.1.10:1053      0.0.0.0:0              LISTENING       1234\n"
        )
        ok_nic, det_nic = vmod.check_dns_1053_loopback_only(ns_extra_nic)
        self.assertFalse(ok_nic)
        self.assertIn("TCP:192.168.1.10:1053", det_nic["exposed"])

        # Clean loopback TCP LISTENING + UDP bound passes
        ns_clean = (
            "  TCP    127.0.0.1:1053         0.0.0.0:0              LISTENING       1234\n"
            "  UDP    127.0.0.1:1053         *:*                                    1234\n"
        )
        ok_clean, _ = vmod.check_dns_1053_loopback_only(ns_clean)
        self.assertTrue(ok_clean)

    def test_selector_reconciles_with_live_velocore_node(self):
        cfg = {
            "selected_daily_name": "美国32",
            "selected_daily_exit_ip": "198.51.100.250",
            "updated_at": "2026-12-26 23:09:34",
            "node_ipinfo_cache": {
                "美国1083原生优化-清": {
                    "ip": "203.0.113.38",
                    "region": "California",
                    "org": "AS7018 AT&T Enterprises, LLC",
                }
            },
        }
        changed = self.mod.reconcile_selector_with_live_core(cfg, "美国1083原生优化-清", live_proto="MASQUE-AutoPool")
        self.assertTrue(changed)
        self.assertEqual(cfg["selected_daily_name"], "美国1083原生优化-清")
        self.assertEqual(cfg["selected_daily_exit_ip"], "203.0.113.38")
        self.assertEqual(cfg["selected_daily_region"], "California")
        self.assertEqual(cfg["previous_selected_snapshot"]["name"], "美国32")
        self.assertEqual(cfg["previous_selected_snapshot"]["exit_ip"], "198.51.100.250")

    def test_same_node_quic_self_heal_and_mobile_v510_5g_hardening(self):
        # Expanded datacenter ASN recognition prevents rotating California AT&T to Amazon/Oracle/Enzu
        self.assertIsNotNone(self.mod.DATACENTER_PROXY_ASN_RE.search("AS16509 Amazon.com, Inc."))
        self.assertIsNotNone(self.mod.DATACENTER_PROXY_ASN_RE.search("AS31898 Oracle Corporation"))
        self.assertIsNotNone(self.mod.DATACENTER_PROXY_ASN_RE.search("AS18978 Enzu Inc"))

        # Stage 1 soft QUIC redial re-asserts proxy(node) with 0ms GLOBAL=REJECT flash-cut AND 0 global DELETE /connections
        self.mod._LAST_SOFT_REDIAL_TS = 0.0
        with mock.patch.object(self.mod, "DIRECT_OPENER") as m_open, \
             mock.patch.object(self.mod, "set_velocore_global_mode", return_value=True) as m_glob, \
             mock.patch.object(self.mod, "set_velocore_proxy", return_value=True) as m_set, \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=182), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("203.0.113.38", "US", "LAX|California|AS7018 AT&T")), \
             mock.patch.object(self.mod, "append_network_blackbox_event"):
            res = self.mod.heal_velocore_same_node_quic("美国1083原生优化-清", expected_ip="203.0.113.38", allow_hard_respawn=False, require_eyeball=True)
            self.assertTrue(res["ok"])
            self.assertTrue(res["ip_verified"])
            self.assertEqual(res["stage"], "soft_redial")
            self.assertEqual([c.args[0] for c in m_glob.call_args_list], [])
            self.assertEqual(m_open.open.call_count, 0)
            self.assertEqual([c.args[0] for c in m_set.call_args_list], ["美国1083原生优化-清"])

        # Same-ISP clean US IP rotation MUST keep PC daily web online (confirmed_drift=False) while flagging ip_verified=False for Muse
        self.mod._LAST_SOFT_REDIAL_TS = 0.0
        with mock.patch.object(self.mod, "DIRECT_OPENER"), \
             mock.patch.object(self.mod, "set_velocore_global_mode", return_value=True) as m_glob_rot, \
             mock.patch.object(self.mod, "set_velocore_proxy", return_value=True), \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=190), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("203.0.113.99", "US", "LAX|California|AS7018 AT&T")), \
             mock.patch.object(self.mod, "append_network_blackbox_event"):
            res_rot = self.mod.heal_velocore_same_node_quic("美国1083原生优化-清", expected_ip="203.0.113.38", allow_hard_respawn=False, require_eyeball=True)
            self.assertTrue(res_rot["ok"])
            self.assertFalse(res_rot["ip_verified"])
            self.assertTrue(res_rot["same_isp_rotation"])
            self.assertFalse(res_rot["confirmed_drift"])
            self.assertEqual([c.args[0] for c in m_glob_rot.call_args_list], [])

        # Toxic datacenter ASN drift (e.g. AWS AS16509 / Baxet AS26383 when eyeball required) MUST fail closed and lock GLOBAL=REJECT
        self.mod._LAST_SOFT_REDIAL_TS = 0.0
        with mock.patch.object(self.mod, "DIRECT_OPENER"), \
             mock.patch.object(self.mod, "set_velocore_global_mode", return_value=True) as m_glob_drift, \
             mock.patch.object(self.mod, "set_velocore_proxy", return_value=True), \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=190), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("203.0.113.99", "US", "LAX|Oregon|AS16509 Amazon.com, Inc.")), \
             mock.patch.object(self.mod, "append_network_blackbox_event"):
            res_drift = self.mod.heal_velocore_same_node_quic("美国1083原生优化-清", expected_ip="203.0.113.38", allow_hard_respawn=False, require_eyeball=True)
            self.assertFalse(res_drift["ok"])
            self.assertTrue(res_drift["confirmed_drift"])
            self.assertEqual([c.args[0] for c in m_glob_drift.call_args_list], ["REJECT"])

        # Transient empty geo-probe timeout returns ok=False with ZERO GLOBAL=REJECT flash-cut or deadlock (14:54 & 15:32 regression!)
        self.mod._LAST_SOFT_REDIAL_TS = 0.0
        with mock.patch.object(self.mod, "DIRECT_OPENER"), \
             mock.patch.object(self.mod, "set_velocore_global_mode", return_value=True) as m_glob_to, \
             mock.patch.object(self.mod, "set_velocore_proxy", return_value=True), \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=156), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("", "", "")), \
             mock.patch.object(self.mod, "append_network_blackbox_event"):
            res_to = self.mod.heal_velocore_same_node_quic("美国1083原生优化-清", expected_ip="203.0.113.38", allow_hard_respawn=False, require_eyeball=True)
            self.assertFalse(res_to["ok"])
            self.assertFalse(res_to["confirmed_drift"])
            self.assertEqual([c.args[0] for c in m_glob_to.call_args_list], [])

        # PC Stage-2 elastic standby relay builder + single-sub friend multi-line YAML parser (without VeloCore!)
        s2_path = os.path.join(REPO_ROOT, "pc-guard", "stage2_deploy_and_cutover.py")
        s2_spec = importlib.util.spec_from_file_location("stage2_deploy_and_cutover", s2_path)
        s2_mod = importlib.util.module_from_spec(s2_spec)
        s2_spec.loader.exec_module(s2_mod)
        with mock.patch.object(s2_mod, "_collect_local_ipv4s", return_value={"127.0.0.1", "100.64.0.40"}):
            relays = s2_mod.build_elastic_standby_relays({
                "standby_relay_endpoints": ["100.64.0.40:18989", "100.64.0.14:18989"],
                "own_nas_cabin_save_urls": ["http://100.64.0.92:18988/save", "http://100.64.0.121:18988/save"],
            })
            self.assertEqual([r["name"] for r in relays], ["Tier2-Standby-Relay", "Tier3-Cabin-1-Relay", "Tier3-Cabin-2-Relay"])
            self.assertEqual([r["server"] for r in relays], ["100.64.0.14", "100.64.0.92", "100.64.0.121"])
            self.assertTrue(all(r.get("interface-name") == "Tailscale" for r in relays))

        import tempfile
        with tempfile.TemporaryDirectory() as td_f:
            os.makedirs(os.path.join(td_f, "profiles"), exist_ok=True)
            block_yaml = (
                "proxies:\n"
                "  - name: 美国 01 原生专线\n"
                "    type: vless\n"
                "    server: 198.51.100.10\n"
                "    port: 443\n"
                "    tls: true\n"
                "    reality-opts:\n"
                "      public-key: testpubkey\n"
                "  - name: 香港 01 节点\n"
                "    type: trojan\n"
                "    server: 198.51.100.20\n"
                "    port: 443\n"
            )
            with open(os.path.join(td_f, "profiles", "friend.yaml"), "w", encoding="utf-8") as wf:
                wf.write(block_yaml)
            with mock.patch.object(s2_mod, "PANEL_DIR", td_f), \
                 mock.patch.object(s2_mod, "_has_local_velocore_available", return_value=False):
                f_nodes, f_extra_names, f_extra_lines = s2_mod.build_workhorse_nodes(
                    td_f,
                    {"resi_item": {"uid": "u1", "file": "friend.yaml"}, "other_remote_items": []},
                )
                self.assertEqual(f_nodes, [])
                self.assertEqual(f_extra_names, ["美国 01 原生专线"])
                self.assertEqual(len(f_extra_lines), 1)

        # Mobile V5.10+ template enforces MTU 1280, 15s keep-alive & Muse cross-continent DNS anti-hairpinning
        tpl_p = os.path.join(REPO_ROOT, "config", "NENEXU-3Lane-Template.yaml")
        with open(tpl_p, encoding="utf-8") as f_tpl:
            tpl = f_tpl.read()
        self.assertIn("mtu: 1280", tpl)
        self.assertIn("keep-alive-idle: 15", tpl)
        self.assertIn("keep-alive-interval: 10", tpl)
        self.assertIn('DOMAIN-SUFFIX,shortwave.meta.ai,🎭 Muse 美区智能容灾', tpl)

        # PC Stage-2 P1 Bulk-CDN offload diverts static package/weight CDNs off single :30808 MASQUE tunnel
        with open(os.path.join(REPO_ROOT, "pc-guard", "stage2_deploy_and_cutover.py"), encoding="utf-8") as f_s2:
            s2_src = f_s2.read()
        self.assertIn('"DOMAIN-SUFFIX,pypi.org,Global-Direct-First"', s2_src)
        self.assertIn('"DOMAIN-SUFFIX,npmjs.org,Global-Direct-First"', s2_src)
        self.assertIn('"DOMAIN,cdn-lfs.hf.co,Global-Direct-First"', s2_src)
        self.assertIn('"DOMAIN-SUFFIX,on.aws,Muse-US-Auto"', s2_src)
        self.assertIn("allow_auto_update", s2_src)

        # P2 standard-TCP California subscription override takes precedence when syncing Dual-TrueNAS cabins
        pushed_urls = []
        class _FakeNasResp:
            status = 200
        class _FakeDirectOp:
            def open(self, req, timeout=4.0):
                pushed_urls.append(req.data.decode("utf-8"))
                return _FakeNasResp()
        with mock.patch.object(
            self.mod,
            "load_homelab_cfg",
            return_value={
                "clean_us_tcp_sub_url": "https://clean-tcp.example.com/sub/ca-att",
                "own_nas_cabin_save_urls": ["http://127.0.0.1:18988/save"],
            },
        ), mock.patch.object(self.mod, "DIRECT_OPENER", _FakeDirectOp()), mock.patch.object(self.mod, "save_local_cfg"):
            ok_sync = self.mod.sync_sub_url_to_own_nas_cabins("https://masque-only.example.com/sub/old", {})
            self.assertTrue(ok_sync)
            self.assertEqual(len(pushed_urls), 1)
            self.assertIn("clean-tcp.example.com", pushed_urls[0])

    def test_entire_public_git_tracked_tree_has_zero_personal_ips_or_usernames(self):
        import ipaddress
        import re
        import subprocess
        tracked = subprocess.check_output(
            ["git", "-c", "core.quotePath=false", "ls-files"],
            cwd=REPO_ROOT,
            text=True,
            encoding="utf-8",
        ).splitlines()
        user_path_re = re.compile(r"(?:[A-Za-z]:\\Users\\|/Users/)([A-Za-z0-9._-]+)", re.I)
        safe_users = {"public", "default", "example", "alice", "bob", "user", "username", "yourname"}
        ipv4_re = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
        allowed_public_nets = [
            ipaddress.ip_network("192.0.2.0/24"),       # RFC 5737 TEST-NET-1
            ipaddress.ip_network("198.51.100.0/24"),    # RFC 5737 TEST-NET-2
            ipaddress.ip_network("203.0.113.0/24"),     # RFC 5737 TEST-NET-3
            ipaddress.ip_network("198.18.0.0/15"),      # RFC 2544 Fake-IP benchmark
            ipaddress.ip_network("160.79.104.0/21"),    # Official Anthropic CIDR
            ipaddress.ip_network("91.108.0.0/16"),      # Official Telegram CIDR
            ipaddress.ip_network("91.105.192.0/23"),    # Official Telegram CIDR
            ipaddress.ip_network("149.154.160.0/20"),   # Official Telegram CIDR
            ipaddress.ip_network("185.76.151.0/24"),    # Official Telegram CIDR
            ipaddress.ip_network("67.198.55.0/24"),     # Official Telegram CIDR
            ipaddress.ip_network("104.18.0.0/16"),      # Official Cloudflare CDN target
            ipaddress.ip_network("34.95.0.0/16"),       # Third-party GCP Once Human target
            ipaddress.ip_network("34.111.0.0/16"),      # Third-party GCP Once Human target
            ipaddress.ip_network("34.120.0.0/16"),      # Third-party NetEase UU GCP/Cloud target
            ipaddress.ip_network("35.71.0.0/16"),       # Third-party AWS Global Accelerator game target
            ipaddress.ip_network("35.190.0.0/16"),      # Third-party GCP target
            ipaddress.ip_network("43.109.171.0/24"),    # Third-party Tencent Cloud game target
            ipaddress.ip_network("45.253.0.0/16"),      # Third-party NetEase UU target
            ipaddress.ip_network("47.88.0.0/14"),       # Third-party Alibaba Cloud UU/DNS target
            ipaddress.ip_network("47.246.0.0/16"),      # Third-party Alibaba Cloud CDN target
            ipaddress.ip_network("59.111.0.0/16"),      # Official NetEase ASN range
            ipaddress.ip_network("75.2.0.0/16"),        # Third-party AWS Global Accelerator game target
            ipaddress.ip_network("103.126.92.0/22"),    # Official NetEase UU range
            ipaddress.ip_network("106.2.0.0/16"),       # Official NetEase UU range
            ipaddress.ip_network("115.236.0.0/16"),     # Official NetEase Hangzhou range
            ipaddress.ip_network("223.252.192.0/19"),   # Official NetEase range
        ]
        allowed_public_exact = {
            "1.1.1.1", "1.0.0.1", "1.2.3.4", "8.8.8.8", "8.8.4.4", "9.9.9.9",
            "223.5.5.5", "223.6.6.6", "119.29.29.29", "119.29.29.98", "119.29.29.99",
            "180.76.76.76", "114.114.114.114", "120.53.53.53", "1.12.12.12",
            "100.100.100.100", "131.107.255.255", "131.0.0.0",
            "62.204.35.148",  # Documented public BlueVPS EEA bad-GeoIP regression fixture
        }
        cgnat_net = ipaddress.ip_network("100.64.0.0/10")
        cgnat_fixture_net = ipaddress.ip_network("100.64.0.0/22")
        leaks = []
        for rel in tracked:
            fp = os.path.join(REPO_ROOT, rel)
            if not os.path.isfile(fp) or rel.lower().endswith((".png", ".ico", ".apk", ".keystore", ".jks")):
                continue
            with open(fp, encoding="utf-8", errors="ignore") as f_in:
                txt = f_in.read()
            file_hits = set()
            for m_u in user_path_re.finditer(txt):
                uname = m_u.group(1)
                if uname.lower() not in safe_users and not uname.startswith("%"):
                    file_hits.add(f"user:{uname}")
            for tok in ipv4_re.findall(txt):
                try:
                    ip_obj = ipaddress.ip_address(tok)
                except ValueError:
                    continue
                if tok in allowed_public_exact:
                    continue
                if ip_obj in cgnat_net:
                    if ip_obj not in cgnat_fixture_net:
                        file_hits.add(f"tailnet:{tok}")
                    continue
                if tok.startswith("192.168.") and not tok.endswith(".0"):
                    if tok not in ("192.168.1.1", "192.168.0.1", "192.168.1.10", "192.168.1.255"):
                        file_hits.add(f"lan:{tok}")
                    continue
                if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_unspecified or ip_obj.is_multicast or tok.startswith("255."):
                    continue
                if any(ip_obj in net for net in allowed_public_nets):
                    continue
                file_hits.add(f"pubip:{tok}")
            if file_hits:
                leaks.append((rel, sorted(file_hits)))
        self.assertEqual(leaks, [], f"Tracked public repo topology leaks found: {leaks}")

    def test_round7_p0_r7_01_transient_empty_asn_immunity_and_strict_eyeball_gate(self):
        # 1) Strict clean exit check: rejects empty org, Baxet, AWS, Cloudflare, and ASN-less generic strings ("Example ISP")
        self.assertTrue(self.mod.is_clean_us_ai_exit("203.0.113.38", "US", "AS7018 AT&T Enterprises, LLC", reject_datacenter=True))
        self.assertFalse(self.mod.is_clean_us_ai_exit("203.0.113.38", "US", "", reject_datacenter=True))
        self.assertFalse(self.mod.is_clean_us_ai_exit("203.0.113.38", "US", "Example ISP", reject_datacenter=True))
        self.assertFalse(self.mod.is_clean_us_ai_exit("203.0.113.38", "US", "AS13335 Cloudflare, Inc.", reject_datacenter=True))
        self.assertFalse(self.mod.is_clean_us_ai_exit("203.0.113.38", "US", "AS26383 Baxet Group Inc.", reject_datacenter=True))
        self.assertFalse(self.mod.is_clean_us_ai_exit("203.0.113.38", "US", "AS16509 Amazon.com, Inc.", reject_datacenter=True))

        # 2) Live 180s geo check encountering transient empty ASN (eorg="") on known pinned IP MUST NEVER blacklist node or lock REJECT
        saved_cfgs = []
        pinned_cfg = {
            "selected_daily_mode": "auto",
            "selected_daily_name": "美国1083原生优化-清",
            "selected_daily_loc": "US",
            "selected_daily_region": "California",
            "selected_daily_org": "AS7018 AT&T Enterprises, LLC",
            "selected_daily_exit_ip": "203.0.113.38",
            "bad_geo_nodes": [],
            "node_ipinfo_cache": {
                "美国1083原生优化-清": {
                    "ip": "203.0.113.38",
                    "region": "California",
                    "org": "AS7018 AT&T Enterprises, LLC",
                    "ts": 1700000000.0,
                }
            },
            "last_health_check_ts": 0.0,
            "last_google_geo_ts": 0.0,
            "fail_streak": 0,
        }
        resp_m = mock.MagicMock()
        resp_m.read.return_value = (
            '{"proxies":{"GLOBAL":{"now":"proxy"},"proxy":{"now":"美国1083原生优化-清"},'
            '"美国1083原生优化-清":{"type":"Masque"}}}'.encode("utf-8")
        )
        with mock.patch.object(self.mod, "sync_tailscale_exitnode_mode"), \
             mock.patch.object(self.mod, "ensure_mihomo_3lane_guard", return_value=True), \
             mock.patch.object(self.mod, "load_local_cfg", return_value=dict(pinned_cfg)), \
             mock.patch.object(self.mod, "save_local_cfg", side_effect=lambda c: saved_cfgs.append(dict(c))), \
             mock.patch.object(self.mod, "ensure_velocore_headless", return_value=True), \
             mock.patch.object(self.mod.DIRECT_OPENER, "open", return_value=resp_m), \
             mock.patch.object(self.mod, "query_mihomo_pipe", return_value={"now": "US-Workhorse-Auto"}), \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=145), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("203.0.113.38", "US", "LAX")), \
             mock.patch.object(self.mod, "enforce_velocore_fail_closed") as m_fc, \
             mock.patch.object(self.mod, "promote_best_verified_us_node") as m_prom, \
             mock.patch("os.path.isdir", return_value=True):
            chosen = self.mod._guard_us_pool_high_inertia_locked()
            self.assertEqual(chosen, "美国1083原生优化-清")
            self.assertEqual(m_fc.call_count, 0)
            self.assertEqual(m_prom.call_count, 0)
            self.assertEqual(saved_cfgs[-1]["bad_geo_nodes"], [])

        # 3) promote_best_verified_us_node rejects Baxet/AWS/empty-ASN when MuseVault exists and fails closed to REJECT
        prom_cfg = {"bad_geo_nodes": [], "node_ipinfo_cache": {}}
        with mock.patch.object(self.mod, "curate_us_ai_pool", return_value={"backend": "velo", "velo_now": "美国1082", "all_healthy": ["美国1082", "美国101", "美国未知"], "reserve_count": 3}), \
             mock.patch.object(self.mod, "load_local_cfg", return_value=prom_cfg), \
             mock.patch.object(self.mod, "save_local_cfg"), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value={"preferred_us_region": "California"}), \
             mock.patch.object(self.mod, "get_expected_resi_ips", return_value=set()), \
             mock.patch.object(self.mod, "mihomo_pipe_request", return_value=({}, 204)), \
             mock.patch.object(self.mod, "set_velocore_proxy", return_value=True), \
             mock.patch.object(
                 self.mod,
                 "probe_daily_real_exit",
                 side_effect=[
                     ("198.51.100.82", "US", "ATL|Georgia|AS26383 Baxet Group Inc."),
                     ("198.51.100.101", "US", "CMH|Ohio|AS16509 Amazon.com, Inc."),
                     ("198.51.100.200", "US", "LAX"),
                 ],
             ), \
             mock.patch.object(self.mod, "enforce_velocore_fail_closed", return_value=True) as m_fc_prom, \
             mock.patch("os.path.isdir", return_value=True):
            res_p = self.mod.promote_best_verified_us_node(force_reprobe=False)
            self.assertFalse(res_p["ok"])
            self.assertGreaterEqual(m_fc_prom.call_count, 1)
            self.assertIn("美国1082", prom_cfg["bad_geo_nodes"])
            self.assertIn("美国101", prom_cfg["bad_geo_nodes"])
            self.assertNotIn("美国未知", prom_cfg["bad_geo_nodes"])

    def test_round7_p0_r7_02_03_single_sub_dedup_complex_yaml_and_mihomo_binary_validation(self):
        import json
        import subprocess
        s2_path = os.path.join(REPO_ROOT, "pc-guard", "stage2_deploy_and_cutover.py")
        s2_spec = importlib.util.spec_from_file_location("stage2_deploy_and_cutover_r7", s2_path)
        s2 = importlib.util.module_from_spec(s2_spec)
        s2_spec.loader.exec_module(s2)

        complex_sub = (
            "proxies:\n"
            "- name: US-LA-ZeroIndent-01\n"
            "  type: trojan\n"
            "  server: 198.51.100.11\n"
            "  port: 443\n"
            "  password: test-trojan-password-01\n"
            "  sni: example.com\n"
            "  skip-cert-verify: true\n"
            "  alpn:\n"
            "    - h2\n"
            "    - http/1.1\n"
            "- name: US-SJ-Reality-02\n"
            "  type: vless\n"
            "  server: 198.51.100.12\n"
            "  port: 443\n"
            "  uuid: 11111111-2222-3333-4444-555555555555\n"
            "  tls: true\n"
            "  network: tcp\n"
            "  servername: www.microsoft.com\n"
            "  client-fingerprint: chrome\n"
            "  reality-opts: {public-key: m6p3qW-7z8x9c0v1b2n3m4l5k6j7h8g9f0d1s2a3q4w, short-id: 1a2b}\n"
            "- name: US-SEA-WS-03\n"
            "  type: trojan\n"
            "  server: 198.51.100.13\n"
            "  port: 443\n"
            "  password: test-trojan-password-03\n"
            "  network: ws\n"
            "  ws-opts:\n"
            "    path: /ws\n"
            "    headers:\n"
            "      Host: cdn.example.com\n"
            "- { name: \"US-Inline-04\", type: socks5, server: 198.51.100.14, port: 1080 }\n"
            "- name: 香港-HK-1x\n"
            "  type: trojan\n"
            "  server: 198.51.100.99\n"
            "  port: 443\n"
            "  password: test-hk-password\n"
            "proxy-groups:\n"
            "  - name: AUTO\n"
            "    type: select\n"
            "    proxies: [US-LA-ZeroIndent-01]\n"
        )
        pairs = s2.extract_inline_proxy_lines(complex_sub)
        names = [nm for nm, _ in pairs]
        self.assertEqual(names, ["US-LA-ZeroIndent-01", "US-SJ-Reality-02", "US-SEA-WS-03", "US-Inline-04", "香港-HK-1x"])

        with tempfile.TemporaryDirectory() as td_cv:
            prof_d = os.path.join(td_cv, "profiles")
            os.makedirs(prof_d, exist_ok=True)
            with open(os.path.join(td_cv, "profiles.yaml"), "w", encoding="utf-8") as wf:
                wf.write("current: u_friend\nitems:\n- uid: u_friend\n  type: remote\n  name: FriendSub\n  file: friend.yaml\n")
            with open(os.path.join(prof_d, "friend.yaml"), "w", encoding="utf-8") as wf:
                wf.write(complex_sub)
            orig_rt = "mixed-port: 7897\nsecret: test-sec\nexternal-controller: ''\n"
            with open(os.path.join(td_cv, "clash-verge.yaml"), "w", encoding="utf-8") as wf:
                wf.write(orig_rt)

            with mock.patch.object(s2, "PANEL_DIR", td_cv), \
                 mock.patch.object(s2, "resolve_cv_dir", return_value=td_cv), \
                 mock.patch.object(s2, "_has_local_velocore_available", return_value=False), \
                 mock.patch.object(s2, "mihomo_control_call", return_value=""), \
                 mock.patch("os.name", "posix"):
                s2.main()

            with open(os.path.join(td_cv, "clash-verge.yaml"), encoding="utf-8") as rf_gen:
                gen_rt = rf_gen.read()
            # Zero duplicate proxy definitions, zero cross-region HK backfill, and ATT-Residential strictly Fail-Closed ["REJECT"]!
            self.assertEqual(gen_rt.count("US-LA-ZeroIndent-01"), 3)  # 1 in proxies + 2 proxy-groups (US-Workhorse, US-Workhorse-Auto); ATT-Residential stays ["REJECT"]
            self.assertIn('name: ATT-Residential', gen_rt)
            att_block = gen_rt.split("name: ATT-Residential", 1)[1].split("name: Muse-US-Auto", 1)[0]
            self.assertIn('proxies: ["REJECT"]', att_block)
            px_section = gen_rt.split("proxies:\n", 1)[1].split("\nproxy-groups:\n", 1)[0]
            self.assertEqual(px_section.count("name: US-LA-ZeroIndent-01"), 1)
            self.assertNotIn("香港-HK-1x", gen_rt)
            self.assertNotIn("30808", gen_rt)
            self.assertIn("reality-opts: {public-key:", px_section)
            self.assertIn("Host: cdn.example.com", px_section)

            # Validate against real verge-mihomo.exe -t if present on this workstation!
            mihomo_bin = s2._discover_verge_mihomo_exe()
            real_cv = s2.resolve_cv_dir()
            if mihomo_bin and os.path.isdir(real_cv):
                test_yaml_p = os.path.join(td_cv, "mihomo_check.yaml")
                with open(test_yaml_p, "w", encoding="utf-8") as wf_t:
                    wf_t.write(gen_rt)
                r_t = subprocess.run([mihomo_bin, "-d", real_cv, "-t", "-f", test_yaml_p], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
                self.assertEqual(r_t.returncode, 0, f"verge-mihomo -t failed: {r_t.stdout}\n{r_t.stderr}")

        # HK-only single subscription MUST abort with non-zero SystemExit BEFORE touching existing Script.js or clash-verge.yaml!
        with tempfile.TemporaryDirectory() as td_hk:
            prof_hk = os.path.join(td_hk, "profiles")
            os.makedirs(prof_hk, exist_ok=True)
            with open(os.path.join(td_hk, "profiles.yaml"), "w", encoding="utf-8") as wf:
                wf.write("current: u_hk\nitems:\n- uid: u_hk\n  type: remote\n  name: HkOnly\n  file: hk.yaml\n")
            with open(os.path.join(prof_hk, "hk.yaml"), "w", encoding="utf-8") as wf:
                wf.write("proxies:\n  - name: 香港 01 1x\n    type: trojan\n    server: 198.51.100.88\n    port: 443\n")
            sentinel_js = "// SENTINEL_ORIGINAL_SCRIPT_JS"
            sentinel_rt = "# SENTINEL_ORIGINAL_CLASH_VERGE_YAML\nmixed-port: 7897\n"
            with open(os.path.join(prof_hk, "Script.js"), "w", encoding="utf-8") as wf_s1:
                wf_s1.write(sentinel_js)
            with open(os.path.join(td_hk, "clash-verge.yaml"), "w", encoding="utf-8") as wf_s2:
                wf_s2.write(sentinel_rt)
            with mock.patch.object(s2, "PANEL_DIR", td_hk), \
                 mock.patch.object(s2, "resolve_cv_dir", return_value=td_hk), \
                 mock.patch.object(s2, "_has_local_velocore_available", return_value=False), \
                 mock.patch.object(s2, "mihomo_control_call", return_value=""):
                with self.assertRaises(SystemExit) as ctx_hk:
                    s2.main()
                self.assertNotEqual(ctx_hk.exception.code, 0)
            with open(os.path.join(prof_hk, "Script.js"), encoding="utf-8") as rf_s1:
                self.assertEqual(rf_s1.read(), sentinel_js)
            with open(os.path.join(td_hk, "clash-verge.yaml"), encoding="utf-8") as rf_s2:
                self.assertEqual(rf_s2.read(), sentinel_rt)

    def test_round7_hard_backoff_120_300_600_and_tun_patch_http500_rejection(self):
        # 1) Exact 120s -> 300s -> 600s hard_respawn backoff & non-bypassed 120s soft cooldown
        self.mod._LAST_SOFT_REDIAL_TS = 0.0
        self.mod._LAST_HARD_RESPAWN_TS = 0.0
        self.mod._HARD_RESPAWN_STREAK = 0
        clock = [1000.0]
        hard_ts = []
        soft_ts = []
        with mock.patch("time.time", side_effect=lambda: clock[0]), \
             mock.patch.object(self.mod, "set_velocore_proxy", side_effect=lambda n: (soft_ts.append(clock[0]) or True)), \
             mock.patch.object(self.mod, "probe_velocore_single_node", return_value=99999), \
             mock.patch.object(self.mod, "ensure_velocore_headless", side_effect=lambda **kw: hard_ts.append(clock[0])):
            # t=1000: first hard_respawn allowed -> 1 soft + 1 hard
            self.mod.heal_velocore_same_node_quic("美国1083", allow_hard_respawn=True)
            # t=1024..1100 (<120s): BOTH soft cooldown AND hard backoff block redundant actions!
            for dt in (24, 48, 96, 119):
                clock[0] = 1000.0 + dt
                r_cd = self.mod.heal_velocore_same_node_quic("美国1083", allow_hard_respawn=True)
                self.assertEqual(r_cd["stage"], "hard_backoff_cooldown")
            self.assertEqual(soft_ts, [1000.0])
            self.assertEqual(hard_ts, [1000.0])
            # t=1120 (+120s): 2nd hard_respawn executes; next interval must be 300s (until t=1420)
            clock[0] = 1120.0
            self.mod.heal_velocore_same_node_quic("美国1083", allow_hard_respawn=True)
            self.assertEqual(hard_ts, [1000.0, 1120.0])
            clock[0] = 1419.0
            self.assertEqual(self.mod.heal_velocore_same_node_quic("美国1083", allow_hard_respawn=True)["stage"], "hard_backoff_cooldown")
            clock[0] = 1420.0
            self.mod.heal_velocore_same_node_quic("美国1083", allow_hard_respawn=True)
            self.assertEqual(hard_ts, [1000.0, 1120.0, 1420.0])
            # Next interval must be 600s (until t=2020)
            clock[0] = 2019.0
            self.assertEqual(self.mod.heal_velocore_same_node_quic("美国1083", allow_hard_respawn=True)["stage"], "hard_backoff_cooldown")
            clock[0] = 2020.0
            self.mod.heal_velocore_same_node_quic("美国1083", allow_hard_respawn=True)
            self.assertEqual(hard_ts, [1000.0, 1120.0, 1420.0, 2020.0])

        # 2) ensure_tun_healthy MUST return ok=False, healed=False if PATCH /configs returns HTTP 500 or readback stays disabled
        def _fake_pipe_500(method, path, payload=None):
            if method == "GET" and path == "/configs":
                return ({"mixed-port": 7897, "tun": {"enable": False, "stack": "gvisor"}}, 200)
            if method == "PATCH" and path == "/configs":
                return ({}, 500)
            return ({}, 200)

        with mock.patch.object(self.mod, "mihomo_pipe_request", side_effect=_fake_pipe_500), \
             mock.patch.object(self.mod, "_probe_http_code_curl", return_value="204"), \
             mock.patch("time.sleep"):
            tun_r = self.mod.ensure_tun_healthy(force=True)
            self.assertFalse(tun_r["ok"])
            self.assertFalse(tun_r["healed"])

    def test_round8_gpt6_edge_cases_hk01_static_js_replay_dedup_and_manual_velo_sandbox(self):
        import json
        import shutil
        import subprocess
        s2_path = os.path.join(REPO_ROOT, "pc-guard", "stage2_deploy_and_cutover.py")
        s2_spec = importlib.util.spec_from_file_location("stage2_deploy_and_cutover_r8", s2_path)
        s2 = importlib.util.module_from_spec(s2_spec)
        s2_spec.loader.exec_module(s2)

        # 1) HK01-Static / SG02-Static / JP03-Static MUST NOT bypass word-boundary or backfill into US-Workhorse
        for bad_nm in ("HK01-Static", "SG02-Static", "JP03-Static", "Static-ISP-01"):
            self.assertFalse(s2.is_qualified_us_resi_proxy_name(bad_nm), bad_nm)
            self.assertFalse(s2.is_qualified_1x_us_proxy_name(bad_nm), bad_nm)
        for good_nm in ("US-Static-01", "美国住宅-Static", "AT&T-Residential-01", "resip-clean-01"):
            self.assertTrue(s2.is_qualified_us_resi_proxy_name(good_nm), good_nm)

        with tempfile.TemporaryDirectory() as td_hks:
            prof_hks = os.path.join(td_hks, "profiles")
            os.makedirs(prof_hks, exist_ok=True)
            with open(os.path.join(td_hks, "profiles.yaml"), "w", encoding="utf-8") as wf:
                wf.write("current: u_hks\nitems:\n- uid: u_hks\n  type: remote\n  name: HkStatic\n  file: hks.yaml\n")
            with open(os.path.join(prof_hks, "hks.yaml"), "w", encoding="utf-8") as wf:
                wf.write(
                    "proxies:\n"
                    "  - { name: HK01-Static, type: trojan, server: 198.51.100.61, port: 443, password: p1 }\n"
                    "  - { name: SG02-Static, type: trojan, server: 198.51.100.62, port: 443, password: p2 }\n"
                    "  - { name: JP03-Static, type: trojan, server: 198.51.100.63, port: 443, password: p3 }\n"
                )
            sent_js = "// SENTINEL_R8_JS"
            sent_rt = "# SENTINEL_R8_RT\nmixed-port: 7897\n"
            with open(os.path.join(prof_hks, "Script.js"), "w", encoding="utf-8") as wf:
                wf.write(sent_js)
            with open(os.path.join(td_hks, "clash-verge.yaml"), "w", encoding="utf-8") as wf:
                wf.write(sent_rt)
            with mock.patch.object(s2, "PANEL_DIR", td_hks), \
                 mock.patch.object(s2, "resolve_cv_dir", return_value=td_hks), \
                 mock.patch.object(s2, "_has_local_velocore_available", return_value=False), \
                 mock.patch.object(s2, "mihomo_control_call", return_value=""):
                with self.assertRaises(SystemExit) as ctx_hks:
                    s2.main()
                self.assertEqual(ctx_hks.exception.code, 2)
            with open(os.path.join(prof_hks, "Script.js"), encoding="utf-8") as rf_j:
                self.assertEqual(rf_j.read(), sent_js)
            with open(os.path.join(td_hks, "clash-verge.yaml"), encoding="utf-8") as rf_y:
                self.assertEqual(rf_y.read(), sent_rt)

        # 2) Duplicate-named raw single subscription replayed through generated Script.js MUST deduplicate origProxies (0 duplicate names)
        dup_sub = (
            "proxies:\n"
            "- name: US-LA-ZeroIndent-01\n"
            "  type: trojan\n"
            "  server: 198.51.100.11\n"
            "  port: 443\n"
            "  password: test-trojan-password-01\n"
            "- name: US-LA-ZeroIndent-01\n"
            "  type: socks5\n"
            "  server: 198.51.100.55\n"
            "  port: 8888\n"
            "- { name: HK01-Static, type: socks5, server: 198.51.100.66, port: 1080 }\n"
        )
        with tempfile.TemporaryDirectory() as td_dup:
            prof_dup = os.path.join(td_dup, "profiles")
            os.makedirs(prof_dup, exist_ok=True)
            with open(os.path.join(td_dup, "profiles.yaml"), "w", encoding="utf-8") as wf:
                wf.write("current: u_dup\nitems:\n- uid: u_dup\n  type: remote\n  name: DupSub\n  file: dup.yaml\n")
            with open(os.path.join(prof_dup, "dup.yaml"), "w", encoding="utf-8") as wf:
                wf.write(dup_sub)
            with open(os.path.join(td_dup, "clash-verge.yaml"), "w", encoding="utf-8") as wf:
                wf.write("mixed-port: 7897\nsecret: s\nexternal-controller: ''\n")
            with mock.patch.object(s2, "PANEL_DIR", td_dup), \
                 mock.patch.object(s2, "resolve_cv_dir", return_value=td_dup), \
                 mock.patch.object(s2, "_has_local_velocore_available", return_value=False), \
                 mock.patch.object(s2, "mihomo_control_call", return_value=""), \
                 mock.patch("os.name", "posix"):
                s2.main()
            node_bin = shutil.which("node")
            if node_bin:
                js_p = os.path.join(prof_dup, "Script.js")
                runner = (
                    "const fs=require('fs'); eval(fs.readFileSync(process.argv[1],'utf8'));"
                    "const out=main({proxies:[{name:'US-LA-ZeroIndent-01',type:'trojan',server:'198.51.100.11',port:443,password:'p'},"
                    "{name:'US-LA-ZeroIndent-01',type:'socks5',server:'198.51.100.55',port:8888},"
                    "{name:'HK01-Static',type:'socks5',server:'198.51.100.66',port:1080}]},'friend');"
                    "console.log(JSON.stringify({names:out.proxies.map(p=>p.name),att:out['proxy-groups'].find(g=>g.name==='ATT-Residential').proxies}));"
                )
                r_n = subprocess.run([node_bin, "-e", runner, js_p], capture_output=True, text=True, encoding="utf-8", timeout=8)
                self.assertEqual(r_n.returncode, 0, r_n.stderr)
                j_out = json.loads(r_n.stdout.strip())
                self.assertEqual(j_out["names"].count("US-LA-ZeroIndent-01"), 1)
                self.assertNotIn("HK01-Static", j_out["att"])

        # 3) Strict ASN checks (reject AS54113 Fastly & RFC6996 private AS64512) + Zero-TOCTOU manual velo:: switch
        self.assertFalse(self.mod.is_clean_us_ai_exit("203.0.113.38", "US", "AS54113 Fastly, Inc.", reject_datacenter=True))
        self.assertFalse(self.mod.is_clean_us_ai_exit("203.0.113.38", "US", "AS64512 Private ASN", reject_datacenter=True))
        live_velo_calls = []
        sw_cfg = {"bad_geo_nodes": [], "node_ipinfo_cache": {}}
        fake_info = {"daily_group": "US-Workhorse", "nodes": [{"id": "velo::美国测试", "name": "美国测试", "via": "loopback-velocore", "proto": "MASQUE"}]}
        with mock.patch.object(self.mod, "list_daily_nodes", return_value=fake_info), \
             mock.patch.object(self.mod, "load_local_cfg", return_value=sw_cfg), \
             mock.patch.object(self.mod, "save_local_cfg"), \
             mock.patch.object(self.mod, "load_homelab_cfg", return_value={"preferred_us_region": "California"}), \
             mock.patch.object(self.mod, "get_expected_resi_ips", return_value=set()), \
             mock.patch.object(self.mod, "set_velocore_proxy", side_effect=lambda n, api_port=30813: (live_velo_calls.append((n, api_port)) or True)), \
             mock.patch.object(self.mod, "probe_daily_real_exit", return_value=("203.0.113.99", "US", "LAX|California|AS16509 Amazon.com, Inc.")), \
             mock.patch("os.path.isdir", return_value=True):
            sw_res = self.mod._switch_daily_node_locked("velo::美国测试")
            self.assertFalse(sw_res["ok"])
            self.assertEqual(live_velo_calls, [])
            self.assertIn("美国测试", sw_cfg["bad_geo_nodes"])


if __name__ == "__main__":
    unittest.main()
