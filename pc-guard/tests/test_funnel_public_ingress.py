import os
import re
import sys
import unittest

PC_GUARD_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PC_GUARD_DIR not in sys.path:
    sys.path.insert(0, PC_GUARD_DIR)

import verify_funnel_public_ingress as guard


SAMPLE_DERP_MAP = {
    "Regions": {
        "20": {"RegionID": 20, "RegionCode": "hkg", "RegionName": "Hong Kong"},
        "900": {"RegionID": 900, "RegionCode": "custom-private", "RegionName": "Private DERP"},
    }
}


class TestFunnelPublicIngressGuard(unittest.TestCase):
    def test_custom_derp_region_900_breaks_funnel_node(self):
        status = {
            "Self": {
                "HostName": "node-a",
                "Relay": "custom-private",
                "Capabilities": ["funnel"],
            },
            "Peer": {
                "p1": {"HostName": "funnel-ingress-node", "Relay": "sfo"},
            },
        }
        ok, msg = guard.evaluate_funnel_home_derp(status, SAMPLE_DERP_MAP)
        self.assertFalse(ok)
        self.assertIn("CUSTOM_DERP_BREAKS_FUNNEL", msg)
        self.assertIn("900", msg)

    def test_official_derp_region_20_passes_funnel_node(self):
        status = {
            "Self": {
                "HostName": "node-a",
                "Relay": "hkg",
                "Capabilities": ["funnel"],
            },
            "Peer": {
                "p1": {"HostName": "funnel-ingress-node", "Relay": "sfo"},
            },
        }
        ok, msg = guard.evaluate_funnel_home_derp(status, SAMPLE_DERP_MAP)
        self.assertTrue(ok, msg)
        self.assertIn("RegionID=20", msg)

    def test_non_funnel_node_on_custom_derp_is_skipped(self):
        status = {
            "Self": {
                "HostName": "internal-host",
                "Relay": "custom-private",
                "Capabilities": [],
            },
            "Peer": {},
        }
        ok, msg = guard.evaluate_funnel_home_derp(status, SAMPLE_DERP_MAP)
        self.assertTrue(ok, msg)
        self.assertTrue(msg.startswith("SKIP:"))

    def test_parse_public_a_records_filters_out_tailscale_cgnat_and_private_ips(self):
        doh = {
            "Answer": [
                {"type": 1, "data": "100.88.44.40"},
                {"type": 1, "data": "192.168.1.25"},
                {"type": 1, "data": "127.0.0.1"},
                {"type": 1, "data": "208.111.34.11"},
                {"type": 1, "data": "208.111.35.209"},
                {"type": 28, "data": "2606:4700::1"},
            ]
        }
        self.assertEqual(guard.parse_public_a_records(doh), ["208.111.34.11", "208.111.35.209"])

    def test_parse_target_spec_valid_and_invalid(self):
        self.assertEqual(
            guard.parse_target_spec("demo.example.ts.net|/workstation/mcp|200,401"),
            ("demo.example.ts.net", "/workstation/mcp", (200, 401)),
        )
        with self.assertRaises(ValueError):
            guard.parse_target_spec("missing-parts|/mcp")

    def test_endpoint_probe_strict_vs_quorum(self):
        mixed = [(True, "ip1 ok"), (False, "ip2 timeout")]
        ok_strict, lines_strict = guard.evaluate_endpoint_probe_results(mixed, require_all_ips=True)
        self.assertFalse(ok_strict)
        self.assertTrue(lines_strict[1].startswith("[FAIL]"))

        ok_quorum, lines_quorum = guard.evaluate_endpoint_probe_results(mixed, require_all_ips=False)
        self.assertTrue(ok_quorum)
        self.assertTrue(lines_quorum[1].startswith("[WARN]"))

    def test_verify_script_contains_no_hardcoded_private_tailnet_fqdn(self):
        script_path = os.path.join(PC_GUARD_DIR, "verify_funnel_public_ingress.py")
        with open(script_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIsNone(
            re.search(r"tail[0-9a-f]{4,}\.ts\.net", src, re.IGNORECASE),
            "Tracked guard script must not hardcode private tailnet FQDNs (use --config local_*.json)",
        )


if __name__ == "__main__":
    unittest.main()
