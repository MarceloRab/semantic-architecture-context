# SAC Validate — operação e critérios

`sac_scan.py validate` é o gate determinístico de integridade das tags SAC. **Strict por padrão.** Stdlib apenas, sem parser por linguagem, sem rede, sem LLM.

```powershell
python src/sac_scan.py validate --root .             # strict (padrão)
python src/sac_scan.py validate --root . --json      # relatório estruturado
python src/sac_scan.py validate --root . --lenient   # qualidade vira warning (migração temporária)
python src/sac_scan.py validate --root . --warning-only  # exit 0 sempre (migração temporária)
```

`--strict` continua aceito (explícito, equivale ao padrão). `--strict` e `--lenient` são mutuamente exclusivos.

Saída de texto: warnings primeiro; no fim, o bloco `blocking (N):` com cada violação que reprova, logo acima da linha `SAC validate FAILED`. O JSON traz `summary_by_code` (contagem por código; warning fora do formato `<file>:<line>: <code>` conta como `unparsed`).

```powershell
python src/sac_scan.py validate --root . --summary                     # + contagem por código
python src/sac_scan.py validate --root . --save-baseline <tmp>/base.json   # grava o estado atual
python src/sac_scan.py validate --root . --baseline <tmp>/base.json        # só o que é novo/resolvido
```

Baseline (`sac-validate-baseline-v1`): cada warning sem o `:<linha>` (código movido não conta como novo), por contagem. `--baseline` lista `new` e `resolved` (JSON: `baseline`); **nunca muda o exit** — violação bloqueante já presente no baseline continua reprovando. Arquivo ilegível ou de outro formato: exit 2 `baseline_invalid`. Guardar o baseline fora do repo (scratchpad/temp). Usar o mesmo `--root` (relativo ou absoluto) ao gravar e ao comparar: a chave traz o caminho na forma que o `--root` produz.

## Configuração do projeto no índice

Linhas `chave: valor` no preâmbulo de `.sac/domains.md` (antes do primeiro `## `). O índice pertence ao projeto alvo e é preservado por `install.py`. Escrita (`split-v1`) por `sac_scan.py drawer-apply --meta key=value [--meta …] --root .` (`none` remove): dry-run com `meta[]` e `approval_required: APROVAR SAC META <chaves>`, depois `--write`; valores conferidos pelas mesmas regras abaixo antes de gravar.

| Linha | Efeito | Findings (bloqueiam) |
|---|---|---|
| `scan_ignore: <dir>, <dir>` | Diretórios relativos à raiz (saída de build, código gerado) que nenhuma varredura de raiz entra (`validate`, `repo-map`, `diff-check`, `lookup` sem `--path` e a evidência de alvos `verify:`/`replacement:`) | `DOMAIN_INDEX_SCAN_IGNORE_INVALID` (absoluto, `..`, drive ou não é diretório; nunca aplicado), `DOMAIN_INDEX_FILES_IGNORED` (`files:` dentro de diretório ignorado) |
| `context_max_bytes: <int>` | Limite do payload de `context` (≥ 512). Ordem: `SAC_CONTEXT_MAX_BYTES` > esta linha > 12288; o payload diz a origem em `max_payload_source` (`env`/`manifest`/`default`) | `DOMAIN_INDEX_CONTEXT_LIMIT_INVALID`; o `context` devolve `invalid_context_payload_limit` com `source` |
| `ui_locale: <path>` | Arquivo base de traduções (`.json`, `.arb`, `.dart`, `.ts`, `.js`) relativo à raiz usado por `locate-ui` para cruzar chaves i18n com texto visível na tela | `DOMAIN_INDEX_UI_LOCALE_INVALID` (`validate` bloqueia; `locate-ui` falha fechado com `ui_locale_invalid`) |

Chave repetida: `DOMAIN_INDEX_META_DUPLICATE` (nenhum dos valores é escolhido). Engine anterior a estas chaves recusa o manifesto `split-v1` com `domain_manifest_invalid`: atualizar os scripts `src/sac_*.py` antes de declarar.

## O que bloqueia (exit 1)

