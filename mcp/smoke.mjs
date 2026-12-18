#!/usr/bin/env node
/**
 * Smoke without Cursor: Node runLookup JSON ≡ Python CLI --json.
 * Also: list-domains; discover; lookup without --path → filepath_required;
 * hop1 scoped to domain files:; membership by domain_id.
 *
 * Usage (from repo root or mcp/):
 *   node mcp/smoke.mjs
 *   SAC_ROOT=<fixture> SAC_PYTHON=python node smoke.mjs
 */

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  assessSacCapillarityPayload,
  discoverSacPayload,
  findSacLocationPayload,
  getSacContextPayload,
  getSacConstraintsPayload,
  locateSacUiPayload,
  resolveCliPath,
  resolvePython,
  resolveSacRoot,
  runCapillarity,
  runContext,
  runDiscover,
  runListDomains,
  runLookup,
} from "./server.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function deepEqual(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

function cliLookup(symbol, root, filepath, python, cliPath, env = process.env, domainId) {
  const args = [cliPath, "lookup", symbol, "--root", root, "--json"];
  if (filepath) args.push("--path", filepath);
  if (domainId) args.push("--domain", domainId);
  const r = spawnSync(python, args, {
    encoding: "utf8",
    windowsHide: true,
    env,
  });
  if (r.error) {
    throw new Error(`CLI spawn failed: ${r.error.message}`);
  }
  const text = (r.stdout || "").trim();
  if (!text) {
    throw new Error(`CLI exit ${r.status}: ${(r.stderr || "").trim()}`);
  }
  const parsed = JSON.parse(text);
  return { status: r.status, parsed };
}

function writeFixture() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "sac_t2_smoke_"));
  const src = path.join(root, "src");
  fs.mkdirSync(src, { recursive: true });
  const tagged = path.join(src, "tagged.py");
  const hop = path.join(src, "hop.py");
  const outside = path.join(src, "outside.py");
  fs.writeFileSync(
    tagged,
    [
      "# SAC:ARCH: RULE - SmokeArch: MUST be reachable via Node MCP adapter.",
      "def SmokeArch():",
      "    pass",
      "",
      "# SAC:REGR: WARNING - SmokeRegr: you MUST verify: SmokeHop",
      "def SmokeRegr():",
      "    pass",
      "",
      "# SAC:ARCH: CONSTRAINT - SmokeDeprecated: MUST remain a contiguous multi-tag declaration.",
      "# SAC:DEPRECATED: WARNING - SmokeDeprecated: MUST NOT be used by new code; replacement: SmokeArch",
      "def SmokeDeprecated():",
      "    pass",
      "",
      "# SAC:DEPRECATED: CRITICAL - SmokeMissingReplacement: MUST NOT be used by new code",
      "def SmokeMissingReplacement():",
      "    pass",
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    hop,
    [
      "# SAC:ARCH: RULE - SmokeHop: MUST fill hop1 from domain scope.",
      "def SmokeHop():",
      "    pass",
      "",
    ].join("\n"),
    "utf8",
  );
  fs.writeFileSync(
    outside,
    [
      "# SAC:ARCH: RULE - SmokeOutside: MUST NOT appear in scoped hop1/discover.",
      "def SmokeOutside():",
      "    pass",
      "",
      "# SAC:ARCH: RULE - SmokeWeakArch: describes behavior without an imperative.",
      "def SmokeWeakArch():",
      "    pass",
      "",
      "# SAC:REGR: RULE - SmokeInvalidRegr: MUST preserve behavior.",
      "def SmokeInvalidRegr():",
      "    pass",
      "",
    ].join("\n"),
    "utf8",
  );
  // Minimal domains index so membership can be exercised positively
  const docs = path.join(root, "sac-context", "docs");
  fs.mkdirSync(docs, { recursive: true });
  const relTagged = path.relative(root, tagged).replace(/\\/g, "/");
  const relHop = path.relative(root, hop).replace(/\\/g, "/");
  fs.writeFileSync(
    path.join(docs, "SAC_domains.md"),
    [
      "# SAC Domain Index",
      "",
      "## smoke_domain",
      "- intent: Smoke fixture domain for MCP parity",
      "- onboarded: 2026-07-20",
      "- drawer_file: .context/docs/architecture_drawers/02_engines_mechanisms.md",
      "- drawer_refs: MECH-SMOKE",
      "- anchor_symbols: SmokeArch, SmokeRegr, SmokeUnmappedAnchor",
      "- files:",
      `  - ${relTagged}`,
      `  - ${relHop}`,
      "- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints",
      "- known_gaps:",
      "",
    ].join("\n"),
    "utf8",
  );
  return { root, tagged, hop, outside, relTagged, relHop };
}

async function assertParity(label, symbol, root, filepath, python, cliPath, domainId) {
  const { status, parsed: fromCli } = cliLookup(
    symbol,
    root,
    filepath,
    python,
    cliPath,
    process.env,
    domainId,
  );
  if (status !== 0) {
    console.error(`[FAIL] ${label}: CLI status ${status}`, fromCli);
    process.exit(1);
  }
  const fromNode = await runLookup(symbol, filepath, {
    root,
    python,
    cliPath,
    domainId,
  });
  if (fromNode.error) {
    console.error(`[FAIL] ${label}: Node error`, fromNode);
    process.exit(1);
  }
  if (!deepEqual(fromCli, fromNode)) {
    console.error(`[FAIL] ${label}: JSON mismatch`);
    console.error("CLI:", JSON.stringify(fromCli, null, 2));
    console.error("Node:", JSON.stringify(fromNode, null, 2));
    process.exit(1);
  }
  console.log(`[OK] ${label} found=${fromNode.found}`);
  return fromNode;
}

async function assertPythonMissing(filepath) {
  const bogus = path.join(
    os.tmpdir(),
    `sac-python-missing-${Date.now()}-noexist`,
  );
  try {
    await runLookup("x", filepath, {
      root: resolveSacRoot(),
      python: bogus,
      timeoutMs: 5_000,
    });
    console.error("[FAIL] expected error when python missing");
    process.exit(1);
  } catch (err) {
    const msg = err?.message ?? String(err);
    if (!/not found|ENOENT|Failed to spawn|spawn error/i.test(msg)) {
      console.error("[FAIL] unexpected missing-python error:", msg);
      process.exit(1);
    }
    console.log("[OK] python missing → explicit error");
  }
}

async function assertListDomains(root, python, cliPath) {
  const fromNode = await runListDomains({ root, python, cliPath });
  const r = spawnSync(
    python,
    [cliPath, "list-domains", "--root", root, "--json"],
    { encoding: "utf8", windowsHide: true, env: process.env },
  );
  if (r.status !== 0) {
    console.error("[FAIL] list-domains CLI", r.stderr);
    process.exit(1);
  }
  const fromCli = JSON.parse((r.stdout || "").trim());
  if (!deepEqual(fromCli, fromNode)) {
    console.error("[FAIL] list-domains catalog mismatch", fromCli, fromNode);
    process.exit(1);
  }
  if (fromNode.mode !== "catalog" || fromNode.count < 1) {
    console.error("[FAIL] expected catalog mode", fromNode);
    process.exit(1);
  }
  const card = fromNode.domains[0];
  const allowedCatalogKeys = new Set([
    "domain_id",
    "summary",
    "files_count",
  ]);
  const forbiddenCatalogKeys = [
    "files",
    "anchor_symbols",
    "anchor_hint",
    "drawer_file",
    "drawer_refs",
    "on_edit",
    "onboarded",
    "known_gaps",
    "intent",
    "path",
  ];
  for (const key of Object.keys(card)) {
    if (!allowedCatalogKeys.has(key)) {
      console.error("[FAIL] catalog card has non-minimal key", key, card);
      process.exit(1);
    }
  }
  for (const key of forbiddenCatalogKeys) {
    if (Object.prototype.hasOwnProperty.call(card, key)) {
      console.error("[FAIL] catalog must not include", key, card);
      process.exit(1);
    }
  }
  if (
    !card.domain_id ||
    !(card.files_count >= 1) ||
    !card.summary ||
    typeof card.summary !== "string"
  ) {
    console.error("[FAIL] catalog card incomplete", card);
    process.exit(1);
  }
  if (fromNode.path || fromNode.domains.some((d) => d.path)) {
    console.error("[FAIL] catalog must not expose absolute path", fromNode);
    process.exit(1);
  }

  const expanded = await runListDomains({
    root,
    python,
    cliPath,
    domainId: "smoke_domain",
  });
  if (expanded.mode !== "expand" || !expanded.domains?.[0]?.files?.length) {
    console.error("[FAIL] expand missing files", expanded);
    process.exit(1);
  }
  if (!expanded.domains[0].anchor_symbols?.length) {
    console.error("[FAIL] expand missing anchors", expanded);
    process.exit(1);
  }
  console.log(
    `[OK] list-domains catalog+expand count=${fromNode.count} files=${expanded.domains[0].files.length}`,
  );
}

