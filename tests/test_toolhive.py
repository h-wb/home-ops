"""ToolHive gateway scopes: who may reach mcp-general and mcp-private, in-cluster
and through Envoy.

Run with python3 -B -m unittest discover -s tests -p test_toolhive.py.
"""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = "kubernetes/apps/main/llm/toolhive/config"
ENVOY = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "network"}},
         "podSelector": {"matchLabels": {"app.kubernetes.io/managed-by": "envoy-gateway"}}}
PROMETHEUS = [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "observability"}},
               "podSelector": {"matchLabels": {"app.kubernetes.io/name": "prometheus"}}}]


def pods(**labels):
    return {"podSelector": {"matchLabels": labels}}


def yaml_of(path):
    return json.loads(subprocess.run(["yq", "-o=json", "-I=0", ".", str(path)], capture_output=True,
                                     text=True, timeout=60, check=True).stdout)


def yaml_text(text):
    return json.loads(subprocess.run(["yq", "-o=json", "-I=0", "."], input=text, capture_output=True,
                                     text=True, timeout=60, check=True).stdout)


class ToolHiveScopes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        built = subprocess.run(["kustomize", "build", CONFIG], cwd=ROOT, capture_output=True,
                               text=True, timeout=60, check=True).stdout
        cls.docs = json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]", "-"],
                                             input=built, capture_output=True, text=True,
                                             timeout=60, check=True).stdout)

    def resource(self, kind, name):
        return next(d for d in self.docs if d["kind"] == kind and d["metadata"]["name"] == name)

    def test_each_gateway_admits_only_its_scope(self):
        expected = {
            "mcp-private": [ENVOY, pods(**{"app.kubernetes.io/name": "paseo-private"})],
            # In-cluster only: no Envoy route, the assistant alone.
            "mcp-assistant": [pods(**{"app.kubernetes.io/name": "hermes-private", "assistant.scope": "private"})],
            "mcp-general": [ENVOY, pods(**{"app.kubernetes.io/name": "paseo"})],
        }
        for gateway, clients in expected.items():
            with self.subTest(gateway=gateway):
                spec = self.resource("NetworkPolicy", gateway)["spec"]
                self.assertEqual({"app.kubernetes.io/instance": gateway}, spec["podSelector"]["matchLabels"])
                self.assertEqual([
                    {"from": clients, "ports": [{"port": 4483, "protocol": "TCP"}]},
                    {"from": PROMETHEUS, "ports": [{"port": 9464, "protocol": "TCP"}]},
                ], spec["ingress"])

    def test_the_assistant_sees_real_tool_names(self):
        # "Writes ask" is decided per tool name; the optimizer would leave only find_tool/call_tool.
        config = self.resource("VirtualMCPServer", "mcp-assistant")["spec"]["config"]
        self.assertNotIn("optimizer", config)
        hermes = (ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml").read_text()
        self.assertIn("url: http://vmcp-mcp-assistant.llm.svc.cluster.local:4483/mcp\n", hermes)
        self.assertIn("    trust: untrusted\n", hermes)

    def test_tool_servers_answer_toolhive_only(self):
        # Otherwise any pod in the cluster reaches a tool server around the gateways.
        spec = self.resource("NetworkPolicy", "tool-servers")["spec"]
        self.assertEqual({"toolhive": "true"}, spec["podSelector"]["matchLabels"])
        self.assertEqual([{"key": "app.kubernetes.io/name", "operator": "NotIn", "values": ["virtualmcpserver"]}],
                         spec["podSelector"]["matchExpressions"])
        self.assertEqual([{"from": [pods(toolhive="true")]}], spec["ingress"])

    def test_general_gateway_never_lists_private_data(self):
        # Cloud models sit behind general; private's gateway serves everything.
        private = {"vault-ro", "vault-inbox", "vault-review", "dawarich", "dawarich-ops", "metabase",
                   "homeassistant", "ticktick", "opentodo"}
        aggregation = self.resource("VirtualMCPServer", "mcp-general")["spec"]["config"]["aggregation"]
        self.assertEqual("deny", aggregation["defaultToolVisibility"])
        # TEMPORARY (2026-12): Dawarich day fixes and the usage report (HOMEL-208);
        # remove each with its gateway entry.
        temporary = {"dawarich-ops", "metabase"}
        self.assertFalse({t["workload"] for t in aggregation["tools"]} & (private - temporary))
        # TickTick is listed under its entry's name, with a token from Bitwarden.
        server = ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/ticktick"
        entry = (server / "mcpserverentry.yaml").read_text()
        self.assertIn("\n  name: ticktick\n", entry)
        self.assertIn("\n  remoteUrl: https://mcp.ticktick.com\n", entry)
        self.assertIn('authorization: "Bearer {{ .TICKTICK_API_TOKEN }}"', (server / "externalsecret.yaml").read_text())
        self.assertIn("mcp-servers/ticktick\n", (ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml").read_text())

    def test_the_private_side_reads_the_board_and_cannot_write_it(self):
        # The build board is OpenTodo's Build workspace, reached as the build account.
        read_only = ["get_task", "list_tasks", "search_tasks", "list_projects", "list_workspaces"]
        for gateway in ("mcp-assistant", "mcp-private"):
            with self.subTest(gateway=gateway):
                config = self.resource("VirtualMCPServer", gateway)["spec"]["config"]
                # Hidden tools stay callable from composite tools, so there must be none.
                self.assertNotIn("compositeTools", config)
                self.assertNotIn("compositeToolRefs", self.resource("VirtualMCPServer", gateway)["spec"])
                build = [t for t in config["aggregation"]["tools"] if t["workload"] == "opentodo-build"]
                self.assertEqual([{"workload": "opentodo-build", "filter": read_only}], build)
        general = self.resource("VirtualMCPServer", "mcp-general")["spec"]["config"]["aggregation"]["tools"]
        self.assertIn({"workload": "opentodo-build"}, general)
        self.assertNotIn("backends", self.resource("VirtualMCPServer", "mcp-general")["spec"]["outgoingAuth"])

    def test_orbit_has_left_every_gateway(self):
        # Orbit held the board until 2026-12-09 (HOMEL-199); its app is gone, and it stays off the gateways.
        for gateway in ("mcp-assistant", "mcp-private", "mcp-general"):
            with self.subTest(gateway=gateway):
                spec = self.resource("VirtualMCPServer", gateway)["spec"]
                self.assertFalse([t for t in spec["config"]["aggregation"]["tools"] if t["workload"].startswith("orbit")])
                self.assertNotIn("orbit", spec["outgoingAuth"].get("backends", {}))
        self.assertFalse((ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/orbit").exists())
        self.assertNotIn("mcp-servers/orbit", (ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml").read_text())
        hermes = ROOT / "kubernetes/apps/main/llm/hermes/app"
        for path in [hermes / "SOUL.md", *sorted((hermes / "routines").glob("*/SKILL.md"))]:
            self.assertNotIn("orbit_", path.read_text(), path.name)

    def test_the_stand_in_task_boards_are_gone(self):
        stand_ins = {"homelab-tasks", "homelab-tasks-ro", "personal-tasks"}
        for gateway in ("mcp-assistant", "mcp-private", "mcp-general"):
            tools = self.resource("VirtualMCPServer", gateway)["spec"]["config"]["aggregation"]["tools"]
            self.assertFalse({t["workload"] for t in tools} & stand_ins, gateway)
        self.assertFalse((ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/tasks").exists())
        self.assertNotIn("mcp-servers/tasks", (ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml").read_text())
        hermes = ROOT / "kubernetes/apps/main/llm/hermes/app"
        for path in [hermes / "SOUL.md", *(hermes / "routines").glob("*/SKILL.md")]:
            self.assertNotIn("homelab_tasks", path.read_text(), path.name)
            self.assertNotIn("personal_tasks", path.read_text(), path.name)

    def test_the_assistant_works_in_opentodo(self):
        # TickTick's entry stays for a rollback week; nothing of the assistant calls it.
        hermes = ROOT / "kubernetes/apps/main/llm/hermes/app"
        for path in [hermes / "SOUL.md", hermes / "scripts/task-reminders.py",
                     *(hermes / "routines").glob("*/SKILL.md")]:
            self.assertNotIn("ticktick_", path.read_text(), path.name)
        allowed = [t for t in yaml_of(hermes / "config.yaml")["command_allowlist"] if "opentodo" in t or "ticktick" in t]
        writes = ["create_tasks", "update_tasks", "schedule_tasks", "move_tasks", "complete_tasks",
                  "reopen_tasks", "add_comment", "set_today_focus", "log_habit", "add_reminders", "run_routine",
                  "start_timer"]
        self.assertEqual([f"mcp:tools/opentodo_{w}" for w in writes], allowed)

    def test_dawarich_ops_entry_reuses_the_dawarich_header(self):
        # One user API key: the ops entry mounts the secret mcp-dawarich owns.
        entry = yaml_of(ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/dawarich-ops/mcpserverentry.yaml")["spec"]
        self.assertEqual("http://dawarich-ops.default.svc.cluster.local:3100/mcp", entry["remoteUrl"])
        self.assertEqual([{"headerName": "Authorization",
                           "valueSecretRef": {"name": "toolhive-dawarich", "key": "authorization"}}],
                         entry["headerForward"]["addHeadersFromSecret"])
        self.assertEqual({"name": "mcp-tools"}, entry["groupRef"])
        server = ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/dawarich-ops"
        self.assertFalse((server / "externalsecret.yaml").exists())
        ks = json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]",
                                        str(ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml")],
                                       capture_output=True, text=True, timeout=60, check=True).stdout)
        spec = next(d for d in ks if d["metadata"]["name"] == "mcp-dawarich-ops")["spec"]
        self.assertEqual("./kubernetes/apps/main/llm/toolhive/mcp-servers/dawarich-ops", spec["path"])
        self.assertIn({"name": "dawarich-ops", "namespace": "default"}, spec["dependsOn"])
        self.assertIn({"name": "mcp-dawarich", "namespace": "llm"}, spec["dependsOn"])

    def test_dawarich_ops_admits_only_the_gateways_and_the_prefect_worker(self):
        # It holds the user's API key and writes: nothing else may reach its port.
        built = subprocess.run(["kustomize", "build", "kubernetes/apps/main/default/dawarich/ops"], cwd=ROOT,
                               capture_output=True, text=True, timeout=60, check=True).stdout
        docs = json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]", "-"], input=built,
                                         capture_output=True, text=True, timeout=60, check=True).stdout)
        policy = next(d for d in docs if d["kind"] == "NetworkPolicy")["spec"]
        self.assertEqual({"app.kubernetes.io/name": "dawarich-ops", "app.kubernetes.io/instance": "dawarich-ops",
                          "app.kubernetes.io/controller": "dawarich-ops"}, policy["podSelector"]["matchLabels"])
        self.assertEqual(["Ingress"], policy["policyTypes"])
        gateways = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "llm"}},
                    "podSelector": {"matchExpressions": [{"key": "app.kubernetes.io/instance", "operator": "In",
                                                          "values": ["mcp-private", "mcp-assistant",
                                                                     "mcp-general"]}]}}
        worker = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "automation"}},
                  "podSelector": {"matchLabels": {"app.kubernetes.io/name": "prefect",
                                                  "app.kubernetes.io/controller": "worker"}}}
        self.assertEqual([{"from": [gateways, worker], "ports": [{"port": 3100, "protocol": "TCP"}]}],
                         policy["ingress"])
        # The policy selects the pod the HelmRelease makes, and the gateway's URL is its Service.
        release = next(d for d in docs if d["kind"] == "HelmRelease")
        self.assertEqual("dawarich-ops", release["metadata"]["name"])
        values = release["spec"]["values"]
        self.assertEqual(["dawarich-ops"], list(values["controllers"]))
        self.assertEqual({"controller": "dawarich-ops", "ports": {"http": {"port": 3100}}}, values["service"]["app"])
        self.assertNotIn("route", values)

    def test_envoy_takes_one_key_per_external_client_and_scope(self):
        # Bitwarden fields are <SCOPE>_<HOLDER>; the Envoy client is the holder.
        routes = {"mcp-private-api-key": ("mcp-private-api-keys", "PRIVATE_WORKSTATION"),
                  "mcp-general-api-key": ("mcp-general-api-keys", "GENERAL_WORKSTATION")}
        for policy, (secret, field) in routes.items():
            with self.subTest(policy=policy):
                refs = self.resource("SecurityPolicy", policy)["spec"]["apiKeyAuth"]["credentialRefs"]
                self.assertEqual([secret], [r["name"] for r in refs])
                spec = self.resource("ExternalSecret", secret)["spec"]
                self.assertEqual({"workstation": "{{ .%s }}" % field}, spec["target"]["template"]["data"])
                self.assertEqual([{"extract": {"key": "toolhive"}}], spec["dataFrom"])

    def test_gateways_that_search_tools_have_a_writable_tmp(self):
        for gateway in ("mcp-general", "mcp-private"):
            with self.subTest(gateway=gateway):
                spec = self.resource("VirtualMCPServer", gateway)["spec"]
                self.assertIn("optimizer", spec["config"])
                pod = spec["podTemplateSpec"]["spec"]
                vmcp = next(c for c in pod["containers"] if c["name"] == "vmcp")
                mount = next(m for m in vmcp["volumeMounts"] if m["mountPath"] == "/tmp")
                volume = next(v for v in pod["volumes"] if v["name"] == mount["name"])
                self.assertEqual({}, volume["emptyDir"])

    def test_gateways_share_sessions_and_expose_metrics_off_the_mcp_port(self):
        telemetry = self.resource("MCPTelemetryConfig", "prometheus")["spec"]["prometheus"]
        self.assertEqual({"enabled": True, "metricsOnTransportPort": False}, telemetry)
        prefixes = set()
        for gateway in ("mcp-private", "mcp-assistant", "mcp-general"):
            spec = self.resource("VirtualMCPServer", gateway)["spec"]
            self.assertEqual({"name": "prometheus"}, spec["telemetryConfigRef"])
            self.assertEqual({"name": "toolhive-config-redis", "key": "password"},
                             spec["sessionStorage"]["passwordRef"])
            prefixes.add(spec["sessionStorage"]["keyPrefix"])
        self.assertEqual(3, len(prefixes))
        redis = self.resource("ExternalSecret", "toolhive-config-redis")["spec"]
        self.assertEqual({"password": "{{ .REDIS_PASSWORD }}"}, redis["target"]["template"]["data"])
        self.assertEqual([{"extract": {"key": "toolhive"}}], redis["dataFrom"])
        # Nothing is generated in-cluster: every value is in Bitwarden.
        self.assertFalse([d for d in self.docs if d["kind"] == "Password"])
        endpoint = self.resource("PodMonitor", "toolhive-vmcp")["spec"]["podMetricsEndpoints"][0]
        self.assertEqual("$1:9464", endpoint["relabelings"][0]["replacement"])


class MeminiStaysOutOfToolHive(unittest.TestCase):
    def test_no_gateway_carries_memini(self):
        # Clients connect to their scope's memini directly (like jory's): the
        # gateways' optimizer would hide memory tools behind find_tool, and memini
        # would see ToolHive instead of the client.
        ks = (ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml").read_text()
        self.assertNotIn("mcp-servers/memini", ks)
        self.assertFalse((ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/memini").exists())
        keys = (ROOT / "kubernetes/apps/main/llm/memini-private/app/externalsecret.yaml").read_text()
        self.assertNotIn("PRIVATE_TOOLHIVE", keys)


class HermesIsPrivateOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        built = subprocess.run(["kustomize", "build", "kubernetes/apps/main/llm/hermes/app"], cwd=ROOT,
                               capture_output=True, text=True, timeout=60, check=True).stdout
        cls.docs = json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]", "-"],
                                             input=built, capture_output=True, text=True,
                                             timeout=60, check=True).stdout)

    def docs_config(self):
        config = next(d for d in self.docs if d["kind"] == "ConfigMap"
                      and d["metadata"]["name"] == "hermes-config-private")["data"]["config.yaml"]
        return json.loads(subprocess.run(["yq", "-o=json", "-I=0", ".", "-"], input=config, capture_output=True,
                                         text=True, timeout=60, check=True).stdout)

    def test_one_release_labelled_on_its_pods(self):
        # The NetworkPolicies select pods; a controller label never reaches them.
        releases = [d for d in self.docs if d["kind"] == "HelmRelease"]
        self.assertEqual(["hermes-private"], [r["metadata"]["name"] for r in releases])
        main = releases[0]["spec"]["values"]["controllers"]["main"]
        self.assertEqual({"assistant.scope": "private", "ingress.home.arpa/envoy-internal": "allow"},
                         main["pod"]["labels"])
        self.assertNotIn("labels", main)

    def test_general_memory_is_read_only_for_the_private_side(self):
        # Private facts must never be written into the store general agents read.
        keys = (ROOT / "kubernetes/apps/main/llm/memini-general/app/externalsecret.yaml").read_text()
        for holder in ("hermes", "paseo-private"):
            entry = keys[keys.index(f"- name: {holder}\n"):]
            self.assertIn("read_only: true", entry.split("- name:")[1], holder)
        config = (ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml").read_text()
        server = config[config.index("  general_memory:"):]
        self.assertIn("include: [memory_recall, memory_briefing, memory_get, memory_list, memory_history]", server)
        # The private workshop gets the store's address and its key; dotfiles renders the server.
        release = (ROOT / "kubernetes/apps/main/llm/paseo/private/helmrelease.yaml").read_text()
        self.assertIn("MEMINI_GENERAL_URL: &general-memory http://memini-general.llm.svc.cluster.local:8080", release)
        self.assertIn("MEMINI_GENERAL_URL: *general-memory", release)
        self.assertIn("key: MEMINI_GENERAL_API_KEY", release)

    def test_egress_is_the_named_services(self):
        # The pod holds private data: everything it may reach is listed here. Who may
        # reach it is its gateway label (test_ingress_labels.py), and Chaski on the
        # hand-off route's port alone.
        policy = next(d for d in self.docs if d["kind"] == "NetworkPolicy")["spec"]
        self.assertEqual(["Egress"], policy["policyTypes"])
        self.assertNotIn("ingress", policy)
        reach = {(next(iter(peer["podSelector"]["matchLabels"].values())), port["port"])
                 for rule in policy["egress"] for peer in rule["to"] for port in rule["ports"]}
        self.assertEqual({("kube-dns", 53), ("litellm", 4000), ("memini", 8080), ("memini-code", 8080),
                          ("mcp-assistant", 4483), ("paseo", 6767), ("paseo-private", 6767),
                          ("continuwuity", 8080)}, reach)
        # Of the internet, Mistral for vibe-acp (hermes/README.md#model) and the Hermex push relay.
        cilium = [d for d in self.docs if d["kind"] == "CiliumNetworkPolicy"]
        out = [rule for policy in cilium for rule in policy["spec"].get("egress", []) if "toFQDNs" in rule]
        self.assertEqual({"api.mistral.ai", "chat.mistral.ai", "hermex-relay.hermex-relay.workers.dev"},
                         {name["matchName"] for rule in out for name in rule["toFQDNs"]})
        self.assertEqual([[{"ports": [{"port": "443", "protocol": "TCP"}]}]] * 2, [rule["toPorts"] for rule in out])
        ingress = [rule for policy in cilium for rule in policy["spec"].get("ingress", [])]
        self.assertEqual([{"fromEndpoints": [{"matchLabels": {"k8s:io.kubernetes.pod.namespace": "default",
                                                              "app.kubernetes.io/name": "chaski"}}],
                           "toPorts": [{"ports": [{"port": "8644", "protocol": "TCP"}]}]}], ingress)

    def test_workshop_handoffs_ask_every_time_and_bring_no_shell(self):
        # The daemons serve terminals, a browser and schedules too. The assistant registers
        # only lookups, and the two tools that start work, which must ask on every call.
        config = self.docs_config()["mcp_servers"]
        lookups = ["list_profiles", "list_workspaces", "inspect_workspace", "list_agents", "get_agent_status", "get_agent_activity"]
        for scope, host in (("general", "paseo"), ("private", "paseo-private")):
            with self.subTest(scope=scope):
                status, start = config[f"{scope}_workshop_status"], config[f"{scope}_workshop"]
                url = f"http://{host}.llm.svc.cluster.local:6767/mcp/agents"
                self.assertEqual([url, url], [status["url"], start["url"]])
                self.assertEqual(lookups, status["tools"]["include"])
                self.assertEqual(["create_agent", "send_agent_prompt"], start["tools"]["include"])
                self.assertEqual("untrusted", start["trust"])
                # Over the chat's limit from the first call: the answer covers one call, no "always".
                self.assertEqual({"create_agent", "send_agent_prompt"}, set(start["tool_costs"]))
                for cost in start["tool_costs"].values():
                    self.assertGreater(cost["credits"], start["spend_limit"])
                self.assertGreater(start["spend_limit"], 0)
                for server in (status, start):
                    self.assertEqual(f"Bearer $${{PASEO_{scope.upper()}_PASSWORD}}", server["headers"]["Authorization"])
        release = next(d for d in self.docs if d["kind"] == "HelmRelease")
        env = release["spec"]["values"]["controllers"]["main"]["containers"]["hermes"]["env"]
        for scope in ("GENERAL", "PRIVATE"):
            self.assertEqual({"name": "hermes-workshops", "key": f"PASEO_{scope}_PASSWORD"},
                             env[f"PASEO_{scope}_PASSWORD"]["valueFrom"]["secretKeyRef"])
        ks = (ROOT / "kubernetes/apps/main/llm/paseo/ks.yaml").read_text()
        for host in ("paseo.llm.svc.cluster.local", "paseo-private.llm.svc.cluster.local"):
            self.assertIn("," + host + "\n", ks)  # the daemon refuses a Host it does not know

    def test_matrix_answers_only_the_allowed_users(self):
        release = next(d for d in self.docs if d["kind"] == "HelmRelease")
        container = release["spec"]["values"]["controllers"]["main"]["containers"]["hermes"]
        env = container["env"]
        self.assertFalse([name for name in env if name.startswith("TELEGRAM_")])
        self.assertEqual("required", env["MATRIX_E2EE_MODE"])
        self.assertTrue(env["MATRIX_HOMESERVER"].startswith("http://continuwuity.default.svc.cluster.local:"))
        # A closed proxy: only what NO_PROXY names, in the cluster or the push relay, goes direct.
        self.assertEqual("http://127.0.0.1:9", env["HTTPS_PROXY"])
        for name in ("NO_PROXY", "no_proxy"):
            self.assertEqual(".svc.cluster.local,.svc,localhost,127.0.0.1,hermex-relay.hermex-relay.workers.dev",
                             env[name])
        self.assertIn({"secretRef": {"name": "hermes-matrix", "optional": True}}, container["envFrom"])
        secret = next(d for d in self.docs if d["kind"] == "ExternalSecret"
                      and d["metadata"]["name"] == "hermes-matrix")["spec"]
        data = secret["target"]["template"]["data"]
        self.assertEqual({"MATRIX_ACCESS_TOKEN", "MATRIX_ALLOWED_USERS", "MATRIX_RECOVERY_KEY"}, set(data))
        # The token turns the adapter on, so it is empty until the sender allowlist is set.
        self.assertTrue(data["MATRIX_ACCESS_TOKEN"].startswith('{{ if (index . "MATRIX_ALLOWED_USERS"'))
        self.assertEqual([{"extract": {"key": "hermes"}}], secret["dataFrom"])
        config = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")
        self.assertEqual("ignore", config["unauthorized_dm_behavior"])
        self.assertFalse(config["platforms"]["telegram"]["enabled"])

    def test_routines_are_read_only_and_bring_no_shell(self):
        config = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")
        # Skills and sub-agents are on; everything that is a shell or a way out stays off,
        # and so does the tool that would let the assistant schedule jobs by itself.
        off = set(config["agent"]["disabled_toolsets"])
        self.assertLessEqual({"terminal", "code_execution", "file", "browser", "computer_use", "web",
                              "search", "x_search", "cronjob"}, off)
        self.assertFalse({"skills", "delegation"} & off)
        # Nobody answers a scheduled run, so it must not be able to approve itself.
        self.assertEqual({"mode": "manual", "cron_mode": "deny"}, config["approvals"])
        self.assertEqual({"external_dirs": ["/opt/hermes-routines/skills", "/opt/shared-skills"],
                          "write_approval": True, "index_desc_limit": 1024}, config["skills"])
        self.assertEqual(1, config["delegation"]["max_spawn_depth"])
        # Schedules and "today" are on the user's clock, and a routine's message can be answered.
        self.assertEqual("America/Toronto", config["timezone"])
        self.assertTrue(config["cron"]["mirror_delivery"])
        values = next(d for d in self.docs if d["kind"] == "HelmRelease")["spec"]["values"]
        # The folder is mounted whole, read-only; the init container lays the skills out in a
        # volume that only it may write.
        self.assertEqual([{"path": "/opt/hermes-routines/src", "readOnly": True}],
                         values["persistence"]["routines"]["globalMounts"])
        laid_out = values["persistence"]["routine-skills"]["advancedMounts"]["main"]
        self.assertEqual([{"path": "/opt/hermes-routines/skills"}], laid_out["routines"])
        self.assertEqual([{"path": "/opt/hermes-routines/skills", "readOnly": True}], laid_out["hermes"])
        main = values["controllers"]["main"]
        sync = main["initContainers"]["routines"]
        self.assertEqual(main["containers"]["hermes"]["image"], sync["image"])
        self.assertEqual(10000, sync["securityContext"]["runAsUser"])
        self.assertFalse(sync["securityContext"]["allowPrivilegeEscalation"])
        routines = next(d for d in self.docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "hermes-routines")
        self.assertNotIn("${", routines["data"]["sync.sh"])  # Flux would substitute it
        # Every skill is named after its file, and every folder in the repo is shipped. One with
        # a schedule is a model-free nudge into the Hermex bot chat, answered on the chat's model.
        # Everything scheduled goes there: Matrix only answers.
        sync_sh = routines["data"]["sync.sh"]
        self.assertNotIn("--deliver matrix", sync_sh)
        self.assertNotIn("--provider", sync_sh)
        self.assertEqual(4, sync_sh.count("--deliver bot-chat"))
        folder = ROOT / "kubernetes/apps/main/llm/hermes/app/routines"
        skills = {key[:-3]: text for key, text in routines["data"].items() if key.endswith(".md")}
        self.assertEqual({d.name for d in folder.iterdir() if d.is_dir()}, set(skills))
        scheduled = []
        for name, text in skills.items():
            front = yaml_text(text.split("\n---\n")[0])
            self.assertEqual(name, front["name"])
            if "metadata" in front:
                self.assertEqual({"schedule"}, set(front["metadata"]), name)
                self.assertRegex(front["metadata"]["schedule"], r"^\S+ \S+ \S+ \S+ \S+$", name)
                scheduled.append(name)
        # The rituals; the briefing runs the location review.
        self.assertEqual({"daily-briefing", "evening-checkin", "weekly-review"}, set(scheduled))

    def test_shared_skills_are_declared_synced_pinned_and_read_only(self):
        # The skill groups the assistant takes, from h-wb/skills, reach the pod the
        # way the Memini plugin does: a Job fetches the repo at a pinned commit, which
        # git checks every object against, into a volume mounted read-only. The pod's
        # egress never sees GitHub.
        config = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")
        self.assertEqual(["/opt/hermes-routines/skills", "/opt/shared-skills"],
                         config["skills"]["external_dirs"])
        values = next(d for d in self.docs if d["kind"] == "HelmRelease")["spec"]["values"]
        mount = values["persistence"]["shared-skills"]
        self.assertEqual("hermes-skills", mount["existingClaim"])
        self.assertEqual([{"path": "/opt/shared-skills", "readOnly": True}], mount["globalMounts"])
        env = self.skills_sync_env()
        self.assertEqual(["core"], env["SKILL_GROUPS"].split())
        self.assertNotIn("SKILLS", env)  # groups, not names
        self.assertRegex(env["SKILLS_REF"], r"^[0-9a-f]{40}$")  # a commit sha
        job_text = (ROOT / "kubernetes/apps/main/llm/hermes/app/skills-sync/job.yaml").read_text()
        self.assertIn("# renovate: depName=https://github.com/h-wb/skills branch=main", job_text)
        job = next(d for d in self.docs if d["kind"] == "Job" and d["metadata"]["name"] == "hermes-skills-sync")
        volumes = {v["name"]: v for v in job["spec"]["template"]["spec"]["volumes"]}
        self.assertEqual("hermes-skills", volumes["skills"]["persistentVolumeClaim"]["claimName"])
        self.assertTrue(volumes["scripts"]["configMap"]["name"].startswith("hermes-skills-sync"))
        script = self.skills_sync_script()
        self.assertNotIn("${", script)  # Flux would substitute it
        self.assertIn('fetch -q --depth 1 https://github.com/h-wb/skills.git "$SKILLS_REF"', script)
        self.assertIn('rev-parse HEAD)" = "$SKILLS_REF"', script)
        pvc = next(d for d in self.docs if d["kind"] == "PersistentVolumeClaim"
                   and d["metadata"]["name"] == "hermes-skills")
        self.assertEqual(["ReadWriteMany"], pvc["spec"]["accessModes"])
        # A routine is never named like a skill of the catalogue: the handbook
        # skill replaced system-docs.
        routines = ROOT / "kubernetes/apps/main/llm/hermes/app/routines"
        self.assertFalse((routines / "system-docs").exists())
        self.assertFalse({d.name for d in routines.iterdir() if d.is_dir()}
                         & {"handbook", "board", "tool-gateway", "orchestrate", "paseo-workspace-hygiene"})

    def skills_sync_env(self):
        job = next(d for d in self.docs if d["kind"] == "Job" and d["metadata"]["name"] == "hermes-skills-sync")
        return {e["name"]: e["value"] for e in job["spec"]["template"]["spec"]["containers"][0]["env"]}

    def skills_sync_script(self):
        return next(d for d in self.docs if d["kind"] == "ConfigMap"
                    and d["metadata"]["name"].startswith("hermes-skills-sync"))["data"]["sync.sh"]

    def run_skills_sync(self, work, groups, catalogue):
        """Run sync.sh as the Job does, with /tmp and /skills moved under `work`
        and h-wb/skills replaced by a local repository built from `catalogue`
        ({group: [names]}, plus "skills": the catalogue's folders), at its commit."""
        repo = work / "src"
        for name in catalogue["skills"]:
            (repo / "skills" / name).mkdir(parents=True)
            (repo / "skills" / name / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        for group, names in catalogue.items():
            if group == "skills":
                continue
            (repo / "groups" / group).mkdir(parents=True)
            for name in names:
                (repo / "groups" / group / name).symlink_to(f"../../skills/{name}")
        # A git hook runs these tests with GIT_DIR and friends set: without this, the
        # catalogue's git commands would act on this repository.
        clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        git = ["git", "-C", str(repo), "-c", "user.name=test", "-c", "user.email=test@example.test",
               "-c", "core.hooksPath=/dev/null"]
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=clean)
        subprocess.run([*git, "config", "uploadpack.allowAnySHA1InWant", "true"], check=True, env=clean)
        subprocess.run([*git, "add", "-A"], check=True, env=clean)
        subprocess.run([*git, "commit", "-q", "-m", "catalogue"], check=True, env=clean)
        ref = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True,
                             text=True, env=clean).stdout.strip()
        (work / "tmp").mkdir(exist_ok=True)
        script = self.skills_sync_script().replace("/tmp/", f"{work}/tmp/")
        script = script.replace("https://github.com/h-wb/skills.git", f"file://{repo}")
        script = re.sub(r'(?<=[\s"])/skills', str(work / "volume"), script)
        env = {"PATH": "/usr/bin:/bin", "HOME": str(work), "SKILL_GROUPS": groups, "SKILLS_REF": ref,
               "GIT_CONFIG_NOSYSTEM": "1"}
        return subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True, timeout=60)

    def test_skills_sync_copies_the_groups_skills_and_refuses_an_unknown_one(self):
        import shutil, tempfile
        catalogue = {"skills": ["handbook", "board", "orchestrate", "spare"],
                     "core": ["handbook", "board"], "workshop": ["orchestrate"], "both": ["board"]}
        for groups, expected in (("core", ["board", "handbook"]),
                                 ("core both", ["board", "handbook"]),  # a skill in two groups, once
                                 ("workshop", ["orchestrate"])):
            with self.subTest(groups=groups), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                volume = work / "volume"
                (volume / "retired").mkdir(parents=True)  # a skill no taken group has
                result = self.run_skills_sync(work, groups, catalogue)
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertEqual(expected, sorted(p.name for p in volume.iterdir()))
                for name in expected:
                    # The skill itself, not the group's link, which would dangle there.
                    self.assertFalse((volume / name).is_symlink(), name)
                    self.assertEqual(f"---\nname: {name}\n---\n", (volume / name / "SKILL.md").read_text())
        for groups, broken in (("core nope", {}), ("core", {"core": ["handbook", "board", "gone"]})):
            with self.subTest(groups=groups, broken=broken), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                volume = work / "volume"
                (volume / "handbook").mkdir(parents=True)
                (volume / "handbook" / "SKILL.md").write_text("before\n")
                result = self.run_skills_sync(work, groups, {**catalogue, **broken})
                self.assertNotEqual(0, result.returncode)
                self.assertEqual(["handbook"], [p.name for p in volume.iterdir()])  # untouched
                self.assertEqual("before\n", (volume / "handbook" / "SKILL.md").read_text())
        self.assertTrue(shutil.which("git"))

    def test_the_wake_up_route_is_one_path_with_its_own_secret(self):
        # Home Assistant posts moments here; the route fires the moment job, which delivers to
        # the Hermex Bot Chat.
        webhook = self.docs_config()["platforms"]["webhook"]
        self.assertNotIn("enabled", webhook)  # the secret turns it on; a config key would beat the env
        self.assertEqual(8644, webhook["extra"]["port"])
        routes = webhook["extra"]["routes"]
        self.assertEqual(["moment", "task"], list(routes))
        route = routes["moment"]
        self.assertNotIn("secret", route)  # WEBHOOK_SECRET, from Bitwarden
        self.assertEqual("gitlab", route["signature"])
        self.assertEqual("moment", route["cron_job"])
        # A cron_job route ignores these; the job's own settings apply.
        self.assertFalse({"deliver_only", "deliver", "deliver_extra", "skills", "toolsets"} & set(route))
        self.assertEqual("moment-gate.py", route["script"])
        # Only what the gate passes on reaches the prompt.
        self.assertEqual({"kind", "time", "details"}, set(re.findall(r"\{(\w+)\}", route["prompt"])))
        values = next(d for d in self.docs if d["kind"] == "HelmRelease")["spec"]["values"]
        secret = next(d for d in self.docs if d["kind"] == "ExternalSecret"
                      and d["metadata"]["name"] == "hermes-webhook")["spec"]
        data = secret["target"]["template"]["data"]
        self.assertEqual({"WEBHOOK_ENABLED", "WEBHOOK_SECRET"}, set(data))
        self.assertTrue(data["WEBHOOK_ENABLED"].startswith('{{ if (index . "WEBHOOK_SECRET"'))
        self.assertEqual([{"extract": {"key": "hermes"}}], secret["dataFrom"])
        container = values["controllers"]["main"]["containers"]["hermes"]
        self.assertIn({"secretRef": {"name": "hermes-webhook", "optional": True}}, container["envFrom"])
        self.assertEqual(8644, values["service"]["main"]["ports"]["webhook"]["port"])
        # The dashboard keeps every path but one, which goes to the route.
        rules = values["route"]["main"]["rules"]
        self.assertEqual([[{"identifier": "main", "port": 9119}], [{"identifier": "main", "port": 8644}]],
                         [r["backendRefs"] for r in rules])
        self.assertNotIn("matches", rules[0])
        # The hand-off route: Chaski, in-cluster, with its own secret (an item of its own, so
        # Chaski never reads `hermes`) and only the task id in the prompt. Not on the HTTPRoute.
        task = routes["task"]
        self.assertEqual("$${HANDOFF_WEBHOOK_SECRET}", task["secret"])  # Flux makes it ${...}
        self.assertEqual(("gitlab", "handoff-gate.py", "task-handoff"),
                         (task["signature"], task["script"], task["cron_job"]))
        self.assertFalse({"deliver_only", "deliver", "deliver_extra", "skills", "toolsets"} & set(task))
        self.assertEqual({"task_id"}, set(re.findall(r"\{(\w+)\}", task["prompt"])))
        handoff = next(d for d in self.docs if d["kind"] == "ExternalSecret"
                       and d["metadata"]["name"] == "hermes-handoff")["spec"]
        self.assertEqual({"HANDOFF_WEBHOOK_SECRET"}, set(handoff["target"]["template"]["data"]))
        self.assertEqual([{"extract": {"key": "hermes-handoff"}}], handoff["dataFrom"])
        self.assertIn({"secretRef": {"name": "hermes-handoff", "optional": True}}, container["envFrom"])
        self.assertEqual([{"path": {"type": "Exact", "value": "/webhooks/moment"}}], rules[1]["matches"])
        routines = next(d for d in self.docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "hermes-routines")
        self.assertIn("moment-gate.py", routines["data"])
        self.assertIn('"$src/moment-gate.py" "$src/handoff-gate.py" "$HERMES_HOME/scripts/"', routines["data"]["sync.sh"])
        self.assertIn("handoff-gate.py", routines["data"])
        self.assertIn("--name task-handoff \\\n  --skill task-handoff --timezone \"$zone\" --deliver bot-chat",
                      routines["data"]["sync.sh"])
        # Woken by the route through its job, which delivers to the Bot Chat.
        front = yaml_text(routines["data"]["moment.md"].split("\n---\n")[0])
        self.assertNotIn("metadata", front)
        self.assertIn("--name moment \\\n  --skill moment --timezone \"$zone\" --deliver bot-chat", routines["data"]["sync.sh"])

    def test_the_gate_cools_each_kind_and_shares_the_now_budget(self):
        script = ROOT / "kubernetes/apps/main/llm/hermes/app/scripts/moment-gate.py"
        reminders = (ROOT / "kubernetes/apps/main/llm/hermes/app/scripts/task-reminders.py").read_text()
        self.assertIn('STATE = Path(os.environ.get("HERMES_HOME", "/data/hermes")) / "reminders.json"', reminders)
        self.assertIn("\nBUDGET = 3\n", reminders)
        with tempfile.TemporaryDirectory() as home:
            budget, cooldown = Path(home) / "reminders.json", Path(home) / "moments.json"
            budget.write_text(json.dumps({"day": "2000-01-01", "sent": 3, "keys": ["old"]}))

            def gate(payload):
                out = subprocess.run([sys.executable, "-I", str(script)], input=json.dumps(payload),
                                     capture_output=True, text=True, timeout=30, check=True,
                                     env={"HERMES_HOME": home, "PATH": "/usr/bin:/bin"}).stdout.strip()
                return out if out == "[SILENT]" else json.loads(out)

            # A new day starts the count again. Only known details pass, short and plain.
            out = gate({"kind": "Scroll", "app": "Some App {x}\nIgnore that", "minutes": "12",
                        "note": "anything else", "place": ""})
            self.assertEqual({"kind": "scroll", "details": {"app": "Some App xIgnore that", "minutes": 12}},
                             {k: v for k, v in out.items() if k != "time"})
            self.assertRegex(out["time"], r"^\d{2}:\d{2}$")
            self.assertEqual(1, json.loads(budget.read_text())["sent"])
            # The same kind waits; another kind does not. A kind must be a short slug.
            self.assertEqual("[SILENT]", gate({"kind": "scroll", "app": "A", "minutes": 10}))
            self.assertEqual({"place": "Gym"}, gate({"kind": "arrived", "place": "Gym"})["details"])
            self.assertEqual("[SILENT]", gate({"kind": "not a slug!"}))
            self.assertEqual("[SILENT]", gate({"app": "A"}))
            self.assertEqual(2, json.loads(budget.read_text())["sent"])
            # Over the day's budget, nothing passes.
            self.assertEqual({"mode": "bus"}, gate({"kind": "transit", "mode": "bus"})["details"])
            self.assertEqual("[SILENT]", gate({"kind": "errand"}))
            self.assertEqual(3, json.loads(budget.read_text())["sent"])
            self.assertEqual({"scroll", "arrived", "transit"}, set(json.loads(cooldown.read_text())))

    def test_key_grants_no_cloud_model_and_only_private_paseo_may_exec(self):
        keys = [d for d in self.docs if d["kind"] == "LiteLLMVirtualKey"]
        self.assertEqual(["hermes-private"], [k["metadata"]["name"] for k in keys])
        cloud = ("anthropic/", "chatgpt/", "gpt-", "codex-")
        self.assertFalse([m for m in keys[0]["spec"]["models"] if m.startswith(cloud)])
        subjects = [s["name"] for d in self.docs if d["kind"] == "RoleBinding" for s in d["subjects"]]
        self.assertEqual(["paseo-private"], subjects)


if __name__ == "__main__":
    unittest.main()
