"""Canonical 0.2.0 tests for trigger vocabulary, canonical parsing, and UI tags."""

import os
import tempfile
import unittest

from src.sac_engine import _ALLOWED_TRIGGERS, _parse_line, scan


class CanonicalTriggerTest(unittest.TestCase):
    def parse(self, line: str):
        tag, warnings = _parse_line(line)
        self.assertIsNotNone(tag, line)
        return tag, warnings

    def test_allowed_trigger_matrix(self) -> None:
        self.assertEqual(
            {
                "ARCH": ("RULE", "CONSTRAINT"),
                "REGR": ("WARNING", "CRITICAL"),
                "DEPRECATED": ("WARNING", "CRITICAL"),
                "UI": ("SCREEN", "FLOW", "ACTION"),
            },
            _ALLOWED_TRIGGERS,
        )

    def test_complete_canonical_matrix(self) -> None:
        fixtures = (
            ("ARCH", "RULE", "MUST remain canonical", [], None),
            ("ARCH", "CONSTRAINT", "MUST remain canonical", [], None),
            ("REGR", "WARNING", "MUST verify: Cache.key, Adapter", ["Cache.key", "Adapter"], None),
            ("REGR", "CRITICAL", "MUST verify: Cache.key, Adapter", ["Cache.key", "Adapter"], None),
            ("DEPRECATED", "WARNING", "MUST NOT be used; replacement: NewApi", [], "NewApi"),
            ("DEPRECATED", "CRITICAL", "MUST NOT be used; replacement: NewApi", [], "NewApi"),
        )
        for tag_type, trigger, constraint, verify, replacement in fixtures:
            with self.subTest(tag_type=tag_type, trigger=trigger):
                tag, warnings = self.parse(
                    f"# SAC:{tag_type}: {trigger} - Sym: {constraint}"
                )
                self.assertEqual(trigger, tag.trigger)
                self.assertEqual("Sym", tag.symbol)
                self.assertEqual(constraint, tag.constraint)
                self.assertEqual(verify, tag.verify)
                self.assertEqual(replacement, tag.replacement)
                self.assertEqual([], warnings)

    def test_deprecated_without_replacement_warns(self) -> None:
        tag, warnings = self.parse(
            "# SAC:DEPRECATED: WARNING - Sym: MUST NOT be used"
        )
        self.assertEqual("WARNING", tag.trigger)
        self.assertIsNone(tag.replacement)
        self.assertEqual(["deprecated_replacement_required"], warnings)

    def test_invalid_arch_trigger_keeps_tag_with_canonical_warning(self) -> None:
        tag, warnings = self.parse(
            "# SAC:ARCH: BOUNDARY - Sym: MUST remain visible"
        )
        self.assertEqual("BOUNDARY", tag.trigger)
        self.assertEqual(
            ["invalid_trigger tag=ARCH trigger=BOUNDARY allowed=RULE|CONSTRAINT"],
            warnings,
        )

    def test_invalid_regr_trigger_keeps_tag_with_canonical_warning(self) -> None:
        tag, warnings = self.parse(
            "# SAC:REGR: INFO - Sym: MUST verify: Target"
        )
        self.assertEqual(("Sym", "INFO", ["Target"]), (tag.symbol, tag.trigger, tag.verify))
        self.assertEqual(
            ["invalid_trigger tag=REGR trigger=INFO allowed=WARNING|CRITICAL"],
            warnings,
        )

    def test_ui_screen_slots_parse_cleanly(self) -> None:
        tag, warnings = self.parse(
            "// SAC:UI: SCREEN - CheckoutStepWidget: screen=checkout.shipping.step4; "
            "triggers: applyShippingWindow, toggleExpress; domain: checkout_flow; keys: window_label"
        )
        self.assertEqual("UI", tag.tag_type)
        self.assertEqual("SCREEN", tag.trigger)
        self.assertEqual("CheckoutStepWidget", tag.symbol)
        self.assertEqual(["checkout.shipping.step4"], tag.ui_screens)
        self.assertEqual(["applyShippingWindow", "toggleExpress"], tag.ui_triggers)
        self.assertEqual(["checkout_flow"], tag.ui_domains)
        self.assertEqual(["window_label"], tag.ui_keys)
        self.assertEqual([], warnings)

    def test_scan_collects_canonical_tags_across_comments(self) -> None:
        source = "\n".join(
            (
                "# SAC:ARCH: RULE - Owner: MUST remain single source",
                "# SAC:REGR: CRITICAL - Guard: MUST verify: Owner",
            )
        )
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "module.py")
            with open(path, "w", encoding="utf-8") as fixture:
                fixture.write(source)
            warnings: list[str] = []
            tags = scan(root, warnings=warnings)
        self.assertEqual(["Owner", "Guard"], [tag.symbol for tag in tags])
        self.assertEqual([], warnings)


if __name__ == "__main__":
    unittest.main()