async function assertContext(root, python, cliPath) {
  const args = [
    cliPath,
    "context",
    "--domain",
    "smoke_domain",
    "--root",
    root,
    "--json",
  ];
  const r = spawnSync(python, args, {
    encoding: "utf8",
    windowsHide: true,
    env: process.env,
  });
  if (r.status !== 0) {
    console.error("[FAIL] context CLI", r.stderr, r.stdout);
    process.exit(1);
  }
  const fromCli = JSON.parse((r.stdout || "").trim());
  const fromNode = await runContext({
    root,
    python,
    cliPath,
    domainId: "smoke_domain",
  });
  if (!deepEqual(fromCli, fromNode)) {
    console.error("[FAIL] context MCP≡CLI mismatch", fromCli, fromNode);
    process.exit(1);
  }
  const constraints = fromNode.constraints || [];
  const symbols = new Set(constraints.map((item) => item.symbol));
  if (
    fromNode.mode !== "context" ||
    !symbols.has("SmokeArch") ||
    !symbols.has("SmokeRegr") ||
    !symbols.has("SmokeDeprecated") ||
    !symbols.has("SmokeMissingReplacement") ||
    symbols.has("SmokeOutside")
  ) {
    console.error("[FAIL] context selection", fromNode);
    process.exit(1);
  }
  if (!(fromNode.warnings || []).some((w) => w.includes("deprecated_replacement_required"))) {
    console.error("[FAIL] context missing deprecated replacement warning", fromNode);
    process.exit(1);
  }
  const deprecated = constraints.find((item) => item.symbol === "SmokeDeprecated");
  if (deprecated?.replacement !== "SmokeArch") {
    console.error("[FAIL] context deprecated replacement", deprecated);
    process.exit(1);
  }
  const regr = constraints.find((item) => item.symbol === "SmokeRegr");
  if (!regr?.hop1?.some((item) => item.symbol === "SmokeHop" && item.found)) {
    console.error("[FAIL] context scoped hop1", regr);
    process.exit(1);
  }
  const viaHandler = await getSacContextPayload("smoke_domain", {
    root,
    python,
    cliPath,
  });
  if (!deepEqual(fromCli, viaHandler)) {
    console.error("[FAIL] getSacContextPayload mismatch");
    process.exit(1);
  }

  const limited = await runContext({
    root,
    python,
    cliPath,
    domainId: "smoke_domain",
    env: { SAC_CONTEXT_MAX_BYTES: "512" },
  });
  if (
    limited.error ||
    limited.payload_status !== "OVER_BUDGET" ||
    limited.payload_warn !== "OVER_BUDGET" ||
    limited.hop1_compact !== true ||
    !(limited.source_payload_bytes > limited.max_payload_bytes) ||
    limited.constraints.length + limited.omitted_constraints.length !==
      fromNode.selected_count
  ) {
    console.error("[FAIL] context over budget must return partial overlay with no silent loss", limited);
    process.exit(1);
  }
  console.log(
    `[OK] context MCP≡CLI selected=${fromNode.selected_count}; over budget partial overlay explicit`,
  );
}

async function assertDiscover(root, python, cliPath) {
  const r = spawnSync(
    python,
    [cliPath, "discover", "--domain", "smoke_domain", "--root", root, "--json"],
    { encoding: "utf8", windowsHide: true, env: process.env },
  );
  if (r.status !== 0) {
    console.error("[FAIL] discover CLI", r.stderr, r.stdout);
    process.exit(1);
  }
  const fromCli = JSON.parse((r.stdout || "").trim());
  const fromNode = await runDiscover({
    root,
    python,
    cliPath,
    domainId: "smoke_domain",
  });
  if (!deepEqual(fromCli, fromNode)) {
    console.error("[FAIL] discover MCP≡CLI mismatch", fromCli, fromNode);
    process.exit(1);
  }
  if (fromNode.mode !== "discover" || fromNode.tag_count < 6) {
    console.error("[FAIL] discover expected tags", fromNode);
    process.exit(1);
  }
  const symbols = new Set((fromNode.tags || []).map((t) => t.symbol));
  if (
    !symbols.has("SmokeArch") ||
    !symbols.has("SmokeHop") ||
    !symbols.has("SmokeDeprecated") ||
    !symbols.has("SmokeMissingReplacement")
  ) {
    console.error("[FAIL] discover missing domain symbols", symbols);
    process.exit(1);
  }
  if (symbols.has("SmokeOutside")) {
    console.error("[FAIL] discover leaked outside-domain tag", fromNode);
    process.exit(1);
  }
  const allowedTagKeys = new Set([
    "file",
    "line",
    "tag_type",
    "symbol",
    "verify",
    "replacement",
  ]);
  if (!(fromNode.warnings || []).some((w) => w.includes("deprecated_replacement_required"))) {
    console.error("[FAIL] discover missing deprecated replacement warning", fromNode);
    process.exit(1);
  }
  const deprecated = (fromNode.tags || []).find(
    (tag) =>
      tag.symbol === "SmokeDeprecated" && tag.tag_type === "DEPRECATED",
  );
  if (deprecated?.replacement !== "SmokeArch") {
    console.error("[FAIL] discover deprecated replacement", deprecated);
    process.exit(1);
  }
  const forbiddenTagKeys = ["constraint", "trigger"];
  for (const tag of fromNode.tags || []) {
    for (const key of Object.keys(tag)) {
      if (!allowedTagKeys.has(key)) {
        console.error("[FAIL] discover tag has non-slim key", key, tag);
        process.exit(1);
      }
    }
    for (const key of forbiddenTagKeys) {
      if (Object.prototype.hasOwnProperty.call(tag, key)) {
        console.error("[FAIL] discover must not include", key, tag);
        process.exit(1);
      }
    }
  }

  const viaHandler = await discoverSacPayload("smoke_domain", {
    root,
    python,
    cliPath,
  });
  if (!deepEqual(fromCli, viaHandler)) {
    console.error("[FAIL] discoverSacPayload mismatch");
    process.exit(1);
  }
  console.log(`[OK] discover MCP≡CLI tag_count=${fromNode.tag_count}`);
}

async function assertUnscopedBlocked(root, python, cliPath) {
  const { status, parsed: fromCli } = cliLookup(
    "SmokeArch",
    root,
    undefined,
    python,
    cliPath,
  );
  if (status === 0 || fromCli.code !== "filepath_required") {
    console.error("[FAIL] expected filepath_required without --path", fromCli);
    process.exit(1);
  }
  if (!fromCli.pause_hint || fromCli.hint_tool !== "list_sac_domains") {
    console.error("[FAIL] missing pause_hint/hint_tool", fromCli);
    process.exit(1);
  }
  if (fromCli.matches || fromCli.found === true || fromCli.hop1) {
    console.error("[FAIL] PAUSE must not include matches/found/hop1", fromCli);
    process.exit(1);
  }

  const fromNode = await getSacConstraintsPayload("SmokeArch", undefined, {
    root,
    python,
    cliPath,
  });
  if (!deepEqual(fromCli, fromNode)) {
    console.error("[FAIL] MCP≡CLI negative parity mismatch");
    console.error("CLI:", JSON.stringify(fromCli, null, 2));
    console.error("Node:", JSON.stringify(fromNode, null, 2));
    process.exit(1);
  }
  console.log("[OK] MCP≡CLI filepath_required (zero matches)");
}

async function assertOutsideDomainsParity(root, python, cliPath) {
  const { status, parsed: fromCli } = cliLookup(
    "SmokeArch",
    root,
    "no/such/file.py",
    python,
    cliPath,
  );
  if (status === 0 || fromCli.code !== "filepath_not_in_sac_domains") {
    console.error("[FAIL] expected filepath_not_in_sac_domains", fromCli);
    process.exit(1);
  }
  const fromNode = await getSacConstraintsPayload(
    "SmokeArch",
    "no/such/file.py",
    { root, python, cliPath },
  );
  if (!deepEqual(fromCli, fromNode)) {
    console.error("[FAIL] MCP≡CLI membership mismatch", fromCli, fromNode);
    process.exit(1);
  }
  if (fromNode.matches || fromNode.found === true) {
    console.error("[FAIL] membership PAUSE leaked matches", fromNode);
    process.exit(1);
  }
  console.log("[OK] MCP≡CLI filepath_not_in_sac_domains");
}

async function assertDomainMembership(root, tagged, python, cliPath) {
  const { status, parsed: fromCli } = cliLookup(
    "SmokeArch",
    root,
    tagged,
    python,
    cliPath,
    process.env,
    "missing_domain",
  );
  if (status === 0 || fromCli.code !== "domain_not_found") {
    console.error("[FAIL] expected domain_not_found", fromCli);
    process.exit(1);
  }
  const fromNode = await getSacConstraintsPayload("SmokeArch", tagged, {
    root,
    python,
    cliPath,
    domainId: "missing_domain",
  });
  if (!deepEqual(fromCli, fromNode)) {
    console.error("[FAIL] domain_not_found MCP≡CLI mismatch", fromCli, fromNode);
    process.exit(1);
  }
  console.log("[OK] MCP≡CLI domain_not_found on Verify");
}

