# Semantic Architecture Context (SAC) V2

> Governança ativa de arquitetura funcional: restrições embarcadas no código-fonte, consumidas por agentes via MCP/CLI e validadas no CI.

## O que é SAC

SAC (Semantic Architecture Context) é um padrão de anotação em comentários de código que associa restrições arquiteturais aos símbolos que as representam. Ele substitui a documentação passiva por um contrato verificável:

- **Agentes** consultam restrições antes de modificar símbolos arquiteturais.
- **CI** bloqueia merges que alterem `SAC:REGR` sem cobrir os alvos declarados.
- **Humanos** liberam exceções explicitamente via `SAC-ACK: <symbol>`.

### Pilares

- **Motor/core:** tags no código são a única SSOT de constraints e regressões.
- **Cérebro:** índices + MCP localizam tags e montam contexto; nunca duplicam constraints.
- **Agente consciente:** Route + overlay antes da primeira leitura de código.
- **Agente cego:** recebe a tag passivamente ao ler o símbolo; CI aplica `REGR` mesmo sem skill.

## Escopo de aplicação

Injete SAC nos escopos de triagem do `sac-onboard`:

- State Managers / Gerenciadores de estado
- Repositórios / Data sources
- Interfaces de Integração (APIs, gateways, clients)
- Orquestradores públicos / Use cases expostos

O `sac-onboard` possui três modos fechados: `ASSESS` (read-only), `REGISTER` (index-only em [`SAC_domains.md`](SAC_domains.md)) e `TAG_DELTA` (ADD/REPLACE/REMOVE literal de tags). Drawer e relatório persistente nunca são saída padrão. Agentes roteiam intent pelo índice; edições usam `sac-execution-overlay` + `get_sac_constraints`.

## READ vs WRITE (contrato anti-inventário)

O MCP `get_sac_constraints` é **somente leitura** (lookup JSON). Não pede e não autoriza criar tags.

```text
EXECUTE: read SAC only (MCP get_sac_constraints → sac_scan lookup → rg "SAC:")
WRITE SAC tags: sac-onboard only (aprovação humana)
No SAC: on target → do nothing about tags (EXECUTE)
Tagged path + MCP and CLI down → NO-GO / STOP
Invent SAC: / compliance comments outside onboard = contract failure
```

| Situação | Ação canônica | Proibido |
| --- | --- | --- |
| EXECUTE, alvo sem `SAC:` | Seguir a trilha; **no-op** quanto a tags | Inventar `// SAC:` ou comentário de compliance |
| EXECUTE, arquivo já tagueado, MCP+CLI falham | **NO-GO** | Soft-fail + inventar tag |
| `sac-onboard` sem modo literal | `ASSESS` read-only | Inferir REGISTER/TAG_DELTA ou escrever |
| `APROVAR SAC REGISTER <id>` | Atualizar somente `SAC_domains.md` com cobertura física já válida | Criar tags, drawer ou relatório |
| `APROVAR SAC TAG_DELTA <id>` + tabela literal | Aplicar somente ADD/REPLACE/REMOVE aprovados | Completar/reformular linhas ou aumentar densidade |

Ausência de MCP **não** autoriza inventar nem disparar `sac-onboard` automaticamente.

### Gate do `sac-onboard`

`ASSESS` é o default seguro e nunca escreve. `REGISTER` exige `APROVAR SAC REGISTER <domain_id>`, reutiliza somente tags físicas canônicas e altera exclusivamente `SAC_domains.md`; não cria tag, drawer, relatório ou `tag_count` manual.

`TAG_DELTA` é o único modo que altera tags. Exige `APROVAR SAC TAG_DELTA <domain_id>` e tabela literal com operação `ADD|REPLACE|REMOVE`, arquivo, assinatura, linha atual e linha nova. A aprovação congela operação e texto. ADD/REPLACE devem retornar `found=true`; REPLACE/REMOVE devem provar ausência da linha anterior; qualquer linha extra, warning, orphan ou divergência exige HALT. Somente após `tag_delta_gate: PASS` o índice de domínio pode mudar. Aprovação genérica e pedido de novo domínio nunca autorizam tags.

## Como o agente usa o projeto (filho)

Ordem fixa. Não pule camadas.

```text
1. Boot    → em toda intenção de código/arquitetura, route_sac(filepath) antes de Read
2. Route   → route_sac / `route --path`: {filepath: [domain_id...]} lido só de files: das gavetas
             0 domínios → gate de diretivas do kernel; 1 ou 2 → context de cada um
             alvo desconhecido → repo-map --query / find_sac_location (auto-refresh in place); catálogo (list_sac_domains) só nesse caso
3. Context → get_sac_context({domain_id})
             todas ARCH + todas REGR/DEPRECATED do domínio + hop1 (Class.method ↔ method e cross-domain)
             payload_status=OVER_BUDGET → overlay parcial (prioridade RULE > CONSTRAINT) + omitted_constraints[] → Verify por item
4. Verify  → get_sac_constraints(symbol_name, filepath, domain_id)
             fast path preciso quando símbolo/path já existem
5. Discover→ discover_sac({domain_id}) para inspeção detalhada
             fallback anunciado: rg somente nos files: do domínio
6. Capillarity (on-demand) → assess_sac_capillarity({domain_id}) ou CLI capillarity --domain
             **nunca no boot**; só auditoria explícita, onboard ASSESS, suspected_stale ou context overflow
7. Gate    → diff-check / validate
```

**Tools MCP**

| Tool | Camada | Papel |
|------|--------|-------|
| `route_sac` | L0 Route | Arquivo alvo → `domain_id[]` (0, 1 ou 2) lido de `files:` das gavetas |
| `locate_sac_ui` | Locate UI | Texto visível/i18n/Key/Semantics/rota/screen → widget, `ui_domain`, `triggers:` (auto-refreshes `ui_map.json`) |
| `find_sac_location` | Locate | Substring em paths/símbolos; auto-refreshes `repo_map.md` ausente/stale (`--check` CLI é read-only) |
| `list_sac_domains` | Catálogo | Só com alvo desconhecido; catalog mínimo |
| `get_sac_context` | Context fast path | Todas `ARCH` + todas `REGR`/`DEPRECATED` + hop1 (`Class.method` ↔ `method` + cross-domain) |
| `discover_sac` | L1 Discover | Tags só em `files:` do `domain_id` — cards slim (sem constraint) |
| `get_sac_constraints` | L2 Verify | Constraint precisa **ou** PAUSE `filepath_*` (MCP≡CLI) |
| `assess_sac_capillarity` | On-demand | (A) claims vs tags, (B) context fitness, (C) payload; **proibido** no boot Route→Context |

**COR-GATE (token economy):** após `filepath_*` → PARAR; mostrar pause_hint; oferecer catalog mínimo. Após catalog, auto-selecionar somente se exatamente 1 intent for compatível; zero → busca bounded-unmapped; múltiplos → PARAR. **Proibido** expandir múltiplos domínios, chutar path ou colar JSON cru.

**Busca bounded:** `files:` do único domínio selecionado é limite de busca, nunca fila de leitura. Após o overlay, abrir o alvo primário; cada arquivo adicional exige alvo explícito, `verify`/hop1, import/chamada direta ou evidência de staleness. Sem domínio, usar `fd` apenas em diretórios objetivos, depois `rg` scoped e `bat` por intervalo. Nunca contornar busca ampla bloqueada com PowerShell equivalente. A resposta registra `sac_scope`, `context_domains_loaded`, `search_scope`, arquivos abertos+motivo, `deprecated_risk` e `domain_index_status`; missing file/anchor ou alvo necessário fora do domínio → `suspected_stale` + `sac-onboard mode=ASSESS`, sem atualização automática.

**Auditoria de suficiência:** qualidade é cobertura de risco, não densidade. Distinções fechadas:

| Conceito | O que mede | Onde |
|---|---|---|
| **coverage_claims** | Rastreabilidade humana aprovada (`claim_id\|scenario\|tag_type\|symbol\|filepath`) | `SAC_domains.md`; ausentes ⇒ capillarity `UNRATED` |
| **minimum_source_tag_lines** | Cardinalidade de tuples físicos únicos `(filepath, symbol, tag_type)` exigidos pelos claims | Payload capillarity; ≠ contagem de claims |
| **tags físicas** | Linhas `SAC:` no código — SSOT semântica | Fonte; constraints nunca vêm do manifesto |
| **files_scanned** | Arquivos lidos pelo motor (Context/Discover/capillarity) | Telemetria MCP/CLI; ≠ arquivos **abertos** pelo agente |
| **open (agente)** | Arquivos efetivamente lidos na sessão | Handoff; motivo por arquivo |

