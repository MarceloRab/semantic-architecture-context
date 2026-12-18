"""SAC validate.

Detects orphan SAC:ARCH/SAC:REGR/SAC:DEPRECATED tags: a tag is valid only when
the first code line below its contiguous SAC block names the tag symbol as a
whole word. Annotation/decorator lines (``@...``, ``#[...]``) between the block
and the signature are skipped. The rule reads text only, so it holds for every
scanned extension without a per-language parser.

API:
    validate(root, extra_exts=None, ignore_dirs=None)
        -> tuple[list[orphan], list[warning]]

Exit codes (consumed by sac_scan.py):
    0  - no orphans found
    1  - orphans found
    2  - fatal error (invalid root, etc.)
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import sys
from dataclasses import dataclass
from typing import Iterable

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from sac_engine import _MAX_CONSTRAINT_WORDS, _RULE_TAGS, SacTag, _parse_line, constraint_word_count, scan, scan_paths  # noqa: E402
from sac_directives import DIRECTIVES_REL, check_directive_layer, lint_model, read_table_text  # noqa: E402
from sac_quality import build_evidence, quality_warnings, tag_quality_warnings  # noqa: E402
from sac_signals import LexiconError, coverage_warnings, lexicon_rel, load_lexicon  # noqa: E402
from sac_domains import (  # noqa: E402
    capillarity_contract_from_domain,
    check_domain_index,
    domains_covering_filepath,
    normalize_repo_path,
    parse_sac_domains,
    relativize_under_root,
    sac_domains_index_rel,
    sac_domains_path,
)

_ORPHAN_REASON = "symbol not named on the first code line below the SAC block"
_ANNOTATION_RE = re.compile(r"^\s*(?:@|#\[)")
_ANNOTATION_HEAD_RE = re.compile(r"^@[A-Za-z_][\w.]*")
_INLINE_SAC_ACK_RE = re.compile(
    r"^\s*(?://|#)\s*SAC-ACK:\s*([A-Za-z0-9_.$-]+(?:\s*,\s*[A-Za-z0-9_.$-]+)*)\s*$"
)
_HASH_COMMENT_EXTS = frozenset({".py", ".ps1", ".sh", ".rb", ".yaml", ".yml"})
_CPP_DIRECTIVE_RE = re.compile(
    r"^#\s*(?:include|define|undef|if|ifdef|ifndef|elif|else|endif|pragma|error|line)\b"
)

# Warning codes that fail `validate` (strict) and `lint-tag`. Single list: they never diverge.
BLOCKING_CODES = (
    "unsupported_sac_grammar",
    "invalid_trigger",
    "arch_imperative_required",
    "regr_verify_required",
    "deprecated_replacement_required",
    "regr_verify_trailing_punctuation",
    "verbose_narrative_constraint",
    "constraint_too_verbose",
    "forbidden_markup_in_constraint",
    "UNMAPPED_ANCHOR_SYMBOL",
    "DOMAIN_INDEX_",
    "DIRECTIVES_",
    "RULES_",
    "MODEL_HEADER",
    "CELL_COUNT",
    "ID_FORMAT",
    "ID_DUP",
    "STATUS_VALUE",
    "SCOPE_VALUE",
    "DATE_FORMAT",
    "EMPTY_FIELD",
    "WHY_FORMAT",
    "CHECK_FORMAT",
    "SUPERSEDES_REF",
    "SUPERSEDED_ORPHAN",
    "verify_target_unresolved",
    "replacement_target_unresolved",
    "ui_slot_invalid",
    "ui_screen_required",
    "ui_triggers_required",
    "ui_flow_target_required",
    "ui_trigger_unresolved",
    "ui_domain_unresolved",
    "signals_lexicon_invalid",
    "orphan_tag",
)
_LINT_OPS = ("ADD", "REPLACE", "REMOVE")
_CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")


# v5.1 model gap (MUST-10): always a warning, never blocking, whatever its ID spells.
DIRECTIVE_GAP_CODE = "directive_gap"


# SAC:ARCH: RULE - is_blocking: MUST classify warning codes consistently with the documented blocking set.
def is_blocking(warning: str) -> bool:
    if warning_code(warning) == DIRECTIVE_GAP_CODE:
        return False
    return any(code in warning for code in BLOCKING_CODES)


# --- warning summary and baseline (A-07/A-26): reporting only, never changes the exit -------

BASELINE_FORMAT = "sac-validate-baseline-v1"
_WARNING_HEAD_RE = re.compile(r"^(.*?):\d+: (\S+)")


class BaselineError(Exception):
    """Baseline file unreadable or not BASELINE_FORMAT."""


def warning_code(warning: str) -> str:
    """Code after `<file>:<line>: `; `unparsed` for any other shape (kept, never dropped)."""
    match = _WARNING_HEAD_RE.match(warning)
    return match.group(2) if match else "unparsed"


def warning_key(warning: str) -> str:
    """Line-insensitive identity: the warning without its `:<line>` (moved code is not a new warning)."""
    return _WARNING_HEAD_RE.sub(lambda m: f"{m.group(1)}: {m.group(2)}", warning, count=1)


def summary_by_code(warnings: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for warning in warnings:
        code = warning_code(warning)
        counts[code] = counts.get(code, 0) + 1
    return dict(sorted(counts.items()))


def baseline_document(warnings: list[str]) -> dict:
    counts: dict[str, int] = {}
    for warning in warnings:
        key = warning_key(warning)
        counts[key] = counts.get(key, 0) + 1
    return {"format": BASELINE_FORMAT, "warnings": dict(sorted(counts.items()))}


def load_baseline(path: str) -> dict[str, int]:
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        raise BaselineError(f"{path}: {exc}") from exc
    counts = doc.get("warnings") if isinstance(doc, dict) else None
    if (
        doc.get("format") != BASELINE_FORMAT
        or not isinstance(counts, dict)
        or not all(isinstance(k, str) and isinstance(v, int) and v > 0 for k, v in counts.items())
    ):
        raise BaselineError(f"{path}: not a {BASELINE_FORMAT} document")
    return counts


def compare_baseline(warnings: list[str], baseline: dict[str, int]) -> dict[str, list[str]]:
    """Multiset difference by warning_key: `new` (now, not in baseline) and `resolved` (gone since)."""
    current = baseline_document(warnings)["warnings"]
    new = [k for k in sorted(current) for _ in range(current[k] - baseline.get(k, 0))]
    resolved = [k for k in sorted(baseline) for _ in range(baseline[k] - current.get(k, 0))]
    return {"new": new, "resolved": resolved}


@dataclass(frozen=True)
class Orphan:
    file: str
    line: int
    tag_type: str
    symbol: str
    reason: str

    def to_dict(self) -> dict:
        return {
            "file": self.file,
            "line": self.line,
            "tag_type": self.tag_type,
            "symbol": self.symbol,
            "reason": self.reason,
        }


def _delimiter_delta(text: str, open_ch: str, close_ch: str) -> int:
    """Return net delimiter delta outside single/double quotes and line comments."""
    delta = 0
    in_quote: str | None = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_quote = ch
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            break
        if ch == open_ch:
            delta += 1
        elif ch == close_ch:
            delta -= 1
        i += 1
    return delta


def _paren_delta(text: str) -> int:
    return _delimiter_delta(text, "(", ")")


def _bracket_delta(text: str) -> int:
    return _delimiter_delta(text, "[", "]")


def _find_matching_delimiter(text: str, start_idx: int, open_ch: str, close_ch: str) -> int | None:
    """Return index of matching closing delimiter starting at ``start_idx``, or None if open at EOL."""
    depth = 0
    in_quote: str | None = None
    i = start_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if in_quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_quote = ch
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            break
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _extract_ack_tokens(line: str, acked: set[str]) -> bool:
    """If ``line`` is an inline ``SAC-ACK: <symbol>`` comment, collect non-'all' tokens and return True."""
    m = _INLINE_SAC_ACK_RE.match(line)
    if not m:
        return False
    for raw_tok in m.group(1).split(","):
        tok = raw_tok.strip()
        if tok and tok.lower() != "all":
            acked.add(tok)
    return True


def _is_hash_comment_line(stripped: str, ext: str | None) -> bool:
    if ext:
        return ext.lower() in _HASH_COMMENT_EXTS
    return not _CPP_DIRECTIVE_RE.match(stripped)


def _consume_annotations(stripped: str, ext: str | None) -> tuple[str, int, int]:
    """Strip leading `@...` and `#[...]` annotations; return (remainder, open_parens, open_brackets)."""
    s = stripped.lstrip()
    while s:
        if s.startswith("@"):
            head = _ANNOTATION_HEAD_RE.match(s)
            if not head:
                break
            pos = head.end()
            if pos < len(s) and s[pos] == "(":
                close_idx = _find_matching_delimiter(s, pos, "(", ")")
                if close_idx is None:
                    return "", _paren_delta(s[pos:]), 0
                s = s[close_idx + 1 :].lstrip()
                continue
            s = s[pos:].lstrip()
            continue
        if s.startswith("#["):
            close_idx = _find_matching_delimiter(s, 1, "[", "]")
            if close_idx is None:
                return "", 0, _bracket_delta(s[1:])
            s = s[close_idx + 1 :].lstrip()
            continue
        break
    if not s or s.startswith("//") or (s.startswith("#") and _is_hash_comment_line(s, ext)):
        return "", 0, 0
    return s, 0, 0


def _scan_contiguous_block(
    lines: list[str], tag_line: int, ext: str | None = None
) -> tuple[str, set[str]]:
    """Scan contiguous comments/annotations below ``tag_line`` (1-based) and collect SAC-ACK symbols."""
    acked: set[str] = set()
    for up_idx in range(tag_line - 2, -1, -1):
        up_stripped = lines[up_idx].strip()
        if not up_stripped or not (up_stripped.startswith("//") or up_stripped.startswith("#")):
            break
        _extract_ack_tokens(up_stripped, acked)

    in_block_comment = False
    anno_paren_depth = 0
    attr_bracket_depth = 0

    for raw_line in lines[tag_line:]:
        stripped = raw_line.strip()
        if not stripped:
            return "", acked

        if in_block_comment:
            if "*/" in stripped:
                after = stripped.split("*/", 1)[1].strip()
                in_block_comment = False
                if not after or after.startswith("//"):
                    continue
                stripped = after
            else:
                continue

        if anno_paren_depth > 0:
            anno_paren_depth = max(0, anno_paren_depth + _paren_delta(stripped))
            continue

        if attr_bracket_depth > 0:
            attr_bracket_depth = max(0, attr_bracket_depth + _bracket_delta(stripped))
            continue

        if _extract_ack_tokens(stripped, acked):
            continue

        if "SAC:" in stripped:
            continue

        while stripped.startswith("/*"):
            if "*/" in stripped[2:]:
                stripped = stripped[2:].split("*/", 1)[1].strip()
            else:
                in_block_comment = True
                stripped = ""
                break
        if in_block_comment or not stripped:
            continue

        if stripped.startswith("//"):
            continue

        if stripped.startswith("#["):
            rem, _, br_depth = _consume_annotations(stripped, ext)
            if br_depth > 0:
                attr_bracket_depth = br_depth
                continue
            if not rem:
                continue
            return raw_line, acked

        if stripped.startswith("#"):
            if _is_hash_comment_line(stripped, ext):
                continue
            return raw_line, acked

        if stripped.startswith("@"):
            rem, p_depth, br_depth = _consume_annotations(stripped, ext)
            if p_depth > 0:
                anno_paren_depth = p_depth
                continue
            if br_depth > 0:
                attr_bracket_depth = br_depth
                continue
            if not rem:
                continue
            if rem.startswith("/*"):
                if "*/" in rem[2:]:
                    after = rem[2:].split("*/", 1)[1].strip()
                    if not after or after.startswith("//"):
                        continue
                else:
                    in_block_comment = True
                    continue
            return raw_line, acked

        return raw_line, acked

    return "", acked


def _signature_line(lines: list[str], tag_line: int, ext: str | None = None) -> str:
    """First code line below ``tag_line`` (1-based), skipping contiguous comments and annotations."""
    return _scan_contiguous_block(lines, tag_line, ext)[0]


def _is_acked(symbol: str, acked: set[str]) -> bool:
    return symbol in acked or symbol.rsplit(".", 1)[-1] in acked


def _names_symbol(signature: str, symbol: str) -> bool:
    # A qualified symbol (Class.method) is declared by its last segment.
    name = symbol.rsplit(".", 1)[-1]
    return re.search(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])", signature) is not None


def lint_tag_line(
    line: str,
    signature: str | None,
    ev,
    known_domains: set[str] | None = None,
) -> list[str]:
    """Same rules as `validate` for one candidate tag line (grammar, quality, orphan)."""
    if "SAC:" not in line:
        return ["unsupported_sac_grammar reason=no SAC: marker"]
    tag, warnings = _parse_line(line)
    if tag is None:
        return warnings or ["unsupported_sac_grammar reason=not a comment header"]
    warnings = list(warnings)
    warnings += [f"{code} {detail}" for _f, _l, code, detail in tag_quality_warnings(tag, ev, known_domains=known_domains)]
    if signature is not None and not _names_symbol(signature, tag.symbol):
        warnings.append(f"orphan_tag symbol={tag.symbol} signature={signature.strip()[:80]}")
    return warnings


def parse_tag_table(text: str) -> list[dict]:
    """Rows of the TAG_DELTA table: | Operacao | Arquivo | Assinatura real | Linha atual | Linha nova | ... |."""
    rows: list[dict] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [_lint_cell(c) for c in _CELL_SPLIT_RE.split(line.strip("|"))]
        if cells[0] not in _LINT_OPS:
            continue  # header, separator, SKIP rows
        if len(cells) < 5:
            raise ValueError(f"table row {number}: expected 6 columns")
        rows.append({"row": number, "op": cells[0], "file": cells[1], "sig": cells[2], "cur": cells[3], "new": cells[4]})
    if not rows:
        raise ValueError("table has no ADD/REPLACE/REMOVE rows")
    return rows


def claim_keys(domain: dict) -> set[tuple[str, str, str]] | None:
    """(file, symbol, tag_type) of every valid coverage claim; None when the domain declares none."""
    contract = capillarity_contract_from_domain(domain)
    if contract.get("status") == "UNRATED":
        return None
    return {(normalize_repo_path(c["filepath"]), c["symbol"], c["tag_type"]) for c in contract["coverage_claims"]}


def tag_without_claim(domain: dict, rel: str, symbol: str, tag_type: str) -> str:
    """Warning in validate. All physical tags enter context (enters_context=yes); requires_claim=yes
    (REGR/DEPRECATED/anchor) makes capillarity OVER_SELECT, so `lint-tag` blocks it before the write
    (fix: claim in the drawer spec, `lint-tag --spec`); requires_claim=no is supplemental ARCH."""
    requires_claim = tag_type in {"REGR", "DEPRECATED"} or symbol in (domain.get("anchor_symbols") or [])
    return (f"tag_without_claim domain={domain['domain_id']} symbol={symbol} tag_type={tag_type} "
            f"file={rel} enters_context=yes requires_claim={'yes' if requires_claim else 'no'}")


# SAC:ARCH: RULE - lint_tags: MUST lint every tag against grammar, quality and claim rules without skipping.
def lint_tags(root: str, rows: list[dict], spec_domain: dict | None = None) -> dict:
    """Lint every ADD/REPLACE line against the state after the table (and `spec_domain`, when given).

    Beyond validate's per-line rules, two lint-only blocks catch a write that would break `context`/`validate`:
    `tag_without_claim … enters_context=yes` and `uncontracted_cross_domain_symbol` in a multimember file.
    REMOVE rows appear only when they cause the second one.
    """
    ev = build_evidence(root)
    domains = parse_sac_domains(root, tolerant=True)
    if spec_domain is not None:
        domains = [d for d in domains if d["domain_id"] != spec_domain["domain_id"]] + [spec_domain]
    by_id = {d["domain_id"]: d for d in domains}
    known_domains = set(by_id) if by_id else None
    keys_by_domain = {did: claim_keys(d) for did, d in by_id.items()}
    uncontracted = _uncontracted_after_table(root, rows, domains)
    out: list[dict] = []
    for row in rows:
        tag, _ = _parse_line(row["new"]) if row["op"] != "REMOVE" else _parse_line(row.get("cur") or "")
        rel = normalize_repo_path(row["file"]) if row.get("file") else None
        cross = uncontracted.get((rel, tag.symbol)) if tag is not None and tag.tag_type in _RULE_TAGS and rel else None
        if row["op"] == "REMOVE":
            if cross:
                out.append({"row": row.get("row"), "file": row.get("file"), "status": "FAIL", "words": None,
                            "max_words": _MAX_CONSTRAINT_WORDS, "blocking": [cross], "warnings": []})
            continue
        sig = row.get("sig")
        warnings = lint_tag_line(row["new"], None if not sig or sig.lower() == "none" else sig, ev, known_domains=known_domains)
        if tag is not None and tag.tag_type in _RULE_TAGS and rel:
            for did in domains_covering_filepath(domains, rel):
                keys = keys_by_domain.get(did)
                if keys is not None and (rel, tag.symbol, tag.tag_type) not in keys:
                    warnings.append(tag_without_claim(by_id[did], rel, tag.symbol, tag.tag_type))
        if cross:
            warnings.append(cross)
        blocking = [w for w in warnings if is_blocking(w) or _lint_blocking(w)]
        out.append({
            "row": row.get("row"),
            "file": row.get("file"),
            "status": "FAIL" if blocking else "PASS",
            "words": None if tag is None else constraint_word_count(tag.constraint),
            "max_words": _MAX_CONSTRAINT_WORDS,
            "blocking": blocking,
            "warnings": [w for w in warnings if w not in blocking],
        })
    failed = sum(1 for r in out if r["status"] == "FAIL")
    return {"mode": "lint-tag", "status": "FAIL" if failed else "PASS", "failed": failed, "rows": out}


def _lint_blocking(warning: str) -> bool:
    """Lint-only blocks (validate keeps them as warning or reports them on its own)."""
    if warning.startswith("tag_without_claim") and "requires_claim=yes" in warning:
        return True
    if warning.startswith("regr_verify_self_reference"):
        return True
    if warning.startswith("ui_trigger_self_reference"):
        return True
    return warning.startswith("uncontracted_cross_domain_symbol")


def _uncontracted_after_table(root: str, rows: list[dict], domains: list[dict]) -> dict[tuple[str, str], str]:
    """(normalized file, symbol) → warning for symbols left uncontracted in multimember files after the table."""
    by_file: dict[str, list[dict]] = {}
    for row in rows:
        if row.get("file"):
            by_file.setdefault(row["file"], []).append(row)
    after: list[SacTag] = []
    for rel, file_rows in by_file.items():
        path = os.path.join(root, rel)
        current = scan_paths([path]) if os.path.isfile(path) else []
        gone = set()
        for row in file_rows:
            if row["op"] in ("REPLACE", "REMOVE"):
                old, _ = _parse_line(row.get("cur") or "")
                if old is not None:
                    gone.add((old.tag_type, old.symbol, old.constraint))
        after += [t for t in current if (t.tag_type, t.symbol, t.constraint) not in gone]
        for row in file_rows:
            if row["op"] in ("ADD", "REPLACE"):
                new, _ = _parse_line(row["new"])
                if new is not None:
                    after.append(dataclasses.replace(new, file=path.replace(os.sep, "/")))
    if not after:
        return {}
    out: dict[tuple[str, str], str] = {}
    for v in find_cross_domain_violations(root, domains=domains, tags=after):
        out[(normalize_repo_path(v["file"]), v["symbol"])] = (
            f"uncontracted_cross_domain_symbol file={v['file']} symbol={v['symbol']} "
            f"domains={','.join(v['domains'])} (needs SAC:REGR with verify:)"
        )
    return out


def _lint_cell(cell: str) -> str:
    cell = cell.strip()
    if len(cell) >= 2 and cell[0] == "`" and cell[-1] == "`":
        cell = cell[1:-1]
    return cell.replace("\\|", "|").strip()


def _validate_file(path: str, tags: list[SacTag]) -> tuple[list[Orphan], list[str]]:
    try:
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as fh:
            lines = fh.read().splitlines()
    except OSError as exc:
        return [], [f"{path}:0: read_error {exc}"]

    ext = os.path.splitext(path)[1].lower()
    orphans: list[Orphan] = []
    for tag in tags:
        if tag.file != path:
            continue
        sig_line, acked = _scan_contiguous_block(lines, tag.line, ext)
        if _is_acked(tag.symbol, acked):
            continue
        if not _names_symbol(sig_line, tag.symbol):
            orphans.append(Orphan(path, tag.line, tag.tag_type, tag.symbol, _ORPHAN_REASON))
    return orphans, []


# SAC:ARCH: RULE - validate: MUST fail closed on orphan tags, quality violations, and uncontracted cross-domain symbols.
def validate(
    root: str,
    extra_exts: Iterable[str] | None = None,
    ignore_dirs: Iterable[str] | None = None,
) -> tuple[list[Orphan], list[str]]:
    """Scan root for orphan SAC tags.

    Args:
        root: Directory to scan.
        extra_exts: Additional file extensions to include.
        ignore_dirs: Directory names to skip.

    Returns:
        (orphans, warnings) where orphans is a list of Orphan objects
        and warnings is a list of human-readable warning strings.
    """
    warnings: list[str] = []
    all_tags = scan(
        root,
        extra_exts=extra_exts,
        ignore_dirs=ignore_dirs,
        warnings=warnings,
    )

    symbols_by_file: dict[str, set[str]] = {}
    for tag in all_tags:
        if tag.tag_type not in _RULE_TAGS:
            continue
        rel = normalize_repo_path(relativize_under_root(root, tag.file))
        symbols_by_file.setdefault(rel, set()).add(tag.symbol)

    warnings.extend(check_domain_index(root))
    domains = parse_sac_domains(root, tolerant=True)
    known_domains = {str(d.get("domain_id") or "").strip() for d in domains if d.get("domain_id")} if domains else None
    warnings.extend(quality_warnings(root, all_tags, ignore_dirs, known_domains=known_domains))

    warnings.extend(check_directive_layer(root, domains))
    warnings.extend(directive_model_warnings(root, domains))
    for d in domains:
        keys = claim_keys(d)
        if keys is None:
            continue
        files = {normalize_repo_path(str(p)) for p in (d.get("files") or [])}
        for tag in all_tags:
            if tag.tag_type not in _RULE_TAGS:
                continue
            rel = normalize_repo_path(relativize_under_root(root, tag.file))
            if rel in files and (rel, tag.symbol, tag.tag_type) not in keys:
                warnings.append(f"{rel}:{tag.line}: {tag_without_claim(d, rel, tag.symbol, tag.tag_type)}")
    try:
        lexicon = load_lexicon(root)
    except LexiconError as exc:
        lexicon = None
        warnings.append(f"{lexicon_rel(root)}:0: signals_lexicon_invalid reason={exc}")
    signal_files: set[str] = set()
    if lexicon is not None:
        signal_warnings, signal_files = coverage_warnings(
            root,
            {
                str(d.get("domain_id") or "unnamed"): [
                    normalize_repo_path(str(p)) for p in (d.get("files") or [])
                ]
                for d in domains
            },
            lexicon,
        )
        warnings.extend(signal_warnings)

    for domain in domains:
        domain_id = domain.get("domain_id") or "unnamed"
        allowed_files = {
            normalize_repo_path(str(path)) for path in (domain.get("files") or [])
        }
        mapped_symbols: set[str] = set()
        for path in allowed_files:
            mapped_symbols.update(symbols_by_file.get(path, set()))
            full_path = os.path.join(root, path)
            if os.path.isfile(full_path):
                try:
                    with open(full_path, "r", encoding="utf-8", errors="ignore") as fh:
                        line_count = sum(1 for line in fh if line.strip())
                except Exception:
                    line_count = 0
                file_tags_count = len(symbols_by_file.get(path, set()))
                # Signal coverage supersedes the count proxy where the lexicon applies.
                if path not in signal_files and line_count > 400 and file_tags_count < 4:
                    warnings.append(
                        f"{path}:0: coarse_coverage_lazy_domain domain={domain_id} "
                        f"lines={line_count} tags={file_tags_count} "
                        "(file exceeds 400 lines but has fewer than 4 tags; lazy mapping violates SAC granularity)"
                    )
        for anchor in dict.fromkeys(domain.get("anchor_symbols") or []):
            if anchor not in mapped_symbols:
                warnings.append(
                    f"{sac_domains_path(root)}:0: UNMAPPED_ANCHOR_SYMBOL "
                    f"domain={domain_id} symbol={anchor}"
                )

    orphans: list[Orphan] = []
    validated_files: set[str] = set()

    for tag in all_tags:
        if tag.file in validated_files:
            continue
        validated_files.add(tag.file)
        file_orphans, file_warnings = _validate_file(tag.file, all_tags)
        orphans.extend(file_orphans)
        warnings.extend(file_warnings)

    orphans.sort(key=lambda o: (o.file, o.line))
    return orphans, warnings


def directive_model_warnings(root: str, domains: list[dict]) -> list[str]:
    """v5.1 model errors as blocking warnings, gaps as `directive_gap <ID> <reason>`.

    DIRECTIVES_UNREFERENCED is already reported by check_directive_layer.
    """
    where = f"{DIRECTIVES_REL}:0:"
    state = lint_model(read_table_text(root), domains)
    out = [
        f"{where} {code} {ident} {detail}".rstrip()
        for code, ident, detail in state["errors"]
        if code != "DIRECTIVES_UNREFERENCED"
    ]
    out.extend(f"{where} {DIRECTIVE_GAP_CODE} {ident} {reason}" for ident, reason in state["gaps"])
    return out


def render_orphans(orphans: list[Orphan]) -> str:
    if not orphans:
        return "SAC validate: no orphan tags found."
    lines = [f"SAC validate: {len(orphans)} orphan tag(s) found:"]
    for o in orphans:
        lines.append(f"  {o.file}:{o.line} [{o.tag_type}/{o.symbol}] — {o.reason}")
    return "\n".join(lines)


# SAC:ARCH: RULE - find_cross_domain_violations: MUST flag tagged symbols reached across domains without a contract.
def find_cross_domain_violations(
    root: str,
    extra_exts: Iterable[str] | None = None,
    ignore_dirs: Iterable[str] | None = None,
    domains: list[dict] | None = None,
    tags: list[SacTag] | None = None,
) -> list[dict]:
    """Find tagged symbols in multimember files lacking REGR with non-empty verify.

    `domains`/`tags` evaluate a proposed state (drawer-apply spec, lint-tag table) instead of the disk.

    Returns:
        List of dicts:
            {
                "code": "uncontracted_cross_domain_symbol",
                "domains": sorted_domain_ids,
                "file": relative_file_path,
                "symbol": symbol_name,
            }
        sorted by (file, symbol).
    """
    if domains is None:
        domains = parse_sac_domains(root, tolerant=True)
    if not domains:
        return []

    domains_by_file: dict[str, set[str]] = {}
    display_by_file: dict[str, str] = {}
    for d in domains:
        did = str(d.get("domain_id") or "").strip()
        if not did:
            continue
        for f in d.get("files") or []:
            raw_f = str(f).strip().replace("\\", "/")
            norm_f = normalize_repo_path(raw_f)
            domains_by_file.setdefault(norm_f, set()).add(did)
            if norm_f not in display_by_file:
                display_by_file[norm_f] = raw_f

    multimember = {
        norm_f: ids for norm_f, ids in domains_by_file.items() if len(ids) >= 2
    }
    if not multimember:
        return []

    all_tags = tags if tags is not None else scan(
        root,
        extra_exts=extra_exts,
        ignore_dirs=ignore_dirs,
    )

    tags_by_symbol: dict[tuple[str, str], list[SacTag]] = {}
    rel_path_by_norm: dict[str, str] = {}
    for tag in all_tags:
        if tag.tag_type not in _RULE_TAGS:
            continue
        rel = relativize_under_root(root, tag.file)
        norm_f = normalize_repo_path(rel)
        if norm_f not in multimember:
            continue
        if norm_f not in rel_path_by_norm:
            rel_path_by_norm[norm_f] = rel
        tags_by_symbol.setdefault((norm_f, tag.symbol), []).append(tag)

    violations: list[dict] = []
    for (norm_f, symbol), group in tags_by_symbol.items():
        has_regr_with_verify = any(
            t.tag_type == "REGR" and bool(t.verify) for t in group
        )
        if not has_regr_with_verify:
            display_file = rel_path_by_norm.get(
                norm_f, display_by_file.get(norm_f, norm_f)
            )
            violations.append(
                {
                    "code": "uncontracted_cross_domain_symbol",
                    "domains": sorted(multimember[norm_f]),
                    "file": display_file,
                    "symbol": symbol,
                }
            )

    violations.sort(key=lambda v: (v["file"], v["symbol"]))
    return violations


def render_cross_domain_violations(violations: list[dict]) -> str:
    if not violations:
        return ""
    lines = [f"SAC validate: {len(violations)} uncontracted cross-domain symbol(s):"]
    for v in violations:
        doms = ",".join(v.get("domains") or [])
        lines.append(
            f"  {v['file']} [{v['symbol']}] domains={doms} \u2014 "
            "add human-approved SAC:REGR with verify: (sac-onboard) "
            "or reduce multimembership in the domains manifest"
        )
    return "\n".join(lines)