async function assertHop1Scoped(root, tagged, python, cliPath) {
  const result = await assertParity(
    "REGR+path hop1 scoped",
    "SmokeRegr",
    root,
    tagged,
    python,
    cliPath,
    "smoke_domain",
  );
  const hop1 = result.matches?.[0]?.hop1 || [];
  const hopFound = hop1.find((h) => h.symbol === "SmokeHop" && h.found);
  if (!hopFound) {
    console.error("[FAIL] expected SmokeHop in scoped hop1", hop1);
    process.exit(1);
  }
  const warnings = (result.warnings || []).join("\n");
  if (
    !/hop1_domain_scan/.test(warnings)
  ) {
    console.error("[FAIL] expected scoped hop1 warning", result.warnings);
    process.exit(1);
  }
  if (/hop1_full_scan/.test(warnings)) {
    console.error("[FAIL] full scan should not run when domain scoped", warnings);
    process.exit(1);
  }
  console.log("[OK] hop1 scoped (no full-root scan)");
}

function assertPreOnboardLookup(root, outside, python, cliPath) {
  const args = [
    cliPath,
    "lookup",
    "SmokeOutside",
    "--root",
    root,
    "--path",
    outside,
    "--pre-onboard",
    "--json",
  ];
  const valid = spawnSync(python, args, {
    encoding: "utf8",
    windowsHide: true,
    env: process.env,
  });
  const validReport = JSON.parse((valid.stdout || "").trim());
  if (valid.status !== 0 || validReport.found !== true) {
    console.error("[FAIL] pre-onboard lookup must find explicit outside-domain file", validReport);
    process.exit(1);
  }
  const warnings = (validReport.warnings || []).join("\n");
  for (const expected of [
    "arch_imperative_required",
    "invalid_trigger tag=REGR trigger=RULE allowed=WARNING|CRITICAL",
    "regr_verify_required",
  ]) {
    if (!warnings.includes(expected)) {
      console.error("[FAIL] missing canonical contract warning", expected, validReport);
      process.exit(1);
    }
  }

  const invalid = spawnSync(python, [...args, "--domain", "smoke_domain"], {
    encoding: "utf8",
    windowsHide: true,
    env: process.env,
  });
  const invalidReport = JSON.parse((invalid.stdout || "").trim());
  if (invalid.status !== 1 || invalidReport.code !== "pre_onboard_domain_forbidden") {
    console.error("[FAIL] pre-onboard lookup must reject --domain", invalidReport);
    process.exit(1);
  }
  console.log("[OK] pre-onboard lookup bounded + canonical contract warnings");
}

async function assertValidateTagBlocks(root, python, cliPath) {
  // --lenient: this fixture intentionally carries an unmapped anchor (a quality violation under the strict default).
  const args = [cliPath, "validate", "--root", root, "--lenient", "--json"];
  const valid = spawnSync(python, args, {
    encoding: "utf8",
    windowsHide: true,
    env: process.env,
  });
  const validReport = JSON.parse((valid.stdout || "").trim());
  if (valid.status !== 0 || validReport.count !== 0) {
    console.error("[FAIL] contiguous SAC tag block must validate", validReport);
    process.exit(1);
  }
  if (
    !(validReport.warnings || []).some((warning) =>
      warning.includes(
        "UNMAPPED_ANCHOR_SYMBOL domain=smoke_domain symbol=SmokeUnmappedAnchor",
      ),
    )
  ) {
    console.error("[FAIL] validate must report unmapped anchor symbol", validReport);
    process.exit(1);
  }

  const orphan = path.join(root, "src", "orphan.py");
  fs.writeFileSync(
    orphan,
    "# SAC:DEPRECATED: CRITICAL - SmokeOrphan: MUST NOT be used; replacement: none\n",
    "utf8",
  );
  const invalid = spawnSync(python, args, {
    encoding: "utf8",
    windowsHide: true,
    env: process.env,
  });
  const invalidReport = JSON.parse((invalid.stdout || "").trim());
  if (
    invalid.status !== 1 ||
    invalidReport.count !== 1 ||
    invalidReport.orphans?.[0]?.tag_type !== "DEPRECATED"
  ) {
    console.error("[FAIL] orphan DEPRECATED must fail validate", invalidReport);
    process.exit(1);
  }
  fs.rmSync(orphan, { force: true });
  console.log("[OK] validate contiguous tag block + DEPRECATED orphan");
}

const CONFORMANCE_CODE_RE =
  /\b(unsupported_sac_grammar|invalid_trigger|arch_imperative_required|regr_verify_required|deprecated_replacement_required|regr_verify_trailing_punctuation|verbose_narrative_constraint|constraint_too_verbose|forbidden_markup_in_constraint|UNMAPPED_ANCHOR_SYMBOL|coarse_coverage_lazy_domain|verify_target_unresolved|replacement_target_unresolved|constraint_unresolved_identifier|tag_obligation_overload|untagged_signal_symbol|signals_lexicon_invalid|regr_verify_self_reference|ui_slot_invalid|ui_screen_required|ui_triggers_required|ui_flow_target_required|ui_trigger_unresolved|ui_domain_unresolved|ui_trigger_self_reference)\b/;

// Advisory codes: reported by validate but never change the exit code.
const CONFORMANCE_NON_BLOCKING = new Set([
  "coarse_coverage_lazy_domain",
  "untagged_signal_symbol",
  "constraint_unresolved_identifier",
  "tag_obligation_overload",
  "regr_verify_self_reference",
  "ui_trigger_self_reference",
]);

function writeConformanceCase(root, c) {
  const body = c.lines.concat(
    Array.from({ length: c.pad ?? 0 }, (_, i) => `filler${i} = ${i}`),
  );
  fs.writeFileSync(path.join(root, `case${c.ext}`), body.join("\n") + "\n", "utf8");
  if (!c.domain) return;
  const docs = path.join(root, "sac-context", "docs");
  fs.mkdirSync(docs, { recursive: true });
  if (c.signals) {
    fs.writeFileSync(path.join(docs, "SAC_signals.json"), JSON.stringify(c.signals), "utf8");
  }
  fs.writeFileSync(
    path.join(docs, "SAC_domains.md"),
    [
      "# SAC Domain Index",
      "",
      "## conformance",
      "- intent: Conformance corpus fixture",
      "- onboarded: 2026-10-08",
      `- anchor_symbols: ${c.domain}`,
      "- files:",
      `  - case${c.ext}`,
      "- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints",
      "- known_gaps:",
      "",
    ].join("\n"),
    "utf8",
  );
}

// Tag-line conformance: validate (strict default) must report exactly `expect`, twice, byte-identical.
function assertConformanceCorpus(python, cliPath) {
  const corpus = JSON.parse(
    fs.readFileSync(path.join(__dirname, "conformance.json"), "utf8"),
  );
  for (const c of corpus.cases) {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "sac_conf_"));
    try {
      writeConformanceCase(root, c);
      const run = () =>
        spawnSync(python, [cliPath, "validate", "--root", root, "--json"], {
          encoding: "utf8",
          windowsHide: true,
        });
      const first = run();
      const second = run();
      if (first.stdout !== second.stdout || first.status !== second.status) {
        console.error(`[FAIL] conformance ${c.name}: validate is not idempotent`);
        process.exit(1);
      }
      const report = JSON.parse((first.stdout || "").trim());
      const got = new Set();
      if (report.count > 0) got.add("orphan");
      for (const w of report.warnings || []) {
        const m = CONFORMANCE_CODE_RE.exec(w);
        if (m) got.add(m[1]);
      }
      const gotSorted = [...got].sort();
      const wantSorted = [...c.expect].sort();
      const blocking = gotSorted.some((code) => !CONFORMANCE_NON_BLOCKING.has(code));
      const wantExit = c.exit ?? (blocking ? 1 : 0);
      if (!deepEqual(gotSorted, wantSorted) || first.status !== wantExit) {
        console.error(
          `[FAIL] conformance ${c.name}: want ${JSON.stringify(wantSorted)} exit=${wantExit}, got ${JSON.stringify(gotSorted)} exit=${first.status}`,
        );
        console.error(first.stdout, first.stderr);
        process.exit(1);
      }
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  }
  console.log(`[OK] conformance corpus ${corpus.cases.length} cases (strict default, idempotent)`);
}

