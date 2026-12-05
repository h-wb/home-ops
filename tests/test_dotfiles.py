"""components/dotfiles and its pods: the rendered hook, run against scratch homes.

Run with python3 -B -m unittest discover -s tests -p test_dotfiles.py.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/h-wb/dotfiles.git"
MISE = shutil.which("mise")
CLUSTER = (ROOT / "kubernetes/clusters/main/ks.yaml").read_text()
PIN = re.search(r'DOTFILES_REF: "([^"]+)"', CLUSTER).group(1)


def run(*args, text=None, env=None, cwd=ROOT):
    result = subprocess.run(args, input=text, env=env, cwd=cwd, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise AssertionError(f"{args[0]} failed: {result.stderr}")
    return result.stdout


def render(app):
    # What Flux does with ks.yaml: the app path plus spec.components, then
    # strict post-build substitution with the cluster's variables added.
    ks = json.loads(run("yq", "-o=json", "-I=0", ".", f"{app}/ks.yaml"))
    path = (ROOT / ks["spec"]["path"]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "kustomization.yaml").write_text(json.dumps({
            "apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization",
            "resources": [os.path.relpath(path, tmp)],
            "components": [os.path.relpath((path / c).resolve(), tmp) for c in ks["spec"]["components"]],
        }))
        built = run("kustomize", "build", "--load-restrictor=LoadRestrictionsNone", tmp)
    variables = {**ks["spec"]["postBuild"]["substitute"], "SECRET_DOMAIN": "example.com",
                 "DOTFILES_REF": PIN}
    env = {key: os.environ[key] for key in ("HOME", "PATH") if key in os.environ}
    built = run("flux", "envsubst", "--strict", text=built, env={**env, **variables})
    return ks, json.loads(run("yq", "eval-all", "-o=json", "-I=0", "[.]", "-", text=built))


def one(docs, kind, name):
    return next(d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name)


# A stand-in for the dotfiles' apply task: what it was told, at which commit,
# under which saved environment, and the status line the real one leaves.
APPLY_TASK = """
[tasks.apply]
usage = 'flag "--unattended"'
dir = "{{ mise_config_dir }}"  # as the real task: vars.repo
run = \'\'\'
echo "apply unattended={{ usage.unattended }} ref=$DOTFILES_REF head=$(git rev-parse HEAD) $(cat miserc.local.toml)" >> "$HOME/apply.runs"
mkdir -p "$HOME/.local/state" && echo "ok secrets now $(git rev-parse HEAD)" > "$HOME/.local/state/dotfiles.status"
exit "$(cat "$HOME/apply.exit" 2>/dev/null || echo 0)"
\'\'\'
"""


class Hook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, docs = render("kubernetes/apps/main/default/code-server")
        cls.data = one(docs, "ConfigMap", "code-server-dotfiles")["data"]
        cls.hook = cls.data["dotfiles-bootstrap"]

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dotfiles-hook-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.dir = self.home / ".dotfiles"
        # GitHub's stand-in: a dotfiles repo with an apply task.
        self.upstream = self.tmp / "dotfiles"
        self.upstream.mkdir()
        self.url = f"file://{self.upstream}"
        self.git("init", "-q", "-b", "master", cwd=self.upstream)
        (self.upstream / ".gitignore").write_text("*.local.toml\n")
        (self.upstream / "mise.toml").write_text(APPLY_TASK)
        self.ref = self.commit("first")

    def git(self, *args, cwd):
        return run("git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args, cwd=cwd).strip()

    def commit(self, marker):
        (self.upstream / "marker").write_text(marker + "\n")
        self.git("add", "-A", cwd=self.upstream)
        self.git("commit", "-q", "-m", marker, cwd=self.upstream)
        return self.git("rev-parse", "HEAD", cwd=self.upstream)

    def run_hook(self, *args, ref=None):
        self.assertEqual(self.hook.count(URL), 1)
        self.assertEqual(self.hook.count(f"ref={PIN}\n"), 1)
        script = self.tmp / "dotfiles-bootstrap"
        # Real mise and git; only the remote is a local repo, and the pin one of its commits.
        script.write_text(self.hook.replace(URL, self.url).replace(f"ref={PIN}\n", f"ref={ref or self.ref}\n"))
        env = {"HOME": str(self.home), "PATH": f"{Path(MISE).parent}:{os.environ['PATH']}", "MISE_YES": "1",
               "MISE_CONFIG_DIR": "/mise", "MISE_DATA_DIR": "/mise",  # what the mise image sets
               **{f"XDG_{d}_HOME": str(self.home / p) for d, p in
                  (("CONFIG", ".config"), ("DATA", ".local/share"), ("STATE", ".local/state"), ("CACHE", ".cache"))}}
        # From the sandbox: mise walks up from the cwd and would load a real ~/.config/mise.
        result = subprocess.run(["/bin/sh", str(script), *args], capture_output=True, text=True, timeout=120,
                                env=env, cwd=self.home)
        self.assertEqual(result.returncode, 0, result.stderr)  # the pod always starts
        runs = self.home / "apply.runs"
        lines = runs.read_text().splitlines() if runs.exists() else []
        runs.unlink(missing_ok=True)
        return result, lines

    def head(self):
        return self.git("rev-parse", "HEAD", cwd=self.dir)

    def applied(self, ref, head):
        return f'apply unattended=true ref={ref} head={head} env = ["editor-pod"]'

    def test_inputs_are_the_pin_and_the_apps_environment(self):
        self.assertIn(f"ref={PIN}\n", self.hook)
        self.assertIn("env=editor-pod\n", self.hook)
        # A start must leave the checkout clean, or the next one cannot move it.
        self.assertIn("export MISE_LOCKED=1\n", self.hook)

    def test_empty_home_gets_the_pin_the_link_and_the_environment(self):
        self.commit("later")  # the pin, not the default branch's tip
        result, runs = self.run_hook()
        self.assertEqual(self.head(), self.ref)
        self.assertEqual((self.home / ".config/mise").resolve(), self.dir.resolve())
        self.assertEqual(runs, [self.applied(self.ref, self.ref)])
        self.assertEqual(self.git("status", "--porcelain", cwd=self.dir), "")
        # Only the hook's own lines reach the pod's log; mise's go to the volume.
        self.assertEqual(result.stdout.splitlines(), [
            f"dotfiles: {self.ref} at {self.dir}",
            f"dotfiles: ok secrets now {self.ref}; log: {self.home}/.local/state/dotfiles.log"])

    def test_a_new_pin_moves_the_clone_and_an_old_one_moves_back(self):
        self.run_hook()
        new = self.commit("second")
        _, runs = self.run_hook(ref=new)
        self.assertEqual(self.head(), new)
        self.assertEqual(runs, [self.applied(new, new)])
        _, runs = self.run_hook()
        self.assertEqual(self.head(), self.ref)

    def test_a_clone_from_before_the_pin_is_moved_and_keeps_its_branch(self):
        # The old flow's clone: on master, maybe with commits never pushed.
        run("git", "clone", "-q", self.url, str(self.dir))
        (self.dir / "unpushed").write_text("work\n")
        self.git("add", "unpushed", cwd=self.dir)
        self.git("commit", "-q", "-m", "unpushed", cwd=self.dir)
        unpushed = self.head()
        new = self.commit("second")
        _, runs = self.run_hook(ref=new)
        self.assertEqual(self.head(), new)
        self.assertEqual(self.git("rev-parse", "master", cwd=self.dir), unpushed)
        self.assertEqual(runs, [self.applied(new, new)])

    def test_a_local_change_keeps_the_previous_commit_and_says_so(self):
        self.run_hook()
        (self.dir / "marker").write_text("edited\n")
        new = self.commit("second")
        result, runs = self.run_hook(ref=new)
        self.assertIn(f"dotfiles: fetch failed for {new}", result.stdout)
        self.assertEqual(self.head(), self.ref)
        self.assertEqual((self.dir / "marker").read_text(), "edited\n")
        # apply is told the pin, so it reports the run as stale.
        self.assertEqual(runs, [self.applied(new, self.ref)])

    def test_failed_fetch_on_an_empty_home_still_starts_the_pod(self):
        shutil.rmtree(self.upstream)
        result, runs = self.run_hook()
        self.assertEqual(runs, [])
        self.assertIn("dotfiles: fetch failed", result.stdout)
        self.assertIn("nothing to run", result.stdout)

    def test_fetch_and_run_alone(self):
        _, runs = self.run_hook("fetch")
        self.assertEqual(runs, [])
        self.assertEqual(self.head(), self.ref)
        shutil.rmtree(self.upstream)
        _, runs = self.run_hook("run")
        self.assertEqual(runs, [self.applied(self.ref, self.ref)])

    def test_each_start_begins_the_log_and_keeps_the_previous_one(self):
        log = self.home / ".local/state/dotfiles.log"
        self.run_hook()
        first = log.read_text()
        self.run_hook("fetch")
        self.run_hook("run")  # neko's later run adds to its start's log
        self.assertEqual((self.home / ".local/state/dotfiles.log.1").read_text(), first)
        self.assertIn("apply unattended=true", log.read_text())
        self.assertNotIn(first, log.read_text())

    def test_a_hung_step_is_killed_after_its_limit(self):
        # TERM, then KILL a minute later: a child that ignores TERM can't hold the pod.
        self.assertIn("timeout -k 60 600 mise -E", self.hook)
        self.assertIn("timeout -k 60 3300 mise run apply", self.hook)
        self.assertEqual(self.hook.count("timeout -k 60 3300 mise -E"), 1)  # fetch-all

    def test_fetch_all_applies_without_a_run(self):
        # The Paseo pods: no secrets, so the fetch applies everything.
        result, runs = self.run_hook("fetch-all")
        self.assertEqual(runs, [])
        self.assertEqual(self.head(), self.ref)
        self.assertEqual((self.home / ".config/mise").resolve(), self.dir.resolve())
        self.assertEqual(result.stdout.splitlines(), [f"dotfiles: {self.ref} at {self.dir}, applied"])
        # Its flags reach mise: private's --skip, here one mise rejects.
        result, _ = self.run_hook("fetch-all", "--no-such-flag")
        self.assertIn("dotfiles: bootstrap did not complete; starting anyway", result.stdout)

    def test_failed_apply_still_starts_the_pod(self):
        (self.home / "apply.exit").write_text("3\n")
        result, _ = self.run_hook()
        self.assertIn("starting anyway", result.stdout)

    def test_the_component_ships_only_the_hook(self):
        self.assertEqual(list(self.data), ["dotfiles-bootstrap"])


class Pods(unittest.TestCase):
    def test_code_server(self):
        ks, docs = render("kubernetes/apps/main/default/code-server")
        self.assertEqual(ks["spec"]["postBuild"]["substitute"]["DOTFILES_ENV"], "editor-pod")
        release = one(docs, "HelmRelease", "code-server")
        values = release["spec"]["values"]
        controller = values["controllers"]["code-server"]
        init = controller["initContainers"]["bootstrap"]
        self.assertEqual(init["command"], ["/bin/sh", "/opt/dotfiles/dotfiles-bootstrap"])
        # mise from its image in both containers, first on PATH: the shims point at it.
        self.assertEqual(values["persistence"]["mise"]["globalMounts"], [{"path": "/opt/mise", "readOnly": True}])
        self.assertTrue(init["env"]["PATH"].startswith("/opt/mise/usr/local/bin:"))
        mount = values["persistence"]["dotfiles"]
        self.assertEqual(mount["name"], "code-server-dotfiles")
        self.assertEqual(mount["advancedMounts"]["code-server"]["bootstrap"][0]["path"], "/opt/dotfiles")
        # A new pin changes the hook's ConfigMap; Reloader rolls the pod.
        self.assertEqual(controller["annotations"]["reloader.stakater.com/auto"], "true")
        app = controller["containers"]["app"]
        self.assertNotIn("--disable-workspace-trust", app["args"])
        # It opens the folder the dotfiles' repo list fills, never one repo.
        self.assertEqual([arg for arg in app["args"] if arg.startswith("/")], ["/home/coder/Repositories"])
        for container in (app, init):
            self.assertEqual(container["envFrom"], [{"secretRef": {"name": "code-server-secret", "optional": True}}])
        template = one(docs, "ExternalSecret", "code-server")["spec"]["target"]["template"]["data"]
        self.assertEqual(list(template), ["PROTON_PASS_TOKEN"])
        self.assertFalse(values["defaultPodOptions"]["automountServiceAccountToken"])
        self.assertEqual(controller["strategy"], "Recreate")

    def test_neko(self):
        ks, docs = render("kubernetes/apps/main/default/neko")
        self.assertEqual(ks["spec"]["postBuild"]["substitute"]["DOTFILES_ENV"], "desktop-pod")
        values = one(docs, "HelmRelease", "neko")["spec"]["values"]
        controller = values["controllers"]["neko"]
        app = controller["containers"]["app"]
        # Fetched before the desktop starts, as the desktop's own user. The neko
        # image has no git, so the fetch runs in a pinned git image.
        init = controller["initContainers"]["dotfiles"]
        self.assertEqual(init["command"], ["/bin/sh", "/opt/dotfiles/dotfiles-bootstrap", "fetch"])
        self.assertEqual(init["image"]["repository"], "ghcr.io/jdx/mise")
        # The session's run uses the same mise, from the image mounted in the app.
        self.assertEqual(values["persistence"]["mise"]["image"], init["image"])
        self.assertEqual(values["persistence"]["mise"]["advancedMounts"]["neko"]["app"],
                         [{"path": "/opt/mise", "readOnly": True}])
        self.assertTrue(app["env"]["PATH"].startswith("/opt/mise/usr/local/bin:"))
        self.assertEqual((init["securityContext"]["runAsUser"], init["env"]["HOME"]), (1000, "/home/neko"))
        self.assertEqual(values["persistence"]["home"]["globalMounts"], [{"path": "/home/neko"}])
        mounts = values["persistence"]["dotfiles"]
        self.assertEqual(mounts["name"], "neko-dotfiles")
        self.assertEqual(mounts["advancedMounts"]["neko"]["dotfiles"], [{"path": "/opt/dotfiles", "readOnly": True}])
        self.assertEqual(mounts["advancedMounts"]["neko"]["app"], [{"path": "/opt/dotfiles", "readOnly": True}])
        # Step 2 in the app container, once per start: one supervisord program
        # beside the image's own, as the desktop's user, after X and to the pod's log.
        supervisord = values["persistence"]["supervisord"]
        self.assertEqual(supervisord["name"], "neko-supervisord")
        self.assertEqual(supervisord["advancedMounts"]["neko"]["app"], [
            {"path": "/etc/neko/supervisord/dotfiles.conf", "readOnly": True, "subPath": "dotfiles.conf"}])
        conf = one(docs, "ConfigMap", "neko-supervisord")["data"]["dotfiles.conf"]
        program = dict(line.split("=", 1) for line in conf.splitlines() if "=" in line and not line.startswith(";"))
        self.assertEqual(program["command"], "/bin/sh /opt/dotfiles/dotfiles-bootstrap run")
        self.assertEqual(program["user"], "%(ENV_USER)s")
        self.assertIn('DISPLAY="%(ENV_DISPLAY)s"', program["environment"])
        self.assertEqual((program["autorestart"], program["startsecs"]), ("false", "0"))
        self.assertTrue(300 < int(program["priority"]) < 500)  # after X, before Plasma
        self.assertEqual((program["stdout_logfile"], program["stdout_logfile_maxbytes"]), ("/dev/fd/1", "0"))
        self.assertNotIn("xdg", json.dumps(values))
        self.assertNotIn("provision", values["persistence"])
        self.assertFalse(any("provision" in d["metadata"]["name"] for d in docs))
        self.assertEqual(controller["annotations"]["reloader.stakater.com/auto"], "true")


class Pin(unittest.TestCase):
    def test_pods_follow_master_and_renovate_leaves_it(self):
        self.assertEqual(PIN, "master")
        self.assertNotIn("h-wb/dotfiles", (ROOT / ".renovaterc.json5").read_text())

    def test_every_consumer_reads_the_pin(self):
        # Nothing else in kubernetes/ names a dotfiles commit or fetches the
        # dotfiles another way.
        users = {}
        for path in (ROOT / "kubernetes").rglob("*"):
            if path.is_file() and path.suffix not in (".md",):
                text = path.read_text(errors="ignore")
                if "github.com/h-wb/dotfiles" in text:
                    users[str(path.relative_to(ROOT))] = text
        self.assertEqual(sorted(users), ["kubernetes/components/dotfiles/dotfiles-bootstrap"])
        self.assertIn("ref=${DOTFILES_REF}", users["kubernetes/components/dotfiles/dotfiles-bootstrap"])
        for text in users.values():
            self.assertEqual(re.findall(r"\b[0-9a-f]{40}\b", text), [])


if __name__ == "__main__":
    unittest.main()
