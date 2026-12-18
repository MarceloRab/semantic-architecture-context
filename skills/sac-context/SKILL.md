---
name: sac-context
description: Gate de contexto para qualquer pergunta, plano, review ou implementação de código/arquitetura em projeto com .sac/domains.md (ou SAC_domains.md). Tags SAC:ARCH/REGR/DEPRECATED/UI são o core e SSOT; MCP monta overlay de um único domínio antes da primeira leitura. Validação contínua via diff-check e validate (strict por padrão).
---

# SAC Context

Camada semântica (In-Code RAG) para ajudar a evitar mudanças cegas e alinhar agentes. Injeta restrições no espaço de atenção local do LLM. Não é documentação humana; é contrato verificável + indexação estática.

**SSOT operacional do pipeline:** `docs/SAC_V2.md` (ou `sac-context/docs/SAC_V2.md` em layout embutido).
**Edição em código tagueado:** skill `sac-execution-overlay` (com pós-edição L4 Gate).
**Criar, avaliar ou atualizar domínios:** skill `sac-onboard` (criação autônoma validada por `validate`, ou modo `ASSESS` sob demanda).

## Pipeline (L0–L4) — não inventar atalho

| Modo | Quem | Ação | MCP? |
|------|------|------|------|
| L0 Route | MCP/CLI | Arquivo alvo → `domain_id[]` (0, 1 ou 2); vazio → gate de diretivas do kernel; alvo desconhecido → `find_sac_location` / `list_sac_domains` | `route_sac` |
| UI Bridge | MCP/CLI | Texto visível / chave i18n / tela → widget + `triggers:` + domínio de negócio | `locate_sac_ui` |
| Fast Context | MCP/CLI | Todas `ARCH` + todas `REGR`/`DEPRECATED` de um domínio + `hop1` (`Class.method` ↔ `method` e cross-domain) | `get_sac_context` |
| L1 Discover | MCP/CLI | Inventário slim para inspeção detalhada | `discover_sac` |
| L2 Verify | MCP/CLI | Constraint precisa por símbolo/path (com `incoming_ui[]`) | `get_sac_constraints` |
| L3 Hop1 | engine | índice **scoped** aos `files:` do domínio; senão scan só desses files | Se preciso |
| L4 Gate | CI/CLI | `diff-check` (estático/advisory UI) + `validate` (strict por padrão: posição da tag + qualidade + multimembership) | Não |
| Capillarity | MCP/CLI **on-demand** | (A) claims vs tags, (B) context fitness, (C) payload em `files:` | `assess_sac_capillarity` |

**Capillarity não entra no boot nem no L0.** Chamar somente em pedido explícito de auditoria/onboard, `domain_index_status=suspected_stale` ou `payload_status=OVER_BUDGET` no `context` — nunca em Route→Context normal.

### Modos de ativação (READ + EXECUTE)

| Modo | Quando | Pipeline |
|------|--------|----------|
| **READ** | Qualquer pergunta de código/arquitetura em projeto SAC-enabled | L0 → Context antes de Read; Verify quando houver alvo |
| **EXECUTE** | Planejamento/review/edição de código em projeto SAC-enabled | L0 → Context antes de Read; Verify + L4 no alvo |

**Proibido** em ambos: `rg` global; `Read` amplo do repo; chutar `domain_id`/filepath antes do Route.

### Session boot (1ª intenção de código/arquitetura na sessão)

1. Antes de ler código, chamar `route_sac(filepath)` com o arquivo alvo.
2. Cada `domain_id` devolvido → `get_sac_context(domain_id)`; `payload_status=OVER_BUDGET` → overlay parcial com retenção `RULE > CONSTRAINT` (`REGR: CRITICAL` > `REGR: WARNING` > `DEPRECATED` > anchor `ARCH: RULE` > anchor `ARCH: CONSTRAINT` > non-anchor `ARCH: RULE` > non-anchor `ARCH: CONSTRAINT`): `get_sac_constraints(symbol, file)` para cada `omitted_constraints[]`.
3. Lista vazia → gate de diretivas do kernel; alvo desconhecido → `find_sac_location` / `repo-map --query` (auto-refresh de `repo_map.md` ausente/stale in place; `--check` é read-only), e só então `list_sac_domains()`; nunca chutar.
4. **MCP error/unavailable** → anunciar CLI (`route --path` / `context` / `lookup --path`).
5. MCP **e** CLI down em alvo tagueado → **NO-GO**.
6. Reportar `_perf.elapsed_ms` + `payload_bytes` em uma linha; não dump JSON.