Reportar `files_scanned` separado de arquivos abertos; tag fora de `anchor_symbols` é `non_anchor_tag`, não orphan; todas as tags `ARCH` entram em `get_sac_context` (`enters_context=yes`), com `requires_claim=yes` para `anchor_symbols`/`REGR`/`DEPRECATED` e `requires_claim=no` para `ARCH` suplementar não-âncora (que não dispara `OVER_SELECT`); orphan só via `validate`. Métricas declaram origem (`MCP-measured|CLI-validated|inferred`). Tag parseável continua visível, mas o motor emite `invalid_trigger`, `arch_imperative_required`, `regr_verify_required`, `deprecated_replacement_required` ou `regr_verify_self_reference`; qualquer desses warnings em risco crítico torna a cobertura capillarity `INSUFFICIENT`. `non_contract_tags` é informativo; nunca autoriza remoção automática.

**Skills por momento**

| Momento | Skill |
|---------|--------|
| Gramática / o que é tag | `sac-context` |
| Editar código já tagueado | `sac-execution-overlay` |
| Avaliar/registrar domínio ou ADD/REPLACE/REMOVE de tags | `sac-onboard` (`ASSESS|REGISTER|TAG_DELTA`) |
| Onboarding em lote | `sac-delegate` |
| Governança de diretivas v5.1 | `project-directives` |

**Instalar ou inicializar um projeto alvo**

```bash
cd mcp && npm ci && cd ..
python install.py --target /caminho/do/seu-projeto
```

O instalador `install.py` valida Python `>= 3.11` e Node `>= 22`, inicializa `.sac/domains.md` a partir de `templates/domains.template.md` (**preservando byte-a-byte** `.sac/domains.md` se já existir), configura `AGENTS.md` / hooks de boot em arquivos existentes, valida `list-domains` e gera o bloco `mcpServers` apontando para `mcp/server.mjs` e `SAC_ROOT`. Recarregar o cliente MCP após configurar ou atualizar.

Detalhe de registro MCP: [`SAC_BOOTSTRAP.md`](SAC_BOOTSTRAP.md).

## Pipeline otimizado (Route → Context → Verify/Discover → Capillarity → Gate)

| Camada | Ferramenta | Papel |
|--------|------------|-------|
| **Route** | `route_sac(filepath)` / `route --path` | Arquivo → `domain_id[]`; vazio → gate de diretivas do projeto; `list_sac_domains` só com alvo desconhecido |
| **Locate UI** | `locate_sac_ui(query)` / `locate-ui --query` | Texto visível/i18n/Key/rota → tela, `domain:` e `triggers:` |
| **Locate** | `find_sac_location(query)` / `repo-map --query` | Substring em paths/símbolos via `repo_map.md` (auto-refresh in place) |
| **Context** | `get_sac_context(domain_id)` | Todas `ARCH` + todas `REGR`/`DEPRECATED` + hop1 (`Class.method` ↔ `method` e cross-domain) em uma chamada |
| **Discover** | `discover_sac(domain_id)` | Inventário slim para inspeção detalhada (opcional) |
| **Verify** | `get_sac_constraints(symbol, filepath, domain_id)` | Contrato preciso (JSON ≡ CLI) + `incoming_ui[]` |
| **Capillarity** | `assess_sac_capillarity(domain_id)` / `capillarity --domain` | **Cold path:** auditoria, onboard ASSESS, evolução — **nunca** READ/EXECUTE boot |
| **Overlay** | skill `sac-execution-overlay` | Compacto; cache por sessão |
| **Gate** | `sac_scan diff-check` / CI | Co-edição estática pós-alteração |

**Regras fechadas:**

- Toda intenção de código/arquitetura → `route_sac(filepath)` antes de ler código.
- Cada `domain_id` devolvido → `get_sac_context`; lista vazia → gate de diretivas do projeto; relato de UI → `locate_sac_ui`; alvo desconhecido → `repo-map --query`, e só então `list_sac_domains`.
- **COR-GATE:** MCP sem `filepath` → JSON `filepath_required` (≡ CLI), **zero matches** — Zod **optional**, handler hard (não schema error opaco).
- CLI `lookup` sem `--path` → mesmo PAUSE (escape: `SAC_ALLOW_UNSCOPED=1`).
- `filepath` ∉ união `files:` → `filepath_not_in_sac_domains`; com `domain_id` e path fora daquele domínio → `filepath_not_in_domain` (escape: `SAC_ALLOW_FILEPATH_OUTSIDE_DOMAINS=1`).
- Hop1 REGR: scan do código-fonte nos `files:` do domínio do path/`domain_id` (`hop1_domain_scan`), com resolução bidirecional `Class.method` ↔ `method` e fallback para outros domínios declarados quando o alvo `verify:` for cross-domain; sem cache de linhas. Full-root (`hop1_full_scan`): `SAC_ALLOW_HOP1_FULL_SCAN=1` ou projeto sem domains.
- Após PAUSE: agente **não** retenta com path chutado; **não** dumpa JSON no chat.

**Modos L0–L4:** ver skill `sac-execution-overlay`.

## Gramática

### Forma canônica (preferida)

```dart
// SAC:<TAG>: <TRIGGER> - <Symbol>: <constraint>
// SAC:REGR: WARNING - calculateDose: you MUST verify: pediatric_module, ui_graph.
```

**Regra espacial:** cada tag ocupa exatamente uma linha física imediatamente acima da assinatura. Quando um símbolo possui múltiplas tags, elas formam um bloco contíguo, sem linha em branco, na ordem `ARCH` → `REGR` → `DEPRECATED` → `UI` → assinatura. O validator associa todo o bloco à declaração seguinte.

**Anti-regressão (LLM cega):** proibida compressão opaca por códigos numéricos, hashes ou abreviações de nomes reais que exija tabela externa; a tag deve ser legível ao abrir o arquivo.

Campos:

- `TAG`: `ARCH` (invariante), `REGR` (alvos de verificação), `DEPRECATED` (risco de uso obsoleto) ou `UI` (ponte estrutural UI ↔ domínio).
- `TRIGGER`: matriz fechada — `ARCH=RULE|CONSTRAINT`; `REGR=WARNING|CRITICAL`; `DEPRECATED=WARNING|CRITICAL`; `UI=SCREEN|FLOW|ACTION`. Fora dela gera `invalid_trigger`.
- `Symbol`: nome exato do símbolo declarado na linha seguinte.
- `constraint`: imperativa. `ARCH` contém `MUST|NEVER|ONLY`; `REGR` preserva a obrigação semântica e termina com `verify:` não vazio contendo apenas tokens `[A-Za-z_][A-Za-z0-9_.$-]*` separados por vírgula (sem auto-referência ao próprio símbolo — `regr_verify_self_reference`), nunca frase narrativa; `DEPRECATED` termina com `replacement: <símbolo|none>`. Ausências geram warnings canônicos.

Exemplo ARCH:

```dart
// SAC:ARCH: RULE - pediatric_module: MUST validate pediatric dosing.
class pediatric_module {
  void validate() {}
}
```

Exemplo REGR:

```dart
// SAC:REGR: WARNING - calculateDose: you MUST verify: pediatric_module, ui_graph.
double calculateDose() { ... }
```

Exemplo DEPRECATED:

```dart
// SAC:DEPRECATED: WARNING - legacyDose: MUST NOT be used by new code; replacement: calculateDose
double legacyDose() { ... }
```

Uso novo/nova dependência de `DEPRECATED` → HALT. Leitura, diagnóstico, remoção ou migração explicitamente pedidos podem prosseguir. Ausência de `replacement` gera `deprecated_replacement_required` e risco bloqueante.

### `SAC:UI` — Ponte estrutural UI ↔ Domínio

Conecta telas/steps/widgets críticos aos handlers de domínio sem disputar o orçamento de `ARCH`/`REGR` nem exigir `coverage_claims`:

```dart
// SAC:UI: SCREEN - CheckoutStepWidget: screen=checkout.shipping.step4; triggers: applyShippingWindowSelection, toggleExpressDelivery; domain: checkout_flow; keys: window_label
```

