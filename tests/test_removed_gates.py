#!/usr/bin/env python3
"""
tests/test_removed_gates.py - gate ids removed from the catalogue are tolerated.

Covers [debt--gates-drop-command-parsing] step 3: a config mode, a repository `gates.yaml`
entry (with or without a handler that no longer resolves) naming a removed gate loads without
error and changes nothing; `along doctor` warns once per id and file; an open denial of a
removed gate settles as `gate-removed`, so it holds neither Stop nor wrap.
"""

from __future__ import annotations

import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import session, textio
from alongkit.commands import doctor
from alongkit.hooks import HookEngine, HookEvent, HookEventType
from alongkit.hooks.config import load_config
from alongkit.hooks.declarative import REMOVED_GATE_IDS, get_all_declarative_gates, load_gate_entries
from alongkit.hooks.predicates import check_unresolved_denials

SLUG = "removed-gate-work"
ADR = "ADR-2026-12-23--gates-never-read-command-text"

REPO_GATES = """gates:
  - id: cli_safety
    enabled: true
    rule:
      type: predicate
      handler: alongkit.hooks.predicates.check_cli_safety_gone
  - id: destructive_command
    profiles: {strict: block, standard: block, light: warn}
  - id: custom_ok
    event: PreToolUse
    tools: [write_to_file]
    rule:
      type: predicate
      handler: alongkit.hooks.missing_module.check_nothing
"""

CONFIG = """hooks:
  gates:
    cli_safety: enforce
    head_switch_protection: shadow
"""


class TestRemovedGateIds(unittest.TestCase):
    def setUp(self):
        self.root = hermetic._mkdtemp_outside_repo(prefix=f"{hermetic.TEST_PREFIX}removed-gate-")
        self.addCleanup(hermetic.rmtree, self.root)
        textio.write_text(os.path.join(self.root, ".along", "ISSUES.md"), "# Active Issues\n")
        textio.write_text(os.path.join(self.root, ".along", "rules", "gates.yaml"), REPO_GATES)
        textio.write_text(os.path.join(self.root, ".along", "config.yaml"), CONFIG)

    def test_table_names_the_adr(self):
        self.assertEqual(set(REMOVED_GATE_IDS), {"cli_safety", "destructive_command", "head_switch_protection"})
        self.assertTrue(all(v == ADR for v in REMOVED_GATE_IDS.values()))

    def test_repo_gates_yaml_skips_removed_and_unresolvable_entries(self):
        err = io.StringIO()
        with redirect_stderr(err):
            entries = load_gate_entries(os.path.join(self.root, ".along", "rules", "gates.yaml"))
            names = {g.name for g in get_all_declarative_gates(repo_root=self.root)}
        self.assertEqual([d.id for d, _ in entries], [])
        self.assertIn("Skipping invalid gate entry", err.getvalue())
        self.assertNotIn("custom_ok", names)
        for gid in REMOVED_GATE_IDS:
            self.assertNotIn(gid, names - {g.id for g in _catalogue_defaults()})

    def test_config_modes_of_removed_ids_are_ignored(self):
        config = load_config(self.root)
        self.assertNotIn("cli_safety", config.gates)
        self.assertNotIn("head_switch_protection", config.gates)

    def test_engine_allows_a_file_read(self):
        with redirect_stderr(io.StringIO()):
            engine = HookEngine(gates=get_all_declarative_gates(repo_root=self.root),
                                config=load_config(self.root), repo_root=self.root)
        event = HookEvent(event_type=HookEventType.PRE_TOOL_USE, tool_name="view_file",
                          tool_args={"AbsolutePath": os.path.join(self.root, ".along", "ISSUES.md")},
                          workspace_root=self.root, runtime="claude", conversation_id="sess-r")
        self.assertTrue(engine.evaluate(event).is_allowed)

    def test_doctor_warns_once_per_id_and_file(self):
        with mock.patch("alongkit.hostconfig.host_config_path", return_value=None):
            refs = doctor.removed_gate_references(self.root)
            out = io.StringIO()
            with redirect_stdout(out):
                warnings = doctor._doctor_removed_gate_checks(self.root, 0)
        self.assertEqual(sorted(g for g, _ in refs),
                         ["cli_safety", "cli_safety", "destructive_command", "head_switch_protection"])
        self.assertEqual(warnings, 4)
        self.assertEqual(out.getvalue().count("[WARN: removed-gate]"), 4)
        self.assertIn(ADR, out.getvalue())


def _catalogue_defaults():
    from alongkit.hooks.declarative import DEFAULT_GATES_FILE, load_gate_definitions
    return load_gate_definitions(DEFAULT_GATES_FILE)


class TestRemovedGateDenialsSettle(unittest.TestCase):
    def setUp(self):
        self.root = hermetic._mkdtemp_outside_repo(prefix=f"{hermetic.TEST_PREFIX}removed-deny-")
        self.addCleanup(hermetic.rmtree, self.root)
        textio.write_text(os.path.join(self.root, ".along", "ISSUES.md"), "# Active Issues\n")
        textio.write_text(os.path.join(self.root, ".along", "ISSUES", f"feat--{SLUG}.md"),
                          f"---\nprotocol: along\nslug: {SLUG}\ntype: feat\nstatus: in-progress\n"
                          "priority: medium\ncreated: 2026-12-23\nupdated: 2026-12-23\n---\n\n# Work\n")
        self.key = session.session_key("claude", "sess-r")
        session.init_session(self.root, SLUG)
        session.bind_session(self.root, SLUG, key=self.key)
        env = mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": self.key})
        env.start()
        self.addCleanup(env.stop)
        for did, gate in (("d-old1", "destructive_command"), ("d-keep", "push_guard")):
            session.append_event(self.root, SLUG, self.key, "deny",
                                 extra={"id": did, "gate": gate, "tool": "run_command",
                                        "target": "rm -rf build"})

    def test_removed_gate_denial_is_settled_as_gate_removed(self):
        items = {d["id"]: d for d in session.denial_status(self.root, SLUG)}
        self.assertEqual(items["d-old1"]["state"], session.DENIAL_RESOLVED)
        self.assertEqual(items["d-old1"]["via"], session.DENIAL_VIA_GATE_REMOVED)
        self.assertEqual(items["d-keep"]["state"], session.DENIAL_OPEN)

    def test_neither_stop_nor_wrap_is_held_by_it(self):
        stop = HookEvent(event_type=HookEventType.STOP, tool_name="", tool_args={},
                         workspace_root=self.root, runtime="claude", conversation_id="sess-r")
        reason = check_unresolved_denials(stop, self.root) or ""
        self.assertNotIn("d-old1", reason)
        self.assertIn("d-keep", reason)
        blockers = " ".join(session.denial_blockers(self.root, SLUG))
        self.assertNotIn("d-old1", blockers)
        self.assertIn("d-keep", blockers)


if __name__ == "__main__":
    unittest.main()