async function assertCapillarity(root, python, cliPath) {
  // Dedicated clean domain: ARCH+REGR only so fitness can be FIT with full claims.
  const capSrc = path.join(root, "src", "cap_clean.py");
  fs.writeFileSync(
    capSrc,
    [
      "# SAC:ARCH: RULE - CapArch: MUST remain the SUMMARY/EXTEND anchor.",
      "def CapArch():",
      "    pass",
      "",
      "# SAC:REGR: WARNING - CapRegr: you MUST verify: CapArch",
      "def CapRegr():",
      "    pass",
      "",
    ].join("\n"),
    "utf8",
  );
  const relCap = path.relative(root, capSrc).replace(/\\/g, "/");
  const domainsPath = path.join(root, "sac-context", "docs", "SAC_domains.md");
  const existing = fs.readFileSync(domainsPath, "utf8");
  fs.writeFileSync(
    domainsPath,
    [
      existing.trimEnd(),
      "",
      "## cap_domain",
      "- intent: Capillarity budget/fitness fixture",
      "- onboarded: 2026-07-27",
      "- drawer_file: .context/docs/architecture_drawers/02_engines_mechanisms.md",
      "- drawer_refs: MECH-CAP",
      "- anchor_symbols: CapArch, CapRegr",
      "- files:",
      `  - ${relCap}`,
      "- context_scenarios: SUMMARY, EXTEND, REGRESSION",
      "- coverage_claims:",
      `  - CAP_SUMMARY | SUMMARY | ARCH | CapArch | ${relCap}`,
      `  - CAP_EXTEND | EXTEND | ARCH | CapArch | ${relCap}`,
      `  - CAP_REGR | REGRESSION | REGR | CapRegr | ${relCap}`,
      "- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints",
      "- known_gaps:",
      "",
    ].join("\n"),
    "utf8",
  );

  // Case A: complete domain under default budget → PASS + payload OK
  const okCli = spawnSync(
    python,
    [cliPath, "capillarity", "--domain", "cap_domain", "--root", root, "--json"],
    { encoding: "utf8", windowsHide: true, env: process.env },
  );
  const okPayload = JSON.parse((okCli.stdout || "").trim());
  const okNode = await assessSacCapillarityPayload("cap_domain", {
    root,
    python,
    cliPath,
  });
  if (!deepEqual(okPayload, okNode)) {
    console.error("[FAIL] capillarity MCP≡CLI mismatch", okPayload, okNode);
    process.exit(1);
  }
  if (
    okCli.status !== 0 ||
    okPayload.status !== "SUFFICIENT" ||
    okPayload.fitness_status !== "FIT" ||
    okPayload.payload_status !== "OK" ||
    okPayload.payload_warn != null ||
    okPayload.quality_status !== "PASS"
  ) {
    console.error("[FAIL] capillarity case A expected PASS under budget", okPayload);
    process.exit(1);
  }

  // Case A': OVER_BUDGET must NOT fail quality when coverage+fitness sound
  const overCli = spawnSync(
    python,
    [cliPath, "capillarity", "--domain", "cap_domain", "--root", root, "--json"],
    {
      encoding: "utf8",
      windowsHide: true,
      env: { ...process.env, SAC_CONTEXT_MAX_BYTES: "512" },
    },
  );
  const overPayload = JSON.parse((overCli.stdout || "").trim());
  const overNode = await runCapillarity({
    root,
    python,
    cliPath,
    domainId: "cap_domain",
    env: { SAC_CONTEXT_MAX_BYTES: "512" },
  });
  if (!deepEqual(overPayload, overNode)) {
    console.error(
      "[FAIL] capillarity OVER_BUDGET MCP≡CLI mismatch",
      overPayload,
      overNode,
    );
    process.exit(1);
  }
  if (
    overCli.status !== 0 ||
    overPayload.status !== "SUFFICIENT" ||
    overPayload.fitness_status !== "FIT" ||
    overPayload.payload_status !== "OVER_BUDGET" ||
    overPayload.payload_warn !== "OVER_BUDGET" ||
    overPayload.quality_status !== "PASS"
  ) {
    console.error(
      "[FAIL] capillarity case A' OVER_BUDGET must PASS with payload_warn",
      overPayload,
    );
    process.exit(1);
  }

  // Case B: insufficient claims → still FAIL
  fs.writeFileSync(
    domainsPath,
    [
      existing.trimEnd(),
      "",
      "## cap_domain",
      "- intent: Capillarity budget/fitness fixture",
      "- onboarded: 2026-07-27",
      "- drawer_file: .context/docs/architecture_drawers/02_engines_mechanisms.md",
      "- drawer_refs: MECH-CAP",
      "- anchor_symbols: CapArch, CapRegr",
      "- files:",
      `  - ${relCap}`,
      "- context_scenarios: SUMMARY, EXTEND, REGRESSION",
      "- coverage_claims:",
      `  - CAP_SUMMARY | SUMMARY | ARCH | CapArch | ${relCap}`,
      `  - CAP_EXTEND | EXTEND | ARCH | CapArch | ${relCap}`,
      `  - CAP_REGR | REGRESSION | REGR | CapMissing | ${relCap}`,
      "- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints",
      "- known_gaps:",
      "",
    ].join("\n"),
    "utf8",
  );
  const insuffCli = spawnSync(
    python,
    [cliPath, "capillarity", "--domain", "cap_domain", "--root", root, "--json"],
    { encoding: "utf8", windowsHide: true, env: process.env },
  );
  const insuffPayload = JSON.parse((insuffCli.stdout || "").trim());
  if (
    insuffCli.status === 0 ||
    insuffPayload.status !== "INSUFFICIENT" ||
    insuffPayload.quality_status !== "FAIL"
  ) {
    console.error("[FAIL] capillarity case B expected INSUFFICIENT FAIL", insuffPayload);
    process.exit(1);
  }

  // Case B2: context must fail closed with domain_contract_violation on failing capillarity
  const contextViolatedCli = spawnSync(
    python,
    [cliPath, "context", "--domain", "cap_domain", "--root", root, "--json"],
    { encoding: "utf8", windowsHide: true, env: process.env },
  );
  const contextViolatedPayload = JSON.parse((contextViolatedCli.stdout || "").trim());
  if (
    contextViolatedCli.status === 0 ||
    contextViolatedPayload.code !== "domain_contract_violation"
  ) {
    console.error("[FAIL] context on failing capillarity expected domain_contract_violation", contextViolatedPayload);
    process.exit(1);
  }
  const contextViolatedNode = await runContext({
    root,
    python,
    cliPath,
    domainId: "cap_domain",
  });
  if (!deepEqual(contextViolatedPayload, contextViolatedNode)) {
    console.error("[FAIL] context domain_contract_violation MCP≡CLI mismatch", contextViolatedPayload, contextViolatedNode);
    process.exit(1);
  }

  // Case C: extreme overflow still explicit on Context (no truncate) — covered in assertContext
  console.log(
    "[OK] capillarity A/A'/B: PASS under budget; PASS+WARN over budget; INSUFFICIENT FAIL; context fails closed",
  );
}

function runCliRaw(python, cliPath, args, env = process.env) {
  const r = spawnSync(python, [cliPath, ...args], {
    encoding: "utf8",
    windowsHide: true,
    env,
  });
  if (r.error) {
    throw new Error(`CLI spawn failed: ${r.error.message}`);
  }
  const stdout = (r.stdout || "").trim();
  return {
    status: r.status,
    stdout,
    stderr: (r.stderr || "").trim(),
    json: stdout ? JSON.parse(stdout) : null,
  };
}

