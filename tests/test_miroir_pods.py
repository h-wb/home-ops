"""Every Miroir pod runs as 1000: the server, the Prefect worker and the flow-run Jobs.

Run with python3 -B -m unittest discover -s tests -p test_miroir_pods.py.
"""
import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / "kubernetes/apps/main/automation"
POD = {"runAsNonRoot": True, "runAsUser": 1000, "runAsGroup": 1000, "seccompProfile": {"type": "RuntimeDefault"}}
CONTAINER = {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}}


def values(path):
    docs = json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]", str(path)],
                                     capture_output=True, text=True, timeout=60, check=True).stdout)
    return next(d for d in docs if d and d["kind"] == "HelmRelease")["spec"]["values"]


class MiroirPods(unittest.TestCase):
    def test_the_server_runs_as_1000(self):
        release = values(APPS / "miroir/app/helmrelease.yaml")
        self.assertEqual(POD, release["defaultPodOptions"]["securityContext"])
        for container in release["controllers"]["server"]["containers"].values():
            self.assertEqual(CONTAINER, container["securityContext"])

    def test_the_worker_runs_as_1000(self):
        worker = values(APPS / "prefect/app/helmrelease.yaml")["controllers"]["miroir-worker"]
        self.assertEqual(POD, worker["pod"]["securityContext"])
        for container in [*worker["initContainers"].values(), *worker["containers"].values()]:
            self.assertEqual(CONTAINER, container["securityContext"])

    def test_the_flow_run_jobs_run_as_1000(self):
        configmap = subprocess.run(["yq", "-o=json", ".data", str(APPS / "prefect/app/miroir-job-template.yaml")],
                                   capture_output=True, text=True, timeout=60, check=True).stdout
        template = json.loads(json.loads(configmap)["miroir-job-template.json"])
        pod = template["job_configuration"]["job_manifest"]["spec"]["template"]["spec"]
        self.assertEqual(POD, pod["securityContext"])
        for container in pod["containers"]:
            self.assertEqual(CONTAINER, container["securityContext"])

    def test_the_server_and_worker_pin_the_same_image(self):
        server = values(APPS / "miroir/app/helmrelease.yaml")["controllers"]["server"]["containers"]["app"]["image"]
        worker = values(APPS / "prefect/app/helmrelease.yaml")["controllers"]["miroir-worker"]["containers"]["app"]
        self.assertEqual(server["tag"], worker["image"]["tag"])


if __name__ == "__main__":
    unittest.main()
