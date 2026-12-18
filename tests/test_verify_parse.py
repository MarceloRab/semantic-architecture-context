"""Canonical 0.2.0 tests for verify target parsing and terminal replacement clauses."""

import unittest

from src.sac_engine import _parse_line


def parse_verify(constraint: str) -> tuple[list[str], list[str]]:
    line = f"# SAC:REGR: WARNING - Subject: {constraint}"
    tag, warnings = _parse_line(line)
    if tag is None:
        raise AssertionError(f"fixture did not parse: {line}")
    return tag.verify, warnings


class VerifyParseTest(unittest.TestCase):
    def test_dotted_target_and_second_target_are_preserved(self) -> None:
        targets, warnings = parse_verify("MUST verify: Cache.key, Adapter")
        self.assertEqual(["Cache.key", "Adapter"], targets)
        self.assertEqual([], warnings)

    def test_multiple_verify_targets_preserved_cleanly(self) -> None:
        targets, warnings = parse_verify("MUST verify: CacheKey, Adapter, Store")
        self.assertEqual(["CacheKey", "Adapter", "Store"], targets)
        self.assertEqual([], warnings)

    def test_preface_before_verify_preserves_targets(self) -> None:
        targets, warnings = parse_verify("Co-edit check MUST verify: CacheKey")
        self.assertEqual(["CacheKey"], targets)
        self.assertEqual([], warnings)

    def test_non_identifier_verify_target_warns_verify_required(self) -> None:
        targets, warnings = parse_verify("MUST verify: 9bad")
        self.assertEqual([], targets)
        self.assertEqual(["regr_verify_required"], warnings)

    def test_trailing_period_warns_under_canonical_verify_contract(self) -> None:
        targets, warnings = parse_verify("MUST verify: CacheKey, Adapter.")
        self.assertEqual(["CacheKey", "Adapter"], targets)
        self.assertEqual(["regr_verify_trailing_punctuation symbol=Subject"], warnings)

    def test_deprecated_replacement_preserved(self) -> None:
        tag, warnings = _parse_line(
            "# SAC:DEPRECATED: CRITICAL - LegacyClient: MUST NOT be used; replacement: ModernClient"
        )
        self.assertIsNotNone(tag)
        self.assertEqual("ModernClient", tag.replacement)
        self.assertEqual([], warnings)


if __name__ == "__main__":
    unittest.main()
