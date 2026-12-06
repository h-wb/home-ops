"""Every Miroir pod runs as 1000: the server, the Prefect worker and the flow-run Jobs.
The server and the flow-run Jobs reach the internet and named services only.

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
INTERNET = {"policy.home.arpa/egress": "internet"}
SERVER = {"app.kubernetes.io/name": "miroir", "app.kubernetes.io/controller": "server"}
FLOW_RUNS = {"prefect.io/work-pool-name": "miroir-k8s"}


def docs(path):
    return [d for d in json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]", str(path)],
                                                 capture_output=True, text=True, timeout=60, check=True).stdout) if d]


def job_pod(path):
    configmap = subprocess.run(["yq", "-o=json", ".data", str(path)], capture_output=True, text=True, timeout=60,
                               check=True).stdout
    template = json.loads(json.loads(configmap)["miroir-job-template.json"])
    return template["job_configuration"]["job_manifest"]["spec"]["template"]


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
        pod = job_pod(APPS / "prefect/app/miroir-job-template.yaml")["spec"]
        self.assertEqual(POD, pod["securityContext"])
        for container in pod["containers"]:
            self.assertEqual(CONTAINER, container["securityContext"])

    def test_the_server_and_worker_pin_the_same_image(self):
        server = values(APPS / "miroir/app/helmrelease.yaml")["controllers"]["server"]["containers"]["app"]["image"]
        worker = values(APPS / "prefect/app/helmrelease.yaml")["controllers"]["miroir-worker"]["containers"]["app"]
        self.assertEqual(server["tag"], worker["image"]["tag"])

    def test_the_server_and_the_flow_run_jobs_carry_the_internet_label(self):
        labels = values(APPS / "miroir/app/helmrelease.yaml")["defaultPodOptions"]["labels"]
        self.assertLessEqual(INTERNET.items(), labels.items())
        self.assertEqual(INTERNET, job_pod(APPS / "prefect/app/miroir-job-template.yaml")["metadata"]["labels"])

    def test_the_egress_selects_labels_prefect_does_not_overwrite(self):
        [policy] = docs(APPS / "miroir/app/networkpolicy-egress.yaml")
        self.assertEqual([SERVER, FLOW_RUNS], [spec["endpointSelector"]["matchLabels"] for spec in policy["specs"]])
        self.assertEqual(policy["specs"][0]["egress"], policy["specs"][1]["egress"])

    def test_the_egress_allows_name_their_targets(self):
        [policy] = docs(APPS / "miroir/app/networkpolicy-egress.yaml")
        targets = [(rule.get("toEndpoints") or rule.get("toCIDR"),
                    [p["port"] for r in rule.get("toPorts", []) for p in r["ports"]]) for rule in policy["specs"][0]["egress"]]
        self.assertEqual([
            ([{"matchLabels": {"cnpg.io/cluster": "postgres-miroir"}},
              {"matchLabels": {"cnpg.io/cluster": "postgres-metabase"}}], ["5432"]),
            ([{"matchLabels": {"app.kubernetes.io/name": "prefect", "app.kubernetes.io/controller": "server"}}], ["4200"]),
            (["${NFS_ADDR:=temp}/32"], ["3900"]),
            ([{"matchLabels": {"k8s:io.kubernetes.pod.namespace": "default", "app.kubernetes.io/name": "nextcloud"}}], []),
        ], targets)


if __name__ == "__main__":
    unittest.main()