async function assertNormalizedContracts(python, cliPath) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "sac_norm_smoke_"));
  const patchDir = fs.mkdtempSync(path.join(os.tmpdir(), "sac_norm_patches_"));
  try {
    const libDir = path.join(root, "lib");
    const fnDir = path.join(root, "functions");
    const docsDir = path.join(root, "sac-context", "docs");
    const domainsDir = path.join(docsDir, "domains");
    fs.mkdirSync(libDir, { recursive: true });
    fs.mkdirSync(fnDir, { recursive: true });
    fs.mkdirSync(domainsDir, { recursive: true });

    const alphaLines = [
      "import 'unrouted_helper.dart';",
      "",
      "// SAC:ARCH: RULE - AlphaAnchorRule: MUST keep anchor rule.",
      "class AlphaAnchorRule {",
      "  // SAC:ARCH: CONSTRAINT - AlphaAnchorConstraint: MUST keep anchor constraint.",
      "  void AlphaAnchorConstraint() {}",
      "",
      "  // SAC:ARCH: RULE - suppArchRule: MUST keep supplemental rule.",
      "  void suppArchRule() {}",
      "",
      "  // SAC:ARCH: CONSTRAINT - suppArchConst: MUST keep supplemental constraint.",
      "  void suppArchConst() {}",
      "",
      "  // SAC:REGR: CRITICAL - critWork: MUST keep critical contract; verify: warnWork, BetaTarget.crossPeer",
      "  void critWork({required int count}) {",
      "    final x = count + 1;",
      "    unroutedHelper();",
      "  }",
      "",
      "  // SAC:REGR: WARNING - warnWork: MUST keep warning contract; verify: critWork",
      "  void warnWork({required String label}) {",
      "    final msg = label.trim();",
      "    print(msg);",
      "  }",
      "",
      "  // SAC:DEPRECATED: WARNING - legacyApi: MUST NOT use legacyApi; replacement: critWork",
      "  void legacyApi() {}",
      "}",
    ];
    const alphaTsLines = [
      '// SAC:REGR: CRITICAL - callableWork: MUST keep callable work; verify: helperCallable',
      "export const callableWork = onCall(",
      '  { region: "southamerica-east1" },',
      "  async (req) => {",
      "    return req.data;",
      "  },",
      ");",
      "",
      "// SAC:ARCH: RULE - helperCallable: MUST keep helper callable.",
      "export function helperCallable() {}",
    ];
    const betaLines = [
      "class BetaTarget {",
      "  // SAC:ARCH: RULE - crossPeer: MUST keep cross domain peer.",
      "  void crossPeer() {}",
      "}",
    ];
    const unroutedLines = ["void unroutedHelper() {}"];
    const selfRefLines = [
      "// SAC:REGR: CRITICAL - selfRefWork: MUST guard self; verify: selfRefWork",
      "void selfRefWork() {",
      "  final a = 1;",
      "}",
    ];
    const dupOneLines = [
      "// SAC:ARCH: RULE - dupSym: MUST stay duplicated one.",
      "void dupSym() {}",
    ];
    const dupTwoLines = [
      "class DupTwoOwner {",
      "  // SAC:REGR: WARNING - dupSym: MUST stay duplicated two; verify: betaRef",
      "  void dupSym() {}",
      "",
      "  // SAC:DEPRECATED: WARNING - oldDupUser: MUST NOT call dupSym; replacement: dupSym",
      "  void oldDupUser() {}",
      "}",
      "",
      "void betaRef() {}",
    ];
    const dupCallerLines = [
      "// SAC:REGR: WARNING - dupCaller: MUST verify peer; verify: dupSym, DupTwoOwner.dupSym",
      "void dupCaller() {}",
    ];

    fs.writeFileSync(path.join(libDir, "alpha.dart"), alphaLines.join("\n") + "\n", "utf8");
    fs.writeFileSync(path.join(fnDir, "alpha.ts"), alphaTsLines.join("\n") + "\n", "utf8");
    fs.writeFileSync(path.join(libDir, "beta.dart"), betaLines.join("\n") + "\n", "utf8");
    fs.writeFileSync(path.join(libDir, "unrouted_helper.dart"), unroutedLines.join("\n") + "\n", "utf8");
    fs.writeFileSync(path.join(libDir, "self_ref.dart"), selfRefLines.join("\n") + "\n", "utf8");
    fs.writeFileSync(path.join(libDir, "dup_one.dart"), dupOneLines.join("\n") + "\n", "utf8");
    fs.writeFileSync(path.join(libDir, "dup_two.dart"), dupTwoLines.join("\n") + "\n", "utf8");
    fs.writeFileSync(path.join(libDir, "dup_caller.dart"), dupCallerLines.join("\n") + "\n", "utf8");

    fs.writeFileSync(
      path.join(docsDir, "SAC_domains.md"),
      [
        "# SAC Domain Index",
        "format: split-v1",
        "sac_drawer: sac-context/docs/domains/{domain_id}.md",
        "> Route L0 only. Drawer = anchors/files/claims; open via get_sac_context(domain_id).",
        "> domain_id | intent (<=50) | files_count",
        "alpha_dom | Alpha domain fixture for normalized contracts | 2",
        "beta_dom | Beta domain fixture for cross-domain hop1 | 1",
        "",
      ].join("\n"),
      "utf8",
    );
    fs.writeFileSync(
      path.join(domainsDir, "alpha_dom.md"),
      [
        "## alpha_dom",
        "- intent: Alpha domain fixture for normalized contracts",
        "- onboarded: 2026-11-17",
        "- anchor_symbols: AlphaAnchorRule, AlphaAnchorConstraint",
        "- files:",
        "  - lib/alpha.dart",
        "  - functions/alpha.ts",
        "- context_scenarios: SUMMARY, EXTEND, REGRESSION",
        "- coverage_claims:",
        "  - A_SUM_RULE | SUMMARY | ARCH | AlphaAnchorRule | lib/alpha.dart",
        "  - A_EXT_CONST | EXTEND | ARCH | AlphaAnchorConstraint | lib/alpha.dart",
        "  - A_REG_CRIT | REGRESSION | REGR | critWork | lib/alpha.dart",
        "  - A_REG_WARN | REGRESSION | REGR | warnWork | lib/alpha.dart",
        "  - A_REG_TS | REGRESSION | REGR | callableWork | functions/alpha.ts",
        "  - A_DEP_OLD | SUMMARY | DEPRECATED | legacyApi | lib/alpha.dart",
        "- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints",
        "- known_gaps:",
        "",
      ].join("\n"),
      "utf8",
    );
    fs.writeFileSync(
      path.join(domainsDir, "beta_dom.md"),
      [
        "## beta_dom",
        "- intent: Beta domain fixture for cross-domain hop1",
        "- onboarded: 2026-11-17",
        "- anchor_symbols: crossPeer",
        "- files:",
        "  - lib/beta.dart",
        "- context_scenarios: SUMMARY, EXTEND",
        "- coverage_claims:",
        "  - B_SUM_PEER | SUMMARY | ARCH | crossPeer | lib/beta.dart",
        "  - B_EXT_PEER | EXTEND | ARCH | crossPeer | lib/beta.dart",
        "- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints",
        "- known_gaps:",
        "",
      ].join("\n"),
      "utf8",
    );

    // Track 01: repo-map --check read-only, --query auto-refresh, --unrouted stale refresh
    const repoMapFile = path.join(root, "sac-context", ".sac", "repo_map.md");
    const checkMissing = runCliRaw(python, cliPath, ["repo-map", "--root", root, "--check", "--json"]);
    if (checkMissing.status !== 1 || checkMissing.json?.reason !== "missing" || fs.existsSync(repoMapFile)) {
      console.error("[FAIL] repo-map --check must be strictly read-only on missing map", checkMissing);
      process.exit(1);
    }
    const queryFirst = runCliRaw(python, cliPath, ["repo-map", "--root", root, "--query", "callableWork", "--json"]);
    if (
      queryFirst.status !== 0 ||
      queryFirst.json?.refreshed !== true ||
      queryFirst.json?.refresh_reason !== "missing" ||
      !queryFirst.json?.matches?.some((m) => m.file === "functions/alpha.ts") ||
      !fs.existsSync(repoMapFile)
    ) {
      console.error("[FAIL] repo-map --query must auto-create missing map", queryFirst);
      process.exit(1);
    }
    const querySecond = await findSacLocationPayload("callableWork", { root, python, cliPath });
    if (!deepEqual({ ...queryFirst.json, refreshed: false, refresh_reason: null }, querySecond)) {
      console.error("[FAIL] findSacLocationPayload repeat parity/refreshed mismatch", querySecond);
      process.exit(1);
    }
    fs.appendFileSync(path.join(libDir, "unrouted_helper.dart"), "void extraUnrouted() {}\n", "utf8");
    const unroutedRes = runCliRaw(python, cliPath, ["repo-map", "--root", root, "--unrouted", "--json"]);
    if (
      unroutedRes.status !== 0 ||
      unroutedRes.json?.refreshed !== true ||
      unroutedRes.json?.refresh_reason !== "stale" ||
      !unroutedRes.json?.unrouted?.some((u) => u.file === "lib/unrouted_helper.dart")
    ) {
      console.error("[FAIL] repo-map --unrouted must auto-refresh stale map", unroutedRes);
      process.exit(1);
    }

    // Track 02: full ARCH inclusion without OVER_SELECT, RULE > CONSTRAINT OVER_BUDGET, Class.method + cross-domain hop1
    const valReport = runCliRaw(python, cliPath, ["validate", "--root", root, "--json"]);
    if (
      valReport.status !== 0 ||
      !(valReport.json?.warnings || []).some(
        (w) => w.includes("symbol=suppArchConst") && w.includes("enters_context=yes requires_claim=no"),
      ) ||
      !(valReport.json?.warnings || []).some((w) => w.includes("regr_verify_self_reference symbol=selfRefWork"))
    ) {
      console.error("[FAIL] validate must allow supplemental ARCH (requires_claim=no) and warn self-ref", valReport);
      process.exit(1);
    }

    const capAlpha = runCliRaw(python, cliPath, ["capillarity", "--domain", "alpha_dom", "--root", root, "--json"]);
    if (
      capAlpha.status !== 0 ||
      capAlpha.json?.status !== "SUFFICIENT" ||
      capAlpha.json?.fitness_status !== "FIT" ||
      capAlpha.json?.quality_status !== "PASS" ||
      capAlpha.json?.uncontracted_context_tag_count !== 0 ||
      capAlpha.json?.context_selected_tag_count !== 9
    ) {
      console.error("[FAIL] capillarity alpha_dom must pass with all 9 tags selected", capAlpha);
      process.exit(1);
    }

    const ctxAlpha = runCliRaw(python, cliPath, ["context", "--domain", "alpha_dom", "--root", root, "--json"]);
    const critItem = (ctxAlpha.json?.constraints || []).find((c) => c.symbol === "critWork");
    if (
      ctxAlpha.status !== 0 ||
      ctxAlpha.json?.selected_count !== 9 ||
      (ctxAlpha.json?.warnings || []).length !== 0 ||
      !critItem?.hop1?.some((h) => h.symbol === "BetaTarget.crossPeer" && h.found === true && h.match?.file?.endsWith("lib/beta.dart"))
    ) {
      console.error("[FAIL] context alpha_dom must select all 9 tags and resolve cross-domain Class.method hop1 quietly", ctxAlpha);
      process.exit(1);
    }

    const gateAlpha = runCliRaw(python, cliPath, ["gate", "--domain", "alpha_dom", "--root", root, "--json"]);
    if (gateAlpha.status !== 0 || gateAlpha.json?.status !== "PASS") {
      console.error("[FAIL] gate alpha_dom must PASS", gateAlpha);
      process.exit(1);
    }

    const overBudget = runCliRaw(
      python,
      cliPath,
      ["context", "--domain", "alpha_dom", "--root", root, "--json"],
      { ...process.env, SAC_CONTEXT_MAX_BYTES: "512" },
    );
    const omittedOrder = (overBudget.json?.omitted_constraints || []).map((c) => c.symbol);
    const expectedDropOrder = [
      "suppArchConst",
      "helperCallable",
      "suppArchRule",
      "AlphaAnchorConstraint",
      "AlphaAnchorRule",
      "legacyApi",
      "warnWork",
      "callableWork",
      "critWork",
    ];
    if (!deepEqual(omittedOrder, expectedDropOrder)) {
      console.error("[FAIL] OVER_BUDGET priority RULE > CONSTRAINT mismatch", { omittedOrder, expectedDropOrder });
      process.exit(1);
    }

    // Track 01 + 03: diff-check 2-pass multi-lang CRITICAL vs WARNING, +/- hunks, self-ref, SAC-ACK
    const lineOf = (arr, needle) => arr.findIndex((l) => l.includes(needle)) + 1;
    const critBodyLn = lineOf(alphaLines, "final x = count + 1;");
    const warnBodyLn = lineOf(alphaLines, "final msg = label.trim();");
    const warnSigLn = lineOf(alphaLines, "void warnWork(");
    const tsBodyLn = lineOf(alphaTsLines, "return req.data;");
    const betaMethodLn = lineOf(betaLines, "void crossPeer()");
    const selfRefBodyLn = lineOf(selfRefLines, "final a = 1;");

    const runPatch = (name, diffText) => {
      const pFile = path.join(patchDir, `${name}.patch`);
      fs.writeFileSync(pFile, diffText, "utf8");
      return runCliRaw(python, cliPath, ["diff-check", "--patch", pFile, "--root", root, "--json"]);
    };

    const critRes = runPatch(
      "crit_body",
      [
        "diff --git a/lib/alpha.dart b/lib/alpha.dart",
        "--- a/lib/alpha.dart",
        "+++ b/lib/alpha.dart",
        `@@ -${critBodyLn},1 +${critBodyLn},1 @@`,
        "-    final x = count + 1;",
        "+    final x = count + 2;",
      ].join("\n"),
    );
    if (
      critRes.status !== 1 ||
      critRes.json?.violations?.length !== 1 ||
      critRes.json?.violations?.[0]?.symbol !== "critWork" ||
      !critRes.json?.changed_symbols?.some((s) => s.symbol === "AlphaAnchorRule" && s.kind === "class-like")
    ) {
      console.error("[FAIL] diff-check CRITICAL Dart body edit must block and attribute enclosing class", critRes);
      process.exit(1);
    }

    const warnBodyRes = runPatch(
      "warn_body",
      [
        "diff --git a/lib/alpha.dart b/lib/alpha.dart",
        "--- a/lib/alpha.dart",
        "+++ b/lib/alpha.dart",
        `@@ -${warnBodyLn},1 +${warnBodyLn},1 @@`,
        "-    final msg = label.trim();",
        "+    final msg = label.trim().toLowerCase();",
      ].join("\n"),
    );
    if (
      warnBodyRes.status !== 0 ||
      warnBodyRes.json?.violations?.length !== 0 ||
      warnBodyRes.json?.warnings?.length !== 1 ||
      warnBodyRes.json?.warnings?.[0]?.symbol !== "warnWork"
    ) {
      console.error("[FAIL] diff-check WARNING body-only edit must exit 0 with warning", warnBodyRes);
      process.exit(1);
    }

    const warnSigRes = runPatch(
      "warn_sig",
      [
        "diff --git a/lib/alpha.dart b/lib/alpha.dart",
        "--- a/lib/alpha.dart",
        "+++ b/lib/alpha.dart",
        `@@ -${warnSigLn},1 +${warnSigLn},1 @@`,
        "-  void warnWork({required String label}) {",
        "+  void warnWork({required String label, bool trim = true}) {",
      ].join("\n"),
    );
    if (warnSigRes.status !== 1 || warnSigRes.json?.violations?.[0]?.symbol !== "warnWork") {
      console.error("[FAIL] diff-check WARNING signature edit must block", warnSigRes);
      process.exit(1);
    }

    const tsRes = runPatch(
      "ts_callable",
      [
        "diff --git a/functions/alpha.ts b/functions/alpha.ts",
        "--- a/functions/alpha.ts",
        "+++ b/functions/alpha.ts",
        `@@ -${tsBodyLn},1 +${tsBodyLn},1 @@`,
        "-    return req.data;",
        "+    return { ok: req.data };",
      ].join("\n"),
    );
    if (
      tsRes.status !== 1 ||
      tsRes.json?.unknown_language_files?.length !== 0 ||
      tsRes.json?.violations?.[0]?.symbol !== "callableWork"
    ) {
      console.error("[FAIL] diff-check TS onCall body edit must block without unknown_language_files", tsRes);
      process.exit(1);
    }

    const pureDelRes = runPatch(
      "pure_del",
      [
        "diff --git a/lib/alpha.dart b/lib/alpha.dart",
        "--- a/lib/alpha.dart",
        "+++ b/lib/alpha.dart",
        `@@ -${critBodyLn},1 +${critBodyLn},0 @@`,
        "-    final oldLine = 0;",
      ].join("\n"),
    );
    if (pureDelRes.status !== 1 || pureDelRes.json?.violations?.[0]?.symbol !== "critWork") {
      console.error("[FAIL] diff-check pure '-' deletion must block", pureDelRes);
      process.exit(1);
    }

    const delTagRes = runPatch(
      "del_tag",
      [
        "diff --git a/lib/alpha.dart b/lib/alpha.dart",
        "--- a/lib/alpha.dart",
        "+++ b/lib/alpha.dart",
        "@@ -20,1 +20,0 @@",
        "-  // SAC:REGR: WARNING - goneSym: MUST keep; verify: warnWork",
      ].join("\n"),
    );
    if (delTagRes.status !== 1 || delTagRes.json?.violations?.[0]?.symbol !== "goneSym") {
      console.error("[FAIL] diff-check deleted SAC:REGR tag must block", delTagRes);
      process.exit(1);
    }

    const selfRefDiff = runPatch(
      "self_ref",
      [
        "diff --git a/lib/self_ref.dart b/lib/self_ref.dart",
        "--- a/lib/self_ref.dart",
        "+++ b/lib/self_ref.dart",
        `@@ -${selfRefBodyLn},1 +${selfRefBodyLn},1 @@`,
        "-  final a = 1;",
        "+  final a = 2;",
      ].join("\n"),
    );
    if (selfRefDiff.status !== 1 || !selfRefDiff.json?.violations?.[0]?.uncovered?.includes("selfRefWork")) {
      console.error("[FAIL] diff-check self-reference verify must not self-cover", selfRefDiff);
      process.exit(1);
    }

    const twoPassCovered = runPatch(
      "two_pass_covered",
      [
        "diff --git a/lib/beta.dart b/lib/beta.dart",
        "--- a/lib/beta.dart",
        "+++ b/lib/beta.dart",
        `@@ -${betaMethodLn},1 +${betaMethodLn},1 @@`,
        "-  void crossPeer() {}",
        "+  void crossPeer() { /* covered */ }",
        "diff --git a/lib/alpha.dart b/lib/alpha.dart",
        "--- a/lib/alpha.dart",
        "+++ b/lib/alpha.dart",
        `@@ -${critBodyLn},1 +${critBodyLn},1 @@`,
        "-    final x = count + 1;",
        "+    final x = count + 2;",
        `@@ -${warnBodyLn},1 +${warnBodyLn},1 @@`,
        "-    final msg = label.trim();",
        "+    final msg = label.trim().toLowerCase();",
      ].join("\n"),
    );
    if (twoPassCovered.status !== 0 || twoPassCovered.json?.violations?.length !== 0) {
      console.error("[FAIL] diff-check 2-pass cross-file Class.method coverage failed", twoPassCovered);
      process.exit(1);
    }

    const ackAll = runPatch(
      "ack_all",
      [
        "SAC-ACK: all",
        "diff --git a/lib/alpha.dart b/lib/alpha.dart",
        "--- a/lib/alpha.dart",
        "+++ b/lib/alpha.dart",
        `@@ -${critBodyLn},1 +${critBodyLn},1 @@`,
        "-    final x = count + 1;",
        "+    final x = count + 2;",
      ].join("\n"),
    );
    if (ackAll.status !== 1 || ackAll.json?.violations?.length !== 1) {
      console.error("[FAIL] diff-check SAC-ACK: all must be rejected", ackAll);
      process.exit(1);
    }

    const ackExplicit = runPatch(
      "ack_explicit",
      [
        "SAC-ACK: critWork",
        "diff --git a/lib/alpha.dart b/lib/alpha.dart",
        "--- a/lib/alpha.dart",
        "+++ b/lib/alpha.dart",
        `@@ -${critBodyLn},1 +${critBodyLn},1 @@`,
        "-    final x = count + 1;",
        "+    final x = count + 2;",
      ].join("\n"),
    );
    if (ackExplicit.status !== 0 || ackExplicit.json?.violations?.length !== 0) {
      console.error("[FAIL] diff-check explicit SAC-ACK: critWork must override", ackExplicit);
      process.exit(1);
    }

    // Track 03: lint-tag self-reference block + rename ambiguity & atomic write
    const lintSelfRef = runCliRaw(python, cliPath, [
      "lint-tag",
      "--line",
      "// SAC:REGR: CRITICAL - foo: MUST guard; verify: foo",
      "--sig",
      "void foo() {}",
      "--root",
      root,
      "--json",
    ]);
    if (
      lintSelfRef.status !== 1 ||
      !lintSelfRef.json?.rows?.[0]?.blocking?.some((b) => b.includes("regr_verify_self_reference"))
    ) {
      console.error("[FAIL] lint-tag must block regr_verify_self_reference", lintSelfRef);
      process.exit(1);
    }

    const renameAmbig = runCliRaw(python, cliPath, ["rename", "--old", "dupSym", "--new", "dupSymV2", "--root", root, "--json"]);
    if (renameAmbig.status !== 1 || renameAmbig.json?.code !== "ambiguous_rename_symbol") {
      console.error("[FAIL] rename without --path on homonym must fail closed", renameAmbig);
      process.exit(1);
    }

    const renameDry = runCliRaw(python, cliPath, [
      "rename",
      "--old",
      "dupSym",
      "--new",
      "dupSymV2",
      "--path",
      "lib/dup_two.dart",
      "--root",
      root,
      "--json",
    ]);
    if (
      renameDry.status !== 0 ||
      renameDry.json?.write !== false ||
      renameDry.json?.tag_updates !== 3 ||
      renameDry.json?.ambiguous_refs?.length !== 1 ||
      renameDry.json?.ambiguous_refs?.[0]?.file !== "lib/dup_caller.dart" ||
      renameDry.json?.ambiguous_refs?.[0]?.token !== "dupSym" ||
      !renameDry.json?.changes?.some(
        (c) =>
          c.file === "lib/dup_caller.dart" &&
          c.after.includes("verify: dupSym, DupTwoOwner.dupSymV2"),
      )
    ) {
      console.error("[FAIL] rename --path dry-run homonym safety unexpected result", renameDry);
      process.exit(1);
    }

    const renameWrite = runCliRaw(python, cliPath, [
      "rename",
      "--old",
      "warnWork",
      "--new",
      "warnWorkV2",
      "--path",
      "lib/alpha.dart",
      "--write",
      "--root",
      root,
      "--json",
    ]);
    if (renameWrite.status !== 0 || renameWrite.json?.write !== true || renameWrite.json?.tag_updates !== 2 || renameWrite.json?.drawer_updates !== 1) {
      console.error("[FAIL] rename --write unexpected counts", renameWrite);
      process.exit(1);
    }
    const alphaContent = fs.readFileSync(path.join(libDir, "alpha.dart"), "utf8");
    fs.writeFileSync(path.join(libDir, "alpha.dart"), alphaContent.replace("void warnWork(", "void warnWorkV2("), "utf8");
    const postRenameVal = runCliRaw(python, cliPath, ["validate", "--root", root, "--json"]);
    const postRenameCap = runCliRaw(python, cliPath, ["capillarity", "--domain", "alpha_dom", "--root", root, "--json"]);
    if (postRenameVal.status !== 0 || postRenameCap.status !== 0 || postRenameCap.json?.quality_status !== "PASS") {
      console.error("[FAIL] post-rename validate/capillarity failed", { postRenameVal, postRenameCap });
      process.exit(1);
    }

    console.log("[OK] normalized contracts: repo-map auto-refresh, diff-check 2-pass/CRITICAL vs WARNING/ACK, full ARCH + OVER_BUDGET RULE>CONSTRAINT, hop1 cross-domain, lint-tag self-ref, rename");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
    fs.rmSync(patchDir, { recursive: true, force: true });
  }
}