| Código | Regra |
|---|---|
| orphan | O símbolo da tag deve aparecer como **palavra inteira** na primeira linha de código abaixo do bloco SAC contíguo. Comentários contíguos (exceto pré-processador C/C++ `#include`/`#define`/`#if*`/`#endif`/`#pragma`), blocos `/* ... */` e anotações/decorators `@...` / `#[...]` (inclusive multilinha com `()`/`[]` balanceados) são pulados; linha em branco quebra o bloco. Inline `// SAC-ACK: <symbol>` / `# SAC-ACK: <symbol>` libera apenas o símbolo nomeado (ou segmento final) e rejeita `all`. Símbolo qualificado (`Classe.metodo`) é declarado pelo último segmento. |
| `uncontracted_cross_domain_symbol` | Símbolo tagueado em arquivo de ≥2 domínios exige `SAC:REGR` com `verify:` não vazio. |
| `invalid_trigger`, `arch_imperative_required`, `regr_verify_required`, `deprecated_replacement_required`, `unsupported_sac_grammar` | Gramática canônica. |
| `verbose_narrative_constraint` | Termo narrativo da denylist do engine (`_FORBIDDEN_NARRATIVE_RE`). |
| `constraint_too_verbose` | Mais de 25 palavras, **sem contar** a cláusula terminal `verify:`/`replacement:`. |
| `forbidden_markup_in_constraint` | Crase, `[]` ou `{}` na constraint. |
| `regr_verify_trailing_punctuation` | `verify:` terminando em `.`, `;` ou `:`. |
| `regr_verify_self_reference` (somente `lint-tag`) | Alvo de `REGR verify:` igual ao próprio símbolo da tag. No `validate` sai como warning (para tags existentes); no `lint-tag` (`_LINT_ONLY_BLOCKING_CODES`) bloqueia antes de gravar tags novas/editadas. |
| `tag_without_claim` com `requires_claim=yes` (somente `lint-tag`) | Em domínio com `coverage_claims`, `lint-tag` bloqueia quando `requires_claim=yes` (`REGR`, `DEPRECATED` ou `ARCH` em `anchor_symbols`); `ARCH` suplementar não-âncora recebe `enters_context=yes requires_claim=no` (entra no `get_sac_context` sem disparar `OVER_SELECT` nem bloquear `lint-tag`). |
| `UNMAPPED_ANCHOR_SYMBOL` | `anchor_symbols` do domínio sem tag física nos `files:`. |
| `verify_target_unresolved` | Alvo de `REGR verify:` que não existe no repo: precisa ser nome de arquivo/diretório (com ou sem extensão) ou ter todo segmento (`A.b`) como identificador inteiro em código, fora de linhas SAC. |
| `replacement_target_unresolved` | Mesma regra para `DEPRECATED replacement:` (`none` sempre válido; alvo com `/` ou `:` resolve pelo basename). |
| `ui_slot_invalid`, `ui_screen_required`, `ui_triggers_required`, `ui_flow_target_required` | Gramática e slots fechados (`;` separados) de `SAC:UI: SCREEN|FLOW|ACTION`. |
| `ui_trigger_unresolved`, `ui_domain_unresolved` | Alvo de `SAC:UI triggers:` inexistente no repo ou `domain:` ausente de `.sac/domains.md`. |
| `ui_trigger_self_reference` (somente `lint-tag`) | Alvo de `SAC:UI triggers:` igual ao próprio símbolo da tag (no `validate` sai como warning). |
| `signals_lexicon_invalid` | `.sac/signals.json` (ou `SAC_signals.json`) existe mas é inválido (JSON, `version != 1`, categoria fora de `[a-z][a-z0-9_]*`, lista vazia ou regex que não compila). |

## Warnings (não bloqueiam; exit inalterado)

| Código | Regra |
|---|---|
| `regr_verify_self_reference` | Tag `SAC:REGR` cujo `verify:` referencia o próprio símbolo da tag (não auto-satisfatório no `diff-check`; bloqueia no `lint-tag`). |
| `ui_trigger_self_reference` | Tag `SAC:UI` cujo `triggers:` referencia o próprio símbolo da tag (bloqueia no `lint-tag`). |
| `tag_without_claim` | Tag sem claim correspondente em domínio com `coverage_claims`, reportada com `enters_context=yes requires_claim=yes|no` (não bloqueia no `validate`; `ARCH` suplementar não-âncora tem `requires_claim=no` e não gera `OVER_SELECT`, enquanto `OVER_BUDGET` no `context` retém por prioridade `RULE > CONSTRAINT`). |
| `untagged_signal_symbol` | Com léxico presente: símbolo de arquivo de domínio cujo corpo casa um sinal do léxico e não tem tag (nem é helper privado `_x` chamado por símbolo tagueado no mesmo arquivo). Substitui `coarse_coverage_lazy_domain` nos arquivos suportados. |
| `constraint_unresolved_identifier` | Token com forma de código na constraint (snake_case, camelCase, PascalCase com 2+ corcovas, CONST_CASE) que não aparece em código. Warning porque regra `NEVER` pode nomear API corretamente ausente. |
| `tag_obligation_overload` | Mais de 2 modais (`MUST`, `MUST NOT`, `NEVER`, `ONLY`) na constraint, excluindo o `MUST verify:` terminal. Proxy de tag que deveria ser dividida. |
| `coarse_coverage_lazy_domain` | Fallback sem léxico (ou em extensão não suportada): arquivo > 400 linhas não vazias com menos de 4 símbolos tagueados. |