- **Triggers:** `SCREEN` (exige `screen=` e `triggers:`), `FLOW` (exige `screen=` e `triggers:` ou `domain:`), `ACTION` (exige `triggers:`; `screen=` opcional).
- **Slots fechados (separador `;`, para não colidir com `|` de `TAG_DELTA`):** `screen=<id.hierarquico>` (minúsculo `[a-z0-9._-]`, CSV), `triggers: <sym1, sym2>` (validado no repo como `verify:` → `ui_trigger_unresolved`, atualizado por `sac_scan.py rename`), `domain: <domain_id>` (validado contra `.sac/domains.md` → `ui_domain_unresolved`), `keys: <i18n_or_key>` (opcional).
- **Isolamento de orçamento e capillarity:** `SAC:UI` **não** entra em `constraints[]` de `context` (0 bytes de impacto em `OVER_BUDGET`; use `context --include-ui` para receber `ui_routes[]` fora do budget) e **não** participa de `coverage_claims`, `tag_without_claim`, `coarse_coverage_lazy_domain` nem `uncontracted_cross_domain_symbol`.
- **Grafo reverso:** `lookup` injeta `incoming_ui[]` quando houver `SAC:UI` apontando para o símbolo consultado; `diff-check` emite `affected_ui[]` em modo **advisory** (não-bloqueante).

## Ferramental

Todos os comandos partem do diretório raiz do projeto e usam o engine em `src/sac_engine.py`.

### `sac_scan.py lookup`

Consulta restrições de um símbolo:

```powershell
python src/sac_scan.py lookup calculateDose --root . --path lib/dosing/calculate_dose.dart --json
python src/sac_scan.py lookup calculateDose --root . --path lib/dosing/calculate_dose.dart --domain dosing --json
```

Sem `--path` → PAUSE `filepath_required`. Com `--domain`, membership e hop1 ficam scoped àquele módulo.

Durante `sac-onboard`, um arquivo ainda fora do índice não passa pela membership do domínio. Em `ASSESS/REGISTER`, use o modo CLI somente para comprovar tags existentes em paths/símbolos explícitos; em `TAG_DELTA`, use-o após aplicar literalmente a operação aprovada:

```powershell
python src/sac_scan.py lookup NewSymbol --root . --path lib/new_file.dart --pre-onboard --json
```

`--pre-onboard` exige `--path`, rejeita `--domain`, proíbe path fora da raiz e restringe lookup/hop1 ao próprio arquivo. Só existe dentro de `sac-onboard` com scope explícito; não é escape de READ/EXECUTE e não existe no MCP.

### `sac_scan.py route`

```powershell
python src/sac_scan.py route --path <repo/relative/path> [--path <outro>] --root .
```

Devolve `{mode: "route", index, routes: {<path>: [domain_id...]}}`, lido só do campo `files:` das gavetas (casamento exato do caminho). Lista vazia = arquivo sem domínio SAC (segue o gate de diretivas do projeto). Caminho fora do `--root` → `route_path_outside_root` (exit 1). MCP: `route_sac(filepath)`.

### `sac_scan.py lint-tag`

```powershell
python src/sac_scan.py lint-tag --line "// SAC:REGR: ..." [--sig "<linha da assinatura>"] --root .
python src/sac_scan.py lint-tag --table <tabela_TAG_DELTA.md> --root .
```

Em domínio com `coverage_claims`, tag cuja tupla (arquivo, símbolo, tipo) não tem claim sai como aviso `tag_without_claim … enters_context=yes requires_claim=yes|no` (não bloqueia no `validate`). Todas as tags `ARCH`, `REGR` e `DEPRECATED` entram no `context` (`enters_context=yes`). `requires_claim=yes` (`REGR`, `DEPRECATED` ou `ARCH` em `anchor_symbols`) deixa o `capillarity` em `OVER_SELECT` e bloqueia no `lint-tag`/`gate` até a claim entrar na gaveta (`drawer-apply`); já `ARCH` suplementar fora de `anchor_symbols` recebe `requires_claim=no`, entrando no `get_sac_context` sem disparar `OVER_SELECT` nem bloquear o `lint-tag`. `list-domains --domain <id>` expõe as `coverage_claims` (id, scenario, tag_type, symbol, filepath). Um `verify` cujo nome existe em 2 arquivos resolve e expande no hop1 os dois (sem `arquivo:símbolo`), e auto-referência ao próprio símbolo dispara `regr_verify_self_reference` (bloqueante no `lint-tag`; warning no `validate`).

Linta linhas candidatas **antes** de escrever, com as mesmas regras do `validate` (gramática, qualidade, `verify`/`replacement` resolvidos, órfão contra a assinatura, além de bloqueios lint-only como `regr_verify_self_reference` e `tag_without_claim` com `requires_claim=yes`). Lista de bloqueantes única (`BLOCKING_CODES` + `_LINT_ONLY_BLOCKING_CODES` em `sac_validate.py`): lint e `validate` compartilham o núcleo determinístico. Saída `{status, failed, rows[{row, file, status, blocking[], warnings[]}]}`; exit 1 com qualquer linha FAIL. O `SD freeze` do `sac-delegate` roda o `--table` e recusa a tabela (`lint_failed`).

### `sac_scan.py drawer-apply`

```powershell
python src/sac_scan.py drawer-apply --spec <gaveta.md> --root . [--write]
python src/sac_scan.py drawer-apply --directives-table <tabela.md> --root . [--write]
```

Única escrita de índice em `split-v1`. `--spec`: um bloco `## <domain_id>` completo → gaveta + linha do manifesto (`truncate_intent`, `files_count`). `--directives-table`: linhas `| domain_id | D001, D006 |` (`none` remove) → campo `- directives:` de cada gaveta. Sem `--write` devolve só o diff (`changed`, `unchanged`, `diff[]`) e `approval_required` com a frase literal exigida antes de `--write` (`APROVAR SAC ONBOARD <id>` para gaveta nova em `--spec`, `APROVAR SAC REGISTER <id>` para gaveta existente em `--spec`, `APROVAR SAC DIRECTIVES <ids>` em `--directives-table`, `APROVAR SAC FIELDS <ids>` em `--field-table`, `APROVAR SAC META <chaves>` em `--meta`, ou `none` quando nada muda). Recusa mudança que acrescente achado `DIRECTIVES_*`/`RULES_*` (`drawer_apply_rejected`), arquivo de `files:` inexistente (`drawer_file_missing`), spec com ≠1 bloco (`drawer_spec_invalid`), domínio fora do manifesto (`domain_not_found`), índice monólito (`drawer_apply_requires_split`). Cada arquivo mantém o EOL próprio; manifesto gravado por último. Idempotente.

### `sac_scan.py gate`

```powershell
python src/sac_scan.py gate --domain <id> --root .
```

Gate único pós-escrita: `validate` strict + `discover` + `context` (sem warnings) + `capillarity` quando o domínio declara `coverage_claims`. Saída `{status, gates[{gate, status, codes[]}]}`; exit 0 só com tudo PASS. `OVER_BUDGET` do `context` aparece como `payload_warn` e não reprova.

### `sac_scan.py context`

Monta o overlay de um domínio em uma leitura scoped:

```powershell
python src/sac_scan.py context --domain dosing --root . --json
```

Retorna todas as tags `ARCH` (âncoras e suplementares), `REGR` e `DEPRECATED` dos `files:` do domínio (incluindo `.tsx`, `.jsx`, `.mjs` e `.go` em `_DEFAULT_EXTS`), hop1 (com resolução bidirecional `Class.method` ↔ `method` no domínio e fallback para outros domínios declarados em alvos cross-domain), anchors ausentes, gaps e a camada de diretivas do domínio (ver "Camada de diretivas"). Constraints continuam originadas exclusivamente das tags no código. O limite preventivo padrão é **12288 bytes** (`SAC_CONTEXT_MAX_BYTES`); se excedido, retorna overlay parcial com `payload_status`/`payload_warn: OVER_BUDGET` (mesmo código do `capillarity`): primeiro o hop1 cai para `symbol`/`file`/`line` (`hop1_compact: true`); se ainda não couber, constraints são descartadas na ordem inversa da prioridade de retenção — sai primeiro `ARCH: CONSTRAINT` não-âncora, depois `ARCH: RULE` não-âncora, `ARCH: CONSTRAINT` âncora, `ARCH: RULE` âncora, `DEPRECATED`, `REGR: WARNING` e, por último, `REGR: CRITICAL` (prioridade `RULE > CONSTRAINT`; última linha primeiro dentro da mesma faixa) — movendo os itens cortados para `omitted_constraints[]` (`symbol`, `file`, `line`, `tag_type`). **MUST** `get_sac_constraints(symbol, file)` por item omitido — nunca truncamento silencioso e **MUST NOT** reduzir `files:`/tags/claims aprovados só para caber no budget. Todo payload traz `payload_status`, `source_payload_bytes` (tags, sem a camada de diretivas) e `max_payload_bytes`.