async function assertUiBridge(python, cliPath) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "sac_ui_bridge_"));
  const patchDir = fs.mkdtempSync(path.join(os.tmpdir(), "sac_ui_patch_"));
  try {
    const libUiDir = path.join(root, "lib", "ui");
    const libDomDir = path.join(root, "lib", "domain");
    const localeDir = path.join(root, "assets", "locales");
    const docsDir = path.join(root, "sac-context", "docs");
    const drawersDir = path.join(docsDir, "domains");
    fs.mkdirSync(libUiDir, { recursive: true });
    fs.mkdirSync(libDomDir, { recursive: true });
    fs.mkdirSync(localeDir, { recursive: true });
    fs.mkdirSync(drawersDir, { recursive: true });

    fs.writeFileSync(
      path.join(localeDir, "pt_BR.json"),
      JSON.stringify(
        {
          window_label: "Janela Padrão",
          continuar_btn: "Continuar",
          nested: { free_shipping_days: "Dias grátis" },
        },
        null,
        2,
      ),
      "utf8",
    );

    fs.writeFileSync(
      path.join(libDomDir, "checkout_controller.dart"),
      [
        "class CheckoutController {",
        "  // SAC:ARCH: RULE - applyShippingWindowSelection: MUST preserve selected days.",
        "  // SAC:REGR: WARNING - applyShippingWindowSelection: MUST keep order; verify: CheckoutRule",
        "  void applyShippingWindowSelection(String time) {",
        "    final normalized = time.trim();",
        "  }",
        "}",
      ].join("\n") + "\n",
      "utf8",
    );

    fs.writeFileSync(
      path.join(docsDir, "SAC_domains.md"),
      [
        "# SAC Domain Index",
        "format: split-v1",
        "sac_drawer: sac-context/docs/domains/{domain_id}.md",
        "",
        "checkout_ui | Checkout UI screens and steps | 1",
        "checkout_client | Checkout business domain | 1",
      ].join("\n") + "\n",
      "utf8",
    );

    // Keep checkout_ui self-contained with ARCH+REGR invariants so capillarity FIT holds without touching SAC:UI.
    fs.writeFileSync(
      path.join(libUiDir, "shipping_window_field.dart"),
      [
        "// SAC:ARCH: RULE - CheckoutRule: MUST keep step 4 window state before date pick.",
        "// SAC:REGR: WARNING - CheckoutRule: MUST verify: applyShippingWindowSelection",
        "class CheckoutRule {}",
        "",
        "// SAC:UI: SCREEN - ShippingWindowField: screen=checkout.shipping.step4; triggers: applyShippingWindowSelection; domain: checkout_client; keys: window_label",
        "class ShippingWindowField {",
        "  String buildLabel() {",
        "    return 'window_label'.tr;",
        "  }",
        "}",
      ].join("\n") + "\n",
      "utf8",
    );
    fs.writeFileSync(
      path.join(drawersDir, "checkout_ui.md"),
      [
        "## checkout_ui",
        "- intent: Checkout UI screens and steps",
        "- onboarded: 2026-12-17",
        "- anchor_symbols: CheckoutRule",
        "- files:",
        "  - lib/ui/shipping_window_field.dart",
        "- context_scenarios: SUMMARY, EXTEND, REGRESSION",
        "- coverage_claims:",
        "  - CHK_UI_SUM | SUMMARY | ARCH | CheckoutRule | lib/ui/shipping_window_field.dart",
        "  - CHK_UI_EXT | EXTEND | ARCH | CheckoutRule | lib/ui/shipping_window_field.dart",
        "  - CHK_UI_REG | REGRESSION | REGR | CheckoutRule | lib/ui/shipping_window_field.dart",
      ].join("\n") + "\n",
      "utf8",
    );
    fs.writeFileSync(
      path.join(drawersDir, "checkout_client.md"),
      [
        "## checkout_client",
        "- intent: Checkout business domain",
        "- onboarded: 2026-12-17",
        "- anchor_symbols: applyShippingWindowSelection",
        "- files:",
        "  - lib/domain/checkout_controller.dart",
        "- context_scenarios: SUMMARY, EXTEND, REGRESSION",
        "- coverage_claims:",
        "  - CHK_DOM_SUM | SUMMARY | ARCH | applyShippingWindowSelection | lib/domain/checkout_controller.dart",
        "  - CHK_DOM_EXT | EXTEND | ARCH | applyShippingWindowSelection | lib/domain/checkout_controller.dart",
        "  - CHK_DOM_REG | REGRESSION | REGR | applyShippingWindowSelection | lib/domain/checkout_controller.dart",
      ].join("\n") + "\n",
      "utf8",
    );

    // 1. Configure ui_locale via drawer-apply --meta
    const metaApply = runCliRaw(python, cliPath, [
      "drawer-apply",
      "--meta",
      "ui_locale=assets/locales/pt_BR.json",
      "--write",
      "--root",
      root,
    ]);
    if (metaApply.status !== 0 || metaApply.json?.write !== true) {
      console.error("[FAIL] drawer-apply --meta ui_locale failed", metaApply);
      process.exit(1);
    }

    // 2. Validate & gate pass cleanly
    const val = runCliRaw(python, cliPath, ["validate", "--root", root, "--json"]);
    if (val.status !== 0 || val.json?.orphans?.length !== 0 || val.json?.quality_violations?.length !== 0) {
      console.error("[FAIL] UI bridge validate must pass", val);
      process.exit(1);
    }
    const gate = runCliRaw(python, cliPath, ["gate", "--domain", "checkout_ui", "--root", root]);
    if (gate.status !== 0 || gate.json?.status !== "PASS") {
      console.error("[FAIL] UI bridge gate must pass without claims for SAC:UI", gate);
      process.exit(1);
    }

    // 3. Context excludes SAC:UI from constraints[] (zero budget bloat) and exposes ui_routes[] on --include-ui
    const ctxDefault = runCliRaw(python, cliPath, ["context", "--domain", "checkout_ui", "--root", root, "--json"]);
    const ctxWithUi = runCliRaw(python, cliPath, ["context", "--domain", "checkout_ui", "--include-ui", "--root", root, "--json"]);
    if (
      ctxDefault.status !== 0 ||
      ctxDefault.json?.selected_count !== 2 ||
      ctxDefault.json?.ui_tag_count !== 1 ||
      "ui_routes" in (ctxDefault.json || {}) ||
      ctxWithUi.json?.ui_routes?.length !== 1 ||
      ctxWithUi.json?.ui_routes?.[0]?.symbol !== "ShippingWindowField"
    ) {
      console.error("[FAIL] context UI isolation / --include-ui mismatch", { ctxDefault, ctxWithUi });
      process.exit(1);
    }

    // 4. Reverse graph in lookup: incoming_ui[]
    const lk = runCliRaw(python, cliPath, [
      "lookup",
      "applyShippingWindowSelection",
      "--path",
      "lib/domain/checkout_controller.dart",
      "--root",
      root,
      "--json",
    ]);
    if (
      lk.status !== 0 ||
      lk.json?.incoming_ui?.length !== 1 ||
      lk.json?.incoming_ui?.[0]?.ui_symbol !== "ShippingWindowField" ||
      lk.json?.incoming_ui?.[0]?.ui_domain !== "checkout_ui"
    ) {
      console.error("[FAIL] lookup incoming_ui missing or wrong", lk);
      process.exit(1);
    }

    // 5. diff-check advisory affected_ui[] (exit 0 when covered/warning, plus check lines)
    const patchPath = path.join(patchDir, "checkout.patch");
    fs.writeFileSync(
      patchPath,
      [
        "diff --git a/lib/domain/checkout_controller.dart b/lib/domain/checkout_controller.dart",
        "--- a/lib/domain/checkout_controller.dart",
        "+++ b/lib/domain/checkout_controller.dart",
        "@@ -5,1 +5,1 @@",
        "-    final normalized = time.trim();",
        "+    final normalized = time.trim().toUpperCase();",
      ].join("\n") + "\n",
      "utf8",
    );
    const dc = runCliRaw(python, cliPath, ["diff-check", "--patch", patchPath, "--root", root, "--json"]);
    if (
      dc.status !== 0 ||
      dc.json?.affected_ui?.length !== 1 ||
      dc.json?.affected_ui?.[0]?.ui_symbol !== "ShippingWindowField"
    ) {
      console.error("[FAIL] diff-check affected_ui missing or blocking", dc);
      process.exit(1);
    }

    // 6. locate-ui (accent-insensitive NFKD) + MCP locate_sac_ui parity + --check
    const locCli = runCliRaw(python, cliPath, ["locate-ui", "--query", "padrao", "--root", root, "--json"]);
    const locMcp = await locateSacUiPayload("padrao", { root, python, cliPath });
    if (
      locCli.status !== 0 ||
      locCli.json?.refreshed !== true ||
      locCli.json?.locale_status !== "loaded" ||
      locCli.json?.matches?.length !== 1 ||
      locCli.json?.matches?.[0]?.symbol !== "ShippingWindowField" ||
      locCli.json?.matches?.[0]?.matched_signals?.[0]?.text !== "Janela Padrão" ||
      locMcp?.matches?.[0]?.symbol !== "ShippingWindowField" ||
      locMcp?.matches?.[0]?.target_domains?.[0] !== "checkout_client"
    ) {
      console.error("[FAIL] locate-ui / locate_sac_ui failed", { locCli, locMcp });
      process.exit(1);
    }
    const locCheck = runCliRaw(python, cliPath, ["locate-ui", "--check", "--root", root, "--json"]);
    if (locCheck.status !== 0 || locCheck.json?.ok !== true) {
      console.error("[FAIL] locate-ui --check must be fresh after query", locCheck);
      process.exit(1);
    }

    // 7. rename propagates to SAC:UI triggers: (and ARCH+REGR in controller + REGR verify: in UI)
    const ren = runCliRaw(python, cliPath, [
      "rename",
      "--old",
      "applyShippingWindowSelection",
      "--new",
      "applyShippingWindowSelectionV2",
      "--path",
      "lib/domain/checkout_controller.dart",
      "--write",
      "--root",
      root,
      "--json",
    ]);
    const updatedUiFile = fs.readFileSync(path.join(libUiDir, "shipping_window_field.dart"), "utf8");
    if (
      ren.status !== 0 ||
      ren.json?.tag_updates !== 4 ||
      !updatedUiFile.includes("triggers: applyShippingWindowSelectionV2;")
    ) {
      console.error("[FAIL] rename did not propagate to SAC:UI triggers:", { ren, updatedUiFile });
      process.exit(1);
    }

    console.log("[OK] UI bridge: SAC:UI validation, zero-budget isolation, incoming_ui, affected_ui, locate-ui + MCP parity, rename");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
    fs.rmSync(patchDir, { recursive: true, force: true });
  }
}