### DoD operacional (hot path)

| PASS | FAIL |
|------|------|
| D2 `get_sac_context` → `missing=[]` **ou** `OVER_BUDGET` + Verify de cada `omitted_constraints[]` | Context thin / thin domain → rg/read amplo |
| D4 resposta ≤15 linhas com constraints do slice | Dump JSON; capillarity no READ/EXECUTE |

Capillarity = **cold path** (auditoria, onboard ASSESS, sac-evolution). Não substitui entrega de Context.

Pedido vago “usar MCP SAC” → **PAUSE** (máquina + humano):

```text
Qual o filepath, ou gostaria de chamar list_sac_domains?
```

`get_sac_constraints` sem path → JSON `filepath_required` (≡ CLI), **zero matches** — não erro Zod opaco. Agente **não** chuta path.

**Pilar (agente cego a skill/MCP):** tags `SAC:` no fonte continuam overlay passivo na leitura do código. MCP/skills só tornam Route/Discover/Verify cirúrgicos.

## O Padrão (Template Obrigatório)

    <comment-marker> SAC:<TAG>: <TRIGGER> - <Symbol>: <Imperative Constraint>

- `<comment-marker>`: Comentário INTERNO (`//`, `#`). NUNCA `///` / `/**`.
- `<TAG>`: `ARCH`, `REGR`, `DEPRECATED` ou `UI`.
- `<TRIGGER>`: INGLÊS (`RULE`, `WARNING`, `CRITICAL`, `CONSTRAINT`; em `UI`: `SCREEN`, `FLOW`, `ACTION`).
- `<Symbol>`: Nome exato do símbolo. Nunca número de linha.
- `<Imperative Constraint>`: Texto estritamente imperativo (`MUST`, `NEVER`, `ONLY`), técnico e voltado para consumo de alta densidade por **outra LLM**. Limite máximo de **25 palavras**. **Proibido prosa explicativa, contextual ou metafórica** (a lista bloqueante vive no engine: `verbose_narrative_constraint`). **Proibido** JSON, crases markdown, `[]`/`{}` de array/objeto.

### 1. SAC:ARCH

- **Triggers:** `RULE`, `CONSTRAINT`.
- **Conteúdo:** `MUST` / `NEVER` / `ONLY`.
- **Exemplo:**

  // SAC:ARCH: RULE - ViewTransform: MUST own all viewport coordinate transforms. DO NOT delegate.
  class ViewTransform { ... }

### 2. SAC:REGR

- **Triggers:** `WARNING`, `CRITICAL`.
- **Formato:** `- <Symbol>: <condicional>. MUST verify: <alvo1>, <alvo2>, ...`
- **Contrato:** lista `verify:` terminal até EOL com tokens separados por vírgula que casem `[A-Za-z_][A-Za-z0-9_.$-]*`. Frase narrativa/regra não é alvo hop1 e é proibida em linha nova ou substituída. **NUNCA terminar a lista com ponto final (`.`), ponto e vírgula ou pontuação** (dispara `regr_verify_trailing_punctuation`), nem auto-referenciar o próprio símbolo (`regr_verify_self_reference`: warning no `validate`, bloqueante no `lint-tag`). No `diff-check`, `verify:` não é auto-satisfatório; `REGR: CRITICAL` bloqueia qualquer edição descoberta, enquanto `REGR: WARNING` bloqueia edição descoberta de assinatura e emite warning com exit 0 em edição apenas de corpo (`SAC-ACK: <symbol>` explícito libera por símbolo; `all` é rejeitado).
- **Exemplo canônico:**

  // SAC:REGR: WARNING - calculateDose: If modifying this method, you MUST verify: pediatric_module, ui_graph
  double calculateDose() { ... }

  > Parser também aceita forma legada; **código novo = forma canônica `- <Symbol>:`**.

