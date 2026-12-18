"""Derived UI map (`locate-ui` layer): SAC:UI tags + lexical UI signals + locale lookup.

Generated deterministically from source code and optional `ui_locale:` index setting.
Pure Python 3.12 stdlib; no LLM, no third-party deps.
Artifact: sac-context/.sac/ui_map.json (local/generated, never versioned).
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from typing import Any

from sac_domains import (
    domains_covering_filepath,
    is_scan_ignored,
    parse_sac_domains,
    relativize_under_root,
    scan_ignore_keys,
    ui_locale_rel,
    uses_embedded_layout,
)
from sac_engine import _DEFAULT_EXTS, _IGNORE_DIRS, SacTag, _parse_line
from sac_repo_map import _GENERATED_RE, DeclSpan, extract_declarations

_STANDALONE_UI_MAP_REL = os.path.join(".sac", "ui_map.json")
_EMBEDDED_UI_MAP_REL = os.path.join("sac-context", ".sac", "ui_map.json")
_UI_MAP_REL = _STANDALONE_UI_MAP_REL
_UI_SIGNAL_EXTS = frozenset({".dart", ".tsx", ".jsx", ".ts", ".js"})
_DEFAULT_LIMIT = 10
_MAX_SIGNALS_PER_CARD = 5

# Dart / Flutter lexical UI extractors
_DART_TR_RE = re.compile(r"""(['"])([A-Za-z0-9_.-]+)\1\.tr(?:Params|Plural)?\b""")
_DART_L10N_RE = re.compile(r"""(?:AppLocalizations\.of\([^)]+\)[!?]?|l10n)\.([A-Za-z_]\w*)""")
_DART_KEY_RE = re.compile(r"""\b(?:ValueKey|Key)(?:<[^>]+>)?\(\s*(['"])([^'"\n]+)\1""")
_DART_SEMANTICS_INLINE_RE = re.compile(
    r"""\bSemantics\b[^;\n]*?\b(?:identifier|label)\s*:\s*(['"])([^'"\n]+)\1"""
)
_DART_SEMANTICS_PROP_RE = re.compile(r"""\b(?:identifier|label|semanticLabel)\s*:\s*(['"])([^'"\n]+)\1""")
_DART_ROUTE_INLINE_RE = re.compile(r"""\b(?:GetPage|GoRoute)\b[^;\n]*?\b(?:name|path)\s*:\s*(['"])([^'"\n]+)\1""")
_DART_ROUTE_PROP_RE = re.compile(r"""\b(?:name|path)\s*:\s*(['"])([^'"\n]+)\1""")

# React / TSX lexical UI extractors
_TS_T_RE = re.compile(r"""(?<![A-Za-z0-9_.$])t\(\s*(['"])([A-Za-z0-9_.-]+)\1""")
_TS_I18N_KEY_RE = re.compile(r"""\bi18nKey\s*=\s*(['"])([A-Za-z0-9_.-]+)\1""")
_TS_TESTID_RE = re.compile(r"""\bdata-testid\s*=\s*(['"])([^'"\n]+)\1""")
_TS_ARIA_RE = re.compile(r"""\baria-label\s*=\s*(['"])([^'"\n]+)\1""")
_TS_ROUTE_RE = re.compile(r"""<Route\b[^>]*\bpath\s*=\s*(['"])([^'"\n]+)\1""")

# Lexical key-value extraction for .dart/.ts/.js locale files
_KV_LOCALE_RE = re.compile(r"""(['"])([A-Za-z0-9_.-]+)\1\s*:\s*(['"])((?:\\.|(?!\3).)*)\3""")


def ui_map_path(root: str) -> str:
    if uses_embedded_layout(root) or (
        not os.path.isfile(os.path.join(root, ".sac", "domains.md"))
        and os.path.isdir(os.path.join(root, "sac-context"))
        and not os.path.isfile(os.path.join(root, _STANDALONE_UI_MAP_REL))
    ):
        return os.path.normpath(os.path.join(root, _EMBEDDED_UI_MAP_REL))
    return os.path.normpath(os.path.join(root, _STANDALONE_UI_MAP_REL))


def _norm(text: str) -> str:
    """Accent-insensitive, casefolded normalization for deterministic UI text matching."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.casefold().split())


def _flatten_json_locale(obj: Any, prefix: str, out: dict[str, str]) -> None:
    if not isinstance(obj, dict):
        return
    for key, val in obj.items():
        if not isinstance(key, str) or key.startswith("@"):
            continue
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(val, str):
            out[full_key] = val
        elif isinstance(val, dict):
            _flatten_json_locale(val, full_key, out)


def _strip_comments_for_locale(line: str, in_block: bool) -> tuple[str, bool]:
    out: list[str] = []
    i = 0
    n = len(line)
    in_quote: str | None = None
    while i < n:
        ch = line[i]
        if in_block:
            if ch == "*" and i + 1 < n and line[i + 1] == "/":
                in_block = False
                i += 2
                continue
            i += 1
            continue
        if in_quote is not None:
            out.append(ch)
            if ch == "\\":
                if i + 1 < n:
                    out.append(line[i + 1])
                    i += 2
                    continue
            elif ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n:
            nxt = line[i + 1]
            if nxt == "/":
                break
            if nxt == "*":
                in_block = True
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out), in_block


def _load_locale(root: str) -> tuple[dict[str, str], str, str | None, str | None]:
    """Return (key_to_text, locale_status, locale_file, error_message)."""
    rel, err = ui_locale_rel(root)
    if err is not None:
        return {}, "invalid", None, err
    if rel is None:
        return {}, "not_configured", None, None

    abs_path = os.path.join(root, rel)
    ext = os.path.splitext(rel)[1].lower()
    try:
        with open(abs_path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return {}, "invalid", rel, f"unreadable_ui_locale path={rel}: {exc}"

    mapping: dict[str, str] = {}
    if ext in {".json", ".arb"}:
        try:
            data = json.loads(raw)
        except ValueError as exc:
            return {}, "invalid", rel, f"invalid_json_locale path={rel}: {exc}"
        if not isinstance(data, dict):
            return {}, "invalid", rel, f"locale_root_not_object path={rel}"
        _flatten_json_locale(data, "", mapping)
        return mapping, "loaded", rel, None

    in_block = False
    for line in raw.splitlines():
        cleaned, in_block = _strip_comments_for_locale(line, in_block)
        for m in _KV_LOCALE_RE.finditer(cleaned):
            k = m.group(2)
            v = m.group(4).replace("\\'", "'").replace('\\"', '"').replace("\\n", " ")
            mapping[k] = v
    return mapping, "loaded", rel, None


def _resolve_locale_text(key: str, locale_map: dict[str, str]) -> str | None:
    if key in locale_map:
        return locale_map[key]
    if "." in key:
        tail = key.rsplit(".", 1)[-1]
        if tail in locale_map:
            return locale_map[tail]
    return None


def _enclosing_symbol(line_no: int, spans: list[DeclSpan], fallback: str) -> str:
    cls_hits = [s for s in spans if s.kind == "class-like" and s.start_line <= line_no <= s.end_line]
    if cls_hits:
        inner_cls = max(cls_hits, key=lambda s: (s.start_line, -s.end_line))
        return inner_cls.name
    fn_hits = [s for s in spans if s.kind == "function-like" and s.start_line <= line_no <= s.end_line]
    if fn_hits:
        inner_fn = max(fn_hits, key=lambda s: (s.start_line, -s.end_line))
        return inner_fn.name
    return fallback


def _extract_file_ui(
    abs_path: str,
    rel_path: str,
    ext: str,
    locale_map: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (ui_tags_dicts, signal_dicts) for one source file."""
    try:
        with open(abs_path, "r", encoding="utf-8", errors="surrogateescape") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return [], []

    ui_tags: list[SacTag] = []
    for line_no, raw in enumerate(lines, start=1):
        if "SAC:UI:" not in raw:
            continue
        tag, _ = _parse_line(raw)
        if tag is not None and tag.tag_type == "UI":
            ui_tags.append(
                SacTag(
                    file=rel_path,
                    line=line_no,
                    tag_type=tag.tag_type,
                    trigger=tag.trigger,
                    symbol=tag.symbol,
                    constraint=tag.constraint,
                    ui_screens=tag.ui_screens,
                    ui_triggers=tag.ui_triggers,
                    ui_domains=tag.ui_domains,
                    ui_keys=tag.ui_keys,
                    ui_slot_errors=tag.ui_slot_errors,
                )
            )

    spans = extract_declarations(lines, ext)
    stem = os.path.splitext(os.path.basename(rel_path))[0]

    # Map each SAC:UI tag to its declaration span range when available.
    tag_ranges: list[tuple[int, int, str]] = []
    for tag in ui_tags:
        below = [s for s in spans if s.start_line >= tag.line and (s.name == tag.symbol or s.qualified_name == tag.symbol)]
        if below:
            first_span = min(below, key=lambda s: s.start_line)
            tag_ranges.append((first_span.start_line, first_span.end_line, tag.symbol))

    def _owner_for_line(ln: int) -> str:
        matching_ranges = [sym for start, end, sym in tag_ranges if start <= ln <= end]
        if matching_ranges:
            return matching_ranges[-1]
        return _enclosing_symbol(ln, spans, stem)

    tag_dicts: list[dict[str, Any]] = []
    for tag in ui_tags:
        resolved_keys: list[dict[str, Any]] = []
        for k in tag.ui_keys:
            txt = _resolve_locale_text(k, locale_map)
            resolved_keys.append({"key": k, "text": txt} if txt is not None else {"key": k})
        tag_dicts.append(
            {
                "file": rel_path,
                "line": tag.line,
                "trigger": tag.trigger,
                "symbol": tag.symbol,
                "screen": list(tag.ui_screens),
                "triggers": list(tag.ui_triggers),
                "domain": list(tag.ui_domains),
                "keys": list(tag.ui_keys),
                "resolved_keys": resolved_keys,
            }
        )

    signals: list[dict[str, Any]] = []
    if ext not in _UI_SIGNAL_EXTS:
        return tag_dicts, signals

    seen_sig: set[tuple[int, str, str]] = set()

    def _add_sig(ln: int, kind: str, value: str, *, key: str | None = None, text: str | None = None) -> None:
        dedup_key = (ln, kind, key or value)
        if dedup_key in seen_sig:
            return
        seen_sig.add(dedup_key)
        item: dict[str, Any] = {
            "line": ln,
            "kind": kind,
            "value": value,
            "symbol": _owner_for_line(ln),
        }
        if key is not None:
            item["key"] = key
        if text is not None:
            item["text"] = text
        signals.append(item)

    if ext == ".dart":
        sem_window = 0
        route_window = 0
        for ln, raw in enumerate(lines, start=1):
            stripped = raw.strip()
            if not stripped or stripped.startswith("//"):
                sem_window = max(0, sem_window - 1)
                route_window = max(0, route_window - 1)
                continue
            code = raw.split("//", 1)[0]
            if "Semantics(" in code:
                sem_window = 6
            if "GetPage(" in code or "GoRoute(" in code:
                route_window = 4

            for m in _DART_TR_RE.finditer(code):
                k = m.group(2)
                txt = _resolve_locale_text(k, locale_map)
                _add_sig(ln, "i18n", txt or k, key=k, text=txt)
            for m in _DART_L10N_RE.finditer(code):
                k = m.group(1)
                txt = _resolve_locale_text(k, locale_map)
                _add_sig(ln, "i18n", txt or k, key=k, text=txt)
            for m in _DART_KEY_RE.finditer(code):
                _add_sig(ln, "value_key", m.group(2))
            for m in _DART_SEMANTICS_INLINE_RE.finditer(code):
                _add_sig(ln, "semantics", m.group(2))
            if sem_window > 0:
                for m in _DART_SEMANTICS_PROP_RE.finditer(code):
                    _add_sig(ln, "semantics", m.group(2))
            elif "semanticLabel:" in code:
                for m in _DART_SEMANTICS_PROP_RE.finditer(code):
                    _add_sig(ln, "semantics", m.group(2))
            for m in _DART_ROUTE_INLINE_RE.finditer(code):
                _add_sig(ln, "route", m.group(2))
            if route_window > 0:
                for m in _DART_ROUTE_PROP_RE.finditer(code):
                    _add_sig(ln, "route", m.group(2))

            sem_window = max(0, sem_window - 1)
            route_window = max(0, route_window - 1)
    else:
        for ln, raw in enumerate(lines, start=1):
            stripped = raw.strip()
            if not stripped or stripped.startswith("//"):
                continue
            code = raw.split("//", 1)[0]
            for m in _TS_T_RE.finditer(code):
                k = m.group(2)
                txt = _resolve_locale_text(k, locale_map)
                _add_sig(ln, "i18n", txt or k, key=k, text=txt)
            for m in _TS_I18N_KEY_RE.finditer(code):
                k = m.group(2)
                txt = _resolve_locale_text(k, locale_map)
                _add_sig(ln, "i18n", txt or k, key=k, text=txt)
            for m in _TS_TESTID_RE.finditer(code):
                _add_sig(ln, "test_id", m.group(2))
            for m in _TS_ARIA_RE.finditer(code):
                _add_sig(ln, "aria_label", m.group(2))
            for m in _TS_ROUTE_RE.finditer(code):
                _add_sig(ln, "route", m.group(2))

    return tag_dicts, signals


# SAC:ARCH: RULE - build_ui_map: MUST derive ui_map entries only from SAC:UI tags and never invent routes.
def build_ui_map(root: str) -> dict[str, Any]:
    """Walk repo and build deterministic UI index (SAC:UI tags + UI signals + locale)."""
    locale_map, locale_status, locale_file, locale_error = _load_locale(root)
    if locale_status == "invalid":
        return {
            "error": True,
            "code": "ui_locale_invalid",
            "message": locale_error or "Invalid ui_locale configuration.",
            "locale_status": locale_status,
            "locale_file": locale_file,
        }

    ignored = scan_ignore_keys(root)
    domains = parse_sac_domains(root, tolerant=True)
    scan_exts = _DEFAULT_EXTS | _UI_SIGNAL_EXTS
    entries: list[dict[str, Any]] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in _IGNORE_DIRS
            and not d.startswith(".")
            and not is_scan_ignored(root, os.path.join(dirpath, d), ignored)
        )
        for filename in sorted(filenames):
            if _GENERATED_RE.search(filename):
                continue
            ext = os.path.splitext(filename)[1].lower()
            if ext not in scan_exts:
                continue
            abs_path = os.path.join(dirpath, filename)
            rel_path = relativize_under_root(root, abs_path)
            ui_tags, signals = _extract_file_ui(abs_path, rel_path, ext, locale_map)
            if not ui_tags and not signals:
                continue
            covering = domains_covering_filepath(domains, rel_path) if domains else []
            entries.append(
                {
                    "file": rel_path,
                    "ui_domains": sorted(covering),
                    "ui_tags": ui_tags,
                    "signals": signals,
                }
            )

    entries.sort(key=lambda e: e["file"])
    return {
        "format": "sac-ui-map-v1",
        "locale_status": locale_status,
        "locale_file": locale_file,
        "file_count": len(entries),
        "entries": entries,
    }


# SAC:ARCH: RULE - render_ui_map: MUST render deterministic sorted output so repeated builds are byte-identical.
def render_ui_map(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


# SAC:ARCH: RULE - check_ui_map: MUST report staleness against tags without rewriting the committed ui_map.
def check_ui_map(root: str) -> dict[str, Any]:
    """Strictly read-only check of sac-context/.sac/ui_map.json."""
    out = ui_map_path(root)
    fresh_data = build_ui_map(root)
    if fresh_data.get("error"):
        return {**fresh_data, "mode": "ui_map_check", "ok": False, "map_path": out}
    if not os.path.isfile(out):
        return {"mode": "ui_map_check", "ok": False, "reason": "missing", "map_path": out}
    try:
        with open(out, "r", encoding="utf-8") as fh:
            on_disk = fh.read()
    except OSError:
        return {"mode": "ui_map_check", "ok": False, "reason": "unreadable", "map_path": out}
    fresh = render_ui_map(fresh_data)
    return {
        "mode": "ui_map_check",
        "ok": on_disk == fresh,
        "reason": None if on_disk == fresh else "stale",
        "map_path": out,
        "locale_status": fresh_data["locale_status"],
    }


def _ensure_fresh_ui_map(root: str) -> tuple[dict[str, Any], bool, str | None]:
    """Return (data_or_error, refreshed, refresh_reason); auto-writes missing/stale map."""
    fresh_data = build_ui_map(root)
    if fresh_data.get("error"):
        return fresh_data, False, None
    out = ui_map_path(root)
    fresh = render_ui_map(fresh_data)
    if not os.path.isfile(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(fresh)
        return fresh_data, True, "missing"
    try:
        with open(out, "r", encoding="utf-8") as fh:
            on_disk = fh.read()
    except OSError:
        on_disk = ""
    if on_disk != fresh:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(fresh)
        return fresh_data, True, "stale"
    return fresh_data, False, None


def _score_candidate(
    query_norm: str,
    terms: list[str],
    rel_file: str,
    symbol: str,
    tag: dict[str, Any] | None,
    signals: list[dict[str, Any]],
) -> tuple[int, int, list[dict[str, Any]]] | None:
    """Return (tier, penalty_score, matched_signals) or None if no match.

    Tiers (lower is better):
      1: exact match in SAC:UI fields (screen/symbol/keys/triggers)
      2: exact match in signal text/value/key inside a file with SAC:UI
      3: all terms matched or partial substring inside a file with SAC:UI
      4: cold match inside a file without SAC:UI
    """
    has_ui_tag = tag is not None
    tag_exact = False
    tag_texts: list[str] = [_norm(symbol), _norm(rel_file)]
    if tag is not None:
        screens = [str(s) for s in (tag.get("screen") or [])]
        triggers = [str(t) for t in (tag.get("triggers") or [])]
        keys = [str(k) for k in (tag.get("keys") or [])]
        rkeys = [str(rk.get("text") or "") for rk in (tag.get("resolved_keys") or []) if rk.get("text")]
        tag_fields = screens + triggers + keys + rkeys + [str(tag.get("symbol") or "")]
        norm_fields = [_norm(f) for f in tag_fields if f]
        if any(f == query_norm for f in norm_fields):
            tag_exact = True
        tag_texts.extend(norm_fields)

    sig_exact = False
    matched_signals: list[dict[str, Any]] = []
    for sig in signals:
        fields = [
            str(sig.get("text") or ""),
            str(sig.get("value") or ""),
            str(sig.get("key") or ""),
        ]
        norm_fields = [_norm(f) for f in fields if f]
        if any(f == query_norm for f in norm_fields):
            sig_exact = True
            matched_signals.append(sig)
            continue
        if any(query_norm in f for f in norm_fields) or all(
            any(term in f for f in norm_fields) for term in terms
        ):
            matched_signals.append(sig)

    combined_haystack = " ".join(tag_texts + [_norm(str(s.get("text") or "")) + " " + _norm(str(s.get("value") or "")) + " " + _norm(str(s.get("key") or "")) for s in signals])
    all_terms_hit = all(term in combined_haystack for term in terms)
    substring_hit = query_norm in combined_haystack

    if not tag_exact and not sig_exact and not matched_signals and not all_terms_hit and not substring_hit:
        return None

    if tag_exact:
        tier = 1
    elif has_ui_tag and sig_exact:
        tier = 2
    elif has_ui_tag:
        tier = 3
    else:
        tier = 4

    # Prefer all-terms match over partial substring, and more matched signals.
    term_penalty = 0 if all_terms_hit else 1
    sig_bonus = -min(len(matched_signals), _MAX_SIGNALS_PER_CARD)
    return (tier, term_penalty * 10 + sig_bonus, matched_signals[:_MAX_SIGNALS_PER_CARD])


# SAC:ARCH: RULE - query_ui_map: MUST normalize queries with NFKD and ui_locale before matching screens.
def query_ui_map(
    root: str,
    query: str,
    *,
    domain: str | None = None,
    screen: str | None = None,
    limit: int = _DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Search UI tags and UI signals by user-facing text, screen, key, route, or symbol."""
    q = (query or "").strip()
    if not q:
        return {"error": True, "code": "query_required", "message": "locate-ui query must be non-empty."}

    data, refreshed, refresh_reason = _ensure_fresh_ui_map(root)
    if data.get("error"):
        return {**data, "mode": "locate_ui"}

    q_norm = _norm(q)
    terms = [t for t in q_norm.split() if t]
    domain_filter = (domain or "").strip().lower() or None
    screen_filter = (screen or "").strip().lower() or None

    scored_cards: list[tuple[tuple[int, int, str, int, str], dict[str, Any]]] = []
    for entry in data.get("entries") or []:
        rel_file = entry["file"]
        ui_domains = list(entry.get("ui_domains") or [])
        ui_tags = list(entry.get("ui_tags") or [])
        signals = list(entry.get("signals") or [])

        tags_by_symbol: dict[str, dict[str, Any]] = {}
        for t in ui_tags:
            tags_by_symbol.setdefault(t["symbol"], t)

        signals_by_symbol: dict[str, list[dict[str, Any]]] = {}
        for s in signals:
            signals_by_symbol.setdefault(s["symbol"], []).append(s)

        candidate_symbols = sorted(set(tags_by_symbol) | set(signals_by_symbol))
        for sym in candidate_symbols:
            tag = tags_by_symbol.get(sym)
            sym_signals = signals_by_symbol.get(sym, [])

            if domain_filter is not None:
                target_doms = [d.lower() for d in (tag.get("domain") or [])] if tag else []
                owner_doms = [d.lower() for d in ui_domains]
                if domain_filter not in target_doms and domain_filter not in owner_doms:
                    continue

            if screen_filter is not None:
                screens = [s.lower() for s in (tag.get("screen") or [])] if tag else []
                if not any(s.startswith(screen_filter) for s in screens):
                    continue

            scored = _score_candidate(q_norm, terms, rel_file, sym, tag, sym_signals)
            if scored is None:
                continue

            tier, penalty, matched_sigs = scored
            line_no = tag["line"] if tag else (matched_sigs[0]["line"] if matched_sigs else sym_signals[0]["line"])
            card: dict[str, Any] = {
                "file": rel_file,
                "line": line_no,
                "symbol": sym,
                "match_tier": tier,
                "ui_domain": ui_domains[0] if len(ui_domains) == 1 else (ui_domains or None),
            }
            if tag is not None:
                card["tag_trigger"] = tag["trigger"]
                if tag.get("screen"):
                    card["screen"] = list(tag["screen"])
                if tag.get("triggers"):
                    card["triggers"] = list(tag["triggers"])
                if tag.get("domain"):
                    card["target_domains"] = list(tag["domain"])
                if tag.get("keys"):
                    card["keys"] = list(tag["keys"])
            if matched_sigs:
                card["matched_signals"] = matched_sigs
            scored_cards.append(((tier, penalty, rel_file, line_no, sym), card))

    scored_cards.sort(key=lambda item: item[0])
    total = len(scored_cards)
    cap = max(1, int(limit or _DEFAULT_LIMIT))
    matches = [card for _key, card in scored_cards[:cap]]

    return {
        "mode": "locate_ui",
        "query": q,
        "locale_status": data.get("locale_status"),
        "locale_file": data.get("locale_file"),
        "refreshed": refreshed,
        "refresh_reason": refresh_reason,
        "total_matches": total,
        "truncated": total > cap,
        "matches": matches,
        "hint": "Call get_sac_context(domain_id) on ui_domain / target_domains or get_sac_constraints(trigger, filepath).",
    }
