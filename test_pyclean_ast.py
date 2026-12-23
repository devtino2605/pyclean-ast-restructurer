import unittest
from pyclean_ast import analyze_and_clean_source, unified_diff


class PyCleanAstTests(unittest.TestCase):
    def test_removes_unused_top_level_imports_and_keeps_used(self):
        src = "import os\nimport json\nimport math\n\ndef area(r):\n    return math.pi * r * r\n"
        cleaned, rep = analyze_and_clean_source(src, "demo.py")
        self.assertEqual(rep.removed_imports, ["os", "json"])
        self.assertIn("import math", cleaned)
        self.assertNotIn("import os", cleaned)
        self.assertTrue(rep.changed)

    def test_preserves_future_and_dunder_all_exports(self):
        src = "from __future__ import annotations\nfrom typing import Any\nfrom pathlib import Path\n\n__all__ = ['Path']\n"
        cleaned, rep = analyze_and_clean_source(src, "exports.py")
        self.assertEqual(rep.removed_imports, ["Any"])
        self.assertIn("from __future__ import annotations", cleaned)
        self.assertIn("from pathlib import Path", cleaned)

    def test_removes_dead_pure_literal_local_assign_only(self):
        src = (
            "def compute(x):\n"
            "    unused_label = 'stale'\n"
            "    unused_list = [1, 2, 3]\n"
            "    side_effect = call_fn()\n"
            "    active = x + 1\n"
            "    return active\n"
        )
        cleaned, rep = analyze_and_clean_source(src, "fn.py")
        self.assertEqual(rep.removed_dead_assigns, ["compute:unused_label", "compute:unused_list"])
        self.assertIn("side_effect = call_fn()", cleaned)
        self.assertIn("return active", cleaned)

    def test_preserves_underscore_prefixed_intentional_dummies(self):
        src = "def f():\n    _intentionally_unused = 42\n    return 1\n"
        cleaned, rep = analyze_and_clean_source(src, "dummy.py")
        self.assertFalse(rep.changed)
        self.assertEqual(cleaned, src)

    def test_unified_diff_output(self):
        src = "import sys\nx = 1\n"
        cleaned, _ = analyze_and_clean_source(src, "mod.py")
        diff = unified_diff(src, cleaned, "mod.py")
        self.assertIn("-import sys", diff)


if __name__ == "__main__":
    unittest.main()