### 3. SAC:DEPRECATED

- **Trigger:** `WARNING` ou `CRITICAL`.
- **Contrato:** identifica símbolo inseguro/obsoleto e termina com `replacement: <símbolo|none>`.
- **Gate:** uso novo ou nova dependência é proibido. Leitura, diagnóstico, remoção ou migração explicitamente pedidos podem usar a tag para alcançar a substituição.
- `replacement` ausente gera `deprecated_replacement_required` e HALT; risco nunca é ocultado.
- **Exemplo:**

  // SAC:DEPRECATED: WARNING - legacyStream: MUST NOT be used by new code; replacement: RealtimeStream
  Stream legacyStream() { ... }

### 3.5. SAC:UI (Ponte estrutural UI ↔ Domínio)

- **Triggers:** `SCREEN` (exige `screen=` e `triggers:`), `FLOW` (exige `screen=` e `triggers:` ou `domain:`), `ACTION` (exige `triggers:`; `screen=` opcional).
- **Slots fechados (separador `;`):** `screen=<id.hierarquico>; triggers: <sym1, sym2>; domain: <domain_id>; keys: <i18n_or_key>`.
- **Isolamento:** `SAC:UI` **não** entra no budget `context_max_bytes` de `ARCH`/`REGR` (use `context --include-ui` se precisar de `ui_routes[]`) e **não** exige `coverage_claims`. `triggers:` é validado como `verify:` (`ui_trigger_unresolved`) e `lookup`/`diff-check` projetam `incoming_ui[]`/`affected_ui[]` reverso automaticamente.
- **Exemplo:**

  // SAC:UI: SCREEN - Step4Widget: screen=checkout.shipping.step4; triggers: applyShippingWindow; domain: checkout_flow; keys: window_label
  class Step4Widget { ... }

- A LLM/agente **não pode economizar trabalho** tagueando apenas a fachada/classe externa em arquivos volumosos.
- Arquivos com > 400 linhas de código devem ter cobertura granular proporcional ancorada nos pontos críticos de mutação, transição de estado e persistência (mínimo de 4 tags). Com léxico `.sac/signals.json` (ou `sac-context/docs/SAC_signals.json`), a cobertura é medida por sinal: símbolo cujo corpo casa o léxico sem tag dispara o warning `untagged_signal_symbol` (`signals --domain <id>` lista os candidatos). Sem léxico, cobertura rasa dispara o warning `coarse_coverage_lazy_domain`. Ambos são proxies não bloqueantes.

---

## Regras de Ouro Espaciais (CRÍTICO)

1. **Anti-Chunking:** uma tag fica imediatamente acima da assinatura; múltiplas tags formam bloco contíguo sem linha em branco, na ordem `ARCH` → `REGR` → `DEPRECATED` → `UI` → assinatura.
2. **Âncora local:** proibido agrupar tags no topo do arquivo / abaixo dos imports.
3. **WRITE vs EXECUTE:**
   - **WRITE** só via `sac-onboard`: `ONBOARD` (criação sob pedido) escreve tags canônicas sob o gate `validate` strict; `REGISTER` altera apenas o índice (`.sac/domains.md` e, em `split-v1`, a gaveta do domínio); `TAG_DELTA` aplica somente ADD/REPLACE/REMOVE e texto literal aprovados. Aprovação genérica não autoriza tag fora desses modos.
   - **EXECUTE:** sem `SAC:` no alvo → no-op de tags. Path tagueado + MCP e CLI down → **NO-GO**.
   - Símbolo crítico sem tag → `known_gaps` / bloqueio; não inventar comentário.
4. **Multimembership Cross-Domain:** arquivos declarados em ≥2 domínios (`.sac/domains.md` / `SAC_domains.md`) cujos símbolos recebam tags SAC DEVEM possuir contrato `SAC:REGR` com alvos `verify:` explícitos. Tags sem `REGR` em arquivos multi-domínio disparam erro determinístico `uncontracted_cross_domain_symbol` no gate `validate` (exit 1).

