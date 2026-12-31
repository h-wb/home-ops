"""The privacy alert watches exactly the OpenCode Go models that private keys allow.

Run with python3 -B -m unittest discover -s tests -p test_zero_retention.py.
"""
import json
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
LLM = ROOT / "kubernetes/apps/main/llm"
RULES = ROOT / "kubernetes/apps/main/observability/exporters/opencode-go-exporter/app/prometheusrule.yaml"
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
    def test_the_alert_watches_every_go_model_on_a_private_key(self):
        allowed = {m.split("/", 1)[1] for path in PRIVATE_KEYS for doc in docs(LLM / path)
                   if doc["kind"] == "LiteLLMVirtualKey" for m in doc["spec"]["models"]
                   if m.startswith(("opencode-go/", "paperless/"))}
        rules = {r["alert"]: r["expr"] for g in docs(RULES)[0]["spec"]["groups"] for r in g["rules"]}
        for alert in ("OpenCodeGoModelNotPrivate", "OpenCodeGoModelFlagsMissing"):
            matchers = re.findall(r'model=~"([^"]+)"', rules[alert])
            self.assertTrue(matchers, alert)
            for matcher in matchers:
                self.assertEqual(allowed, set(matcher.replace("[.]", ".").split("|")), alert)
        self.assertTrue(rules["OpenCodeGoModelFlagsMissing"].endswith(f"< {len(allowed)}"))


if __name__ == "__main__":
    unittest.main()