async function assertStandaloneLayout(python, cliPath) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "sac_standalone_"));
  try {
    const srcDir = path.join(root, "src");
    const sacDir = path.join(root, ".sac");
    const drawersDir = path.join(sacDir, "domains");
    fs.mkdirSync(srcDir, { recursive: true });
    fs.mkdirSync(drawersDir, { recursive: true });

    fs.writeFileSync(
      path.join(srcDir, "billing.py"),
      [
        "# SAC:ARCH: RULE - computeTax: MUST round half-even.",
        "# SAC:UI: ACTION - TaxButton: triggers: computeTax",
        "def TaxButton():",
        "    pass",
        "",
        "def computeTax(amount):",
        "    return amount",
      ].join("\n") + "\n",
      "utf8",
    );

    fs.writeFileSync(
      path.join(sacDir, "domains.md"),
      [
        "# SAC Domain Index",
        "format: split-v1",
        "sac_drawer: .sac/domains/{domain_id}.md",
        "> Route L0 only.",
        "",
        "billing_core | Tax and billing calculation | 1",
      ].join("\n") + "\n",
      "utf8",
    );

    fs.writeFileSync(
      path.join(drawersDir, "billing_core.md"),
      [
        "## billing_core",
        "- intent: Tax and billing calculation",
        "- onboarded: 2026-12-18",
        "- anchor_symbols: computeTax",
        "- files:",
        "  - src/billing.py",
        "- context_scenarios: SUMMARY, EXTEND",
        "- coverage_claims:",
        "  - BIL_SUM | SUMMARY | ARCH | computeTax | src/billing.py",
        "  - BIL_EXT | EXTEND | ARCH | computeTax | src/billing.py",
        "- on_edit: sac-execution-overlay + get_sac_context + get_sac_constraints",
        "- known_gaps:",
      ].join("\n") + "\n",
      "utf8",
    );

    const routed = runCliRaw(python, cliPath, ["route", "--root", root, "--path", "src/billing.py"]);
    if (routed.status !== 0 || !deepEqual(routed.json?.routes?.["src/billing.py"], ["billing_core"])) {
      console.error("[FAIL] standalone route failed", routed);
      process.exit(1);
    }

    const repoQuery = await findSacLocationPayload("computeTax", { root, python, cliPath });
    if (
      repoQuery?.refreshed !== true ||
      !repoQuery?.matches?.some((m) => m.file === "src/billing.py") ||
      !fs.existsSync(path.join(sacDir, "repo_map.md"))
    ) {
      console.error("[FAIL] standalone .sac/repo_map.md query failed", repoQuery);
      process.exit(1);
    }

    const uiQuery = await locateSacUiPayload("TaxButton", { root, python, cliPath });
    if (
      uiQuery?.refreshed !== true ||
      uiQuery?.matches?.[0]?.symbol !== "TaxButton" ||
      !fs.existsSync(path.join(sacDir, "ui_map.json"))
    ) {
      console.error("[FAIL] standalone .sac/ui_map.json query failed", uiQuery);
      process.exit(1);
    }

    console.log("[OK] standalone .sac/ layout: split-v1 + repo_map.md + ui_map.json");
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

async function main() {
  const python = resolvePython();
  const cliPath = resolveCliPath();
  if (!fs.existsSync(cliPath)) {
    console.error(`[FAIL] CLI missing: ${cliPath}`);
    process.exit(1);
  }

  const { root, tagged, outside } = writeFixture();
  try {
    await assertListDomains(root, python, cliPath);
    await assertContext(root, python, cliPath);
    await assertDiscover(root, python, cliPath);
    await assertCapillarity(root, python, cliPath);
    await assertUnscopedBlocked(root, python, cliPath);
    await assertOutsideDomainsParity(root, python, cliPath);
    assertPreOnboardLookup(root, outside, python, cliPath);
    await assertDomainMembership(root, tagged, python, cliPath);
    await assertParity(
      "ARCH+path",
      "SmokeArch",
      root,
      tagged,
      python,
      cliPath,
    );
    await assertHop1Scoped(root, tagged, python, cliPath);
    await assertValidateTagBlocks(root, python, cliPath);
    assertConformanceCorpus(python, cliPath);
    await assertNormalizedContracts(python, cliPath);
    await assertUiBridge(python, cliPath);
    await assertStandaloneLayout(python, cliPath);
    await assertPythonMissing(tagged);
    console.log("[OK] smoke exit 0");
    console.log(`SAC_ROOT default would be: ${resolveSacRoot()}`);
    console.log(`mcp dir: ${__dirname}`);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error("[FAIL]", err?.message ?? err);
  process.exit(1);
});