### `sac_scan.py discover`

Inventário slim de tags só nos `files:` de um domínio (L1 motor):

```powershell
python src/sac_scan.py discover --domain dosing --root . --json
```

Cada card: `file`, `line`, `tag_type`, `symbol` (+ `verify` se REGR). **Sem** `constraint`/`trigger` — isso é L2 Verify.

### `sac_scan.py capillarity` (on-demand)

Compara `coverage_claims` declarados no domínio contra tags físicas nos `files:` — **não** faz parte do boot Route→Context.

```powershell
python src/sac_scan.py capillarity --domain dosing --root . --json
```

MCP equivalente: `assess_sac_capillarity({domain_id})` (JSON ≡ CLI + `_perf`).

**Quando chamar:** auditoria explícita, `sac-onboard` ASSESS, `suspected_stale`, ou `payload_status=OVER_BUDGET` no `context`. **Proibido** em task normal de código/arquitetura.

**Status fechados (eixo A — coverage):** `UNRATED` (sem `context_scenarios`/`coverage_claims`), `INVALID_CONTRACT` (schema parcial ou inválido), `INSUFFICIENT` (claim/tag ausente ou warning canônico), `SUFFICIENT` (coverage 100%, zero missing/warning contratado).

**Eixo B — context fitness (`fitness_status`):** `null` quando UNRATED/INVALID; senão `TOO_THIN` (papel estrutural ausente por cenário declarado — `SUMMARY`→≥1 ARCH, `EXTEND`→≥1 ARCH, `REGRESSION`→≥1 REGR; `MIGRATION`→≥1 ARCH se declarado; não é cota numérica), `UNFIT` (claim matched não entraria em `get_sac_context` — `ARCH`, `REGR` e `DEPRECATED` dos `files:` do domínio agora sempre entram), `OVER_SELECT` (`uncontracted_context_tag_count>0` — tags com `requires_claim=yes`, isto é, `REGR`, `DEPRECATED` ou `ARCH` em `anchor_symbols`, selecionadas além do contrato de claims; `ARCH` suplementar não-âncora recebe `requires_claim=no` e não gera `OVER_SELECT`), `FIT` (papéis cobertos, matched claims ⊆ seleção Context). **`OVER_BUDGET` não força `OVER_SELECT`.**

**Eixo C — payload:** `payload_status` (`OK`|`OVER_BUDGET` vs `SAC_CONTEXT_MAX_BYTES`, default **12288**). Quando `OVER_BUDGET`, emitir `payload_warn=OVER_BUDGET` (WARN) e **MUST** `discover_sac` → `get_sac_constraints`; **MUST NOT** thin do domínio para “passar” métrica.

**Qualidade composta:** `quality_status=PASS` com `status=SUFFICIENT` **e** `fitness_status=FIT` **e** (`payload_status=OK` **ou** `payload_status=OVER_BUDGET`). Cobertura insuficiente (`INSUFFICIENT`) e fitness `TOO_THIN`/`UNFIT`/`OVER_SELECT` continuam FAIL.

**Campos JSON adicionais:** `fitness_status`, `uncovered_scenarios`, `missing_roles`, `context_unfit_claims`, `uncontracted_context_tag_count`, `context_selected_tag_count`, `payload_warn` (`null`|`OVER_BUDGET`).

Schema de claims e cenários: [`SAC_domains.md`](SAC_domains.md). Domínio sem metadata ⇒ `UNRATED` e Route/Context inalterados.

### `sac_scan.py repo-map` (Locate)

Mapa derivado do código (símbolos + imports locais por arquivo, extraídos via `DeclSpan` léxico unificado para `.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1` e `.go`), sem tags e sem LLM. Artefato local/gerado `.sac/repo_map.md` (não versionar).

```powershell
python src/sac_scan.py repo-map --root .                       # build manual
python src/sac_scan.py repo-map --root . --check               # estritamente read-only: exit 0 fresh | 1 missing/stale
python src/sac_scan.py repo-map --root . --query hydrateNow    # JSON: auto-refresh in place se missing/stale + match
python src/sac_scan.py signals --root . --domain <id> --json   # sinais de risco sem tag (léxico do projeto; ver SAC_validate.md)
```

- `--query`: substring case-insensitive em path ou símbolo; match por path devolve o card inteiro, match por símbolo devolve só os símbolos casados + imports. `--limit` (default 20) com `truncated`. Requer query não vazia (`query_required`, exit 1).
- Auto-refresh: `--query` e `--unrouted` verificam e atualizam automaticamente `.sac/repo_map.md` in place quando ausente (`missing`) ou desatualizado (`stale`), reportando `refreshed: true|false` e `refresh_reason: "missing"|"stale"|null`. Já `--check` permanece estritamente read-only (nunca escreve em disco).
- MCP: `find_sac_location({query, limit?})` ≡ CLI `repo-map --query --json` + `_perf`.
- Não substitui Verify: regra vem de `get_sac_constraints`.

### `sac_scan.py locate-ui` (Locate UI)

Índice derivado de UI (`.sac/ui_map.json`, nunca versionado) unindo tags `SAC:UI:`, chaves i18n (`.tr`, `l10n.*`, `t('...')`, `i18nKey`), `ValueKey`, `Semantics`, `data-testid`/`aria-label` e rotas (`GetPage`, `GoRoute`, `<Route>`), cruzados com `ui_locale:` do preâmbulo do índice:

```powershell
python src/sac_scan.py locate-ui --query "Padrão" --root .            # texto enxuto (~100-200 tokens)
python src/sac_scan.py locate-ui --query "padrao" --domain checkout_flow --screen checkout.shipping --json
python src/sac_scan.py locate-ui --check --root .                      # read-only: exit 0 fresh | 1 missing/stale
```

- Normalização Unicode `NFKD` sem acentos (`"padrao"` casa `"Janela Padrão"`), ranking em 4 tiers (`SAC:UI` exato > sinal em arquivo com `SAC:UI` > parcial com `SAC:UI` > descoberta fria sem `SAC:UI`).
- MCP: `locate_sac_ui({query, domain?, screen?, limit?})` ≡ CLI `locate-ui --query --json` + `_perf`.

### `sac_scan.py rename`

Propaga renomeação de símbolo atomicamente por comentários `SAC:` físicos (`<Symbol>`, `verify:`, `replacement:`, `SAC:UI triggers:`) e gavetas/manifesto (`anchor_symbols`, `coverage_claims`):

```powershell
python src/sac_scan.py rename --old <old_symbol> --new <new_symbol> [--path <repo/relative/file>] [--write] [--json] --root .
```

- Dry-run por padrão (`write: false`); passe `--write` para aplicar em disco de forma atômica.
- Aceita símbolo simples ou qualificado (`Owner.symbol`). Se `--old` simples casar múltiplos arquivos sem `--path`, falha com `ambiguous_rename_symbol` (exit 1) listando os candidatos; use `--path` para desambiguar. Nomes vazios ou idênticos retornam exit `2`.
- Quando `--old` simples for homônimo (`>1` arquivo declarante) e desambiguado via `--path`, referências `verify:`/`replacement:` **nuas** em outros arquivos não são reescritas automaticamente e saem listadas em `ambiguous_refs[]` (qualifique como `Owner.symbol` ou atualize explicitamente).

### Resolução do índice de domínios

No layout standalone padrão, `.sac/domains.md` é o manifesto principal; quando ausente, `sac-context/docs/SAC_domains.md` é reconhecido como fallback para layouts embarcados. `index` em Route/Discover/Context/erros reporta o arquivo efetivamente lido.

### Formato `split-v1` (Manifest L0 + gavetas)

O monólito cresce com o nº de domínios (claims + files). `split-v1` separa o catálogo da gaveta:

```
# SAC Domain Index
format: split-v1
sac_drawer: .sac/domains/{domain_id}.md
domain_id | intent (<=50 chars, "..." se truncado) | files_count
```

