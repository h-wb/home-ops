"""Actual Budget lets any visitor set a password and own the server when Kanidm is
unreachable on its first start. The startup probe keeps it off the route until then.

Run with python3 -B -m unittest discover -s tests -p test_actual_startup_probe.py.
"""
import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "kubernetes/apps/main/default/actual/app/helmrelease.yaml"


class StartupProbe(unittest.TestCase):
    def setUp(self):
        doc = json.loads(subprocess.run(["yq", "-o=json", ".", str(RELEASE)],
                                        capture_output=True, text=True, timeout=60, check=True).stdout)
        self.app = doc["spec"]["values"]["controllers"]["actual"]["containers"]["app"]

    def test_it_fails_until_the_login_is_configured(self):
        probe = self.app["probes"]["startup"]
        self.assertTrue(probe["enabled"] and probe["custom"])
        node, flag, script = probe["spec"]["exec"]["command"]
        self.assertEqual(("node", "-e"), (node, flag))
        self.assertIn('process.env.ACTUAL_PORT + "/account/needs-bootstrap"', script)
        self.assertIn("process.exit(j.data.bootstrapped ? 0 : 1)", script)
        self.assertIn(".catch(() => process.exit(1))", script)
        # Flux substitutes ${...} here, so a JavaScript template literal breaks the build.
        self.assertNotIn("${", script)

    def test_readiness_is_on_and_kanidm_is_the_only_login(self):
        self.assertTrue(self.app["probes"]["readiness"]["enabled"])
        self.assertEqual("openid", self.app["env"]["ACTUAL_ALLOWED_LOGIN_METHODS"])
        self.assertEqual("true", self.app["env"]["ACTUAL_OPENID_ENFORCE"])


if __name__ == "__main__":
    unittest.main()
