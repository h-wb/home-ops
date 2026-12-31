"""ToolHive gateway scopes: who may reach them, and what each one holds.

Run with python3 -B -m unittest discover -s tests -p test_toolhive.py.
"""
import fnmatch
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = "kubernetes/apps/main/llm/toolhive/config"
APPS = "kubernetes/apps/main"
SHARED = f"{APPS}/llm-shared/mcp/app"
PRIVATE = f"{APPS}/llm-private/mcp/app"
SERVERS = f"{APPS}/llm/toolhive/mcp-servers"
PLAYWRIGHT = f"{APPS}/llm/playwright"
SHARED_COMPONENT = "kubernetes/components/mcp-shared-tools"
SHARED_PROXIES = {"arr", "excel", "flux", "github", "kubectl", "kubesearch", "overseerr", "talos", "video-analyzer"}
SHARED_TOOLS = SHARED_PROXIES | {"anki", "grafana", "n8n", "opentodo-build"}
TEMPORARY_TOOLS = {"dawarich-ops"}
PRIVATE_ONLY = {"airtrail", "dawarich", "firecrawl", "homeassistant", "karakeep", "opentodo", "paperless",
                 "metabase", "paseo-general", "paseo-private", "proton-mail", "vault-inbox", "vault-ro", "ynab"}
ENVOY = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "network"}},
         "podSelector": {"matchLabels": {"app.kubernetes.io/managed-by": "envoy-gateway"}}}
PROMETHEUS = [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "observability"}},
               "podSelector": {"matchLabels": {"app.kubernetes.io/name": "prometheus"}}}]


def pods(**labels):
    return {"podSelector": {"matchLabels": labels}}


def namespace(name):
    return {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": name}}}


def build(path):
    built = subprocess.run(["kustomize", "build", path], cwd=ROOT, capture_output=True,
                           text=True, timeout=60, check=True).stdout
    return json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]", "-"],
                                     input=built, capture_output=True, text=True,
                                     timeout=60, check=True).stdout)


def build_file(path):
    return json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]", str(ROOT / path)],
                                     capture_output=True, text=True, timeout=60, check=True).stdout)


def yaml_of(path):
    return json.loads(subprocess.run(["yq", "-o=json", "-I=0", ".", str(path)], capture_output=True,
                                     text=True, timeout=60, check=True).stdout)


