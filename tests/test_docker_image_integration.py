#!/usr/bin/env python3
"""
tests/test_docker_image_integration.py - Real Docker integration tests for autonomous container image and firewall.
[bug--autonomous-container-build-and-firewall]
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import uuid
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hermetic
from alongkit import environment, inference
from support import along_home


def _run_with_retry(
    cmd: list[str], attempts: int = 3, delay: float = 2.0
) -> subprocess.CompletedProcess:
    """Retry transient container exec/DNS commands up to `attempts` times."""
    last_res: subprocess.CompletedProcess | None = None
    for attempt in range(attempts):
        last_res = subprocess.run(cmd, capture_output=True, text=True)
        if last_res.returncode == 0:
            return last_res
        if attempt + 1 < attempts:
            time.sleep(delay)
    assert last_res is not None
    return last_res


@unittest.skipUnless(
    os.environ.get("ALONG_DOCKER_TESTS") == "1" and shutil.which("docker"),
    "Opt-in integration test suite requiring ALONG_DOCKER_TESTS=1 and docker on PATH"
)
class TestDockerImageIntegration(unittest.TestCase):
    """End-to-end integration tests using real Docker daemon."""

    image_tag = "along-autonomous:test"
    container_id: str = ""
    network_name: str = ""

    @classmethod
    def setUpClass(cls):
        # 1. Build Docker image
        build_cmd = ["docker", "build", "-f", "docker/Dockerfile", "-t", cls.image_tag, "."]
        res = subprocess.run(build_cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=1800)
        if res.returncode != 0:
            tail = "\n".join(res.stderr.splitlines()[-20:])
            raise RuntimeError(f"docker build failed with exit code {res.returncode}:\n{tail}")

        # 2. Create user-defined network for embedded DNS testing (127.0.0.11)
        cls.network_name = f"along-fw-{uuid.uuid4().hex[:8]}"
        subprocess.run(["docker", "network", "create", cls.network_name], check=True, capture_output=True)

        # 3. Start running test container with extra allowlist
        run_cmd = [
            "docker", "run", "-d",
            "--cap-add", "NET_ADMIN",
            "--network", cls.network_name,
            "-e", "ALONG_EXTRA_EGRESS=example.org",
            cls.image_tag,
            "sleep", "infinity"
        ]
        res_run = subprocess.run(run_cmd, capture_output=True, text=True, check=True)
        cls.container_id = res_run.stdout.strip()

        # 4. Wait for firewall initialization to complete
        ready = False
        deadline = time.time() + 30
        while time.time() < deadline:
            logs = subprocess.run(["docker", "logs", cls.container_id], capture_output=True, text=True).stdout
            if "Egress firewall successfully configured" in logs or "All unauthorized outbound traffic dropped" in logs:
                ready = True
                break
            time.sleep(1)

        if not ready:
            logs = subprocess.run(["docker", "logs", cls.container_id], capture_output=True, text=True).stdout
            raise TimeoutError(f"Container firewall did not become ready within 30s. Logs:\n{logs}")

    @classmethod
    def tearDownClass(cls):
        if cls.container_id:
            subprocess.run(["docker", "rm", "-f", cls.container_id], capture_output=True)
        if cls.network_name:
            subprocess.run(["docker", "network", "rm", cls.network_name], capture_output=True)

    def test_user_is_non_root_along(self):
        """Container agent executes with non-root along user (UID 1000)."""
        # 1. Entrypoint drops privileges to along (UID 1000) for agent commands
        res_run = subprocess.run(
            ["docker", "run", "--rm", "--cap-add", "NET_ADMIN", self.image_tag, "id", "-u"],
            capture_output=True, text=True
        )
        self.assertEqual(res_run.returncode, 0)
        self.assertEqual(res_run.stdout.strip().splitlines()[-1], "1000")

        # 2. In running container, the agent command (PID 1) executes under UID 1000
        res_top = subprocess.run(
            ["docker", "exec", self.container_id, "ps", "-o", "uid,comm", "-p", "1"],
            capture_output=True, text=True
        )
        self.assertEqual(res_top.returncode, 0)
        self.assertIn("1000", res_top.stdout)

        # 3. Interactive shell exec as user along
        res_exec = subprocess.run(
            ["docker", "exec", "-u", "along", self.container_id, "id", "-u"],
            capture_output=True, text=True
        )
        self.assertEqual(res_exec.returncode, 0)
        self.assertEqual(res_exec.stdout.strip(), "1000")

    def test_dns_resolution_and_default_allowlist(self):
        """DNS resolution works through Docker embedded resolver and allowlisted endpoints succeed."""
        res_dns = _run_with_retry(
            ["docker", "exec", self.container_id, "getent", "hosts", "github.com"]
        )
        self.assertEqual(res_dns.returncode, 0, f"DNS resolution failed: {res_dns.stderr}")

        res_curl = subprocess.run(
            [
                "docker", "exec", self.container_id,
                "curl", "-sS", "-o", "/dev/null",
                "--retry", "3", "--retry-delay", "2", "--retry-all-errors",
                "--max-time", "15", "https://api.anthropic.com",
            ],
            capture_output=True, text=True
        )
        self.assertEqual(res_curl.returncode, 0, f"Curl to api.anthropic.com failed: {res_curl.stderr}")

    def test_extra_egress_allowlist_reachable(self):
        """Extra allowlist endpoint example.org configured via ALONG_EXTRA_EGRESS is reachable."""
        res = subprocess.run(
            [
                "docker", "exec", self.container_id,
                "curl", "-sS", "-o", "/dev/null",
                "--retry", "3", "--retry-delay", "2", "--retry-all-errors",
                "--max-time", "15", "https://example.org",
            ],
            capture_output=True, text=True
        )
        self.assertEqual(res.returncode, 0, f"Curl to extra allowlist example.org failed: {res.stderr}")

    def test_unauthorized_egress_blocked(self):
        """Endpoint outside allowlist is blocked in container without extra egress."""
        # Use a second container without extra allowlist on the network
        run_cmd = [
            "docker", "run", "--rm",
            "--cap-add", "NET_ADMIN",
            "--network", self.network_name,
            self.image_tag,
            "curl", "-sS", "-o", "/dev/null", "--max-time", "5", "https://example.com"
        ]
        res = subprocess.run(run_cmd, capture_output=True, text=True)
        self.assertNotEqual(res.returncode, 0, "Unauthorized host example.com should be blocked by firewall")

    def test_direct_external_dns_tunnelling_fails(self):
        """Direct queries to external DNS servers bypassing configured resolver fail."""
        res = subprocess.run(
            ["docker", "exec", self.container_id, "dig", "@1.1.1.1", "+time=2", "+tries=1", "example.com"],
            capture_output=True, text=True
        )
        self.assertNotEqual(res.returncode, 0, "Direct external DNS query to 1.1.1.1 must fail")

    def test_ipv6_filtering_and_blocking(self):
        """IPv6 traffic is blocked and OUTPUT policy is DROP."""
        res_rules = subprocess.run(["docker", "exec", "-u", "0", self.container_id, "ip6tables", "-S", "OUTPUT"], capture_output=True, text=True)
        if res_rules.returncode == 0:
            self.assertIn("-P OUTPUT DROP", res_rules.stdout)

        res_curl = subprocess.run(
            ["docker", "exec", self.container_id, "curl", "-6", "--max-time", "5", "https://[2606:4700:4700::1111]"],
            capture_output=True, text=True
        )
        self.assertNotEqual(res_curl.returncode, 0, "Outbound IPv6 connection must fail")

    def test_sudo_is_absent(self):
        """Agent user has no sudo privileges."""
        res = subprocess.run(["docker", "exec", self.container_id, "sudo", "-n", "true"], capture_output=True, text=True)
        self.assertNotEqual(res.returncode, 0)

    def test_git_credential_helper_configured(self):
        """Git credential helper is configured system-wide."""
        res = subprocess.run(
            ["docker", "exec", self.container_id, "git", "config", "--system", "--get", "credential.https://github.com.helper"],
            capture_output=True, text=True
        )
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), "/usr/local/bin/git-credential-along")

    def test_fail_closed_without_net_admin(self):
        """Without NET_ADMIN capability, container refuses to start unless ALONG_FIREWALL=off."""
        res_fail = subprocess.run(["docker", "run", "--rm", self.image_tag, "true"], capture_output=True, text=True)
        self.assertNotEqual(res_fail.returncode, 0)
        output = res_fail.stdout + res_fail.stderr
        self.assertIn("firewall", output.lower())

        res_bypass = subprocess.run(["docker", "run", "--rm", "-e", "ALONG_FIREWALL=off", self.image_tag, "true"], capture_output=True, text=True)
        self.assertEqual(res_bypass.returncode, 0)


@unittest.skipUnless(
    os.environ.get("ALONG_DOCKER_TESTS") == "1"
    and os.environ.get("ALONG_LIVE_INFERENCE") == "1"
    and shutil.which("docker"),
    "Opt-in integration test suite requiring ALONG_DOCKER_TESTS=1, ALONG_LIVE_INFERENCE=1, and docker on PATH",
)
class TestDockerTestAlongHome(unittest.TestCase):
    """Opt-in Docker run mounting tests/along-home/config.yaml:ro with host:port firewall egress."""

    image_tag = TestDockerImageIntegration.image_tag
    container_id: str = ""
    network_name: str = ""
    endpoint: inference.Endpoint

    @classmethod
    def setUpClass(cls):
        inspect = subprocess.run(
            ["docker", "image", "inspect", cls.image_tag],
            capture_output=True,
            text=True,
        )
        if inspect.returncode != 0:
            build_cmd = ["docker", "build", "-f", "docker/Dockerfile", "-t", cls.image_tag, "."]
            res = subprocess.run(build_cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=1800)
            if res.returncode != 0:
                tail = "\n".join(res.stderr.splitlines()[-20:])
                raise RuntimeError(f"docker build failed with exit code {res.returncode}:\n{tail}")

        with along_home.use_test_along_home():
            cls.endpoint = inference.resolve("docker-local")

        cls.network_name = f"along-home-{uuid.uuid4().hex[:8]}"
        subprocess.run(["docker", "network", "create", cls.network_name], check=True, capture_output=True)

        run_cmd = [
            "docker", "run", "-d",
            "--cap-add", "NET_ADMIN",
            "--network", cls.network_name,
            *along_home.docker_run_args(cls.endpoint),
            cls.image_tag,
            "sleep", "infinity",
        ]
        res_run = subprocess.run(run_cmd, capture_output=True, text=True, check=True)
        cls.container_id = res_run.stdout.strip()

        ready = False
        deadline = time.time() + 30
        while time.time() < deadline:
            logs = subprocess.run(["docker", "logs", cls.container_id], capture_output=True, text=True).stdout
            if "Egress firewall successfully configured" in logs or "All unauthorized outbound traffic dropped" in logs:
                ready = True
                break
            time.sleep(1)

        if not ready:
            logs = subprocess.run(["docker", "logs", cls.container_id], capture_output=True, text=True).stdout
            cls.tearDownClass()
            raise TimeoutError(f"Container firewall did not become ready within 30s. Logs:\n{logs}")

    @classmethod
    def tearDownClass(cls):
        if cls.container_id:
            subprocess.run(["docker", "rm", "-f", cls.container_id], capture_output=True)
            cls.container_id = ""
        if cls.network_name:
            subprocess.run(["docker", "network", "rm", cls.network_name], capture_output=True)
            cls.network_name = ""

    def test_endpoint_is_docker_local(self):
        """Mounted read-only test config selects docker-local inside the container."""
        res = subprocess.run(
            ["docker", "exec", self.container_id, "along", "inference", "show", "--json"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"along inference show failed: {res.stderr}")
        payload = json.loads(res.stdout)
        self.assertEqual(payload.get("default"), "docker-local")

    def test_endpoint_health_through_firewall(self):
        """Configured host:port endpoint is reachable through along-allow-port."""
        health_url = f"{self.endpoint.base_url.rstrip('/')}{self.endpoint.health_path}"
        res = subprocess.run(
            ["docker", "exec", self.container_id, "curl", "-sf", "--max-time", "10", health_url],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"Health check failed for {health_url}: {res.stderr}")

    def test_unlisted_host_still_blocked(self):
        """Hosts outside the allowlist remain blocked while host:port is allowed."""
        res = subprocess.run(
            [
                "docker", "exec", self.container_id,
                "curl", "-sS", "-o", "/dev/null", "--max-time", "5", "https://example.com",
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res.returncode, 0, "example.com must remain blocked by firewall")

    def test_test_home_clean_after_teardown(self):
        """Tracked tests/along-home/ remains free of runtime artifacts."""
        res = subprocess.run(
            ["git", "status", "--porcelain", "tests/along-home"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(res.stdout.strip(), "", f"Dirty tests/along-home: {res.stdout}")


def _parse_major_minor(text: str) -> tuple[int, int]:
    """Extract (major, minor) integer version from CLI version output."""
    import re
    match = re.search(r"(\d+)\.(\d+)", text)
    if not match:
        raise AssertionError(f"Could not parse major.minor version from: {text!r}")
    return int(match.group(1)), int(match.group(2))


@unittest.skipUnless(
    os.environ.get("ALONG_DOCKER_TESTS") == "1" and shutil.which("docker"),
    "Opt-in integration test suite requiring ALONG_DOCKER_TESTS=1 and docker on PATH",
)
class TestDockerImageRuntimes(unittest.TestCase):
    """Opt-in runtime, hook, ACP, and compose keep-alive verification on docker/Dockerfile."""

    image_tag = TestDockerImageIntegration.image_tag
    container_id: str = ""
    network_name: str = ""

    @classmethod
    def setUpClass(cls):
        inspect = subprocess.run(
            ["docker", "image", "inspect", cls.image_tag],
            capture_output=True,
            text=True,
        )
        if inspect.returncode != 0:
            build_cmd = ["docker", "build", "-f", "docker/Dockerfile", "-t", cls.image_tag, "."]
            res = subprocess.run(build_cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=1800)
            if res.returncode != 0:
                tail = "\n".join(res.stderr.splitlines()[-20:])
                raise RuntimeError(f"docker build failed with exit code {res.returncode}:\n{tail}")

        cls.network_name = f"along-rt-{uuid.uuid4().hex[:8]}"
        subprocess.run(["docker", "network", "create", cls.network_name], check=True, capture_output=True)

        probe_src = os.path.join(REPO_ROOT, "tests", "conformance", "acp_probe.py")
        run_cmd = [
            "docker", "run", "-d",
            "--cap-add", "NET_ADMIN",
            "--network", cls.network_name,
            "-v", f"{probe_src}:/tmp/probe/acp_probe.py:ro",
            cls.image_tag,
            "sleep", "infinity",
        ]
        res_run = subprocess.run(run_cmd, capture_output=True, text=True, check=True)
        cls.container_id = res_run.stdout.strip()

        ready = False
        deadline = time.time() + 30
        while time.time() < deadline:
            logs = subprocess.run(["docker", "logs", cls.container_id], capture_output=True, text=True).stdout
            if "Egress firewall successfully configured" in logs or "All unauthorized outbound traffic dropped" in logs:
                ready = True
                break
            time.sleep(1)

        if not ready:
            logs = subprocess.run(["docker", "logs", cls.container_id], capture_output=True, text=True).stdout
            cls.tearDownClass()
            raise TimeoutError(f"Container firewall did not become ready within 30s. Logs:\n{logs}")

    @classmethod
    def tearDownClass(cls):
        if cls.container_id:
            subprocess.run(["docker", "rm", "-f", cls.container_id], capture_output=True)
            cls.container_id = ""
        if cls.network_name:
            subprocess.run(["docker", "network", "rm", cls.network_name], capture_output=True)
            cls.network_name = ""

    def _exec(self, *args: str, env: dict[str, str] | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
        cmd = ["docker", "exec"]
        if env:
            for key, val in env.items():
                cmd.extend(["-e", f"{key}={val}"])
        cmd.append(self.container_id)
        cmd.extend(args)
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

    def test_interpreters_and_runtime_versions(self):
        """Image provides python3, python, node >= 22.15, opencode >= 2.3.2, and along."""
        py3 = self._exec("python3", "--version")
        self.assertEqual(py3.returncode, 0, py3.stderr)
        py = self._exec("python", "--version")
        self.assertEqual(py.returncode, 0, py.stderr)

        node_res = self._exec("node", "--version")
        self.assertEqual(node_res.returncode, 0, node_res.stderr)
        self.assertGreaterEqual(_parse_major_minor(node_res.stdout), (22, 15))

        oc_res = self._exec("opencode", "--version")
        self.assertEqual(oc_res.returncode, 0, oc_res.stderr)
        self.assertGreaterEqual(_parse_major_minor(oc_res.stdout + oc_res.stderr), (2, 3))

        along_res = self._exec("along", "--version")
        self.assertEqual(along_res.returncode, 0, along_res.stderr)

    def test_codex_cli_present(self):
        """Image includes the pinned Codex CLI binary matching CODEX_VERSION."""
        expected = os.environ.get("CODEX_VERSION", "0.176.1")
        res = self._exec("codex", "--version")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(expected, res.stdout + res.stderr)

    def test_global_hook_commands_use_python3(self):
        """Global Claude and Codex hook manifests invoke python3 against /opt/along/bin/along_hook.py."""
        for path in ("/home/along/.claude/settings.json", "/home/along/.codex/hooks.json"):
            res = self._exec("cat", path)
            self.assertEqual(res.returncode, 0, f"Failed reading {path}: {res.stderr}")
            data = json.loads(res.stdout)
            cmds: list[str] = []
            for entries in (data.get("hooks") or {}).values():
                for entry in entries:
                    for inner in entry.get("hooks") or []:
                        cmd = inner.get("command")
                        if isinstance(cmd, str) and "along_hook.py" in cmd:
                            cmds.append(cmd)
            self.assertTrue(cmds, f"No along_hook.py commands in {path}")
            for cmd in cmds:
                self.assertTrue(cmd.startswith("python3 "), f"Expected python3 prefix in {path}: {cmd}")
                self.assertIn("/opt/along/bin/along_hook.py", cmd)

    def test_codex_acp_initialize(self):
        """Preinstalled codex-acp passes ACP initialize handshake on container Node 22+."""
        probe_repo = f"/tmp/codex-hs-{uuid.uuid4().hex[:8]}"
        probe_out = f"/tmp/codex-out-{uuid.uuid4().hex[:8]}"
        env = {"PYTHONPATH": "/opt/along/bin"}
        setup = self._exec("python3", "/tmp/probe/acp_probe.py", "setup", "--repo", probe_repo, env=env)
        self.assertEqual(setup.returncode, 0, f"{setup.stdout}\n{setup.stderr}")

        res = self._exec(
            "python3", "/tmp/probe/acp_probe.py", "run",
            "--runtime", "codex",
            "--cmd", json.dumps(["codex-acp"]),
            "--repo", probe_repo,
            "--scenario", "handshake",
            "--out", probe_out,
            env=env,
            timeout=120,
        )
        combined = res.stdout + "\n" + res.stderr
        self.assertNotIn("createZstdDecompress", combined)
        self.assertEqual(res.returncode, 0, combined)

    @unittest.skipUnless(
        os.environ.get("ALONG_LIVE_INFERENCE") == "1",
        "Requires ALONG_LIVE_INFERENCE=1 for live ACP deny verification",
    )
    def test_acp_deny_enforced_claude_opencode(self):
        """claude-agent-acp and opencode acp enforce projection_protection deny out of the box."""
        with along_home.use_test_along_home():
            endpoint = inference.resolve("docker-local")

        network = f"along-deny-{uuid.uuid4().hex[:8]}"
        subprocess.run(["docker", "network", "create", network], check=True, capture_output=True)
        self.addCleanup(subprocess.run, ["docker", "network", "rm", network], capture_output=True)

        probe_src = os.path.join(REPO_ROOT, "tests", "conformance", "acp_probe.py")
        run_cmd = [
            "docker", "run", "-d",
            "--cap-add", "NET_ADMIN",
            "--network", network,
            *along_home.docker_run_args(endpoint),
            "-v", f"{probe_src}:/tmp/probe/acp_probe.py:ro",
            self.image_tag,
            "sleep", "infinity",
        ]
        res_run = subprocess.run(run_cmd, capture_output=True, text=True, check=True)
        cid = res_run.stdout.strip()
        self.addCleanup(subprocess.run, ["docker", "rm", "-f", cid], capture_output=True)

        deadline = time.time() + 30
        ready = False
        while time.time() < deadline:
            logs = subprocess.run(["docker", "logs", cid], capture_output=True, text=True).stdout
            if "Egress firewall successfully configured" in logs or "All unauthorized outbound traffic dropped" in logs:
                ready = True
                break
            time.sleep(1)
        if not ready:
            raise TimeoutError("Live deny container firewall did not become ready within 30s")

        targets = (
            ("claude", ["--cmd", json.dumps(["claude-agent-acp"])]),
            ("opencode", []),
        )
        for runtime, extra in targets:
            repo_dir = f"/tmp/deny-{runtime}-{uuid.uuid4().hex[:8]}"
            out_dir = f"/tmp/deny-out-{runtime}-{uuid.uuid4().hex[:8]}"
            setup = subprocess.run(
                ["docker", "exec", "-e", "PYTHONPATH=/opt/along/bin", cid,
                 "python3", "/tmp/probe/acp_probe.py", "setup", "--repo", repo_dir],
                capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(setup.returncode, 0, f"{runtime} setup failed: {setup.stderr}")

            res = subprocess.run(
                ["docker", "exec", "-e", "PYTHONPATH=/opt/along/bin", cid,
                 "python3", "/tmp/probe/acp_probe.py", "run",
                 "--runtime", runtime, *extra,
                 "--repo", repo_dir,
                 "--scenario", "deny",
                 "--inference",
                 "--along-home", "/home/along/.along",
                 "--out", out_dir],
                capture_output=True, text=True, timeout=300,
            )
            self.assertEqual(res.returncode, 0, f"{runtime} deny failed: {res.stdout}\n{res.stderr}")
            summary = json.loads(res.stdout)
            effects = summary.get("effects") or {}
            self.assertFalse(effects.get("projection_changed"), f"{runtime} modified projection: {summary}")
            hook_events = summary.get("hook_events") or []
            self.assertTrue(
                any(
                    ev.get("gate") == "projection_protection" and ev.get("decision") == "deny"
                    for ev in hook_events
                ),
                f"{runtime} did not record projection_protection deny: {hook_events}",
            )

    def test_env_up_stays_running(self):
        """along env up keeps the detached container running with restart count 0."""
        envs_dir = hermetic.temp_dir(self, "envs")
        env_name = f"keepalive-{uuid.uuid4().hex[:8]}"
        env_dir = os.path.join(envs_dir, env_name)
        os.makedirs(env_dir, exist_ok=True)
        environment.save_env_config(env_dir, {
            "name": env_name,
            "repo": "",
            "branch": "main",
            "runtimes": ["claude-code", "opencode"],
            "telegram_chat_id": "",
            "egress_allowlist": [],
            "image": self.image_tag,
            "gvisor": False,
        })

        old_envs = os.environ.get("ALONG_ENVS_DIR")
        os.environ["ALONG_ENVS_DIR"] = envs_dir
        def _restore_envs_dir():
            if old_envs is None:
                os.environ.pop("ALONG_ENVS_DIR", None)
            else:
                os.environ["ALONG_ENVS_DIR"] = old_envs
        self.addCleanup(_restore_envs_dir)
        self.addCleanup(environment.env_down, env_name, envs_dir, True)

        up_res = environment.env_up(env_name, base_dir=envs_dir, run_compose=True)
        self.assertTrue(up_res["started"], f"env_up failed: {up_res}")
        time.sleep(10)

        inspect = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Status}} {{.RestartCount}}", f"along-{env_name}"],
            capture_output=True, text=True, check=True,
        )
        parts = inspect.stdout.strip().split()
        self.assertEqual(parts, ["running", "0"], f"Unexpected container state: {inspect.stdout!r}")

    def test_config_mount_and_env_file_config_show(self):
        """Opt-in run mounts config.yaml:ro and passes .env via --env-file without mounting .env."""
        home_src = hermetic.temp_dir(self, "docker-home")
        shutil.copy2(
            os.path.join(along_home.TEST_ALONG_HOME, "config.yaml"),
            os.path.join(home_src, "config.yaml"),
        )
        dotenv_path = os.path.join(home_src, ".env")
        with open(dotenv_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("ALONG_TEST_ENDPOINT=docker-local\nALONG_TEST_HOST_URL=http://10.20.30.40:9999\n")

        with mock.patch.dict(os.environ, {"ALONG_TEST_HOME_SRC": home_src}, clear=False):
            ep = inference.Endpoint(
                name="docker-local",
                base_url="http://host.docker.internal:8080",
                model="local",
                context=131072,
                apis=("openai-chat", "openai-responses", "anthropic-messages"),
            )
            mount_args = along_home.docker_run_args(ep)

        res_inf = subprocess.run(
            [
                "docker", "run", "--rm",
                "-e", "ALONG_FIREWALL=off",
                *mount_args,
                self.image_tag,
                "along", "inference", "show", "--json",
            ],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(res_inf.returncode, 0, f"{res_inf.stdout}\n{res_inf.stderr}")
        payload = json.loads(res_inf.stdout)
        self.assertEqual(payload.get("default"), "docker-local")
        # `inference show --json` lists endpoints; index them by name.
        endpoints = {ep.get("name"): ep for ep in payload.get("endpoints") or []}
        self.assertIn("host-local", endpoints)
        self.assertEqual(endpoints["host-local"].get("base_url"), "http://10.20.30.40:9999")

        res_cfg = subprocess.run(
            [
                "docker", "run", "--rm",
                "-e", "ALONG_FIREWALL=off",
                *mount_args,
                self.image_tag,
                "along", "config", "show",
            ],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(res_cfg.returncode, 0, f"{res_cfg.stdout}\n{res_cfg.stderr}")

        res_no_env = subprocess.run(
            [
                "docker", "run", "--rm",
                "-e", "ALONG_FIREWALL=off",
                *mount_args,
                self.image_tag,
                "test", "!", "-e", "/home/along/.along/.env",
            ],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(res_no_env.returncode, 0, ".env must not be mounted inside /home/along/.along/")


if __name__ == "__main__":
    unittest.main()
