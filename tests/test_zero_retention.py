"""The privacy alerts watch exactly the OpenCode Go models that private keys allow, and the
DeepSeek agreement job fails on a passed or missing date.

Run with python3 -B -m unittest discover -s tests -p test_zero_retention.py.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
LLM = ROOT / "kubernetes/apps/main/llm"
EXPORTER = ROOT / "kubernetes/apps/main/observability/exporters/opencode-go-exporter/app"
PRIVATE_KEYS = (
    "hermes/app/virtualkey.yaml",
    "paseo/private/virtualkey.yaml",
    "litellm/app/virtualkeys/paperless.yaml",
    "litellm/app/virtualkeys/paperless-gpt.yaml",
)


def docs(path):
    return [d for d in json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]", str(path)],
                                                 capture_output=True, text=True, timeout=60, check=True).stdout) if d]


class ZeroRetention(unittest.TestCase):
    def test_the_alerts_watch_every_go_model_on_a_private_key(self):
        allowed = {m.split("/", 1)[1] for path in PRIVATE_KEYS for doc in docs(LLM / path)
                   if doc["kind"] == "LiteLLMVirtualKey" for m in doc["spec"]["models"]
                   if m.startswith(("opencode-go/", "paperless/"))}
        rules = {r["alert"]: r["expr"] for g in docs(EXPORTER / "prometheusrule.yaml")[0]["spec"]["groups"]
                 for r in g["rules"]}
        for alert in ("OpenCodeGoModelNotPrivate", "OpenCodeGoModelFlagsMissing"):
            matchers = re.findall(r'model=~"([^"]+)"', rules[alert])
            self.assertTrue(matchers, alert)
            for matcher in matchers:
                self.assertEqual(allowed, set(matcher.replace("[.]", ".").split("|")), alert)
        # Both flags of every model must be there.
        self.assertIn("(zero_retention|trains)", rules["OpenCodeGoModelFlagsMissing"])
        self.assertTrue(rules["OpenCodeGoModelFlagsMissing"].endswith(f"< {2 * len(allowed)}"))

    def test_the_agreement_job_fails_on_a_passed_or_missing_date(self):
        values = docs(EXPORTER / "deepseek-agreement.yaml")[0]["spec"]["values"]
        script = values["controllers"]["deepseek-agreement"]["containers"]["app"]["args"][0]
        # A function stands in for curl; the doubled dollar is Flux's escape.
        script = 'curl() { [ -n "$PAGE" ] && echo "$PAGE"; }\n' + script.replace("$${", "${")
        line = "- **DeepSeek:** ZDR agreement is renewed monthly. The current agreement is valid through {}."
        for page, passes in (
            (line.format("December 31, 2099"), True),
            (line.format("December 31, 2000"), False),
            ("- **DeepSeek:** ZDR agreement is renewed monthly.", False),
            ("", False),
        ):
            with self.subTest(page=page):
                run = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True, timeout=30,
                                     env={"PATH": os.environ["PATH"], "PAGE": page})
                self.assertEqual(passes, run.returncode == 0, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
