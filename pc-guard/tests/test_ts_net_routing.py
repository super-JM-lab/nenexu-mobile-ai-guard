import json
import os
import re
import subprocess
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
STAGE2_PATH = os.path.join(REPO_ROOT, "pc-guard", "stage2_deploy_and_cutover.py")
STOPBLEED_PATH = os.path.join(REPO_ROOT, "config", "NENEXU-PC-ClashVerge-StopBleed.js")

PUBLIC_DNS_SERVERS = ("119.29.29.29", "223.5.5.5", "8.8.8.8", "1.1.1.1", "doh.pub", "dns.alidns.com")


class TestTsNetRouting(unittest.TestCase):
    def test_stage2_ts_net_nameserver_policy_has_no_public_dns_race(self):
        with open(STAGE2_PATH, "r", encoding="utf-8") as f:
            src = f.read()
        m = re.search(r'"\+\.ts\.net"\s*:\s*\[([^\]]+)\]', src)
        self.assertIsNotNone(m, 'stage2_deploy_and_cutover.py must configure ns_policy["+.ts.net"]')
        policy_expr = m.group(1)
        self.assertIn("100.100.100.100", policy_expr, "+.ts.net must query Tailscale MagicDNS 100.100.100.100")
        for pub in PUBLIC_DNS_SERVERS:
            self.assertNotIn(
                pub,
                policy_expr,
                f"+.ts.net MUST NOT race public DNS ({pub}) against MagicDNS (causes Funnel public IP TLS reset)",
            )

    def test_stage2_domain_suffix_ts_net_uses_ts_direct_target(self):
        with open(STAGE2_PATH, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn(
            '"DOMAIN-SUFFIX,ts.net,DIRECT"',
            src,
            "DOMAIN-SUFFIX,ts.net must not hardcode DIRECT (breaks Tailscale NIC routing & shadows TS-Direct rules)",
        )
        self.assertIn(
            'f"DOMAIN-SUFFIX,ts.net,{ts_direct_target}"',
            src,
            "DOMAIN-SUFFIX,ts.net must route via {ts_direct_target} (TS-Direct when Tailscale homelab is active)",
        )

    def test_stopbleed_js_ts_net_policy_has_no_public_dns_race(self):
        js_harness = (
            "const fs=require('fs'), vm=require('vm');"
            f"const code=fs.readFileSync({json.dumps(STOPBLEED_PATH)}, 'utf8');"
            "const ctx={}; vm.createContext(ctx); vm.runInContext(code, ctx);"
            "const out=ctx.main({proxies:[{name:'US-Node-1',type:'ss',server:'1.2.3.4',port:443}],dns:{},rules:[]});"
            "console.log(JSON.stringify({ns:out.dns['nameserver-policy']['+.ts.net'], rules:out.rules.filter(r=>r.includes('ts.net'))}));"
        )
        proc = subprocess.run(["node", "-e", js_harness], capture_output=True, text=True, check=True)
        data = json.loads(proc.stdout.strip())
        ns_list = data.get("ns") or []
        self.assertIn("100.100.100.100", ns_list)
        for entry in ns_list:
            for pub in PUBLIC_DNS_SERVERS:
                self.assertNotIn(
                    pub,
                    str(entry),
                    f"StopBleed +.ts.net policy must not race public DNS ({pub}); got {ns_list}",
                )

    def test_patrol_guard_self_heals_stale_boot_ts_net_direct_rule(self):
        import importlib.util
        import tempfile
        from unittest import mock

        patrol_path = os.path.join(REPO_ROOT, "pc-guard", "Patrol-QuotaGuard.py")
        spec = importlib.util.spec_from_file_location("patrol_guard_test", patrol_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as td:
            yaml_body = 'rules:\n  - "DOMAIN-SUFFIX,ts.net,TS-Direct"\n'
            with open(os.path.join(td, "clash-verge.yaml"), "w", encoding="utf-8") as f:
                f.write(yaml_body)
            calls = []

            def fake_pipe(method="GET", path="/connections", body_obj=None):
                calls.append((method, path, body_obj))
                if method == "GET" and path == "/rules":
                    return ({"rules": [{"type": "DomainSuffix", "payload": "ts.net", "proxy": "DIRECT"}]}, 200)
                if method == "PUT" and path == "/configs?force=true":
                    return (None, 204)
                return (None, 404)

            with mock.patch.object(mod, "mihomo_pipe_request", side_effect=fake_pipe), mock.patch.object(
                mod, "get_clash_verge_dir", return_value=td
            ):
                res = mod.ensure_ts_net_direct_healthy(force=True, state={})
            self.assertTrue(res["ok"])
            self.assertTrue(res["healed"])
            self.assertEqual(res["reload_code"], 204)
            self.assertEqual(calls[1][0], "PUT")
            self.assertEqual(calls[1][1], "/configs?force=true")
            self.assertEqual(calls[1][2], {"payload": yaml_body})


if __name__ == "__main__":
    unittest.main()
