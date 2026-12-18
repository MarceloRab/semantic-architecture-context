"""Canonical 0.2.0 fixtures for unified lexical DeclSpan extraction across 9 languages."""

import os
import sys
import unittest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sac_repo_map import SUPPORTED_DECL_EXTS, extract_declarations


POSITIVE_FIXTURES = {
    ".py": [("class Ledger:", "Ledger"), ("async def settle(item):", "settle")],
    ".js": [("export class Ledger {}", "Ledger"), ("const settle = item => item;", "settle")],
    ".mjs": [("export class Ledger {}", "Ledger"), ("export async function settle(item) {", "settle")],
    ".jsx": [("function LedgerView() {", "LedgerView"), ("export const Row = (item) => <li />;", "Row")],
    ".ts": [("export interface Ledger {}", "Ledger"), ("async function settle(item: Item) {", "settle")],
    ".tsx": [("export class LedgerView {}", "LedgerView"), ("const Row: Component = (item) => <li />;", "Row")],
    ".go": [("type Ledger struct {", "Ledger"), ("func (l *Ledger) Settle(item Item) error {", "Settle")],
    ".dart": [("abstract class Ledger {", "Ledger"), ("Future<void> settle() async {", "settle")],
    ".ps1": [("function Invoke-Ledger {", "Invoke-Ledger"), ("$ledger = @{}", "ledger")],
}

NEGATIVE_FIXTURES = {
    ".py": ["settle(item)", "# def commented():", 'text = "def string():"', "from ledger import settle"],
    ".js": ["settle(item);", "// function commented() {}", 'const text = "function string() {}";', "import { settle } from './ledger.js';"],
    ".mjs": ["settle(item);", "// export function commented() {}", 'const text = "class StringValue {}";', "import { settle } from './ledger.mjs';"],
    ".jsx": ["render(view);", "// const Commented = () => null;", 'const text = "class StringValue {}";', "import Row from './Row.jsx';"],
    ".ts": ["settle(item);", "// interface Commented {}", 'const text = "type StringValue = string";', "import type { Ledger } from './ledger';"],
    ".tsx": ["render(<Row />);", "// function Commented() {}", 'const text = "interface StringValue {}";', "import { Row } from './Row';"],
    ".go": ["Settle(item)", "// func Commented() {}", 'text := "func StringValue() {}"', 'import "example/ledger"'],
    ".dart": ["obj.settle();", "// class Commented {}", 'var text = "class StringValue {}";', "import 'package:app/ledger.dart';"],
    ".ps1": ["Invoke-Ledger -Mode Dry", "# function Commented-Out {}", "'function StringValue {}'", "[void]$ledger.Clear()"],
}


def recognized_symbols(extension: str, lines: list[str]) -> list[str]:
    return [span.name for span in extract_declarations(lines, extension)]


class SymbolRegistryTest(unittest.TestCase):
    def test_supported_decl_exts_cover_all_nine_languages(self) -> None:
        self.assertEqual(
            frozenset({".py", ".js", ".mjs", ".jsx", ".ts", ".tsx", ".go", ".dart", ".ps1"}),
            SUPPORTED_DECL_EXTS,
        )

    def test_positive_fixtures_recognize_every_declared_symbol(self) -> None:
        for extension, fixture in POSITIVE_FIXTURES.items():
            for line, expected in fixture:
                with self.subTest(extension=extension, line=line):
                    self.assertEqual([expected], recognized_symbols(extension, [line]))

    def test_negative_fixtures_have_zero_false_positives(self) -> None:
        for extension, lines in NEGATIVE_FIXTURES.items():
            with self.subTest(extension=extension):
                self.assertEqual([], recognized_symbols(extension, lines))


if __name__ == "__main__":
    unittest.main()