Evidência de referência: identificadores de arquivos de código e esquema (`.dart .py .ts .tsx .js .mjs .jsx .go .rs .kt .swift .java .cs .c* .h* .ps1 .sql .graphql .proto .yaml`) sob a raiz, mesmos diretórios ignorados do scan, arquivos > 2 MB pulados. Linhas SAC nunca contam: uma tag não resolve a si mesma. Prova existência, não pertinência do alvo.

## Léxico de sinais e `signals`

`.sac/signals.json` pertence ao projeto alvo (exemplo em `docs/SAC_signals.example.json`). Mapeia categoria → regex que marcam uma linha de código como sinal de risco:

```json
{"version": 1, "signals": {"persistence": ["\\.(?:insert|upsert|update)\\("], "shared_state": ["\\bnotifyListeners\\("]}}
```

```powershell
python src/sac_scan.py signals --root . --domain <id> [--json]
python src/sac_scan.py signals --root . --path lib/a.dart --path lib/b.dart [--json]   # domínio ainda não registrado
```

Saída: por arquivo, símbolos-sinal (categorias, `covered_by: tag|subordinate|null`), `coverage`, `tagged_without_signal` (tag sem sinal: ruído ou léxico incompleto) e `candidates` — a lista fechada de símbolos-sinal sem tag. Exit 2 com `signals_lexicon_missing`/`signals_lexicon_invalid`.

Limites: declarações vêm do extrator léxico unificado (`DeclSpan`) do `repo-map` (`.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1`, `.go`, com suporte a membros internos e classes envolventes); membro não visto é atribuído à declaração que o contém. `repo-map --query` e `--unrouted` atualizam `.sac/repo_map.md` automaticamente in place quando ausente ou stale (`refreshed`/`refresh_reason`), enquanto `repo-map --check` permanece estritamente read-only. Extensões sem extrator aparecem em `files_unsupported`, nunca são puladas em silêncio. Regex é proxy: calibrar o léxico do filho olhando `candidates` e `tagged_without_signal`.

Exit `2`: raiz inválida ou erro de uso/I/O.

## Escopo de linguagens

A regra de orphan lê texto, então vale para toda extensão escaneada (`.dart .py .ps1 .js .mjs .jsx .ts .tsx .kt .swift .java .go .rs .cs .c .cc .cpp .h .hpp`) com marcador `//` ou `#`. Não há dependência de `tree-sitter`; remover `unsupported_language` do ambiente é esperado.

No `diff-check` (2 passadas sobre hunks `+` e `-`, paths POSIX, atribuição de método interno + classe envolvente em `.dart`/`.ts`/`.tsx`/`.js`/`.mjs`/`.jsx`/`.py`/`.ps1`/`.go`), `verify:` não é auto-satisfatório, `REGR: CRITICAL` bloqueia qualquer edição descoberta e `REGR: WARNING` bloqueia edição descoberta de assinatura (emitindo warning com exit 0 em edição apenas de corpo); override exige `SAC-ACK: <symbol>` explícito (rejeita `all`). Para renomear símbolos com segurança após `split-v1`, usar `sac_scan.py rename --old <old> --new <new> [--path <file>] [--write] [--json]`.

## Idempotência e conformidade

- Mesma árvore → mesma saída em bytes (relatório ordenado). `smoke.mjs` roda cada caso duas vezes e compara.
- Corpus de conformidade: `mcp/conformance.json` (limpos e inválidos por código, incluindo `SAC:UI`). Executado por `cd mcp && npm run smoke`. Novo código de qualidade exige um caso positivo e um negativo no corpus.

## Formato JSON

```json
{
  "orphans": [{"file": "lib/foo.dart", "line": 42, "tag_type": "ARCH", "symbol": "Foo", "reason": "symbol not named on the first code line below the SAC block"}],
  "warnings": ["lib/bar.dart:12: verbose_narrative_constraint symbol=Bar term='responsible for'"],
  "count": 1,
  "cross_domain_violations": [],
  "quality_violations": ["lib/bar.dart:12: verbose_narrative_constraint symbol=Bar term='responsible for'"]
}
```

## Adoção em projeto filho

1. **Dry-run:** `validate --root . --json` e contar `orphans` + `quality_violations` (cada forma antiga precisa de destino: migrar por `TAG_DELTA` aprovado ou rejeitar com a ação de recuperação do código).
2. **Migração (temporária):** CI com `--lenient` ou `--warning-only`, com prazo registrado.
3. **Estado final:** CI em strict (o template `sac_guard.yml` já vem assim).

## validate vs capillarity

`validate` prova integridade física (tag ↔ símbolo, gramática, multimembership). `capillarity` mede suficiência de claims declarados; não substitui `validate` e não entra no hot path.

## Edge cases

- Tag em doc comment ou string: só conta se a linha casar a gramática canônica; a posição é checada como qualquer outra.
- Forma legada de REGR (`If modifying ... verify:`): aceita pelo parser; código novo usa a forma canônica.