---

## Ferramental (`src/` + `mcp/`)

| Peça | Papel |
|------|--------|
| `src/sac_engine.py` | Parse + lookup + hop1 scoped + discover + capillarity (stdlib-only) |
| `src/sac_scan.py` | CLI: `route`, `repo-map` (`--query`/`--unrouted` auto-refresh in place; `--check` read-only), `locate-ui` (`--query`/`--check`), `list-domains` (`--status`), `context`, `discover`, `lookup`, `capillarity`, `signals`, `diff-check`, `validate`, `split-domains`, `tag-diff`; escrita: `lint-tag` (`--spec`), `drawer-apply` (`--spec`, `--directives-table`, `--field-table`, `--meta`), `rename`, `gate`; diretrizes: `directives-lint`, `directives-select`, `directives-convert`; auditoria: `audit-refs` |
| `src/sac_diff.py` | Co-edit gate em PR (2 passadas; `.dart`/`.ts`/`.tsx`/`.js`/`.jsx`/`.mjs`/`.py`/`.ps1`/`.go`; hunks `+`/`-`; método interno + classe envolvente; `CRITICAL` vs `WARNING`; `verify:` não auto-satisfatório; `SAC-ACK: <symbol>` rejeitando `all`; `affected_ui[]` advisory) |
| `mcp/server.mjs` | MCP Node (8 tools): `route_sac`, `find_sac_location`, `locate_sac_ui`, `list_sac_domains`, `get_sac_context`, `get_sac_constraints`, `discover_sac`, `assess_sac_capillarity` |
| `src/sac_domains.py` | Manifesto `split-v1` ou monólito + gaveta lazy por domínio + membership + hop1 scope + pause_hint |
| `docs/SAC_V2.md` | Contrato canônico (gramática, pipeline, MCP, UI bridge, CI) |
| `.sac/domains.md` | Índice L0 (manifesto `split-v1` ou monólito); lido só via `route_sac`/`list_sac_domains`/CLI, nunca aberto pelo agente |
| `.sac/domains/<domain_id>.md` | Gaveta SAC (`split-v1`): anchors, `files:`, claims, `directives:`, `rules:`; aberta só pelo motor para o `domain_id` pedido |
| `docs/SAC_BOOTSTRAP.md` | Ativar MCP no projeto alvo |

### Comandos agent-facing

```bash
# Route — arquivo alvo → domain_id[] (sem scan de tags)
python src/sac_scan.py route --path <repo/relative/path> --root .

# Locate — símbolos/arquivos ou UI reversa
python src/sac_scan.py repo-map --query <termo> --root . --json
python src/sac_scan.py locate-ui --query "<texto>" --root . --json

# Catálogo — só com alvo desconhecido
python src/sac_scan.py list-domains --root .

# Context — todas ARCH + todas REGR/DEPRECATED + hop1 (+ ui_routes com --include-ui)
python src/sac_scan.py context --domain <domain_id> --root . --json

# Discover detalhado — tags só nos files: do domínio
python src/sac_scan.py discover --domain <domain_id> --root . --json

# Verify (filepath obrigatório; --domain opcional para membership/hop1 scoped)
python src/sac_scan.py lookup <symbol> --root . --path <file> --json
python src/sac_scan.py lookup <symbol> --root . --path <file> --domain <id> --json

# Pré-onboard: somente dentro de sac-onboard, em scope explícito; CLI-only e bounded ao path
python src/sac_scan.py lookup <symbol> --root . --path <file> --pre-onboard --json

# Gate
python src/sac_scan.py diff-check --base origin/main
python src/sac_scan.py validate --root .      # strict por padrão: posição da tag + qualidade + multimembership (exit 1)
python src/sac_scan.py validate --root . --lenient       # qualidade como warning
python src/sac_scan.py validate --root . --warning-only   # exit 0 sempre
python src/sac_scan.py validate --root . --summary        # + contagem por código; bloqueantes listados no fim
python src/sac_scan.py validate --root . --save-baseline <tmp>/b.json   # depois: --baseline <tmp>/b.json

# Rename atômico de símbolo (dry-run por padrão; --write aplica em tags físicas, UI triggers e gavetas)
python src/sac_scan.py rename --old <old> --new <new> [--path <file>] [--write] [--json] --root .

# Capillarity — on-demand; nunca no boot
python src/sac_scan.py capillarity --domain <domain_id> --root . --json

# Migração monólito -> split-v1 (manifesto L0 + gavetas); --dry-run primeiro; gavetas existentes exigem --force
python src/sac_scan.py split-domains --root . --dry-run
python src/sac_scan.py split-domains --root .
```

