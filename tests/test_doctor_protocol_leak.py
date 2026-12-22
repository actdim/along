#!/usr/bin/env python3
"""
tests/test_doctor_protocol_leak.py - `along doctor` reports the protocol reference leaked into docs.

[feat--doctor-detect-protocol-leak]: the protocol reference moved to `.along/PROTOCOL.md`;
a consumer repo keeps the legacy `docs/topic--along-protocol.md` and its index entries until
`along update` and `along kb-sync` run. Doctor makes that leak visible. Temp repos only.
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
for _path in (TESTS_DIR, SCRIPTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic
from alongkit import scaffold, textio
from alongkit.commands import doctor

MANAGED_DOC = (
    "---\nprotocol: along\nslug: along-protocol\ntitle: Along Protocol Reference\n---\n"
    f"{scaffold.REFERENCE_MARKER} - do not edit by hand) -->\n\n# Along Protocol Reference\n\nBody.\n"
)
UNMARKED_DOC = "# Our protocol notes\n\nHand-written team guidance.\n"
LEAKED_INDEX = (
    "# Knowledge Base Index\n\n"
    "- [Along Protocol Reference](./topic--along-protocol.md)\n"
    "- [Architecture](./topic--architecture.md)\n"
)
CLEAN_INDEX = "# Knowledge Base Index\n\n- [Architecture](./topic--architecture.md)\n"


class TestDoctorProtocolLeak(unittest.TestCase):
    def setUp(self):
        self.root = hermetic.temp_dir(self, "protocol-leak")
        os.makedirs(os.path.join(self.root, "docs"))

    def _write(self, rel, text):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        textio.write_text(path, text)

    def _run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            warnings, findings = doctor._doctor_protocol_leak_checks(self.root, 0)
        return warnings, findings, out.getvalue()

    def test_managed_doc_and_index_entry_warn_with_fix(self):
        self._write("docs/topic--along-protocol.md", MANAGED_DOC)
        self._write("docs/INDEX.md", LEAKED_INDEX)
        self._write("llms.txt", "# Repo\n\n- [docs/topic--along-protocol.md](docs/topic--along-protocol.md): Along Protocol Reference.\n")
        warnings, findings, output = self._run()
        kinds = sorted((f["path"], f["kind"]) for f in findings)
        self.assertEqual(kinds, [
            ("docs/INDEX.md", "index-entry"),
            ("docs/topic--along-protocol.md", "managed-doc"),
            ("llms.txt", "index-entry"),
        ])
        self.assertEqual(warnings, 3)
        self.assertIn("[WARN: protocol-leak]", output)
        self.assertIn("along update", output)
        self.assertIn("along kb-sync", output)

    def test_unmarked_doc_is_reported_without_delete_advice(self):
        self._write("docs/topic--along-protocol.md", UNMARKED_DOC)
        warnings, findings, output = self._run()
        self.assertEqual([f["kind"] for f in findings], ["unmarked-doc"])
        self.assertEqual(warnings, 1)
        self.assertIn("review it by hand", output)
        self.assertNotIn("along update", output)
        self.assertNotIn("delete", output.lower())

    def test_index_only_leak_in_a_subproject(self):
        self._write("packages/app/docs/INDEX.md", LEAKED_INDEX)
        self._write("packages/app/llms-full.txt",
                    "# App - Full Documentation Context\n\n## Document: docs/topic--along-protocol.md (Along Protocol Reference)\n")
        _, findings, output = self._run()
        self.assertEqual(sorted(f["path"] for f in findings),
                         ["packages/app/docs/INDEX.md", "packages/app/llms-full.txt"])
        self.assertIn("along kb-sync", output)

    def test_clean_repo_prints_ok(self):
        self._write("docs/INDEX.md", CLEAN_INDEX)
        self._write("docs/topic--agent-run-protocol.md", "# Agent Run Protocol\n\nNot the Along reference.\n")
        self._write("llms-full.txt",
                    "Migration moves `docs/topic--along-protocol.md` to `.along/PROTOCOL.md`; "
                    "see Along Protocol Reference (`.along/PROTOCOL.md`).\n")
        warnings, findings, output = self._run()
        self.assertEqual(findings, [])
        self.assertEqual(warnings, 0)
        self.assertIn("[OK]", output)

    def test_ignored_dirs_are_not_scanned(self):
        self._write("node_modules/pkg/docs/topic--along-protocol.md", MANAGED_DOC)
        self._write(".claude/docs/topic--along-protocol.md", MANAGED_DOC)
        _, findings, _ = self._run()
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