- **Manifesto** (`.sac/domains.md`): somente linhas `domain_id | intent | files_count` (meta: ~2–3 KB para 25 domínios). `sac_drawer` é o template único do caminho da gaveta. `list_sac_domains`/`list-domains` leem apenas o manifesto (`summary` = intent truncado; intent completo na gaveta).
- **Gaveta** (`.sac/domains/<domain_id>.md`): o bloco `## <domain_id>` completo e idêntico ao do monólito (`intent`, `drawer_file`, `drawer_refs`, `anchor_symbols`, `files:`, `context_scenarios`, `coverage_claims`, `on_edit`, `known_gaps`). `drawer_file` continua apontando para o doc de arquitetura; `sac_drawer` é a gaveta SAC.
- **Campos de lista:** `files`, `coverage_claims`, `rules` e `known_gaps` levam itens `  - <item>` nas linhas seguintes; valor na mesma linha (`- known_gaps: <texto>`) é o único item. `context` e `list-domains` devolvem `known_gaps` como lista de strings (`[]` quando vazio). Item `  - ` sob campo que não é lista, ou depois de valor na mesma linha, é `domain_drawer_invalid` (`field`, `line`); `validate` reporta `DOMAIN_INDEX_DRAWER_INVALID`.
- **Lazy:** `get_sac_context`, `discover_sac`, `assess_sac_capillarity`, `list_sac_domains(domain_id)` e `get_sac_constraints(domain_id)` abrem só a gaveta pedida. Única varredura de todas as gavetas: Verify/hop1 por `filepath` **sem** `domain_id`, e `validate`.
- **Retrocompatível:** sem `format: split-v1` o motor lê o monólito como antes. `index_format` (`split-v1`|`monolith`) aparece no payload de Route.
- **Migração:** `python src/sac_scan.py split-domains --root . [--dry-run] [--force]`. Cada gaveta é o bloco verbatim e precisa re-parsear idêntica, senão recusa (`split_roundtrip_mismatch`). Gavetas existentes exigem `--force`. Manifesto é gravado por último; reverter = `git checkout` do índice.
- **Erros explícitos:** `domain_drawer_missing`, `domain_drawer_invalid`, `domain_manifest_invalid`. Sem fallback silencioso para o monólito.
- **`validate` (bloqueante):** `DOMAIN_INDEX_DRAWER_MISSING`, `DOMAIN_INDEX_DRAWER_ORPHAN`, `DOMAIN_INDEX_FILES_COUNT_MISMATCH`, `DOMAIN_INDEX_INTENT_DRIFT`, `DOMAIN_INDEX_DRAWER_INVALID`, `DOMAIN_INDEX_MANIFEST_INVALID`, `DOMAIN_INDEX_AMBIGUOUS` (diretório de gavetas com arquivos `.md` mas índice sem o marcador).
- **Instalador:** `install.py` preserva `.sac/domains.md` e `.sac/domains/` se já existirem no projeto destino.
- **LLM:** nunca abrir `.sac/domains.md` nem `.sac/domains/*` diretamente; usar as tools/CLI.

### Camada de diretivas (global + domínio)

Leitura de um domínio = `SAC_architecture.md` (uma vez por sessão) + `context --domain <id>`. O agente não lê `DIRECTIVES.md` inteiro nem diretiva/regra de outro domínio. Cada texto vive em um só lugar:

| Camada | Onde vive | Entra no `context` |
|---|---|---|
| Definições e invariantes globais (não-diretiva) | `docs/SAC_architecture.md` (ou `.sac/architecture.md`; modelo `SAC_architecture.example.md`) | só o caminho, em `architecture_file` |
| Diretiva global | linha de `.context/DIRECTIVES.md` com `Scope=global` | sempre, em `directives[]` |
| Diretiva compartilhada | linha de `.context/DIRECTIVES.md` com `Scope=shared` | só se a gaveta listar o ID em `directives:` |
| Regra local (fora do código, não-diretiva) | gaveta, campo `rules:` | sempre para aquele domínio, em `rules[]` |

- **Gaveta:** `- directives: D001, D006` (só IDs `shared`) e `- rules:` com itens `  - <RULE_ID> | <regra> | <source>` (`RULE_ID` casa `[A-Z][A-Z0-9_-]{2,63}`; `|` literal = `\|`; `source` = doc/seção/decisão de origem).
- **Payload `context`:** `directives_status` (`adopted`|`not_adopted`), `architecture_file`, `directives[]` (`id`, `scope`, `rule`, `forbidden`, `validation`; só `active`), `directives_not_active[]` (IDs `planned` referenciados, sem texto), `rules[]`. A camada fica fora do budget `SAC_CONTEXT_MAX_BYTES` (leitura obrigatória, não reduzível).
- **Adoção explícita:** coluna `Scope` no `DIRECTIVES.md` ou qualquer gaveta com `directives:`/`rules:`. Sem nenhum dos dois: `directives_status: not_adopted` e o gate de diretivas do projeto segue pelo `directives_map.md`. `DIRECTIVES.md` sem cabeçalho `| ID |` com `Scope` não é tabela SAC: não é lido nem validado; gaveta com `directives:` nesse estado falha com `DIRECTIVES_SCOPE_COLUMN_MISSING`.
- **Erros (fail closed):** `context` devolve `domain_directives_invalid` (com `problems[]`) ou `directives_table_invalid`, sem overlay. `validate` bloqueia `DIRECTIVES_TABLE_INVALID`, `DIRECTIVES_SCOPE_COLUMN_MISSING`, `DIRECTIVES_SCOPE_INVALID`, `DIRECTIVES_FILE_MISSING`, `DIRECTIVES_UNKNOWN_ID`, `DIRECTIVES_GLOBAL_REFERENCED` (global já entra sempre), `DIRECTIVES_DUPLICATE_REF`, `DIRECTIVES_UNREFERENCED` (`shared` + `active` sem nenhuma gaveta: diretiva sem destino), `RULES_ITEM_INVALID`, `RULES_DUPLICATE_ID` (mesmo ID em duas gavetas).
- **Classificação:** `global` só quando a regra vale para o app inteiro; caso contrário `shared` e cada domínio afetado lista o ID. Regra que vale para um único domínio e não é diretiva vai para `rules:`; promover a diretiva é decisão do operador (`project-directives`).
- **`directives_map.md`:** índice de transição só para arquivos sem domínio SAC; sai quando todo arquivo coberto por `diff_targets` tiver domínio, provado por comando, e o operador confirmar.

### Camada de diretrizes v5.1 (modelo, lint, seleção, conversão)

Modelo único para a tabela e as gavetas; o parser vive no próprio engine Python SAC (`src/sac_directives.py` / `src/sac_directives_convert.py`). Modelo de arquivo: [`DIRECTIVES.template.md`](DIRECTIVES.template.md).

