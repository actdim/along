#!/usr/bin/env python3
"""tests/test_envcfg.py - Hermetic unit tests for Docker Compose interpolation in alongkit.envcfg."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts")))

from alongkit import envcfg


class TestEnvCfg(unittest.TestCase):
    def test_braced_var_substituted(self) -> None:
        self.assertEqual(envcfg.resolve_env_string("a-${X}-b", {"X": "1"}), "a-1-b")
        self.assertEqual(envcfg.resolve_env_string("a-${X}-b", {}), "a--b")

    def test_colon_dash_default_on_unset_and_empty(self) -> None:
        self.assertEqual(envcfg.resolve_env_string("${X:-d}", {}), "d")
        self.assertEqual(envcfg.resolve_env_string("${X:-d}", {"X": ""}), "d")
        self.assertEqual(envcfg.resolve_env_string("${X:-d}", {"X": "v"}), "v")

    def test_dash_default_only_on_unset(self) -> None:
        self.assertEqual(envcfg.resolve_env_string("${X-d}", {}), "d")
        self.assertEqual(envcfg.resolve_env_string("${X-d}", {"X": ""}), "")
        self.assertEqual(envcfg.resolve_env_string("${X-d}", {"X": "v"}), "v")

    def test_colon_question_required_non_empty(self) -> None:
        with self.assertRaises(envcfg.EnvInterpolationError) as ctx:
            envcfg.resolve_env_string("${X:?need it}", {"X": ""}, key_path="service.token")
        msg = str(ctx.exception)
        self.assertIn("'X'", msg)
        self.assertIn("service.token", msg)
        self.assertIn("need it", msg)

        with self.assertRaises(envcfg.EnvInterpolationError) as ctx_def:
            envcfg.resolve_env_string("${X:?}", {}, key_path="service.token")
        msg_def = str(ctx_def.exception)
        self.assertIn("is required and must be non-empty", msg_def)
        self.assertIn("service.token", msg_def)
        self.assertIn("'X'", msg_def)

        self.assertEqual(envcfg.resolve_env_string("${X:?need it}", {"X": "ok"}), "ok")

    def test_question_required_allows_empty(self) -> None:
        self.assertEqual(envcfg.resolve_env_string("${X?m}", {"X": ""}), "")
        self.assertEqual(envcfg.resolve_env_string("${X?m}", {"X": "ok"}), "ok")

        with self.assertRaises(envcfg.EnvInterpolationError) as ctx:
            envcfg.resolve_env_string("${X?}", {}, key_path="cfg.x")
        msg = str(ctx.exception)
        self.assertIn("'X'", msg)
        self.assertIn("cfg.x", msg)
        self.assertIn("is required", msg)
        self.assertNotIn("non-empty", msg)

    def test_dollar_escape(self) -> None:
        self.assertEqual(envcfg.resolve_env_string("$${X}", {"X": "secret"}), "${X}")
        self.assertEqual(envcfg.resolve_env_string("$$$$", {}), "$$")
        self.assertEqual(envcfg.resolve_env_string("$$PATH", {}), "$PATH")
        self.assertEqual(envcfg.resolve_env_string("$X", {"X": "secret"}), "$X")
        self.assertEqual(envcfg.resolve_env_string("$$${X}", {"X": "1"}), "$1")

    def test_nested_default(self) -> None:
        self.assertEqual(envcfg.resolve_env_string("${A:-${B}}", {"B": "b"}), "b")
        self.assertEqual(envcfg.resolve_env_string("${A:-${B:-c}}", {}), "c")
        self.assertEqual(envcfg.resolve_env_string("${A:-$${B}}", {"B": "b"}), "${B}")
        with self.assertRaises(envcfg.EnvInterpolationError) as ctx:
            envcfg.resolve_env_string("${A:?${B}}", {"B": "custom reason"}, key_path="k")
        self.assertIn("custom reason", str(ctx.exception))

    def test_legacy_env_form_rejected(self) -> None:
        with self.assertRaises(envcfg.EnvInterpolationError) as ctx:
            envcfg.interpolate_data({"k": "${env:X:-d}"}, {}, source="p.yaml")
        msg = str(ctx.exception)
        self.assertIn("p.yaml", msg)
        self.assertIn("k", msg)
        self.assertIn("${X:-d}", msg)

    def test_error_never_contains_values(self) -> None:
        with self.assertRaises(envcfg.EnvInterpolationError) as ctx:
            envcfg.resolve_env_string(
                "${SECRET}-${MISSING:?required}",
                {"SECRET": "s3cr3t-value"},
                key_path="service.token",
            )
        self.assertNotIn("s3cr3t-value", str(ctx.exception))
        self.assertIn("MISSING", str(ctx.exception))

    def test_key_path_includes_list_index(self) -> None:
        with self.assertRaises(envcfg.EnvInterpolationError) as ctx:
            envcfg.interpolate_data({"stages": [{"t": "${X:?}"}]}, {})
        self.assertIn("stages[0].t", str(ctx.exception))

    def test_preserve_paths_ignore_list_index(self) -> None:
        raw = {"stages": [{"run": "echo ${HOME}", "timeout": "${T}"}]}
        out = envcfg.interpolate_data(
            raw,
            {"HOME": "/override", "T": "42"},
            preserve_paths=(("stages", "run"),),
        )
        self.assertEqual(out["stages"][0]["run"], "echo ${HOME}")
        self.assertEqual(out["stages"][0]["timeout"], "42")

    def test_has_env_ref_escape_aware(self) -> None:
        self.assertIs(envcfg.has_env_ref("$${FAKE}"), False)
        self.assertIs(envcfg.has_env_ref("${X}"), True)
        self.assertIs(envcfg.has_env_ref("${X:-d}"), True)
        self.assertIs(envcfg.has_env_ref("${env:X}"), False)
        self.assertIs(envcfg.has_env_ref("$$${X}"), True)
        self.assertIs(envcfg.has_env_ref("${123}"), False)
        self.assertIs(envcfg.has_env_ref("${foo.bar}"), False)

    def test_extract_single_env_var(self) -> None:
        self.assertEqual(envcfg.extract_single_env_var("${K}"), "K")
        self.assertEqual(envcfg.extract_single_env_var(" ${K} "), "K")
        self.assertIsNone(envcfg.extract_single_env_var("${K:-x}"))
        self.assertIsNone(envcfg.extract_single_env_var("${K-x}"))
        self.assertIsNone(envcfg.extract_single_env_var("Bearer ${K}"))
        self.assertIsNone(envcfg.extract_single_env_var("${env:K}"))
        self.assertIsNone(envcfg.extract_single_env_var("$${K}"))
        self.assertIsNone(envcfg.extract_single_env_var("${A}${B}"))

    def test_mask_env_refs(self) -> None:
        self.assertEqual(envcfg.mask_env_refs("Bearer ${K}"), "Bearer ***K***")
        self.assertEqual(envcfg.mask_env_refs("${A:-fallback}"), "***A***")
        self.assertEqual(envcfg.mask_env_refs("$${K}"), "$${K}")
        self.assertEqual(envcfg.mask_env_refs("${A:-${B}}"), "***A***")

    def test_find_legacy_env_refs(self) -> None:
        self.assertEqual(
            envcfg.find_legacy_env_refs({"a": {"b": "${env:X:-d}"}}),
            [("a.b", "${env:X:-d}", "${X:-d}")],
        )
        self.assertEqual(envcfg.find_legacy_env_refs({"esc": "$${env:X}"}), [])
        self.assertEqual(
            envcfg.find_legacy_env_refs({"list": [{"k": "${env:A}"}]}),
            [("list[0].k", "${env:A}", "${A}")],
        )


if __name__ == "__main__":
    unittest.main()