Escapes (debug only): `SAC_ALLOW_UNSCOPED=1`, `SAC_ALLOW_FILEPATH_OUTSIDE_DOMAINS=1`, `SAC_ALLOW_HOP1_FULL_SCAN=1`.

## Índice de domínios (`.sac/domains.md`)

Após `sac-onboard REGISTER` ou `TAG_DELTA` com gate PASS. `REGISTER` é index-only; `TAG_DELTA` é o único modo que altera tags; nenhum modo cria relatório persistente por padrão. Agentes:

- **Boot:** toda intenção de código/arquitetura chama `route_sac(filepath)` antes de Read.
- **COR-3:** cada `domain_id` da rota → `get_sac_context`; vazio → gate de diretivas do kernel; alvo desconhecido → `find_sac_location` / `list_sac_domains` (bounded-unmapped).
- **Context:** `get_sac_context({domain_id})` uma vez para o único domínio selecionado, antes de ler código.
- **Recorte:** `domain.files` é limite de busca, não fila de leitura; abrir apenas o alvo primário e arquivos adicionais com relação objetiva (`verify`/hop1, import/chamada direta ou staleness).
- **Precisão:** Discover/Verify somente quando houver necessidade ou alvo concreto; nunca carregar todos os domínios.

Cada bloco: `anchor_symbols`, `files`, `drawer_refs`, `known_gaps`.

**Formatos do índice (`SAC_V2.md` § `split-v1`):**

- **`split-v1`** (`format: split-v1` no topo): `.sac/domains.md` é só manifesto (`domain_id | intent ≤50 | files_count`); o bloco completo do domínio vive na gaveta `.sac/domains/<domain_id>.md` (ou `sac-context/docs/domains/<domain_id>.md`). Route lê só o manifesto (`summary` truncado; intent completo na gaveta). Context, Discover, Capillarity, Expand e Verify com `domain_id` abrem só a gaveta pedida. Verify/hop1 por `filepath` **sem** `domain_id` abre todas as gavetas — informar `domain_id` após o Route.
- **Monólito** (sem marcador): formato legado em arquivo único.
- `drawer_file`/`drawer_refs` continuam apontando para o drawer de arquitetura; `sac_drawer` (template no manifesto) é a gaveta SAC. Não confundir.
- O agente **nunca** abre `.sac/domains.md` nem `.sac/domains/*` diretamente; usa `route_sac` / `list_sac_domains` / CLI.
- Erros explícitos, sem fallback silencioso: `domain_drawer_missing`, `domain_drawer_invalid`, `domain_manifest_invalid`, `invalid_context_payload_limit` (com `source`) → HALT e encaminhar `sac-onboard`. `validate` bloqueia com `DOMAIN_INDEX_*` (gaveta ausente/órfã, `files_count` ou intent divergente, índice ambíguo; preâmbulo: `SCAN_IGNORE_INVALID`, `FILES_IGNORED`, `CONTEXT_LIMIT_INVALID`, `UI_LOCALE_INVALID`, `META_DUPLICATE`).