- **Tabela adotada:** primeiro cabeçalho `| ID |` que contém `Why` e `Supersedes` e é exatamente `| ID | Status | Scope | Date | Applies_to | Rule | Forbidden | Validation | Source | Why | Supersedes |`; outro cabeçalho com `Why`/`Supersedes` → `[X] MODEL_HEADER`. Tabela sem `Why`/`Supersedes` não é lintada (validate de antes) e o `directives-select` imprime `DIRECTIVES not_adopted`; sem arquivo, `DIRECTIVES absent`.
- **Item de gaveta:** `  - ID | Status | Date | Rule | Forbidden | Validation | Source | Why | Supersedes` (9 campos, `|` literal = `\|`); 3 campos `ID | regra | source` = `legacy` (lacuna, não erro); outro número → `[X] RULES_ITEM_INVALID`.
- **Campos:** ID de tabela `^D\d{3,}$`; ID de gaveta casa `[A-Z][A-Z0-9_-]{2,63}` e não casa `^D\d{3,}$`; ID único na união tabela + gavetas; Status ∈ `active|planned|superseded|retired`; Scope ∈ `global|shared`; Date `AAAA-MM-DD`; Rule, Forbidden e Source não vazios; Why completo contém `Evidence: <texto>`; Validation tipada = entradas separadas por ` ; ` iniciadas por `proof: `, `proxy: ` ou `manual: ` (proof/proxy com comando entre crases), Check k da entrada X tem chave `X#k`; Supersedes = `-` ou IDs separados por `; `. `superseded` e `retired` aceitam `-` em Why.
- **Três níveis por contagem:** 1 domínio → item `rules:` da gaveta; 2+ domínios → linha `shared` citada em `- directives:` de cada gaveta; app inteiro → `global`. `shared` active citada por 1 gaveta → `[GAP] <ID> single_domain`; por 0 → `DIRECTIVES_UNREFERENCED`; item active ou legacy com Rule igual byte a byte à de outra gaveta → `[GAP] <ID> duplicate_text`. Reclassificação = supersessão com Rule, Forbidden e Validation idênticos (herda só as lacunas que a substituída tinha).
- **Lacunas (`[GAP] <ID> <motivo>`, só em active, planned e legacy):** `why_gap`, `forbidden_gap`, `validation_gap` (`GAP:operator` no campo), `validation_untyped` (Validation sem prefixo de tipo), `legacy`, `single_domain`, `duplicate_text`.
- **Códigos `[X]` do modelo:** `MODEL_HEADER`, `CELL_COUNT`, `ID_FORMAT`, `ID_DUP`, `STATUS_VALUE`, `SCOPE_VALUE`, `DATE_FORMAT`, `EMPTY_FIELD <ID> <campo>`, `WHY_FORMAT`, `CHECK_FORMAT`, `SUPERSEDES_REF` (ID inexistente ou não superseded), `SUPERSEDED_ORPHAN` (superseded citada por 0 ou mais de 1 entrada active|planned), `RULES_ITEM_INVALID`, `READ` (arquivo fora de UTF-8), `GIT` (REV inválida). Com `--base REV`: `ADOPTION_LOST`, `ROW_DELETED`, `NEW_ROW <ID>` (entrada nova sem active|planned ou com lacuna, salvo reclassificação), `CHANGED_ROW_GAP <ID>`, `IMMUTABLE_FIELD <ID> <campo>`; uma entrada só muda Status (planned→active, planned→retired, active→superseded, active→retired), Applies_to, Source, Why/Forbidden de lacuna para texto, Validation de sem tipo para tipada, ou migra legacy→v5.1 com Rule e Source iguais e Forbidden, Validation e Why `GAP:operator`; REV sem o arquivo ou sem modelo → `BASE not_adopted` e só formato.
- **`validate`:** bloqueia os códigos `[X]` do modelo e mostra cada lacuna como warning não bloqueante `directive_gap <ID> <motivo>`.

Comandos (saída `[X] <código> <ID> <detalhe>` / `[GAP] <ID> <motivo>`; última linha `RESULT PASS` exit 0, `RESULT GAPS n=<k>` exit 1 ou `RESULT FAIL` exit 1):

```powershell
# Lint da tabela e de todas as gavetas; --base REV compara com git show REV: (prova de escrita)
python src/sac_scan.py directives-lint --root . [--base HEAD]

# Diretrizes de caminhos (via route) ou de domínios, ordem global → shared → domain:<domain_id>
python src/sac_scan.py directives-select --path <repo/rel/path> --root . [--overlay <design.md>] [--json]
python src/sac_scan.py directives-select --domain <domain_id> --root .

# Migração da tabela de 9 colunas e dos itens legacy (nunca lê nem escreve directives_map.md)
python src/sac_scan.py directives-convert --write --root .
python src/sac_scan.py directives-convert --drawer-specs <dir fora de .sac/domains> --date AAAA-MM-DD --root .
python src/sac_scan.py directives-convert --verify-against HEAD --root .
python src/sac_scan.py directives-convert --manifest HEAD --root .
```

- **`directives-select`:** linha `- <ID> (<global|shared|domain:<domain_id>>) | Rule: … | Forbidden: … | Validation: …` com o texto bruto, sem repetir ID; não active citada → `- NOT_ACTIVE <ID>`; caminho sem domínio → `- UNROUTED <path>`; domínio inexistente → `[X] UNKNOWN_DOMAIN`. `--overlay` aplica em memória as linhas de `## Directive delta` do design (entrada nova `active` no fim do seu nível; substituída fica onde está como `superseded`; `shared` exige `| Domains: <a>, <b>`): `[X] DELTA_FORMAT`, `DELTA_UNAPPROVED`, `DELTA_DOMAINS`, `[GAP] <ID> single_domain`.
- **`directives-convert`:** `--write` exige o cabeçalho das 9 primeiras colunas do modelo e grava cada linha com as 9 células byte a byte + `GAP:operator` + `-` (texto fora da tabela, ordem, codificação e EOL preservados); recusa sem escrever com `[X] ALREADY_ADOPTED`, `BASE_HEADER` (8 colunas sem Scope: classificar Scope a pedido do operador), `TABLE_INVALID` ou `EMPTY_SET`. `--drawer-specs` grava em DIR um spec por gaveta com item legacy (`ID | regra | source` → `ID | active | <date> | regra | GAP:operator | GAP:operator | source | GAP:operator | -`), aplicado só por `drawer-apply --spec` (`[X] SPEC_DIR`, `SPEC_EXISTS`, `SPLIT_REQUIRED`). `--verify-against REV` prova migração (tabela 9→11 colunas e itens legacy→9 campos) contra `REV` — aceitando `REV` em 9 ou 11 colunas (migração em 2 commits; com `REV` já em 11 colunas, `IDS` conta apenas linhas não-`retired`) e imprimindo `IDS <n>` e `RULES <n>` (`[X] VERIFY_MISMATCH <ID> <campo>`, `EMPTY_SET`); rejeita por design mudanças de `Status` ou adições não-`retired` (não se aplica a reclassificação/supersessão, onde o gate é `directives-lint --base <REV>` + preservação das entradas inalteradas). `--manifest REV` imprime uma linha JSON `{"sets":{"ids":[…],"rules":["<domain_id>:<ID>",…]},"derived":["domain_payloads"]}`.
- **Payload `context` (só por acréscimo):** `directives[]` ganha `why` (quando a coluna existe); `rules[]` mantém `id`, `rule`, `source` e, em item v5.1, ganha `forbidden`, `validation`, `why`; item legacy ganha `legacy: true`; `rules[]` só com active e legacy; IDs de gaveta não active em `rules_not_active` ordenado.

### `sac_scan.py diff-check`

Valida um PR em duas passadas (Pass 1 coleta todos os arquivos, hunks `+`/`-` e declarações com paths POSIX normalizados; Pass 2 avalia todas as violações cross-file) contra restrições REGR:

```powershell
# Contra um patch unificado
python src/sac_scan.py diff-check --patch changes.patch --root .

# Contra uma ref git (modo CI/pre-push)
python src/sac_scan.py diff-check --base origin/main --root .
```

- **Linguagens e atribuição:** suporta `.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1` e `.go` via extrator `DeclSpan` (`start_line..sig_end_line` como assinatura vs `sig_end_line+1..end_line` como corpo); hunks `+` e `-` (inclusive deleções puras de código e remoção de tags `SAC:REGR` em linhas `-`) são atribuídos simultaneamente ao método interno (`function-like`) e à classe envolvente (`class-like`).
- **Severidade (`CRITICAL` vs `WARNING`):** `REGR: CRITICAL` bloqueia (exit `1`) qualquer edição descoberta no símbolo ou deleção da tag; `REGR: WARNING` bloqueia (exit `1`) edição descoberta na assinatura ou deleção da tag, e em edição descoberta apenas no corpo emite `warnings[]` / `WARNING:` advisory com exit `0`.
- **Cobertura e override:** `verify:` não é auto-satisfatório (`(source_file, source_symbol)` nunca cobre a si mesmo); override exige `SAC-ACK: <symbol>` ou `SAC-ACK: <Class.symbol>` (`SAC-ACK: all` é rejeitado).

Exit codes:

- `0`: sem violação bloqueante (pode conter `warnings[]` de `REGR: WARNING` em corpo).
- `1`: `REGR` violado (`violations[]`) ou arquivo com SAC tag em linguagem fora do registry (`unknown_language_files[]`).
- `2`: erro de uso ou I/O.

### `sac_scan.py validate`

Gate determinístico, strict por padrão: falha (exit 1) em tags órfãs (o símbolo da tag não é nomeado como palavra inteira na primeira linha de código abaixo do bloco SAC contíguo; linhas de comentário contíguo exceto diretivas de pré-processador `#include`/`#define`/`#if*`/`#endif`/`#pragma`, blocos `/* ... */` e anotações/decorators `@...` / `#[...]` inclusive multilinha com parênteses/colchetes balanceados são pulados, enquanto linha em branco quebra o bloco; inline `// SAC-ACK: <symbol>` / `# SAC-ACK: <symbol>` suprime órfão apenas do símbolo nomeado e rejeita `all`), em violações de qualidade de tag e em multimembership sem contrato, e reporta quando um `anchor_symbols` do domínio não possui tag física em seus `files:` (`UNMAPPED_ANCHOR_SYMBOL`). Também emite `regr_verify_self_reference` como warning no `validate` (e erro bloqueante no `lint-tag`):

