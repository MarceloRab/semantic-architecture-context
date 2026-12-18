#!/usr/bin/env python3
"""
Release lifecycle verification suite originating in Block 01 Track 10.

The original Track 10 established an unchecked Block 02 gate and the 0.1.0-rc
tag policy. Block 02 is complete and the repository now also tracks 0.2.0
release readiness, so this gate validates that all 9 Block 02 Tracks remain
checked with cited evidence and no unchecked items remain anywhere in
RELEASE_GATE.md.

Validates:
- RELEASE_GATE.md includes all Tracks 01–09 checked with evidence and zero '- [ ]'.
- DoD 2: README.md describes co-edit gate and lists .dart and .ps1.
- DoD 3: README.md does NOT contain "prevenção de regressão" or "prova de teste".
- Any fetched release tag (0.1.0 / 0.2.0) is annotated when present in the checkout.
"""

from pathlib import Path
import subprocess
import sys


def test_dod_1_release_gate(repo_root: Path) -> None:
    """All nine Block 02 Tracks are checked with evidence and zero pending items remain."""
    gate_file = repo_root / "RELEASE_GATE.md"
    assert gate_file.is_file(), "RELEASE_GATE.md not found"
    content = gate_file.read_text(encoding="utf-8")

    lines = content.splitlines()
    for number in range(1, 10):
        track_id = f"Track {number:02d}"
        prefix = f"- [x] **{track_id}**:"
        matches = [line for line in lines if line.startswith(prefix)]
        assert len(matches) == 1, f"Missing checked box for {track_id} in RELEASE_GATE.md"
        assert "Evidência:" in matches[0], f"Missing cited evidence for {track_id}"

    assert "- [ ]" not in content, "RELEASE_GATE.md still has a pending item"
    print("  [PASS] Release gate has all 9 Block 02 Tracks checked with cited evidence and zero pending items.")


def test_dod_2_readme_coedit_gate_and_languages(repo_root: Path) -> None:
    """DoD 2: README.md describes co-edit gate and lists .dart and .ps1."""
    readme_file = repo_root / "README.md"
    assert readme_file.is_file(), "README.md not found"
    content = readme_file.read_text(encoding="utf-8")

    assert "co-edit gate" in content.lower(), "README.md does not describe 'co-edit gate'"
    assert ".dart" in content, "README.md does not list .dart"
    assert ".ps1" in content, "README.md does not list .ps1"
    print("  [PASS] DoD 2: README.md describes co-edit gate and lists supported languages (.dart, .ps1).")


def test_dod_3_readme_no_unsubstantiated_claims(repo_root: Path) -> None:
    """DoD 3: README.md does not contain 'prevenção de regressão' or 'prova de teste'."""
    readme_file = repo_root / "README.md"
    content = readme_file.read_text(encoding="utf-8").lower()

    forbidden_phrases = [
        "prevenção de regressão",
        "prevencao de regressao",
        "prova de teste",
    ]

    for phrase in forbidden_phrases:
        assert phrase not in content, f"Forbidden phrase '{phrase}' found in README.md"

    print("  [PASS] DoD 3: README.md contains zero unevidenced regression prevention/test proof claims.")


def test_release_tag_if_available(repo_root: Path) -> None:
    """Any fetched release tag must be annotated; absence in a PR checkout is allowed."""
    found = []
    for tag_name in ("0.1.0", "0.2.0"):
        res = subprocess.run(
            ["git", "tag", "--list", tag_name], capture_output=True, text=True, cwd=str(repo_root)
        )
        if not res.stdout.strip():
            continue
        tag_type = subprocess.run(
            ["git", "cat-file", "-t", tag_name], capture_output=True, text=True, cwd=str(repo_root)
        )
        assert tag_type.returncode == 0 and tag_type.stdout.strip() == "tag", (
            f"Tag {tag_name} must be an annotated tag"
        )
        found.append(tag_name)
    if not found:
        print("  [INFO] Release tags (0.1.0/0.2.0) are not present in this checkout; document gate remains authoritative.")
        return

    print(f"  [PASS] Available release tag(s) {', '.join(found)} annotated and release gate is complete.")


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    print("=== SAC Track 10 DoD Verification Suite ===")
    test_dod_1_release_gate(repo_root)
    test_dod_2_readme_coedit_gate_and_languages(repo_root)
    test_dod_3_readme_no_unsubstantiated_claims(repo_root)
    test_release_tag_if_available(repo_root)

    print("============================================")
    print("SUCCESS: Release lifecycle checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