**Capillarity (opcional, on-demand):** `context_scenarios` + `coverage_claims` no bloco do domínio; ausentes ⇒ assessor `UNRATED`. Não entram no catalog L0 nem no expand. Linhas de claim: `claim_id|scenario|tag_type|symbol|filepath` (`tag_type` ∈ `ARCH|REGR|DEPRECATED` — CAP-01: sem tipos novos). Cenários base: `SUMMARY`, `EXTEND`, `REGRESSION` (+ `MIGRATION` opcional). Assessor: `capillarity --domain` / `assess_sac_capillarity({domain_id})`. **Três eixos:** (A) `status` claims vs tags físicas; (B) `fitness_status` papéis estruturais + seleção Context; (C) `payload_status` `OK|OVER_BUDGET` + `payload_warn`. `quality_status=PASS` com `SUFFICIENT` + `fitness_status=FIT` + (`payload_status=OK` \| `OVER_BUDGET`). `OVER_BUDGET` é WARN — **MUST** Discover→Verify; **MUST NOT** thin domain. `non_contract_tags` informativo; não autoriza remoção automática. **PASS capillarity ≠ domínio onboard completo:** se `files:` listar paths sem tag física, domínio permanece incompleto até TAG_DELTA ou redução aprovada de `files:` (`coverage_strategy: representative`). Corrigir via `sac-onboard mode=ASSESS` — update, não criação.

## Auditoria de suficiência (qualidade, não densidade)

- Quantidade de arquivos/tags é telemetria, nunca mínimo ou máximo de qualidade.
- `files_scanned` pelo MCP não significa arquivos abertos/lidos pelo agente; reportar ambos separadamente.
- Todas as tags `ARCH` do domínio entram em `get_sac_context` com `enters_context=yes requires_claim=yes|no` (`anchor_symbols`, `REGR` e `DEPRECATED` têm `requires_claim=yes`; `ARCH` suplementar não-âncora tem `requires_claim=no`, sem disparar `OVER_SELECT` nem bloquear `lint-tag`). Tag válida fora de anchors = `non_anchor_tag`, não orphan.
- `orphan` só pode ser afirmado por `sac_scan.py validate`; auditoria MCP-only registra `orphans: not_measured`.
- Violação de multimembership (`uncontracted_cross_domain_symbol`) no `validate` é erro bloqueante determinístico de integridade (exit 1).
- `validate` (strict por padrão) bloqueia com exit 1: orphan (pula comentários contíguos — exceto pré-processador —, blocos `/* ... */` e anotações multilinha `@...`/`#[...]`; linha em branco quebra o bloco; inline `// SAC-ACK: <symbol>` / `# SAC-ACK: <symbol>` libera só o símbolo nomeado e rejeita `all`), `verbose_narrative_constraint`, `constraint_too_verbose` (> 25 palavras, sem contar a cláusula terminal `verify:`/`replacement:`), `forbidden_markup_in_constraint` (crase, `[]`, `{}`), `regr_verify_trailing_punctuation`, gramática canônica, `UNMAPPED_ANCHOR_SYMBOL`, `verify_target_unresolved`/`replacement_target_unresolved` (alvo inexistente no repo) e `signals_lexicon_invalid`. Warnings: `regr_verify_self_reference` (bloqueia no `lint-tag`), `untagged_signal_symbol`, `constraint_unresolved_identifier`, `tag_obligation_overload`, `coarse_coverage_lazy_domain`. `--lenient` rebaixa a qualidade a warning.
- Tag parseada não prova gramática canônica: validar matriz de trigger (`ARCH=RULE|CONSTRAINT`, `REGR=WARNING|CRITICAL`, `DEPRECATED=WARNING|CRITICAL`, `UI=SCREEN|FLOW|ACTION`) e campos terminais (`verify`, `replacement`, slots `UI`).
- Warnings canônicos do engine são bloqueantes para suficiência: `invalid_trigger`, `arch_imperative_required`, `regr_verify_required` e `deprecated_replacement_required`. A tag pode continuar visível no lookup, mas não é canônica.
- Qualquer warning canônico em risco crítico força `INSUFFICIENT`; nunca “gap não bloqueante”.
- `duplicate_constraints=0` só é comprovado se todas as constraints forem verificadas; Discover slim sozinho não prova.
- Métricas devem declarar origem: `MCP-measured`, `CLI-validated` ou `inferred`. Inferência nunca fecha DoD.