```powershell
# Scanning local
python src/sac_scan.py validate --root .

# Saída JSON
python src/sac_scan.py validate --root . --json

# Migração temporária: qualidade vira warning
python src/sac_scan.py validate --root . --lenient

# Migração temporária: exit 0 sempre
python src/sac_scan.py validate --root . --warning-only
```

Exit codes:

- `0`: sem órfãos, sem multimembership descontratada e sem violações de qualidade (ou `--warning-only`).
- `1`: órfãos, multimembership descontratada ou violações de qualidade (estas só sob strict, o padrão; `--lenient` as rebaixa a warning).
- `2`: erro de uso ou I/O.

Sem dependências externas: a regra de orphan lê texto e vale para toda extensão escaneada. Detalhes e códigos bloqueantes: `SAC_validate.md`.

> O CI template roda strict. `--lenient`/`--warning-only` só como etapa de migração documentada em projeto alvo.

#### O que é um órfão

Uma tag SAC é órfã quando o símbolo que ela nomeia **não aparece como palavra inteira** na primeira linha de código abaixo do bloco SAC contíguo (comentários contíguos — exceto pré-processador C/C++ `#include`/`#define`/`#if*`/`#endif`/`#pragma` —, comentários de bloco `/* ... */` e anotações/decorators `@...` / `#[...]` inclusive multilinha são pulados; linha em branco quebra a contiguidade e gera órfão). Inline `// SAC-ACK: <symbol>` / `# SAC-ACK: <symbol>` no bloco libera somente o símbolo nomeado (ou segmento final), rejeitando `SAC-ACK: all`.

#### Formato JSON

```json
{
  "orphans": [
    {
      "file": "lib/foo.dart",
      "line": 42,
      "tag_type": "ARCH",
      "symbol": "Foo",
      "reason": "symbol not named on the first code line below the SAC block"
    }
  ],
  "warnings": [
    "lib/bar.dart:12: verbose_narrative_constraint symbol=Bar term='responsible for'"
  ],
  "count": 1
}
```

## Ativar SAC MCP em um projeto alvo (checklist do agente)

Objetivo observável: no workspace do projeto alvo, `get_sac_constraints(<symbol>, filepath=<file>)` retorna `found: true` e `hop1` com paths **desse** repositório (não de outro).

Ordem obrigatória:

### 1. Instalar dependências Node e inicializar o projeto alvo

Na raiz deste repositório (`semantic-architecture-context`):

```bash
cd mcp && npm ci && cd ..
python install.py --target /caminho/do/seu-projeto
```

- `--target` inicializa `/caminho/do/seu-projeto/.sac/domains.md` e `AGENTS.md`, injetando hooks idempotentes em `.cursorrules`/`CLAUDE.md`/`.github/copilot-instructions.md` existentes.
- Se `.sac/domains.md` (ou `.sac/domains/*.md`) **já existir** no destino, o instalador **não** sobrescreve (preserva 100% byte-a-byte).
- Garanta que `mcp/server.mjs` + `package.json` + `package-lock.json` tenham suas dependências instaladas (`npm ci`).

### 2. Manter artefatos locais fora do Git no projeto alvo

Garanta no `.gitignore` do projeto alvo e deste repositório:
  - `node_modules/`
  - `mcp/node_modules/`
  - `**/__pycache__/`
  - `.sac/repo_map.md`
  - `.sac/ui_map.json`

### 3. Registrar MCP no cliente

Use o bloco `mcpServers` gerado pelo `install.py` no config do seu cliente MCP (Cursor, Claude Desktop, etc.), com `args` apontando para `mcp/server.mjs` e `SAC_ROOT` apontando para a raiz do projeto alvo:

```json
{
  "mcpServers": {
    "sac": {
      "command": "node",
      "args": ["/caminho/absoluto/para/semantic-architecture-context/mcp/server.mjs"],
      "env": {
        "SAC_ROOT": "/caminho/absoluto/para/seu-projeto",
        "SAC_PYTHON": "python3"
      }
    }
  }
}
```

- `SAC_ROOT` define a raiz analisada pelo motor; se o SAC estiver embutido no próprio projeto, use `./mcp/server.mjs` e `"SAC_ROOT": "."`.
- Ao trocar de projeto ativo: atualizar `SAC_ROOT` (e `args` se aplicável) antes de editar código tagueado.

**Proibido (SAC-MCP-01):** `SAC_ROOT`/`args` apontando para outro repositório enquanto o workspace ativo é outro; declarar MCP operacional sem smoke verde.

### 4. Smoke (gate — sem isto a instalação não está validada)

Com workspace na raiz do projeto alvo, recarregue o MCP e execute:

1. Local (sem IDE):

```bash
cd mcp
npm run smoke
```

2. CLI (paridade + hop1):

```bash
python src/sac_scan.py lookup <symbol_tagueado> --path <file_in_domain> --root . --json
```

Esperado: `found: true`; em REGR, `hop1` com `found: true` e paths sob o projeto alvo. Sem `--path` → `filepath_required`.

3. MCP na sessão: `get_sac_constraints(symbol_name, filepath=<file>)` → `found: true` em &lt; 5s; paths/warnings referem o projeto alvo. Chamada **sem** `filepath` → JSON `filepath_required` (PAUSE ≡ CLI), **zero** matches — Zod optional + handler hard.

Sem smoke verde → **BLOQUEIO** documentado; usar CLI anunciado; **não** inventar tags; **não** chamar feature MCP cumprida.

Detalhe operacional: [`SAC_BOOTSTRAP.md`](SAC_BOOTSTRAP.md).

## Registro MCP (contrato)

**Contrato (MCP-1…9):** entrypoint = **Node** (`mcp/server.mjs`, Node `>= 22`); tags no código = SSOT; Python CLI = implementação canônica de leitura/montagem; adapter Node = zero parse. Feature MCP só é cumprida com **smoke verde** no host (8 tools listáveis + chamadas &lt; 5s). Sem smoke → BLOQUEIO documentado + CLI anunciado; **proibido** rebaixar MCP a “opcional por desenho” ou inventar tags.

Pré-requisito Node: `cd mcp && npm ci`. Env: `SAC_ROOT` = raiz do **workspace ativo**; opcional `SAC_PYTHON`.

### Cursor / Claude Desktop

```json
{
  "mcpServers": {
    "sac": {
      "command": "node",
      "args": ["/caminho/absoluto/para/seu-projeto/mcp/server.mjs"],
      "env": {
        "SAC_ROOT": "/caminho/absoluto/para/seu-projeto"
      }
    }
  }
}
```

Execução: `route_sac(filepath)` → `get_sac_context(domain_id)` → `get_sac_constraints(symbol_name, filepath, domain_id)` quando houver alvo preciso.

### OpenCode

Arquivo: `.opencode.json` (projeto) ou `~/.opencode.json`. `cwd` = raiz do projeto.

```json
{
  "mcpServers": {
    "sac": {
      "type": "stdio",
      "command": "node",
      "args": ["./mcp/server.mjs"],
      "env": {
        "SAC_ROOT": "."
      }
    }
  }
}
```

### Codex (OpenAI)

Arquivo: `~/.codex/config.toml` (user) ou `.codex/config.toml` (projeto trusted).

```toml
[mcp_servers.sac]
command = "node"
args = ["./mcp/server.mjs"]
env = { SAC_ROOT = "." }
```

Tools (8): `route_sac(filepath)` (Route) + `locate_sac_ui(query, domain?, screen?, limit?)` (Locate UI, auto-refresh in place) + `find_sac_location(query, limit?)` (Locate, auto-refresh in place) + `list_sac_domains` (catálogo, alvo desconhecido) + `get_sac_context(domain_id)` (overlay completo do domínio) + `discover_sac(domain_id)` (inspeção) + `get_sac_constraints(symbol_name, filepath?, domain_id?)` (Verify preciso) + `assess_sac_capillarity(domain_id)` (capillarity on-demand; nunca boot). `filepath` omitido → `filepath_required` PAUSE. JSON de máquina idêntico ao CLI; `_perf` é envelope exclusivo do MCP.

## CI Guard