class ToolHiveScopes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = build(CONFIG)
        cls.shared = build(SHARED)
        cls.private = build(PRIVATE)

    def resource(self, kind, name, docs=None):
        return next(d for d in (self.docs if docs is None else docs)
                    if d["kind"] == kind and d["metadata"]["name"] == name)

    def gateway(self, name, docs):
        return self.resource("VirtualMCPServer", name, docs)

    def test_each_gateway_admits_only_its_scope(self):
        expected = (
            (self.private, "mcp", [ENVOY, {**namespace("llm"), **pods(**{"app.kubernetes.io/name": "paseo-private"})}]),
            (self.private, "assistant", [{**namespace("llm"), **pods(**{"app.kubernetes.io/name": "hermes-private", "assistant.scope": "private"})}]),
            (self.shared, "mcp", [ENVOY, {**namespace("llm"), **pods(**{"app.kubernetes.io/name": "paseo"})}]),
        )
        for docs, gateway, clients in expected:
            with self.subTest(gateway=gateway, clients=clients):
                spec = self.resource("NetworkPolicy", gateway, docs)["spec"]
                self.assertEqual({"app.kubernetes.io/instance": gateway}, spec["podSelector"]["matchLabels"])
                self.assertEqual([
                    {"from": clients, "ports": [{"port": 4483, "protocol": "TCP"}]},
                    {"from": PROMETHEUS, "ports": [{"port": 9464, "protocol": "TCP"}]},
                ], spec["ingress"])

    def test_the_assistant_sees_real_tool_names(self):
        # What asks is decided per tool name; the optimizer would leave only find_tool/call_tool.
        config = self.gateway("assistant", self.private)["spec"]["config"]
        self.assertNotIn("optimizer", config)
        servers = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")["mcp_servers"]
        free, ask = servers["tools"], servers["tools_ask"]
        for server in (free, ask):
            self.assertEqual("http://vmcp-assistant.llm-private.svc.cluster.local:4483/mcp", server["url"])
        # The trusted entry lists what runs freely; every other tool, a new one too, asks.
        self.assertEqual("full", free["trust"])
        self.assertEqual("untrusted", ask["trust"])
        self.assertEqual(free["tools"]["include"], ask["tools"]["exclude"])
        self.assertNotIn("include", ask["tools"])

    def test_tool_servers_answer_toolhive_only(self):
        # Otherwise any pod in the cluster reaches a tool server around the gateways.
        spec = self.resource("NetworkPolicy", "tool-servers")["spec"]
        self.assertEqual({"toolhive": "true"}, spec["podSelector"]["matchLabels"])
        self.assertEqual([{"key": "app.kubernetes.io/name", "operator": "NotIn", "values": ["virtualmcpserver"]}],
                         spec["podSelector"]["matchExpressions"])
        self.assertEqual([{"from": [pods(toolhive="true")]}], spec["ingress"])

    def test_the_private_gateways_may_reach_every_llm_proxy_they_list(self):
        # A proxy missing here drops the gateway's connections: its backend never initializes.
        proxies = {e["metadata"]["name"] for e in self.private if e["kind"] == "MCPServerEntry"
                   and ".llm.svc.cluster.local:8080/" in e["spec"]["remoteUrl"]}
        spec = self.resource("NetworkPolicy", "gateway-egress", self.private)["spec"]
        rule = next(r for r in spec["egress"]
                    if r["to"][0].get("podSelector", {}).get("matchLabels") == {"app.kubernetes.io/name": "mcpserver"}
                    and r["to"][0]["namespaceSelector"]["matchLabels"] == {"kubernetes.io/metadata.name": "llm"})
        [selector] = rule["to"][0]["podSelector"]["matchExpressions"]
        self.assertLessEqual(proxies, set(selector["values"]))
        self.assertIn("firecrawl", proxies)

    def test_tool_servers_admit_the_general_gateway_to_its_proxies_only(self):
        # Exactly the llm proxies the general catalogue points at, on the proxy port.
        spec = self.resource("NetworkPolicy", "tool-servers-general")["spec"]
        proxies = {e["metadata"]["name"] for e in self.shared if e["kind"] == "MCPServerEntry"
                   and ".llm.svc.cluster.local:8080/" in e["spec"]["remoteUrl"]}
        self.assertEqual({"app.kubernetes.io/name": "mcpserver"}, spec["podSelector"]["matchLabels"])
        [selector] = spec["podSelector"]["matchExpressions"]
        self.assertEqual(("app.kubernetes.io/instance", "In"), (selector["key"], selector["operator"]))
        self.assertEqual(proxies, set(selector["values"]))
        for name in proxies:
            url = self.resource("MCPServerEntry", name, self.shared)["spec"]["remoteUrl"]
            self.assertEqual(f"http://mcp-{name}-proxy.llm.svc.cluster.local:8080/mcp", url)
        self.assertEqual([{"from": [{**namespace("llm-shared"), **pods(**{"app.kubernetes.io/instance": "mcp"})}],
                           "ports": [{"port": 8080, "protocol": "TCP"}]}], spec["ingress"])

    def test_tool_servers_admit_private_gateways_to_all_proxies(self):
        spec = self.resource("NetworkPolicy", "tool-servers-private")["spec"]
        self.assertEqual(pods(**{"app.kubernetes.io/name": "mcpserver"})["podSelector"], spec["podSelector"])
        private = {**namespace("llm-private"), "podSelector": {"matchExpressions": [
            {"key": "app.kubernetes.io/instance", "operator": "In", "values": ["mcp", "assistant"]}]}}
        self.assertEqual([{"from": [private], "ports": [{"port": 8080, "protocol": "TCP"}]}], spec["ingress"])

    def test_both_scopes_use_the_shared_component(self):
        component = ROOT / SHARED_COMPONENT
        self.assertEqual("Component", yaml_of(component / "kustomization.yaml")["kind"])
        for scope, docs in (("llm-shared", self.shared), ("llm-private", self.private)):
            with self.subTest(scope=scope):
                app = ROOT / APPS / scope
                self.assertEqual(scope, yaml_of(app / "kustomization.yaml")["namespace"])
                components = yaml_of(app / "mcp/app/kustomization.yaml")["components"]
                self.assertIn(component, [(app / "mcp/app" / path).resolve() for path in components])
                self.assertEqual(["tools"], [d["metadata"]["name"] for d in docs if d["kind"] == "MCPGroup"])
                for name in SHARED_TOOLS:
                    entry = self.resource("MCPServerEntry", name, docs)
                    self.assertEqual(entry, self.resource("MCPServerEntry", name, self.shared))
        self.assertFalse([d for d in self.docs if d["kind"] in {"VirtualMCPServer", "MCPGroup"}])

    def test_shared_gateway_never_lists_private_data(self):
        entries = {d["metadata"]["name"]: d["spec"] for d in self.shared if d["kind"] == "MCPServerEntry"}
        self.assertEqual(SHARED_TOOLS | TEMPORARY_TOOLS, set(entries))
        self.assertEqual(TEMPORARY_TOOLS, {d["metadata"]["name"] for d in build_file(SHARED + "/temporary.yaml")
                                          if d["kind"] == "MCPServerEntry"})
        secrets = {d["metadata"]["name"] for d in self.shared if d["kind"] in {"ExternalSecret", "Secret"}}
        self.assertEqual({"mcp-api-keys", "toolhive-n8n", "toolhive-anki", "toolhive-opentodo-build",
                           "toolhive-dawarich"}, secrets)
        self.assertEqual(["mcp"], [d["metadata"]["name"] for d in self.shared if d["kind"] == "LiteLLMVirtualKey"])

    def test_photos_stay_off_the_shared_gateway(self):
        [entry] = self.gateway("mcp", self.shared)["spec"]["config"]["aggregation"]["tools"]
        self.assertEqual("dawarich-ops", entry["workload"])
        self.assertTrue(entry["filter"])
        self.assertFalse([t for t in entry["filter"] if "photo" in t])

    def test_private_catalogue_resolves_backends_and_header_secrets(self):
        entries = {d["metadata"]["name"]: d["spec"] for d in self.private if d["kind"] == "MCPServerEntry"}
        self.assertEqual(SHARED_TOOLS | TEMPORARY_TOOLS | PRIVATE_ONLY, set(entries))
        releases = {
            "airtrail": ("default/airtrail/app", "/api/mcp"),
            "dawarich": ("default/dawarich/app", "/api/v1/mcp"),
            "dawarich-ops": ("default/dawarich/ops", "/mcp"),
            "grafana": ("observability/grafana/mcp", "/sse"),
            "homeassistant": ("llm/toolhive/mcp-servers/homeassistant", "/mcp"),
            "metabase": ("automation/metabase/app", "/api/metabase-mcp"),
            "n8n": ("automation/n8n/app", "/mcp-server/http"),
            "opentodo": ("default/opentodo/app", "/mcp"),
        }
        endpoints = {}
        for name, (directory, path) in releases.items():
            release = yaml_of(ROOT / APPS / directory / "helmrelease.yaml")
            service = release["metadata"]["name"]
            port = release["spec"]["values"]["service"]["app"]["ports"]["http"]["port"]
            endpoints[name] = (f"{service}.{directory.split('/')[0]}", port, path)
        endpoints["opentodo-build"] = endpoints["opentodo"]
        anki = self.resource("Service", "neko-ankimcp", build_file(f"{APPS}/default/neko/app/service.yaml"))
        endpoints["anki"] = ("neko-ankimcp.default", anki["spec"]["ports"][0]["port"], "/")
        vault = build_file(f"{APPS}/default/obsidian-vault/app/seekstone.yaml")
        for name in ("vault-inbox", "vault-ro"):
            server = self.resource("MCPServer", name, vault)
            endpoints[name] = (f"mcp-{name}-proxy.default", server["spec"]["proxyPort"], "/mcp")
        mail = yaml_of(ROOT / APPS / "llm-private/proton-mail/app/mcpserver.yaml")
        endpoints["proton-mail"] = (f"mcp-{mail['metadata']['name']}-proxy.llm-private", mail["spec"]["proxyPort"], "/mcp")
        endpoints["paseo-general"] = ("paseo.llm", 6767, "/mcp")
        endpoints["paseo-private"] = ("paseo-private.llm", 6767, "/mcp")
        ynab = yaml_of(ROOT / APPS / "llm-private/ynab/app/mcpserver.yaml")
        endpoints["ynab"] = (f"mcp-{ynab['metadata']['name']}-proxy.llm-private", ynab["spec"]["proxyPort"], "/mcp")
        for name in SHARED_PROXIES | {"firecrawl", "karakeep", "paperless"}:
            server = yaml_of(ROOT / SERVERS / name / "mcpserver.yaml")
            self.assertEqual(name, server["metadata"]["name"])
            self.assertNotIn("groupRef", server["spec"])
            self.assertEqual("streamable-http", server["spec"]["proxyMode"])
            endpoints[name] = (f"mcp-{name}-proxy.llm", server["spec"]["proxyPort"], "/mcp")
        for name, spec in entries.items():
            with self.subTest(entry=name):
                host, port, path = endpoints[name]
                self.assertEqual(f"http://{host}.svc.cluster.local:{port}{path}", spec["remoteUrl"])
                self.assertEqual("sse" if name == "grafana" else "streamable-http", spec["transport"])
                self.assertTrue(spec["allowPrivateEndpoint"])
        for docs in (self.shared, self.private):
            for entry in (d for d in docs if d["kind"] == "MCPServerEntry"):
                self.assertEqual({"name": "tools"}, entry["spec"]["groupRef"])
                headers = entry["spec"].get("headerForward", {}).get("addHeadersFromSecret", [])
                for header in headers:
                    ref = header["valueSecretRef"]
                    secret = self.resource("ExternalSecret", ref["name"], docs)["spec"]["target"]
                    self.assertEqual(ref["name"], secret["name"])
                    self.assertIn(ref["key"], secret["template"]["data"])

    def test_every_gateway_uses_inline_outgoing_auth(self):
        self.assertEqual({"mcp", "assistant"}, {d["metadata"]["name"] for d in self.private if d["kind"] == "VirtualMCPServer"})
        self.assertEqual(["mcp"], [d["metadata"]["name"] for d in self.shared if d["kind"] == "VirtualMCPServer"])
        for docs in (self.shared, self.private):
            for gateway in (d for d in docs if d["kind"] == "VirtualMCPServer"):
                self.assertEqual({"name": "tools"}, gateway["spec"]["groupRef"])
                self.assertEqual("inline", gateway["spec"]["outgoingAuth"]["source"])

    def test_private_workshops_read_the_board_and_the_assistant_also_writes_steps(self):
        # The build board is OpenTodo's Build workspace, reached as the build account.
        read_only = ["get_task", "list_tasks", "search_tasks", "list_projects", "list_workspaces"]
        # No trash and no projects: those stay the owner's.
        writes = ["create_tasks", "update_tasks", "move_tasks", "add_comment", "complete_tasks"]
        for gateway, tools in (("mcp", read_only), ("assistant", read_only + writes)):
            with self.subTest(gateway=gateway):
                config = self.gateway(gateway, self.private)["spec"]["config"]
                # Hidden tools stay callable from composite tools, so there must be none.
                self.assertNotIn("compositeTools", config)
                self.assertNotIn("compositeToolRefs", self.gateway(gateway, self.private)["spec"])
                build = [t for t in config["aggregation"]["tools"] if t["workload"] == "opentodo-build"]
                self.assertEqual([{"workload": "opentodo-build", "filter": tools}], build)
        # The assistant's board writes run free and report in the chat.
        free = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")["mcp_servers"]["tools"]["tools"]["include"]
        for prefix in ("opentodo-build", "opentodo_build"):
            for write in writes:
                self.assertIn(f"{prefix}_{write}", free)
            for risky in ["trash_tasks", "create_project", "update_project", "archive_projects"]:
                self.assertFalse([p for p in free if fnmatch.fnmatchcase(f"{prefix}_{risky}", p)], risky)
        # General lists every tool of the build account's entry.
        build_entry = self.resource("MCPServerEntry", "opentodo-build", self.shared)["spec"]
        self.assertEqual("http://opentodo.default.svc.cluster.local:8080/mcp", build_entry["remoteUrl"])
        filtered = self.gateway("mcp", self.shared)["spec"]["config"]["aggregation"]["tools"]
        self.assertNotIn("opentodo-build", [t["workload"] for t in filtered])
        self.assertNotIn("backends", self.gateway("mcp", self.shared)["spec"]["outgoingAuth"])

    def test_mail_is_read_only_and_reaches_the_assistant_only(self):
        reads = ["get_message", "get_attachments", "list_mailboxes", "list_messages", "get_server_info"]
        tools = self.gateway("assistant", self.private)["spec"]["config"]["aggregation"]["tools"]
        self.assertEqual([{"workload": "proton-mail", "filter": reads}],
                         [t for t in tools if t["workload"] == "proton-mail"])
        tools = self.gateway("mcp", self.private)["spec"]["config"]["aggregation"]["tools"]
        self.assertEqual([{"workload": "proton-mail", "excludeAll": True}],
                         [t for t in tools if t["workload"] == "proton-mail"])
        docs = build(f"{APPS}/llm-private/proton-mail/app")
        [release] = [d["spec"]["values"] for d in docs if d["kind"] == "HelmRelease"]
        containers = release["controllers"]["proton-mail"]["containers"]
        self.assertEqual({"bridge"}, set(containers))
        self.assertNotIn("command", containers["bridge"])
        imap = release["service"]["app"]["ports"]["imap"]
        self.assertEqual(1143, imap["port"])
        self.assertEqual(str(imap["targetPort"]), containers["bridge"]["env"]["IMAP_PORT"])
        server = self.resource("MCPServer", "imap-mcp", docs)["spec"]
        env = {item["name"]: item["value"] for item in server["env"]}
        self.assertEqual({"IMAP_HOST": "proton-mail.llm-private.svc.cluster.local", "IMAP_PORT": str(imap["port"]),
                          "IMAP_TLS": "starttls", "IMAP_INSECURE_TLS": "true", "IMAP_READ_ONLY": "true",
                          "IMAP_SEEN_KEYWORD": ""}, env)
        self.assertEqual([{"path": "/data"}], release["persistence"]["data"]["globalMounts"])
        [policy] = [d["spec"] for d in docs if d["kind"] == "CiliumNetworkPolicy"]
        server_pod = self.resource("NetworkPolicy", "imap-mcp", docs)["spec"]
        self.assertEqual([{"fromEndpoints": [{"matchLabels": {"k8s:io.kubernetes.pod.namespace": "llm-private",
                                                             **server_pod["podSelector"]["matchLabels"]}}],
                           "toPorts": [{"ports": [{"port": str(imap["targetPort"]), "protocol": "TCP"}]}]}],
                         policy["ingress"])
        free = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")["mcp_servers"]["tools"]["tools"]["include"]
        self.assertTrue(all(any(fnmatch.fnmatch(f"proton-mail_{t}", p) for p in free) for t in reads))

    def test_ynab_is_read_only_and_uses_shared_internet_egress(self):
        for gateway in ("assistant", "mcp"):
            with self.subTest(gateway=gateway):
                tools = self.gateway(gateway, self.private)["spec"]["config"]["aggregation"]["tools"]
                self.assertFalse([t for t in tools if t["workload"] == "ynab"])
        docs = build(f"{APPS}/llm-private/ynab/app")
        server = self.resource("MCPServer", "ynab", docs)["spec"]
        self.assertEqual([{"name": "YNAB_READ_ONLY", "value": "true"}], server["env"])
        self.assertEqual([{"name": "ynab", "key": "YNAB_ACCESS_TOKEN", "targetEnvName": "YNAB_ACCESS_TOKEN"}],
                         server["secrets"])
        self.assertEqual("internet", server["podTemplateSpec"]["metadata"]["labels"]["policy.home.arpa/egress"])
        self.assertFalse([doc for doc in docs if doc["kind"] == "CiliumNetworkPolicy"])
        proxy = self.resource("NetworkPolicy", "ynab-proxy", docs)["spec"]
        [source] = proxy["ingress"][0]["from"]
        self.assertEqual({"app.kubernetes.io/name": "virtualmcpserver"}, source["podSelector"]["matchLabels"])
        self.assertNotIn("namespaceSelector", source)
        free = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")["mcp_servers"]["tools"]["tools"]["include"]
        self.assertIn("ynab_*", free)

    def test_orbit_has_left_every_gateway(self):
        # Orbit held the board until 2026-12-09 (HOMEL-199); its app is gone, and it stays off the gateways.
        self.assertFalse([e for e in self.shared if e["metadata"]["name"].startswith("orbit")])
        for gateway in ("assistant", "mcp"):
            with self.subTest(gateway=gateway):
                spec = self.gateway(gateway, self.private)["spec"]
                self.assertFalse([t for t in spec["config"]["aggregation"]["tools"] if t["workload"].startswith("orbit")])
                self.assertNotIn("orbit", spec["outgoingAuth"].get("backends", {}))
        self.assertFalse((ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/orbit").exists())
        self.assertNotIn("mcp-servers/orbit", (ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml").read_text())

    def test_the_stand_in_task_boards_are_gone(self):
        stand_ins = {"homelab-tasks", "homelab-tasks-ro", "personal-tasks"}
        self.assertFalse({e["metadata"]["name"] for e in self.shared} & stand_ins)
        for gateway in ("assistant", "mcp"):
            tools = self.gateway(gateway, self.private)["spec"]["config"]["aggregation"]["tools"]
            self.assertFalse({t["workload"] for t in tools} & stand_ins, gateway)
        self.assertFalse((ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/tasks").exists())
        self.assertNotIn("mcp-servers/tasks", (ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml").read_text())

    def test_the_assistant_works_in_opentodo(self):
        # TickTick is gone from the gateways; nothing of the assistant calls it.
        hermes = ROOT / "kubernetes/apps/main/llm/hermes/app"
        self.assertFalse((ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/ticktick").exists())
        self.assertNotIn("mcp-ticktick", (ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml").read_text())
        config = yaml_of(hermes / "config.yaml")
        # A managed list would replace the "Always" answers Hermes keeps in its own config.
        self.assertNotIn("command_allowlist", config)
        free = config["mcp_servers"]["tools"]["tools"]["include"]
        self.assertFalse([t for t in free if "ticktick" in t])
        for write in ["create_tasks", "update_tasks", "schedule_tasks", "move_tasks", "complete_tasks",
                      "reopen_tasks", "add_comment", "set_today_focus", "log_habit", "add_reminders",
                      "run_routine", "start_timer", "create_note", "append_to_note"]:
            self.assertIn(f"opentodo_{write}", free)
        # Losing or overwriting something still asks.
        for risky in ["trash_tasks", "trash_note", "note_to_task", "update_note", "archive_projects",
                      "update_calendar_event", "update_time_entries"]:
            self.assertFalse([p for p in free if fnmatch.fnmatchcase(f"opentodo_{risky}", p)], risky)

    def test_dawarich_ops_entry_reuses_the_dawarich_header(self):
        # One user API key: the ops entry mounts the secret mcp-dawarich owns.
        entry = self.resource("MCPServerEntry", "dawarich-ops", self.private)["spec"]
        self.assertEqual("http://dawarich-ops.default.svc.cluster.local:3100/mcp", entry["remoteUrl"])
        self.assertEqual([{"headerName": "Authorization",
                           "valueSecretRef": {"name": "toolhive-dawarich", "key": "authorization"}}],
                         entry["headerForward"]["addHeadersFromSecret"])
        self.assertEqual({"name": "tools"}, entry["groupRef"])
        secret = self.resource("ExternalSecret", "toolhive-dawarich", self.private)["spec"]
        self.assertEqual({"authorization": "Bearer {{ .DAWARICH_API_KEY }}"}, secret["target"]["template"]["data"])
        self.assertFalse((ROOT / SERVERS / "dawarich-ops").exists())
        for scope, dependencies in (("llm-shared", {"dawarich-ops"}), ("llm-private", {"dawarich-ops", "dawarich"})):
            spec = yaml_of(ROOT / APPS / scope / "mcp/ks.yaml")["spec"]
            self.assertEqual(f"./{APPS}/{scope}/mcp/app", spec["path"])
            self.assertLessEqual(dependencies, {ref["name"] for ref in spec["dependsOn"] if ref["namespace"] == "default"})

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
        gateways = {**namespace("llm-private"),
                    "podSelector": {"matchExpressions": [{"key": "app.kubernetes.io/instance", "operator": "In",
                                                          "values": ["mcp", "assistant"]}]}}
        shared = {**namespace("llm-shared"), **pods(**{"app.kubernetes.io/instance": "mcp"})}
        worker = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "automation"}},
                  "podSelector": {"matchLabels": {"app.kubernetes.io/name": "prefect",
                                                  "app.kubernetes.io/controller": "worker"}}}
        self.assertEqual([{"from": [gateways, shared, worker], "ports": [{"port": 3100, "protocol": "TCP"}]}],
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
        routes = ((self.shared, "GENERAL_WORKSTATION", ["mcp-general.${SECRET_DOMAIN}", "mcp-ops.${SECRET_DOMAIN}"]),
                  (self.private, "PRIVATE_WORKSTATION", ["mcp-private.${SECRET_DOMAIN}", "mcp.${SECRET_DOMAIN}"]))
        for docs, field, hosts in routes:
            with self.subTest(field=field):
                self.assertEqual(["mcp"], [d["metadata"]["name"] for d in docs if d["kind"] == "HTTPRoute"])
                route = self.resource("HTTPRoute", "mcp", docs)["spec"]
                self.assertEqual(hosts, route["hostnames"])
                self.assertEqual([{"name": "vmcp-mcp", "port": 4483}], route["rules"][0]["backendRefs"])
                policy = self.resource("SecurityPolicy", "mcp-api-key", docs)["spec"]
                self.assertEqual(["mcp"], [r["name"] for r in policy["targetRefs"]])
                self.assertEqual(["mcp-api-keys"], [r["name"] for r in policy["apiKeyAuth"]["credentialRefs"]])
                spec = self.resource("ExternalSecret", "mcp-api-keys", docs)["spec"]
                self.assertEqual({"workstation": "{{ .%s }}" % field}, spec["target"]["template"]["data"])
                self.assertEqual([{"extract": {"key": "toolhive"}}], spec["dataFrom"])

    def test_gateways_that_search_tools_have_a_writable_tmp(self):
        for scope, docs in (("llm-shared", self.shared), ("llm-private", self.private)):
            with self.subTest(scope=scope):
                spec = self.gateway("mcp", docs)["spec"]
                self.assertIn("optimizer", spec["config"])
                pod = spec["podTemplateSpec"]["spec"]
                vmcp = next(c for c in pod["containers"] if c["name"] == "vmcp")
                mount = next(m for m in vmcp["volumeMounts"] if m["mountPath"] == "/tmp")
                volume = next(v for v in pod["volumes"] if v["name"] == mount["name"])
                self.assertEqual({}, volume["emptyDir"])

    def test_gateways_keep_sessions_and_expose_metrics_off_the_mcp_port(self):
        for docs in (self.shared, self.private):
            telemetry = self.resource("MCPTelemetryConfig", "prometheus", docs)["spec"]["prometheus"]
            self.assertEqual({"enabled": True, "metricsOnTransportPort": False}, telemetry)
            endpoint = self.resource("PodMonitor", "toolhive-vmcp", docs)["spec"]["podMetricsEndpoints"][0]
            self.assertEqual("$1:9464", endpoint["relabelings"][0]["replacement"])
        prefixes = set()
        for scope, docs in (("llm-shared", self.shared), ("llm-private", self.private)):
            with self.subTest(scope=scope):
                for gateway in (d for d in docs if d["kind"] == "VirtualMCPServer"):
                    spec = gateway["spec"]
                    self.assertEqual({"name": "prometheus"}, spec["telemetryConfigRef"])
                    storage = spec["sessionStorage"]
                    self.assertEqual("redis", storage["provider"])
                    self.assertEqual(f"mcp-dragonfly.{scope}.svc.cluster.local:6379", storage["address"])
                    prefixes.add(storage["keyPrefix"])
                    if scope == "llm-private":
                        self.assertEqual({"name": "mcp-redis", "key": "password"}, storage["passwordRef"])
                    else:
                        self.assertNotIn("passwordRef", storage)
                ks = yaml_of(ROOT / APPS / scope / "mcp/ks.yaml")
                self.assertEqual((scope, "mcp"), (ks["metadata"]["namespace"], ks["metadata"]["name"]))
                self.assertEqual(["../../../../../components/dragonfly"], ks["spec"]["components"])
                self.assertEqual("mcp", ks["spec"]["postBuild"]["substitute"]["APP"])
                key = self.resource("LiteLLMVirtualKey", "mcp", docs)["spec"]
                self.assertEqual(("litellm", "llm", ["embed"]), (key["proxyRef"], key["proxyNamespace"], key["models"]))
                vmcp = self.gateway("mcp", docs)["spec"]["podTemplateSpec"]["spec"]["containers"][0]
                self.assertEqual({"name": key["secretName"], "key": key["secretKey"]},
                                 vmcp["env"][0]["valueFrom"]["secretKeyRef"])
        self.assertEqual(3, len(prefixes))
        redis = self.resource("ExternalSecret", "mcp-redis", self.private)["spec"]
        self.assertEqual({"password": "{{ .REDIS_PASSWORD }}"}, redis["target"]["template"]["data"])
        self.assertEqual([{"extract": {"key": "toolhive"}}], redis["dataFrom"])
        self.assertFalse([d for d in self.docs + self.shared + self.private if d["kind"] == "Password"])

    def test_each_paseo_scope_calls_its_own_gateway(self):
        ks = json.loads(subprocess.run(["yq", "eval-all", "-o=json", "-I=0", "[.]",
                                        str(ROOT / "kubernetes/apps/main/llm/paseo/ks.yaml")],
                                       capture_output=True, text=True, timeout=60, check=True).stdout)
        urls = {d["spec"]["postBuild"]["substitute"]["PASEO_DATA_SCOPE"]: d["spec"]["postBuild"]["substitute"]["TOOLHIVE_URL"]
                for d in ks}
        self.assertEqual({"general": "http://vmcp-mcp.llm-shared.svc.cluster.local:4483/mcp",
                          "private": "http://vmcp-mcp.llm-private.svc.cluster.local:4483/mcp"}, urls)
        self.assertIn("TOOLHIVE_URL: ${TOOLHIVE_URL}\n",
                      (ROOT / "kubernetes/apps/main/llm/paseo/common/helmrelease.yaml").read_text())


class MeminiStaysOutOfToolHive(unittest.TestCase):
    def test_no_gateway_carries_memini(self):
        # Clients connect to their scope's memini directly (like jory's): the
        # gateways' optimizer would hide memory tools behind find_tool, and memini
        # would see ToolHive instead of the client.
        ks = (ROOT / "kubernetes/apps/main/llm/toolhive/ks.yaml").read_text()
        self.assertNotIn("mcp-servers/memini", ks)
        self.assertFalse((ROOT / "kubernetes/apps/main/llm/toolhive/mcp-servers/memini").exists())
        keys = (ROOT / "kubernetes/apps/main/llm/memini/app/externalsecret.yaml").read_text()
        self.assertNotIn("TOOLHIVE", keys)


class HermesIsPrivateOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = build(f"{APPS}/llm/hermes/app")
        cls.browser_docs = build(f"{PLAYWRIGHT}/app")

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
        keys = (ROOT / "kubernetes/apps/main/llm/memini/app/externalsecret.yaml").read_text()
        for holder in ("shared-hermes-reader", "shared-private-paseo-reader"):
            entry = keys[keys.index(f"- name: {holder}\n"):].split("- name:")[1]
            self.assertIn("read_only: true", entry, holder)
            self.assertIn("namespaces: [shared]", entry, holder)
        config = (ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml").read_text()
        server = config[config.index("  general_memory:"):]
        self.assertIn("include: [memory_recall, memory_briefing, memory_get, memory_list, memory_history]", server)
        # The private workshop gets the store's address and its key; dotfiles renders the server.
        release = (ROOT / "kubernetes/apps/main/llm/paseo/private/helmrelease.yaml").read_text()
        self.assertIn("MEMINI_GENERAL_URL: &general-memory http://memini.llm.svc.cluster.local:8081", release)
        self.assertIn("MEMINI_GENERAL_URL: *general-memory", release)
        self.assertIn("key: MEMINI_GENERAL_API_KEY", release)

    def test_egress_is_the_named_services(self):
        # The pod holds private data: everything it may reach is listed here. Who may
        # reach it is its gateway label (test_ingress_labels.py).
        policy = next(d for d in self.docs if d["kind"] == "NetworkPolicy")["spec"]
        self.assertEqual(["Egress"], policy["policyTypes"])
        self.assertNotIn("ingress", policy)
        reach = {(next(iter(peer["podSelector"]["matchLabels"].values())), port["port"])
                 for rule in policy["egress"] for peer in rule["to"] for port in rule["ports"]}
        self.assertEqual({("kube-dns", 53), ("litellm", 4000), ("memini", 8080),
                          ("assistant", 4483),
                          ("playwright", 8931), ("searxng", 8080), ("firecrawl", 3002),
                          ("hermes-sandbox", 2222), ("envoy-external", 10443)}, reach)
        # envoy-external only for Kanidm, the dashboard sign-in's back-channel.
        values = next(d for d in self.docs if d["kind"] == "HelmRelease")["spec"]["values"]
        self.assertEqual([{"ip": "192.168.1.201", "hostnames": ["idm.${SECRET_DOMAIN}"]}],
                         values["defaultPodOptions"]["hostAliases"])
        [assistant] = [rule for rule in policy["egress"] if rule["ports"][0]["port"] == 4483]
        self.assertEqual([{**namespace("llm-private"), **pods(**{"app.kubernetes.io/instance": "assistant"})}],
                         assistant["to"])

    def test_browser_allows_only_hermes_and_public_web(self):
        [browser] = [d["spec"] for d in self.browser_docs if d["kind"] == "CiliumNetworkPolicy"]
        self.assertEqual({"matchLabels": {"app.kubernetes.io/name": "playwright"}}, browser["endpointSelector"])
        self.assertEqual([{"fromEndpoints": [{"matchLabels": {"app.kubernetes.io/name": "hermes-private",
                                                              "assistant.scope": "private"}}],
                           "toPorts": [{"ports": [{"port": "8931", "protocol": "TCP"}]}]}], browser["ingress"])
        dns, web = browser["egress"]
        self.assertEqual([{"matchLabels": {"k8s:io.kubernetes.pod.namespace": "kube-system", "k8s-app": "kube-dns"}}],
                         dns["toEndpoints"])
        [cidr] = web["toCIDRSet"]
        self.assertEqual("0.0.0.0/0", cidr["cidr"])
        self.assertLessEqual({"10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
                              "192.168.0.0/16"}, set(cidr["except"]))
        self.assertEqual([{"ports": [{"port": "80", "protocol": "TCP"}, {"port": "443", "protocol": "TCP"}]}],
                         web["toPorts"])
        self.assertEqual([{"toEntities": ["host", "remote-node"]}], browser["egressDeny"])

    def test_the_browser_asks_before_anything_leaves_and_paseo_has_none(self):
        config = self.docs_config()
        servers = config["mcp_servers"]
        # A server named like a disabled built-in toolset ("browser") would be dropped with it.
        self.assertFalse(set(servers) & set(config["agent"]["disabled_toolsets"]))
        browser = servers["playwright"]
        self.assertEqual("http://playwright.llm.svc.cluster.local:8931/mcp", browser["url"])
        self.assertEqual("full", browser["trust"])
        include = set(browser["tools"]["include"])
        self.assertFalse(include & {"browser_evaluate", "browser_run_code_unsafe", "browser_file_upload"})
        # Acting on a page costs more than the limit: Allow Once, every call. Opening and
        # reading pages runs freely, as web_extract does.
        outbound = {"browser_click", "browser_type", "browser_fill_form",
                    "browser_select_option", "browser_press_key", "browser_handle_dialog"}
        costs = browser["tool_costs"]
        self.assertEqual(outbound, {t for t, c in costs.items() if c != 0})
        self.assertIn("browser_navigate", include)
        self.assertLessEqual(outbound, include)
        # Zero, not absent: a stale entry in Hermes's own config would otherwise fail the server.
        self.assertEqual(0, costs["browser_navigate"])
        self.assertEqual(0, costs["browser_tabs"])
        self.assertGreater(browser["spend_limit"], 0)
        for tool in outbound:
            self.assertGreater(costs[tool]["credits"], browser["spend_limit"])
        # Paseo (ACP) sessions, the Location chat among them, get every server but the browser,
        # and no web toolset: the list is explicit (not the `hermes-acp` bundle, which includes
        # web/search now that the chat has them through the in-cluster backends).
        acp = config["platform_toolsets"]["acp"]
        self.assertEqual(set(servers) - {"playwright"}, set(acp) & set(servers))
        self.assertNotIn("hermes-acp", acp)
        self.assertFalse({"web", "search", "browser", "x_search"} & set(acp))

    def test_web_search_and_extract_go_through_the_in_cluster_backends(self):
        # The pod has no internet egress; search/extraction leave through SearXNG and
        # Firecrawl only, and never through the anonymous SaaS tiers.
        config = self.docs_config()
        web = config["web"]
        self.assertEqual("searxng", web["search_backend"])
        self.assertEqual("firecrawl-rest", web["extract_backend"])
        self.assertFalse(web["keyless_fallback"])
        release = next(d for d in self.docs if d["kind"] == "HelmRelease")
        env = release["spec"]["values"]["controllers"]["main"]["containers"]["hermes"]["env"]
        # Managed, so a second profile gets it too: Hermes hides the pod's env from those.
        self.assertNotIn("SEARXNG_URL", env)
        managed = next(d for d in self.docs if d["metadata"]["name"] == "hermes-config-private")["data"][".env"]
        self.assertIn("SEARXNG_URL=http://searxng.llm.svc.cluster.local:8080\n", managed)
        self.assertIn({"path": "/etc/hermes/.env", "subPath": ".env", "readOnly": True},
                      release["spec"]["values"]["persistence"]["config"]["globalMounts"])
        self.assertEqual("http://firecrawl-api.llm.svc.cluster.local:3002", env["FIRECRAWL_API_URL"])

    def test_web_backends_admit_only_hermes_and_only_the_fetchers_leave(self):
        searxng = build(f"{APPS}/llm/searxng/app")
        [release] = [d for d in searxng if d["kind"] == "HelmRelease"]
        values = release["spec"]["values"]
        # Internet egress comes from the cluster-wide egress-internet label on the pod;
        # the pod reaches nothing else in the cluster.
        self.assertEqual({"policy.home.arpa/egress": "internet"}, values["defaultPodOptions"]["labels"])
        [policy] = [d["spec"] for d in searxng if d["kind"] == "CiliumNetworkPolicy"]
        self.assertEqual({"matchLabels": {"app.kubernetes.io/name": "searxng"}}, policy["endpointSelector"])
        [ingress] = policy["ingress"]
        self.assertEqual([{"matchLabels": {"app.kubernetes.io/name": "hermes-private",
                                           "assistant.scope": "private"}}], ingress["fromEndpoints"])
        self.assertEqual([{"ports": [{"port": "8080", "protocol": "TCP"}]}], ingress["toPorts"])
        # settings.yml renders from a generated secret; JSON format is on for the API.
        [settings] = [d for d in searxng if d["kind"] == "ExternalSecret"]
        rendered = settings["spec"]["target"]["template"]["data"]["settings.yml"]
        self.assertIn("- json", rendered)
        self.assertIn('secret_key: "{{ .password }}"', rendered)
        self.assertIn("limiter: false", rendered)
        self.assertTrue(any(d["kind"] == "Password" for d in searxng))

        firecrawl = build(f"{APPS}/llm/firecrawl/app")
        [frelease] = [d for d in firecrawl if d["kind"] == "HelmRelease"]
        fvalues = frelease["spec"]["values"]
        for controller in ("api", "playwright-service"):
            self.assertEqual({"policy.home.arpa/egress": "internet"},
                             fvalues["controllers"][controller]["pod"]["labels"])
        for controller in ("worker", "nuq-worker", "nuq-postgres"):
            self.assertNotIn("labels", fvalues["controllers"][controller].get("pod", {}))
        api_env = fvalues["controllers"]["api"]["containers"]["app"]["env"]
        self.assertEqual("false", api_env["USE_DB_AUTHENTICATION"])
        self.assertEqual("http://firecrawl-playwright.llm.svc.cluster.local:3000/scrape",
                         api_env["PLAYWRIGHT_MICROSERVICE_URL"])
        [fpolicy] = [d["spec"] for d in firecrawl if d["kind"] == "CiliumNetworkPolicy"]
        self.assertEqual({"matchLabels": {"app.kubernetes.io/name": "firecrawl"}}, fpolicy["endpointSelector"])
        hermes, mcp, intra = fpolicy["ingress"]
        self.assertEqual([{"matchLabels": {"app.kubernetes.io/name": "hermes-private",
                                           "assistant.scope": "private"}}], hermes["fromEndpoints"])
        # The Firecrawl MCP server's stdio pod, which reaches only the private gateways.
        self.assertEqual([{"matchLabels": {"toolhive-name": "firecrawl", "toolhive": "true"}}],
                         mcp["fromEndpoints"])
        for rule in (hermes, mcp):
            self.assertEqual([{"ports": [{"port": "3002", "protocol": "TCP"}]}], rule["toPorts"])
        self.assertEqual([{"matchLabels": {"app.kubernetes.io/name": "firecrawl"}}], intra["fromEndpoints"])

    def test_flux_waits_for_the_web_backends(self):
        hermes = yaml_of(ROOT / APPS / "llm/hermes/ks.yaml")
        for name in ("searxng", "firecrawl"):
            self.assertIn({"name": name, "namespace": "llm"}, hermes["spec"]["dependsOn"])
        llm = yaml_of(ROOT / APPS / "llm/kustomization.yaml")
        self.assertIn(f"./searxng/ks.yaml", llm["resources"])
        self.assertIn(f"./firecrawl/ks.yaml", llm["resources"])

    def test_the_browser_pod_has_room_and_is_watched(self):
        [release] = [d for d in self.browser_docs if d["kind"] == "HelmRelease"]
        values = release["spec"]["values"]
        controller = values["controllers"]["playwright"]
        container = controller["containers"]["app"]
        self.assertEqual("Recreate", controller["strategy"])
        # Chromium crashes on the runtime's 64Mi /dev/shm; the memory volume counts in the limit.
        shm = values["persistence"]["shm"]
        self.assertEqual("emptyDir", shm["type"])
        self.assertEqual("Memory", shm["medium"])
        self.assertIn({"path": "/dev/shm"}, shm["globalMounts"])
        probe = container["probes"]["liveness"]
        self.assertTrue(probe["enabled"])
        self.assertTrue(probe["custom"])
        # Every argument a string: an unquoted ": " turns one into a map the API rejects.
        self.assertTrue(all(isinstance(arg, str) for arg in probe["spec"]["exec"]["command"]))
        self.assertIn("--isolated", container["args"])
        self.assertIn("--allowed-hosts=playwright.llm.svc.cluster.local:8931", container["args"])
        self.assertFalse(values["defaultPodOptions"]["automountServiceAccountToken"])

    def test_flux_waits_for_the_standalone_browser(self):
        [ks] = [d for d in build(f"{APPS}/llm") if d["metadata"]["name"] == "playwright"]
        self.assertEqual("llm", ks["metadata"]["namespace"])
        self.assertEqual(f"./{PLAYWRIGHT}/app", ks["spec"]["path"])
        self.assertEqual([{"apiVersion": "helm.toolkit.fluxcd.io/v2", "kind": "HelmRelease", "name": "playwright",
                           "namespace": "llm"}], ks["spec"]["healthChecks"])
        hermes = yaml_of(ROOT / APPS / "llm/hermes/ks.yaml")
        self.assertIn({"name": "playwright", "namespace": "llm"}, hermes["spec"]["dependsOn"])
        self.assertFalse([d for d in self.docs if d["metadata"]["name"] in {"hermes-browser", "playwright"}])

    def test_workshop_handoffs_ask_every_time_and_bring_no_shell(self):
        # The daemons serve terminals, a browser and schedules too. The assistant gateway
        # passes only lookups and the two tools that start work, which must ask on every call.
        private = build(PRIVATE)
        lookups = ["list_profiles", "list_workspaces", "inspect_workspace", "list_agents", "get_agent_status", "get_agent_activity"]
        starts = ["create_agent", "send_agent_prompt"]
        gateways = {d["metadata"]["name"]: d["spec"]["config"]["aggregation"]["tools"]
                    for d in private if d["kind"] == "VirtualMCPServer"}
        servers = self.docs_config()["mcp_servers"]
        free = servers["tools"]["tools"]["include"]
        ask = servers["tools_ask"]
        for scope in ("general", "private"):
            workload = f"paseo-{scope}"
            with self.subTest(scope=scope):
                [assistant] = [t for t in gateways["assistant"] if t["workload"] == workload]
                self.assertEqual(lookups + starts, assistant["filter"])
                # The private workshops' own gateway must not start agents.
                self.assertEqual([{"workload": workload, "excludeAll": True}],
                                 [t for t in gateways["mcp"] if t["workload"] == workload])
                for prefix in (workload, workload.replace("-", "_")):
                    for tool in lookups:
                        self.assertTrue([p for p in free if fnmatch.fnmatchcase(f"{prefix}_{tool}", p)], tool)
                    for tool in starts:
                        self.assertFalse([p for p in free if fnmatch.fnmatchcase(f"{prefix}_{tool}", p)], tool)
                        # Over the chat's limit from the first call: the answer covers one call, no "always".
                        self.assertGreater(ask["tool_costs"][f"{prefix}_{tool}"]["credits"], ask["spend_limit"])
        self.assertEqual("untrusted", ask["trust"])
        self.assertGreater(ask["spend_limit"], 0)
        # Only through the gateway: no direct server, token or route to the daemons.
        self.assertFalse([s for s in servers.values() if ":6767" in s.get("url", "")])
        self.assertFalse([d for d in self.docs if d["metadata"]["name"] == "hermes-workshops"])
        policy = self.resource_policy(private, "assistant-egress")
        self.assertEqual({"matchLabels": {"app.kubernetes.io/instance": "assistant"}}, policy["podSelector"])
        [rule] = policy["egress"]
        self.assertEqual([6767], [port["port"] for port in rule["ports"]])
        self.assertEqual(["paseo", "paseo-private"], rule["to"][0]["podSelector"]["matchExpressions"][0]["values"])
        ks = (ROOT / "kubernetes/apps/main/llm/paseo/ks.yaml").read_text()
        for host in ("paseo.llm.svc.cluster.local", "paseo-private.llm.svc.cluster.local"):
            self.assertIn("," + host + "\n", ks)  # the daemon refuses a Host it does not know
        for scope in ("general", "private"):
            paseo = yaml_of(ROOT / f"kubernetes/apps/main/llm/paseo/{scope}/config/paseo.json")
            self.assertTrue(paseo["daemon"]["mcpServer"]["enabled"])

    @staticmethod
    def resource_policy(docs, name):
        return next(d["spec"] for d in docs if d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == name)

    def test_internet_is_github_and_the_push_relay_only(self):
        # Plugin installs, which the chat cannot start, and the official app's push relay.
        policy = next(d for d in self.docs if d["kind"] == "CiliumNetworkPolicy")["spec"]
        hosts = {name["matchName"] for rule in policy["egress"] for name in rule.get("toFQDNs", [])}
        self.assertEqual({"github.com", "mobile-push-relay.nousresearch.com"}, hosts)
        self.assertIn("catalog", self.docs_config()["agent"]["disabled_toolsets"])
        self.assertFalse(self.docs_config()["plugins"]["auto_apply"])

    def test_messaging_adapters_are_disabled_and_proxy_is_closed(self):
        release = next(d for d in self.docs if d["kind"] == "HelmRelease")
        container = release["spec"]["values"]["controllers"]["main"]["containers"]["hermes"]
        env = container["env"]
        self.assertFalse([name for name in env if name.startswith(("MATRIX_", "TELEGRAM_"))])
        # A closed proxy: only what NO_PROXY names, in the cluster, goes direct.
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            self.assertEqual("http://127.0.0.1:9", env[name])
        for name in ("NO_PROXY", "no_proxy"):
            self.assertEqual(".svc.cluster.local,.svc,localhost,127.0.0.1,idm.${SECRET_DOMAIN},github.com,"
                             "mobile-push-relay.nousresearch.com", env[name])
        self.assertNotIn("hermes-matrix", {source["secretRef"]["name"] for source in container["envFrom"]})
        self.assertNotIn("hermes-matrix", {d["metadata"]["name"] for d in self.docs if d["kind"] == "ExternalSecret"})
        config = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")
        self.assertEqual("ignore", config["unauthorized_dm_behavior"])
        self.assertFalse(config["platforms"]["matrix"]["enabled"])
        self.assertFalse(config["platforms"]["telegram"]["enabled"])

    def test_the_sandbox_key_is_a_mount_in_the_passwd_home(self):
        values = next(d for d in self.docs if d["kind"] == "HelmRelease")["spec"]["values"]
        main = values["controllers"]["main"]
        # Never in an environment, and OpenSSH reads ~/.ssh from the passwd home (/opt/data).
        for container in main["containers"].values():
            self.assertNotIn("hermes-sandbox-ssh", {source.get("secretRef", {}).get("name")
                                                    for source in container.get("envFrom", [])})
        mount = values["persistence"]["sandbox-ssh"]
        self.assertEqual({"secretName": "hermes-sandbox-ssh", "optional": True, "defaultMode": 0o440,
                          "items": [{"key": "PRIVATE_KEY", "path": "id_ed25519"},
                                    {"key": "KNOWN_HOSTS", "path": "known_hosts"}]},
                         mount["volumeSpec"]["secret"])
        self.assertEqual({"main": {"hermes": [{"path": "/opt/data/.ssh", "readOnly": True}]}},
                         mount["advancedMounts"])

    def test_routines_are_hermes_own_and_the_shell_is_sandboxed(self):
        config = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")
        # Skills, sub-agents and schedules are on: Hermes owns its routines and their jobs.
        # Everything that is a way out stays off; the shell itself is ON but runs over SSH in
        # the hermes-sandbox pod, with no environment passed through.
        off = set(config["agent"]["disabled_toolsets"])
        # code_execution stays off: its scripts can call web_extract back through Hermes.
        self.assertLessEqual({"code_execution", "browser", "computer_use", "x_search"}, off)
        self.assertFalse({"terminal", "file"} & off)
        self.assertEqual({"backend": "ssh",
                          "ssh_host": "hermes-sandbox.llm.svc.cluster.local",
                          "ssh_user": "agent", "ssh_port": 2222,
                          "ssh_key": "/opt/data/.ssh/id_ed25519", "cwd": "/home/agent",
                          "env_passthrough": [], "sync_back_max_bytes": 0}, config["terminal"])
        # Web search/extraction stay on, but only through the in-cluster backends (next test).
        self.assertFalse({"web", "search"} & off)
        self.assertFalse({"skills", "delegation", "cronjob"} & off)
        # Nobody answers a scheduled run, so it must not be able to approve itself.
        self.assertEqual({"mode": "manual", "timeout": 1800, "cron_mode": "deny"}, config["approvals"])
        # The other skill settings live in Hermes's own config; here they would lock it.
        self.assertEqual({"write_approval": False}, config["skills"])
        self.assertEqual(1, config["delegation"]["max_spawn_depth"])
        # Schedules and "today" are on the user's clock, and a routine's message can be answered.
        self.assertEqual("America/Toronto", config["timezone"])
        self.assertTrue(config["cron"]["mirror_delivery"])
        values = next(d for d in self.docs if d["kind"] == "HelmRelease")["spec"]["values"]
        # Nothing of git covers or seeds them: no SOUL.md, no routine, no schedule.
        app = ROOT / "kubernetes/apps/main/llm/hermes/app"
        self.assertFalse((app / "SOUL.md").exists())
        self.assertFalse((app / "routines").exists())
        self.assertFalse({"routine-skills", "soul", "routines"} & set(values["persistence"]))
        # Nothing runs before Hermes or writes to its volume for it.
        self.assertNotIn("initContainers", values["controllers"]["main"])
        self.assertEqual({"hermes", "logs"}, set(values["persistence"]["data"]["advancedMounts"]["main"]))

    def test_git_plugins_are_mounted_read_only_and_enabled(self):
        ours = {"day-review"}  # the rest work around an upstream bug
        plugins = ROOT / "kubernetes/apps/main/llm/hermes/app/plugins"
        folders = {p.name for p in plugins.iterdir()}
        values = next(d for d in self.docs if d["kind"] == "HelmRelease")["spec"]["values"]
        enabled = self.docs_config()["plugins"]["enabled"]
        # In a toolset of its own, saving the tool list in an app can hide the tool.
        self.assertIn('register_tool("day_review", "file",', (plugins / "day-review/__init__.py").read_text())
        for name in folders:
            with self.subTest(name):
                mount = values["persistence"][f"plugin-{name}"]
                self.assertEqual({"main": {"hermes": [{"path": f"/opt/hermes/plugins/{name}", "readOnly": True}]}},
                                 mount["advancedMounts"])
                config_map = next(d for d in self.docs if d["kind"] == "ConfigMap"
                                  and d["metadata"]["name"] == mount["name"])
                data = config_map["data"]
                paths = {i["key"]: i["path"] for i in mount.get("items", [])} or {key: key for key in data}
                files = {str(f.relative_to(plugins / name)): f.read_text()
                         for f in (plugins / name).rglob("*") if f.is_file() and "__pycache__" not in f.parts}
                self.assertEqual(files, {paths[key]: text for key, text in data.items()})
                self.assertIn(f"name: {name}\n", data["plugin.yaml"])
                if name not in ours:
                    self.assertRegex(data["__init__.py"], r"workaround: [\w.-]+/[\w.-]+#\d+")
                off = config_map["metadata"].get("annotations", {}).get("kustomize.toolkit.fluxcd.io/substitute")
                if off != "disabled":
                    self.assertNotIn("${", "".join(data.values()))  # Flux would substitute it
                self.assertIn(name, enabled)

    def test_shared_skills_are_pinned_and_mounted_read_only(self):
        names = {"board", "handbook", "tool-gateway"}
        values = next(d for d in self.docs if d["kind"] == "HelmRelease")["spec"]["values"]
        mount = values["persistence"]["shared-skills"]
        self.assertEqual("configMap", mount["type"])
        self.assertEqual("hermes-shared-skills", mount["name"])
        self.assertEqual([{"path": "/opt/shared-skills", "readOnly": True}], mount["globalMounts"])
        self.assertEqual({name: f"{name}/SKILL.md" for name in names},
                         {item["key"]: item["path"] for item in mount["items"]})

        shared = next(d for d in self.docs if d["kind"] == "ConfigMap"
                      and d["metadata"]["name"] == mount["name"])
        self.assertEqual("disabled", shared["metadata"]["annotations"]["kustomize.toolkit.fluxcd.io/substitute"])
        self.assertEqual(names, set(shared["data"]))
        for name, skill in shared["data"].items():
            self.assertRegex(skill, rf"^---\nname: {name}\n")
        self.assertFalse([d for d in self.docs if d["metadata"]["name"] in {"hermes-skills", "hermes-skills-sync"}])

        app = ROOT / "kubernetes/apps/main/llm/hermes/app"
        generator = next(g for g in yaml_of(app / "kustomization.yaml")["configMapGenerator"]
                         if g["name"] == mount["name"])
        for entry in generator["files"]:
            name, _ = entry.split("=", 1)
            self.assertRegex(entry, rf"^{name}=https://raw\.githubusercontent\.com/h-wb/skills/[0-9a-f]{{40}}/skills/{name}/SKILL\.md$")

    def test_the_wake_up_route_is_one_path_with_its_own_secret(self):
        # Home Assistant posts moments here; the route fires the moment job, which delivers to
        # the Bot Chat.
        webhook = self.docs_config()["platforms"]["webhook"]
        self.assertNotIn("enabled", webhook)  # the secret turns it on; a config key would beat the env
        self.assertEqual(8644, webhook["extra"]["port"])
        routes = webhook["extra"]["routes"]
        self.assertEqual(["moment"], list(routes))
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
        self.assertEqual([{"path": {"type": "Exact", "value": "/webhooks/moment"}}], rules[1]["matches"])
        # Woken by the route through Hermes's own moment job, which delivers to the Bot Chat.
        # The gate is one read-only file: the routines' own scripts sit beside it on the volume.
        mount = values["persistence"]["moment-gate"]
        self.assertEqual({"main": {"hermes": [{"path": f"/data/hermes/scripts/{route['script']}",
                                              "subPath": route["script"], "readOnly": True}]}},
                         mount["advancedMounts"])
        gate = next(d for d in self.docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == mount["name"])
        self.assertEqual({route["script"]}, set(gate["data"]))
        self.assertNotIn("${", gate["data"][route["script"]])  # Flux would substitute it

    def test_the_gate_cools_each_kind_and_limits_the_daily_budget(self):
        script = ROOT / "kubernetes/apps/main/llm/hermes/app/scripts/moment-gate.py"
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


class HermesSandboxIsLockedDown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = build(f"{APPS}/llm/hermes-sandbox/app")

    def test_ingress_only_from_the_assistant_and_no_egress(self):
        [policy] = [d for d in self.docs if d["kind"] == "NetworkPolicy"]
        spec = policy["spec"]
        self.assertEqual({"app.kubernetes.io/name": "hermes-sandbox"}, spec["podSelector"]["matchLabels"])
        self.assertEqual(["Ingress", "Egress"], spec["policyTypes"])
        [rule] = spec["ingress"]
        self.assertEqual([pods(**{"assistant.scope": "private"})], rule["from"])
        self.assertEqual([{"port": 2222, "protocol": "TCP"}], rule["ports"])
        # No egress at all: DNS lookups would be a way to send synced files out.
        self.assertEqual([], spec["egress"])

    def test_non_root_sshd_with_only_its_side_of_the_key(self):
        release = next(d for d in self.docs if d["kind"] == "HelmRelease")
        values = release["spec"]["values"]
        main = values["controllers"]["main"]
        app = main["containers"]["app"]
        self.assertEqual("ghcr.io/h-wb/hermes-sandbox", app["image"]["repository"])
        self.assertNotIn("DIGEST_PENDING", app["image"]["tag"])
        pod = values["defaultPodOptions"]["securityContext"]
        self.assertEqual((True, 1000, 1000), (pod["runAsNonRoot"], pod["runAsUser"], pod["runAsGroup"]))
        self.assertEqual({"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                          "capabilities": {"drop": ["ALL"]}}, app["securityContext"])
        config = yaml_of(ROOT / "kubernetes/apps/main/llm/hermes/app/config.yaml")
        self.assertEqual("agent", config["terminal"]["ssh_user"])
        # The cache again at its path in the Hermes pod, which Hermes may name in a chat.
        hermes = next(d for d in build(f"{APPS}/llm/hermes/app") if d["kind"] == "HelmRelease")["spec"]["values"]
        env = hermes["controllers"]["main"]["containers"]["hermes"]["env"]
        self.assertEqual([{"path": config["terminal"]["cwd"]},
                          {"path": f"{env['HERMES_HOME']}/cache", "subPath": ".hermes/cache", "readOnly": True}],
                         values["persistence"]["home"]["globalMounts"])
        self.assertEqual(f"{config['terminal']['cwd']}:/tmp", env["HERMES_WRITE_SAFE_ROOT"])
        # The image reads both files from /etc/hermes-sandbox/ssh; never the assistant's client key.
        self.assertNotIn("initContainers", main)
        ssh = values["persistence"]["ssh"]
        self.assertEqual(("secret", "hermes-sandbox-ssh"), (ssh["type"], ssh["name"]))
        self.assertEqual([{"key": "HOST_KEY", "path": "ssh_host_ed25519_key", "mode": 0o440},
                          {"key": "PUBLIC_KEY", "path": "authorized_keys", "mode": 0o440}], ssh["items"])
        self.assertEqual([{"path": "/etc/hermes-sandbox/ssh", "readOnly": True}],
                         ssh["advancedMounts"]["main"]["app"])
        self.assertEqual("hermes-sandbox-ssh", main["annotations"]["secret.reloader.stakater.com/reload"])

    def test_the_credential_is_one_bitwarden_item(self):
        [secret] = [d for d in self.docs if d["kind"] == "ExternalSecret"]
        self.assertEqual("hermes-sandbox-ssh", secret["metadata"]["name"])
        self.assertEqual([{"extract": {"key": "hermes-sandbox"}}], secret["spec"]["dataFrom"])
        data = secret["spec"]["target"]["template"]["data"]
        self.assertEqual({"PRIVATE_KEY", "PUBLIC_KEY", "KNOWN_HOSTS", "HOST_KEY", "HOST_KEY_PUB"},
                         set(data))
        self.assertIn("hermes-sandbox.llm.svc.cluster.local]:2222", data["KNOWN_HOSTS"])


if __name__ == "__main__":
    unittest.main()
