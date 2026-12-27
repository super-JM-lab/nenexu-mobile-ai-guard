import importlib.util
import os
import tempfile
import unittest
import unittest.mock
import urllib.error
import urllib.request

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GW_PATH = os.path.join(REPO_ROOT, "nas-dual-gateway", "dual_cabin_gateway.py")


def load_gw_module():
    spec = importlib.util.spec_from_file_location("dual_cabin_gateway", GW_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestDualCabinGateway(unittest.TestCase):
    def setUp(self):
        self.mod = load_gw_module()

    def test_zero_private_tailnet_ips_in_source(self):
        import re
        with open(GW_PATH, encoding="utf-8") as f:
            src = f.read()
        non_doc_ts = re.findall(r"\b100\.(?!64\.)\d{1,3}\.\d{1,3}\.\d{1,3}\b", src)
        self.assertEqual(non_doc_ts, [])

    def test_strict_cabin_whitelist_and_subscription_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            self.mod.BASE_DIR = td
            gcfg = {
                "node_name": "HK-TrueNAS",
                "bind_ips": ["127.0.0.1"],
                "admin_ips": ["100.64.1.1"],
                "cabins": {
                    "jm": {
                        "title": "Owner Cabin",
                        "owner_label": "Owner",
                        "web_port": 18988,
                        "relay_port": 18989,
                        "mihomo_port": 31808,
                        "controller_port": 31813,
                        "initial_sub_url": "https://example.com/sub/owner-secret",
                        "allowed_devices": {"100.64.1.1": "Workstation-Primary", "100.64.1.2": "Mobile-Primary"},
                    },
                    "friend": {
                        "title": "Friend Cabin",
                        "owner_label": "Partner",
                        "web_port": 28988,
                        "relay_port": 28989,
                        "mihomo_port": 32808,
                        "controller_port": 32813,
                        "initial_sub_url": "",
                        "allowed_devices": {"100.64.2.1": "Partner-PC"},
                    },
                },
            }
            c_jm = self.mod.IsolatedCabinRuntime(gcfg, "jm")
            c_fr = self.mod.IsolatedCabinRuntime(gcfg, "friend")

            # Strict cross-cabin proxy relay denial: Partner cannot consume JM's subscription
            self.assertTrue(c_jm.is_ip_allowed("100.64.1.2", allow_admin=False))
            self.assertFalse(c_jm.is_ip_allowed("100.64.2.1", allow_admin=False))
            self.assertFalse(c_jm.is_ip_allowed("100.64.2.1", allow_admin=True))

            # Zero-Trust admin separation: JM admin_ip CAN read friend /api/health, MUST NOT read/write friend / or /save
            self.assertTrue(c_fr.is_ip_allowed("100.64.1.1", allow_admin=False, health_only=True))
            self.assertFalse(c_fr.is_ip_allowed("100.64.1.1", allow_admin=True, health_only=False))
            self.assertFalse(c_fr.is_ip_allowed("127.0.0.1", allow_admin=True, health_only=False))
            self.assertTrue(c_fr.is_ip_allowed("100.64.2.1", allow_admin=True, health_only=False))

            # Partner cabin starts with empty sub_url (0 burn on JM subscription)
            self.assertEqual(c_fr.get_state()["sub_url"], "")
            self.assertEqual(c_fr.query_active_node()["status"], "waiting_sub")

            # Valid Mihomo YAML generated only when cabin has its own sub_url, and NO Overseas-Emergency non-US drift
            y_jm = self.mod.build_mihomo_cabin_yaml(c_jm.get_state()["sub_url"], 31808, 31813)
            self.assertIn("https://example.com/sub/owner-secret", y_jm)
            self.assertNotIn("Overseas-Emergency", y_jm)
            self.assertNotIn("cabin_all_fallback", y_jm)
            self.assertIn("1060sk", y_jm)
            self.assertIn("1061sk", y_jm)
            self.assertIn('"REJECT"', y_jm)
            self.assertTrue(self.mod.BAD_PROXY_ASN_RE.search("AS174 Cogent Communications, LLC"))
            self.assertEqual(self.mod.build_mihomo_cabin_yaml("", 32808, 32813), "")

            # Fail-Closed Exit Admission Control: poisoned/hk_redirect/waiting_sub MUST NOT be admitted to forward traffic
            with unittest.mock.patch.object(c_jm, "_peek_mihomo_selected_node", return_value=None):
                c_jm._exit_quality_cache = {"quality": "blocked_hk_redirect", "checked_at": 9999999999.0, "active_node": ""}
                self.assertFalse(c_jm.is_relay_admitted())
                c_jm._exit_quality_cache = {"quality": "clean_us", "checked_at": 9999999999.0, "active_node": ""}
                self.assertTrue(c_jm.is_relay_admitted())
                # If Mihomo previously reported an active_node and controller suddenly returns None, DO NOT reuse stale 25s cache!
                c_jm._exit_quality_cache = {"quality": "clean_us", "checked_at": 9999999999.0, "active_node": "US-Node-1"}
                self.assertFalse(c_jm.is_relay_admitted())

    def test_https_only_anti_ssrf_subscription_validation(self):
        self.assertFalse(self.mod.validate_sub_url("http://example.com/sub"))
        self.assertFalse(self.mod.validate_sub_url("https://127.0.0.1:8080/sub"))
        self.assertFalse(self.mod.validate_sub_url("https://192.168.1.1/sub"))
        self.assertFalse(self.mod.validate_sub_url("https://10.0.0.1/sub"))
        self.assertFalse(self.mod.validate_sub_url("https://100.64.0.10:18988/sub"))
        self.assertFalse(self.mod.validate_sub_url("https://localhost/sub"))
        self.assertFalse(self.mod.validate_sub_url("https://nas.local/sub"))
        self.assertFalse(self.mod.validate_sub_url("https://box.ts.net/sub"))
        self.assertTrue(self.mod.validate_sub_url("https://sub.provider-example.com/api/v1/client/subscribe?token=abc"))
        h = self.mod._SafeHTTPSRedirectHandler()
        req = urllib.request.Request("https://8.8.8.8/sub")
        with self.assertRaises(urllib.error.URLError):
            h.redirect_request(req, None, 302, "Found", {}, "http://8.8.8.8/sub")
        with self.assertRaises(urllib.error.URLError):
            h.redirect_request(req, None, 302, "Found", {}, "https://127.0.0.1:8080/internal")
        with self.assertRaises(urllib.error.URLError):
            h.redirect_request(req, None, 302, "Found", {}, "https://100.64.0.10:18988/admin")
        redir_ok = h.redirect_request(req, None, 302, "Found", {}, "https://8.8.4.4/sub-clean")
        self.assertEqual(redir_ok.full_url, "https://8.8.4.4/sub-clean")
        # Enforce strict <=3 redirect hops cap (4th hop MUST fail closed)
        h_cap = self.mod._SafeHTTPSRedirectHandler(max_hops=3)
        for hop_i in range(3):
            h_cap.redirect_request(req, None, 302, "Found", {}, f"https://8.8.4.4/hop-{hop_i}")
        with self.assertRaises(urllib.error.URLError):
            h_cap.redirect_request(req, None, 302, "Found", {}, "https://8.8.4.4/hop-4-excessive")

    def test_affirmative_clean_us_and_fail_closed_ssrf_errors(self):
        with tempfile.TemporaryDirectory() as td:
            self.mod.BASE_DIR = td
            gcfg = {
                "node_name": "HK-TrueNAS",
                "bind_ips": ["127.0.0.1"],
                "admin_ips": ["100.64.1.1"],
                "cabins": {
                    "jm": {
                        "title": "JM Cabin",
                        "owner_label": "JM",
                        "web_port": 18988,
                        "relay_port": 18989,
                        "mihomo_port": 31808,
                        "controller_port": 31813,
                        "initial_sub_url": "https://8.8.8.8/sub/owner",
                        "allowed_devices": {"100.64.1.1": "Workstation-Primary"},
                    }
                },
            }
            c_jm = self.mod.IsolatedCabinRuntime(gcfg, "jm")
            # Network failure during SSRF preflight MUST fail closed (never return True/"dns_verified")
            with unittest.mock.patch("urllib.request.OpenerDirector.open", side_effect=urllib.error.URLError("TLS handshake timeout")):
                ok_r, msg_r = c_jm.verify_remote_sub_redirects_safe("https://8.8.8.8/sub/unreachable")
                self.assertFalse(ok_r)
                self.assertNotEqual(msg_r, "dns_verified")

            # Missing ASN/Org (e.g., trace-only fallback) MUST block as blocked_unverified_asn, NEVER clean_us
            class _FakeTraceResp:
                def read(self):
                    return b"ip=203.0.113.38\nloc=US\n"
            class _FakeOpener:
                def open(self, req, timeout=5.0):
                    if "ipwho" in req.full_url or "ipinfo" in req.full_url:
                        raise urllib.error.URLError("rate limited")
                    return _FakeTraceResp()
            class _FakeCurlOk:
                returncode = 0
                stdout = "HTTP/1.1 200 Connection established\r\n\r\nHTTP/2 200 \r\n"
            with unittest.mock.patch.object(c_jm, "_peek_mihomo_selected_node", return_value="US-Node-A"), \
                 unittest.mock.patch("urllib.request.build_opener", return_value=_FakeOpener()), \
                 unittest.mock.patch("subprocess.run", return_value=_FakeCurlOk()):
                eq_no_asn = c_jm.audit_exit_quality(force=True)
                self.assertEqual(eq_no_asn["quality"], "blocked_unverified_asn")
                self.assertFalse(eq_no_asn["admitted"])

            # Node rotation in Mihomo MUST invalidate cached clean_us immediately
            c_jm._exit_quality_cache = {"quality": "clean_us", "admitted": True, "checked_at": 9999999999.0, "active_node": "US-Node-A"}
            with unittest.mock.patch.object(c_jm, "_peek_mihomo_selected_node", return_value="REJECT"):
                self.assertFalse(c_jm.is_relay_admitted())

    def test_bounded_ledger_eviction(self):
        with tempfile.TemporaryDirectory() as td:
            lp = os.path.join(td, "ledger.json")
            led = self.mod.BoundedCabinLedger(lp)
            for i in range(80):
                led.record_bytes(f"100.64.9.{i}", 1024)
            snap = led.snapshot({})
            self.assertLessEqual(len(snap["rows"]), self.mod.MAX_DEVICES_PER_DAY + 1)
            self.assertEqual(snap["today_sum"], 80 * 1024)

    def test_universal_client_yaml_roaming_and_cloud_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            self.mod.BASE_DIR = td
            gcfg = {
                "node_name": "GZ-TrueNAS",
                "bind_ips": ["127.0.0.1"],
                "admin_ips": ["100.64.1.1"],
                "cabins": {
                    "friend": {
                        "title": "Friend Cabin",
                        "owner_label": "Partner",
                        "web_port": 28988,
                        "relay_port": 28989,
                        "mihomo_port": 32808,
                        "controller_port": 32813,
                        "primary_gateway": "100.64.0.10:28989",
                        "secondary_gateway": "100.64.0.20:28989",
                        "initial_sub_url": "",
                        "allowed_devices": {"100.64.2.1": "Partner-PC"},
                    }
                },
            }
            c_fr = self.mod.IsolatedCabinRuntime(gcfg, "friend")
            yaml_empty = c_fr.build_universal_client_yaml()
            self.assertIn("type: fallback", yaml_empty)
            self.assertIn("max-failed-times: 3", yaml_empty)
            self.assertIn("listen: 127.0.0.1:1053", yaml_empty)
            self.assertIn("DOMAIN-SUFFIX,clients6.google.com,🤖 双地常驻AI智能漫游", yaml_empty)
            self.assertIn("PROCESS-NAME,com.google.android.googlequicksearchbox,🤖 双地常驻AI智能漫游", yaml_empty)
            self.assertIn("mtu: 1280", yaml_empty)
            self.assertIn("DOMAIN-SUFFIX,on.aws,🤖 双地常驻AI智能漫游", yaml_empty)
            self.assertIn("DOMAIN-SUFFIX,shortwave.meta.ai,🤖 双地常驻AI智能漫游", yaml_empty)
            self.assertIn("DOMAIN,wifi.hihonor.com,DIRECT", yaml_empty)
            self.assertNotIn("my_cloud_us", yaml_empty)

            import socket
            s1, s2 = socket.socketpair()
            try:
                self.mod._configure_fast_tcp_keepalive(s1, idle_sec=15, interval_sec=5, count=4)
                self.assertTrue(bool(s1.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)))
            finally:
                s1.close()
                s2.close()

            with unittest.mock.patch.object(c_fr, "verify_remote_sub_redirects_safe", return_value=(True, "ok")):
                ok, _ = c_fr.update_subscription("【某机场】您的专属订阅：https://1.1.1.1/sub/partner-own 请勿外泄", propagate_peer=False)
            self.assertTrue(ok)
            self.assertEqual(c_fr.get_state()["sub_url"], "https://1.1.1.1/sub/partner-own")
            yaml_sub = c_fr.build_universal_client_yaml()
            self.assertIn("my_cloud_us:", yaml_sub)
            self.assertIn("https://1.1.1.1/sub/partner-own", yaml_sub)
            self.assertIn("☁️ 个人订阅云端直连兜底 (免组网漫游)", yaml_sub)
            # Anti-WebRTC leak, remote AI DoH nameserver-policy & domestic Chinese AI DIRECT shield
            self.assertIn("DOMAIN-KEYWORD,stun,REJECT", yaml_sub)
            self.assertIn("DOMAIN-SUFFIX,deepseek.com,DIRECT", yaml_sub)
            self.assertIn("https://1.1.1.1/dns-query#🤖 双地常驻AI智能漫游", yaml_sub)
            cabin_m_yaml = self.mod.build_mihomo_cabin_yaml("https://1.1.1.1/sub/partner-own", 32808, 32813)
            self.assertIn('name: "US-AI-Auto"\n    type: fallback', cabin_m_yaml)


if __name__ == "__main__":
    unittest.main()