O workflow `ci/sac_guard.yml` roda em todo `pull_request` e executa:

```bash
python src/sac_scan.py diff-check --base origin/${{ github.base_ref }}
python src/sac_scan.py validate --root .
```

O corpo do PR é passado via env `SAC_PR_BODY` para reconhecimento de `SAC-ACK`.

### Override humano: `SAC-ACK`

A única forma de liberar uma violação REGR é incluir, no corpo do PR ou em mensagem de commit, o token exato (bare ou qualificado `Class.symbol`):

```text
SAC-ACK: calculateDose
```

Regras:

- Por símbolo apenas.
- `SAC-ACK: all` é ignorado (override em lote proibido).
- Só libera o símbolo explicitamente nomeado.

### Wrapper local Windows

```powershell
.\ci\sac_ci_guard.ps1 -Base origin/main
```

Útil para validação pre-push ou execução manual no ambiente de desenvolvimento.

> **Capillarity no CI:** o guard atual valida `diff-check` + `validate` (tags órfãs/REGR). **Não** valida schema `context_scenarios`/`coverage_claims` em `.sac/domains.md`. Domínios sem capillarity metadata permanecem válidos; contrato inválido **presente** no manifesto não é bloqueado pelo CI até opt-in explícito de schema guard.

## Cobertura REGR (C16)

Um alvo `verify:` é considerado coberto quando (após a Pass 1 coletar todos os hunks `+` e `-` de todos os arquivos do diff):

1. Um símbolo alterado no diff (em arquivo distinto ou símbolo distinto de `(source_file, source_symbol)`) tem o mesmo nome do alvo (ou casa o segmento `Class.method` ↔ `method`); **ou**
2. O basename (sem extensão) de um arquivo alterado no diff é igual ao alvo (desde que não seja auto-satisfação do próprio `(source_file, source_symbol)`).

Qualquer outra forma (substring, fuzzy, diretório ou auto-referência do próprio símbolo/arquivo) **não cobre**.

## Registry de linguagens (C14)

O extrator léxico unificado (`DeclSpan` em `sac_repo_map.py`) mapeia declarações e spans (`start_line..sig_end_line..end_line`) para 9 linguagens (`.dart`, `.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`, `.py`, `.ps1` e `.go`), com rastreamento de delimitadores (`()`, `{}`, `[]`) ciente de comentários e strings, atribuindo o método interno (`function-like`) e a classe envolvente (`class-like`). Outras linguagens com SAC tags causam **fail closed** (`unknown_language_files`, exit 1) se alteradas.

- **Dart (`.dart`):** classes, mixins, extensions, enums e métodos/funções tipadas/top-level e membros.
- **TypeScript / JavaScript (`.ts`, `.tsx`, `.js`, `.mjs`, `.jsx`):** classes, interfaces, tipos, enums, funções, métodos e callables/exports.
- **Python (`.py`):** classes e funções/métodos `def` / `async def` por indentação.
- **PowerShell (`.ps1`):** `class`, `function`, `filter` e variáveis atribuídas (`$foo = ...`).
- **Go (`.go`):** `type` structs/interfaces, `func` top-level e receivers.

## V2.1 — validate (completo)

A V2.1 adiciona validação para detectar tags SAC órfãs, sem parser externo por linguagem (regra de texto, stdlib):

- Símbolo da tag deve ser nomeado na primeira linha de código abaixo do bloco SAC contíguo (pulando comentários contíguos, blocos `/* ... */` e anotações `@...`/`#[...]` multilinha; linha em branco quebra o bloco).
- Qualidade de tag (prosa, tamanho, markup, pontuação em `verify:`) bloqueia por padrão; `regr_verify_self_reference` sai como warning no `validate` e bloqueia no `lint-tag`.
- Comando `sac_scan.py validate` fail-fast (exit 1 na presença de órfãos).
- Integrado no `ci/sac_guard.yml` (CI) e `ci/sac_ci_guard.ps1` (local).

**Gate cross-domain:** todo símbolo tagueado em arquivo listado em `files:` de ≥2 domínios exige `SAC:REGR` com `verify:` não vazio; senão `uncontracted_cross_domain_symbol` (exit 1). Recuperação: REGR aprovada literalmente pelo humano via `sac-onboard`, ou redução da multimembership em `.sac/domains.md`. Sem allowlist.

### Overrides para validate

Diferente do diff-check, o validate detecta órfãos. Para liberar um símbolo órfão, use `SAC-ACK: <symbol>` no comentário da mesma linha (suportado em `// SAC-ACK: <symbol>` e `# SAC-ACK: <symbol>`; `SAC-ACK: all` é rejeitado):

```dart
// SAC-ACK: orphanSymbol
// SAC:ARCH: RULE - orphanSymbol: MUST maintain backward identity.
class orphanSymbol {} // a tag agora casa com a declaração
```

## DoD operacional (cristalino)

Regra-mãe: **1 intenção → 1 pacote de contexto suficiente → 1 ação (responder ou editar) → evidência binária.** Sem métrica pós-hoc no hot path, sem revert, sem segundo chat de auditoria.

### Hot path (READ / EXECUTE — código)

| # | PASS | FAIL automático |
|---|------|-----------------|
| D1 | `route_sac(filepath)` → `domain_id[]` (vazio → gate de diretivas) | Chute de domínio; rg global |
| D2 | `get_sac_context(domain_id)` → `missing=[]` | Context thin → improviso/read amplo |
| D3 | Context monta **ou** overflow explícito + Discover→Verify (sem thin) | Truncar; thin domain; ignorar overflow |
| D4 | Resposta/edit usa constraints do packet | Dump JSON; inventar `SAC:` |
| D5 | `_perf` citado em 1 linha | Dump `_perf`/JSON |

**Capillarity proibido** em READ/EXECUTE normal. Só: auditoria humana explícita, `sac-onboard ASSESS`, ou `suspected_stale` encaminhando onboard.

### Onboard (`sac-onboard`)

| # | PASS | FAIL automático |
|---|------|-----------------|
| O1 | ASSESS: diff persistente = ∅ | Qualquer tag/`.sac/domains.md` antes de `APROVAR` |
| O2 | Proposta: `coverage_strategy` + claims + tabela TAG_DELTA (se needed) | Amostra representativa implícita |
| O3 | PAUSE + `approval_required` | Write no mesmo turno que ASSESS |
| O4 | TAG_DELTA: 1 apply; diff ⊆ tabela aprovada | write→capillarity→revert |
| O5 | `files_listed == files_tagged == claims_listed` (ou strategy aprovada + `files:` reduzido) | 14 em `files:`, 4 tagueados |
| O6 | `validate` zero orphan no recorte | REGISTER com tags ausentes |

Capillarity **pós** TAG_DELTA: somente verificação; FAIL → report + HALT; **proibido** REMOVE/revert automático. PASS capillarity ≠ COMPLETE se O5 falhar.

### Session boot (5 checks)

`sac` Ready → `route_sac(filepath)` OK → `get_sac_context` `missing=[]` → payload OK → `sac_perf` agregado. Falha D1–D2: CLI anunciado ou NO-GO.

### Fricção humana permitida

- READ/EXECUTE: **zero** aprovação extra.
- Onboard: **no máximo 2** interações (`ASSESS` → `APROVAR SAC TAG_DELTA|REGISTER`).

## Referências

- [`src/sac_engine.py`](../src/sac_engine.py) — engine stdlib-only.
- [`src/sac_scan.py`](../src/sac_scan.py) — CLI unificada.
- [`src/sac_diff.py`](../src/sac_diff.py) — co-edit gate estático em 2 passadas.
- [`src/sac_validate.py`](../src/sac_validate.py) — validação (posição da tag, qualidade, `SAC:UI`, multimembership; stdlib).
- [`mcp/server.mjs`](../mcp/server.mjs) — adaptador MCP stdio Node (`>= 22`, 8 tools).
- [`ci/sac_guard.yml`](../ci/sac_guard.yml) — template GitHub Actions.
- [`ci/sac_ci_guard.ps1`](../ci/sac_ci_guard.ps1) — wrapper local.
- [`SAC_validate.md`](SAC_validate.md) — operacionalidade e critérios de avaliação.
- [`skills/sac-context/SKILL.md`](../skills/sac-context/SKILL.md) — contrato e gramática.
- [`skills/sac-onboard/SKILL.md`](../skills/sac-onboard/SKILL.md) — triagem e onboarding de domínios.
