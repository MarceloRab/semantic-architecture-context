"""Canonical 0.2.0 tests for comment headers and non-header SAC strings."""

import os
import sys
import tempfile
import unittest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sac_engine import _parse_line, scan


class CommentMarkerTests(unittest.TestCase):
    def test_canonical_slash_and_hash_markers_parse_cleanly(self):
        for marker in ("// ", "# "):
            with self.subTest(marker=marker):
                tag, warnings = _parse_line(
                    f"{marker}SAC:ARCH: RULE - Existing: NEVER bypass boundary"
                )
                self.assertIsNotNone(tag)
                self.assertEqual("Existing", tag.symbol)
                self.assertEqual("RULE", tag.trigger)
                self.assertEqual([], warnings)

    def test_quoted_string_and_non_comment_lines_are_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "fixture.py")
            with open(path, "w", encoding="utf-8") as fixture:
                fixture.write(
                    '"# SAC:ARCH: RULE - StringValue: MUST be ignored"\n'
                    'pattern = "SAC:REGR: CRITICAL - AlsoIgnored: MUST verify: Foo"\n'
                    "# SAC:ARCH: RULE - RealTag: MUST be scanned\n"
                )
            warnings = []
            tags = scan(root, warnings=warnings)
        self.assertEqual(["RealTag"], [tag.symbol for tag in tags])
        self.assertEqual([], warnings)

    def test_arch_imperative_enforcement(self):
        valid, valid_warnings = _parse_line(
            "# SAC:ARCH: CONSTRAINT - Owner: MUST preserve invariant contract"
        )
        only_rule, only_warnings = _parse_line(
            "# SAC:ARCH: RULE - Owner: ONLY via validated adapter"
        )
        missing, missing_warnings = _parse_line(
            "# SAC:ARCH: RULE - Owner: preserves invariant contract"
        )
        self.assertIsNotNone(valid)
        self.assertEqual([], valid_warnings)
        self.assertIsNotNone(only_rule)
        self.assertEqual([], only_warnings)
        self.assertIsNotNone(missing)
        self.assertIn("arch_imperative_required", missing_warnings)

    def test_non_header_prefixes_are_ignored(self):
        for line in (
            "value SAC:ARCH: RULE - False: MUST ignore",
            "!!!!! SAC:ARCH: RULE - False: MUST ignore",
            "-- SAC:ARCH: RULE - SqlFalse: MUST ignore",
        ):
            with self.subTest(line=line):
                self.assertEqual((None, []), _parse_line(line))


if __name__ == "__main__":
    unittest.main()
