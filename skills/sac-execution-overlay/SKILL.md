---
name: sac-execution-overlay
description: Gate obrigatório para qualquer pergunta, plano, review ou implementação de código/arquitetura em projeto SAC-enabled. Antes da primeira leitura, seleciona no máximo um domínio e monta apenas o recorte da task via get_sac_context. Tags ARCH/REGR/DEPRECATED continuam SSOT; zero domínios → busca bounded-unmapped; múltiplos → HALT.
---

# SAC Execution Overlay

Skill operacional para carregar restrições SAC como overlay **antes** de editar código tagueado. Não substitui `sac-context` (gramática); não faz onboard (`sac-onboard`).

**Papéis (fechados):**

| Quem | Papel |
|------|--------|
| **MCP** | Cérebro de busca (`route_sac`, `get_sac_context`, Discover, Verify); tags são SSOT |
| **Esta skill** | Orquestra L0–L4 e traduz códigos MCP → ação humana / overlay |
| **CLI** | Fallback anunciado se MCP down — **mesmo JSON** |

**Pipeline:** L0 Route → Context fast path → Verify preciso → Capillarity (on-demand) → L4 Gate.

**Capillarity = cold path.** Proibido em READ/EXECUTE boot. Permitido: auditoria explícita; encaminhar `sac-onboard mode=ASSESS`. **Nunca** reverter tags por capillarity; **nunca** entre ADDs da mesma tabela TAG_DELTA.

## Contrato de fidelidade MCP (COR-GATE)

**Resposta ao user sobre SAC = só o que o MCP devolveu neste turno** (PAUSE ou overlay). Nenhuma ferramenta supera o MCP para fidelidade ao contrato.

| Estado MCP | Agente **deve** | **Proibido** |
|------------|-----------------|--------------|
| `route_sac` OK | `get_sac_context` de cada `domain_id` devolvido; vazio → gate de diretivas do kernel | Chutar domínio; abrir o catálogo com alvo conhecido; listar files |
| `get_sac_context` OK | Montar overlay de todas `ARCH` + todas `REGR`/`DEPRECATED` + hop1 (`Class.method` ↔ `method` e cross-domain) dos domínios roteados; `OVER_BUDGET` (prioridade `RULE > CONSTRAINT`) → Verify de cada `omitted_constraints[]` | Reconsultar `ARCH`; carregar domínio não roteado; abrir todos os `files:` |
| `discover_sac` OK | ≤1 linha/símbolo (`file:line TYPE symbol`); **sem** constraint; depois Verify | Dump JSON; esperar constraint no Discover; rg global |
| `filepath_required` | ≤2 linhas: `pause_hint`; oferecer catalog | Chutar path; retry; dump JSON; constraints |
| `filepath_not_in_sac_domains` / `filepath_not_in_domain` | Pause + `domains_hint` | Lookup “mesmo assim” |
| `domain_drawer_missing` / `domain_drawer_invalid` / `domain_manifest_invalid` (índice `split-v1`) | HALT em ≤2 linhas (`code` + `domain_id`); encaminhar `sac-onboard mode=ASSESS`; `validate` aponta o `DOMAIN_INDEX_*` | Ler `SAC_domains.md`/`docs/domains/*` à mão; reconstruir a gaveta; seguir sem domínio |
| `invalid_context_payload_limit` | HALT em ≤2 linhas (`code` + `source`: `env`/`manifest`); `validate` aponta `DOMAIN_INDEX_CONTEXT_LIMIT_INVALID`; encaminhar `sac-onboard` | Trocar o limite no shell para seguir; editar o índice à mão |
| `domain_directives_invalid` / `directives_table_invalid` | HALT em ≤2 linhas (`code` + `problems`); `validate` aponta o `DIRECTIVES_*`/`RULES_*` | Ler `DIRECTIVES.md` inteiro “para compensar”; editar sem a camada |
| VERIFY `found: true` | Overlay ≤15 linhas/símbolo | Colar JSON cru |
| VERIFY `found: false` (scoped) | no-op tags | Inventar `SAC:` |
| MCP down / session boot fail | CLI anunciado (`lookup --path` / `list-domains` / `discover`) | Fingir MCP OK; rg global; continuar sem anunciar |
| MCP OK + `_perf` | 1 linha: `sac_perf: <tool> <elapsed_ms>ms` (agregar se N calls) | Dump `_perf` ou JSON cru |

**Hierarquia de ferramentas:**

```text
1º MCP  route_sac / discover_sac / get_sac_constraints
2º CLI  route --path / discover --domain / lookup --path   (só se MCP down; anunciar)
3º rg   só em files: do domínio         (fallback Discover — nunca Verify)
Nunca: lookup sem path · `lookup --pre-onboard` em READ/EXECUTE · rg global · path inventado · hop1 full-root sem escape
```

**pause_hint canônico:**

```text
Qual domain_id expandir, ou informe filepath direto?
```

**Auto-route (COR-GATE-9/10):** após catalog, exatamente 1 intent compatível autoriza `get_sac_context(domain_id)`; zero → bounded-unmapped; múltiplos → PAUSE. Proibido expandir múltiplos ou listar `files:` no chat.

Schema: `filepath` **optional** no Zod; omitido → PAUSE JSON ≡ CLI (**zero** `matches`/`hop1`/`found: true`).

## Quando ativar

Ative quando **qualquer** condição for verdadeira:

1. **EXECUTE:** qualquer plano, review, refactor ou implementação de código/arquitetura.
2. **READ:** qualquer pergunta sobre código ou arquitetura no projeto.
3. Pré-condição: `.sac/domains.md` (ou `sac-context/docs/SAC_domains.md`) existe (monólito ou manifesto `split-v1`). Esse arquivo e as gavetas `domains/*` são lidos só pelo motor via `route_sac`/`list_sac_domains`/CLI; o agente nunca os abre.

**Session boot (obrigatório na 1ª intenção de código/arquitetura):**

| Estado | Ação |
|--------|------|
| MCP `route_sac` OK | Continuar L0; registrar `_perf.elapsed_ms` (1 linha) |
| MCP error / tool ausente | Anunciar CLI fallback; **não** rg global |
| MCP + CLI down + alvo tagueado | **NO-GO** |

**Não ative** para: arquivos sem SAC e sem intent de domínio; onboard (`sac-onboard`); arquitetura de alto nível genérica (`briefing-architecture-drawers`).

## Pré-condições

- **MCP (obrigatório para fidelidade):** Node `mcp/server.mjs` (ou `sac-context/mcp/server.mjs`) com as 8 tools (`route_sac`, `find_sac_location`, `locate_sac_ui`, `list_sac_domains`, `get_sac_context`, `get_sac_constraints`, `discover_sac`, `assess_sac_capillarity`).
- Smoke verde: `node mcp/smoke.mjs` (inclui discover + hop1 scoped + UI bridge + paridade MCP≡CLI).
- Após mudar MCP: **recarregar** servidor na IDE.
- **CLI (fallback):** `python src/sac_scan.py route|context|lookup|list-domains|discover|repo-map|locate-ui`.

**Anti-inventário:**

- Alvo **sem** `SAC:` → manter gate ativo, registrar gap/unmapped e não inventar tags.
- Alvo tagueado + MCP **e** CLI down → **NO-GO**.
- Host sem smoke → BLOQUEIO + CLI anunciado; nunca inventar tags.

## Workflow de overlay

### 0. Route (L0) — preferir MCP

1. Antes de qualquer Read de código → `route_sac(filepath)` com o arquivo alvo.
2. **Relato em vocabulário de interface (sem path conhecido):** chamar `locate_sac_ui(query)` (CLI `locate-ui --query "<termo>"`, auto-refresh de `ui_map.json` in place; `--check` é read-only) usando texto visível, chave i18n, `ValueKey`, `Semantics`, rota ou `screen` para obter widget + `ui_domain` + `triggers:` + `domain:` de negócio, e então seguir para `route_sac`/`get_sac_context`.
3. Cada `domain_id` devolvido (1 ou 2) → `get_sac_context(domain_id)` **uma vez**; nunca carregar domínio não roteado.
4. Lista vazia → `sac_scope: unmapped` + gate de diretivas do kernel. Alvo desconhecido (código/símbolo) → localizar com `find_sac_location(query)` (CLI `repo-map --query`, que faz auto-refresh de `repo_map.md` ausente/stale in place; `--check` é read-only) e rotear o arquivo achado; `list_sac_domains()` só se ainda não houver alvo; sem diretório objetivo, HALT.
4. Erro de rota (`route_path_outside_root`, índice inválido) → HALT com o `code`.
5. Cachear catalog + overlay durante a sessão; path conhecido pode seguir para Verify preciso.
6. Proibido: chutar domínio/path, expandir múltiplos, dump de files, scan global.

### 1. Context fast path

`get_sac_context(domain_id)` retorna intent, todas as tags `ARCH` (âncoras e suplementares, com `enters_context=yes requires_claim=yes|no`), todas `REGR` e `DEPRECATED`, hop1 (resolução bidirecional `Class.method` ↔ `method` no domínio e fallback cross-domain em outros domínios declarados), missing anchors, gaps e warnings. `invalid_trigger`, `arch_imperative_required`, `regr_verify_required`, `deprecated_replacement_required` ou `regr_verify_self_reference` tornam a constraint não canônica e bloqueiam suficiência (`regr_verify_self_reference` também bloqueia no `lint-tag`). `REGR verify` com item fora de `[A-Za-z_][A-Za-z0-9_.$-]*` (por exemplo frase narrativa) também bloqueia. Se retornar `payload_status=OVER_BUDGET`, o overlay é parcial: hop1 traz só `symbol`/`file`/`line` e `omitted_constraints[]` lista o que saiu na ordem inversa de retenção (`ARCH: CONSTRAINT` não-âncora → `ARCH: RULE` não-âncora → `ARCH: CONSTRAINT` âncora → `ARCH: RULE` âncora → `DEPRECATED` → `REGR: WARNING` → `REGR: CRITICAL`, isto é, prioridade `RULE > CONSTRAINT`). Registrar `source_payload_bytes`, **MUST** `get_sac_constraints(symbol, file)` para cada item omitido (e para alvo hop1 tocado pela mudança), **MUST NOT** remover `files:`/tags/claims para caber na métrica. O limite padrão é **12288 bytes** (`SAC_CONTEXT_MAX_BYTES`); nunca truncar silenciosamente. Domínio completo é SSOT; Context compacto é otimização.

**Camada de diretrizes v5.1** (quando `directives_status: adopted`; formato em `docs/DIRECTIVES.template.md`): `directives[]` (globais + `shared` do domínio, só `active`, com `why` quando a coluna existe) e `rules[]` (itens `active` e `legacy` da gaveta) são o conjunto completo de diretrizes da task. Item v5.1 de `rules[]` traz `id`, `rule`, `forbidden`, `validation`, `why` e `source`; item legacy traz só `id`, `rule`, `source` e `legacy: true`. Cada `rule` entra como requisito e cada `forbidden` entra como atalho proibido; `validation` vira evidência no gate (`proof:`/`proxy:` = comando, `manual:` = passo); `why` explica a regra e não gateia. `GAP:operator` em `forbidden`/`validation` e item `legacy` (sem `forbidden`/`validation`) são lacunas: a `rule` gateia, a lacuna vai ao report, nunca forbidden ou validation inventados. `architecture_file` é lido uma vez por sessão. **Proibido:** ler `.context/DIRECTIVES.md` inteiro, `directives_map.md` ou `rules:` de outro domínio. `directives_not_active[]` e `rules_not_active` não gateiam (só a trilha aprovada da diretriz `planned`). `not_adopted` → seguir o gate de diretivas do kernel (map → linhas). `domain_directives_invalid` / `directives_table_invalid` → HALT com `code` + `problems`; encaminhar `validate`; nunca editar código sem a camada.

### 2. Recortar a task antes de abrir código

`domain.files` é **limite de busca**, nunca fila de leitura. O Context é overlay semântico; não autoriza abrir cada arquivo listado.

1. Começar com zero arquivos de código abertos após o overlay.
2. Abrir o alvo explícito da task ou, se não houver, um único arquivo primário encontrado por `find_sac_location(query)` / `repo-map --query` (camada Locate, derivada do código, sem tags — faz auto-refresh in place de `repo_map.md` ausente ou stale) ou, na falta, `fd`/`rg` scoped.
3. Cada arquivo adicional exige uma relação objetiva: alvo explícito, `verify`/hop1, import/chamada direta do primário ou evidência de índice stale.
4. Sem relação objetiva ou com dúvida sobre o domínio/alvo → HALT; não compensar lendo o domínio inteiro.
5. Registrar no report cada arquivo aberto e o motivo.

Arquivos do diff devem pertencer a `files:` do domínio resolvido.

### 3. Discover (L1) — somente se o overlay não localizar o alvo

Preferir MCP **`discover_sac({domain_id})`** (tags só em `files:`).  
Fallback anunciado: `rg "SAC:(ARCH|REGR|DEPRECATED):"` **somente** no recorte objetivo dentro de `files:`.
`rg` scoped é permitido e preferido; bloqueio de busca ampla não autoriza trocar por `Get-ChildItem -Recurse`, `Select-String` ou script PowerShell equivalente. Discover é opcional após Context; Verify pode seguir direto quando o alvo já é conhecido.

### 4. Verify (L2) — MCP

Para cada símbolo tagueado **com** `filepath` ∈ `files:`:

```json
{
  "name": "get_sac_constraints",
  "arguments": {
    "symbol_name": "<symbol>",
    "filepath": "<path relativo ∈ files:>",
    "domain_id": "<domain_id>"
  }
}
```

`domain_id` opcional mas **recomendado** após Route (membership + hop1 scoped). Em índice `split-v1`, omitir `domain_id` faz o motor abrir todas as gavetas; com `domain_id` abre só a do domínio.

SE retorno `filepath_required` | `filepath_not_in_sac_domains` | `filepath_not_in_domain` → aplicar COR-GATE (tabela acima).

**CLI fallback (anunciar):**

```bash
python src/sac_scan.py lookup <symbol> --root . --path <file> --domain <id> --json
```

**Token economy:** cache `(symbol, filepath)`; sem lookup de símbolo não tagueado; sem JSON cru no chat.

### 5. Hop1 (L3) — só REGR

1. Usar `hop1` do Verify (scan do código-fonte nos `files:` do domínio, `hop1_domain_scan` anunciado).
2. Lookup extra só com `filepath` do match hop1 (+ mesmo `domain_id`).
3. Cap 10; sem recursão.
4. **Proibido** depender de `hop1_full_scan` no EXECUTE quando há domínio (escape só debug).
### 6. Overlay compacto

```text
SAC OVERLAY (mandatório)
=======================
<file>:<line> [<tag_type>/<trigger>] <symbol>
  constraint: <constraint>
  verify: [<target1>, ...]  (somente REGR)
  replacement: <symbol|none>  (somente DEPRECATED)
  hop1:
    - <target1> -> <file>:<line> [...]
    - <target2> -> untagged (resolves in repo)
    - <target3> -> UNRESOLVED (names nothing in repo; `validate` blocks `verify_target_unresolved`)
=======================
```

Só após VERIFY_OK. ≤15 linhas/símbolo.

### 7. Executar respeitando overlay (EXECUTE) ou responder (READ)

- **EXECUTE — ARCH:** restrição inegociável.
- **EXECUTE — REGR:** validar `verify:` antes de alterar.
- **DEPRECATED:** uso novo ou nova dependência → HALT. Leitura, diagnóstico, remoção ou migração explicitamente pedidos podem prosseguir usando `replacement`. `deprecated_replacement_required` → risco bloqueante/HALT.
- **READ (Q&A):** resumo ≤15 linhas: intent do domínio + constraints relevantes à task; **sem** colar JSON; incluir `sac_perf` agregado se `_perf` presente.
- Toda resposta final registra `sac_scope: domain=<id>|unmapped`, `context_domains_loaded: 1|0`, limite real da busca, arquivos abertos com motivo, `deprecated_risk: none|present|blocking` e `domain_index_status: current|suspected_stale|not_applicable`.
- Auditoria/report: `files_scanned` ≠ arquivos abertos; tag fora de anchors = `non_anchor_tag`, não orphan; orphan só via `validate`; métricas rotuladas `MCP-measured|CLI-validated|inferred`.
- Tag parseada não basta: warnings `invalid_trigger`, `arch_imperative_required`, `regr_verify_required` e `deprecated_replacement_required` → `INSUFFICIENT`/HALT em risco crítico, nunca cobertura aprovada.
- Evidência de staleness: missing file/anchor, alvo necessário fora de `files:`, ou resultado relevante encontrado apenas no fallback bounded. Não atualizar automaticamente; encaminhar `sac-onboard mode=ASSESS`. Somente REGISTER/TAG_DELTA literalmente aprovados escrevem. EXECUTE material fora do domínio → HALT.
- **Capillarity on-demand:** encaminhar `sac-onboard mode=ASSESS` se stale; **não** reverter tags; PASS capillarity ≠ domínio completo se `files:` > tagged.
- Risco de regressão → pause + decisão humana.

### 8. Pós-Edição — Gate de Integridade Unificado (L4)

Ao concluir qualquer alteração em arquivos de domínio ou código tagueado, execute o gate determinístico em 2 camadas:

1. **L4a Diff-Check (Estático):**
   ```bash
   python src/sac_scan.py diff-check --base <ref>
   ```
   Valida em 2 passadas sobre hunks `+` e `-` (suporta `.dart`, `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.py`, `.ps1`, `.go`; atribui método interno e classe envolvente; `verify:` não é auto-satisfatório). `REGR: CRITICAL` bloqueia (exit 1) qualquer edição descoberta ou deleção da tag; `REGR: WARNING` bloqueia edição descoberta de assinatura (ou deleção da tag) e emite warning com exit 0 em edição apenas de corpo (`affected_ui[]` sai como advisory). Override exige `SAC-ACK: <symbol>` explícito (rejeita `all`).

2. **L4b Validate (posição da tag, qualidade e Multimembership Cross-Domain; strict por padrão):**
   ```bash
   python src/sac_scan.py validate --root .
   ```
   Garante zero tags órfãs (pula comentários contíguos — exceto diretivas de pré-processador —, blocos `/* ... */` e anotações multilinha `@...`/`#[...]`, quebrando em linha em branco; aceita inline `// SAC-ACK: <symbol>` / `# SAC-ACK: <symbol>`, rejeitando `all`), zero violações de qualidade (`regr_verify_self_reference` sai como warning no `validate` e bloqueia no `lint-tag`) e conformidade estrita de arquivos multi-domínio. Se um arquivo pertencer a ≥2 domínios em `.sac/domains.md` (ou `SAC_domains.md`) e tiver símbolos tagueados sem contrato `SAC:REGR` com `verify:` não vazio, `validate` falha com `uncontracted_cross_domain_symbol` (exit 1).
   *Recuperação em falha:* adicionar `SAC:REGR` com `verify:` válido (para renomear símbolos com segurança, usar `sac_scan.py rename --old <old> --new <new> [--path <file>] [--write] [--json]`) ou reduzir a lista `files:` do domínio via `sac-onboard` (`drawer-apply`), nunca editando o índice à mão. Em `split-v1`, `validate` também bloqueia `DOMAIN_INDEX_*` (gaveta ausente/órfã, `files_count`/intent divergentes): encaminhar `sac-onboard`, não corrigir à mão.

### DoD sessão (hot path)

D1 MCP Ready → D2 catalog → D3 `get_sac_context` `missing=[]` **ou** overflow + Discover→Verify (sem thin) → D4 responder/editar → D5 L4 Gate (diff-check + validate). Sem auditoria redundante de agente em turno 2.

## Exemplo

Diff: `lib/dose_calculator.dart` com REGR em `calculateDose`.

1. Route/domínio ok → Discover no arquivo.
2. `get_sac_constraints(symbol_name="calculateDose", filepath="lib/dose_calculator.dart")`.
3. Overlay ≤15 linhas a partir do JSON (não colar JSON).
4. Editar só se consistente com hop1/`verify:`.
5. Pós-edição: rodar `diff-check` + `validate`.

## Fallbacks

| Situação | Ação |
|---|---|
| MCP down | CLI anunciado (`route` / `context --domain` / `discover --domain` / `lookup --path` / `locate-ui`) |
| Sem domínio compatível | `sac_scope: unmapped`; `fd` bounded para paths, `rg` scoped para texto, `bat` para intervalos; sem diretório objetivo → HALT |
| CLI down, arquivo tem `SAC:` | `rg` **só** no arquivo-alvo (ler tags) |
| MCP **e** CLI down em path tagueado | **NO-GO** |
| Path sem `SAC:` | no-op |
| `found=false` scoped | continuar sem escrever `SAC:`; encaminhar `sac-onboard` se o índice estiver stale |
| Tentativa de `lookup --pre-onboard` em READ/EXECUTE | HALT; esse modo é exclusivo do `sac-onboard` com scope explícito |
| Warning canônico (`invalid_trigger`, `arch_imperative_required`, `regr_verify_required`, `deprecated_replacement_required`) | `INSUFFICIENT`/HALT em risco crítico + `sac-context`; não inventar tag |

## Campos MCP (VERIFY_OK)

`found`, `matches[].file|line|tag_type|trigger|constraint|verify|replacement|hop1[]`, `incoming_ui[]`, `warnings`.

## Integração

- `sac-context` — gramática e contratos.
- `sac-onboard` — criação autônoma e manutenção de domínios/tags.
- `project-directives` — governança de diretrizes v5.1.

## Invariantes

1. MCP = fidelidade; skill = orquestração.
2. Nunca ignorar overlay sem motivo registrado.
3. Nunca além de 1-hop.
4. Nunca full-scan / path chutado / dump JSON; busca blocked não pode reaparecer por PowerShell equivalente.
5. Cache por sessão `(symbol, filepath)`.
6. Nunca inventar `SAC:`.
7. Tags físicas devem respeitar a gramática canônica; `--pre-onboard` é proibido nesta skill.
8. Pós-edição em código tagueado exige validação no L4 Gate (diff-check + validate).

## Modos L0–L4

| Modo | Ação | MCP |
|------|------|-----|
| L0 Route | `route_sac(filepath)` (preferir); `list_sac_domains` só com alvo desconhecido | `route_sac` |
| L1 Discover | `discover_sac(domain_id)` (preferir); rg só em `files:` como fallback | Sim |
| L2 Verify | `get_sac_constraints(symbol, filepath?, domain_id?)` | Sim |
| L3 Hop1 | `verify:` / índice **scoped** ao domínio | Se necessário |
| L4 Gate | `diff-check` (estático) + `validate` (posição + qualidade, strict) | Não |

---

## Prompt resumido (copiar/colar)

Use no chat para ativar o contrato sem reler a skill inteira:

```text
Ative sac-execution-overlay. Contrato COR-GATE (tags = SSOT; MCP = cérebro de busca):

1. Toda intenção de código/arquitetura → route_sac(filepath) antes de Read.
2. Cada domain_id devolvido → get_sac_context(domain_id).
3. Rota vazia → `sac_scope: unmapped` + gate de diretivas do kernel + fd/rg/bat bounded; alvo desconhecido → repo-map --query; sem diretório objetivo → HALT.
4. Nunca chutar domínio nem abrir o catálogo com alvo conhecido.
5. Cachear contexto; `payload_status=OVER_BUDGET` → overlay parcial: MUST get_sac_constraints(symbol, file) por `omitted_constraints[]`; MUST NOT thin files:/tags/claims.
6. Discover só para detalhe; rg scoped permitido, rg global proibido.
7. Verify preciso quando símbolo/path forem conhecidos; `filepath_*` → PARAR sem chute/dump.
8. Busca ampla bloqueada não pode ser refeita por PowerShell equivalente.
9. MCP down → CLI+jq anunciado; nunca fingir MCP OK.
10. READ/EXECUTE respeitam ARCH/REGR/DEPRECATED e hop1 scoped; uso novo de DEPRECATED → HALT.
11. `domain.files` é limite de busca, não fila; abrir só arquivos com relação objetiva à task.
12. Reportar `sac_scope`, `context_domains_loaded` (`0|1|2`), `search_scope`, `files_scanned` separado de arquivos abertos+motivo, `deprecated_risk`, `domain_index_status`, evidência de staleness e `sac_perf`; non-anchor ≠ orphan e inferência ≠ evidência.
13. Índice suspeito → encaminhar `sac-onboard mode=ASSESS`; REGISTER/TAG_DELTA exigem aprovação literal; EXECUTE material fora do domínio → HALT.
14. Capillarity **nunca** no boot; assessor só em pedido explícito, `suspected_stale` ou `payload_status=OVER_BUDGET`.
15. `domain.files` ≠ fila de leitura; proibido abrir todos os arquivos listados.
16. `.sac/domains.md` (`SAC_domains.md`) e `.sac/domains/*` nunca são lidos diretamente; `domain_drawer_*`/`domain_manifest_invalid` → HALT + `sac-onboard mode=ASSESS`.

Pipeline: boot → Route → Context ou bounded-unmapped → Verify/Discover → Capillarity(on-demand) → Gate.
```

### Handoff curto (após overlay montado)

```text
SAC OVERLAY READY | SAC QUERY READY
- mode: EXECUTE | READ
- sac_scope: domain=<domain_id> | unmapped
- context_domains_loaded: 1 | 0
- search_scope: files=<n> | dirs=<csv>
- opened_files: <path=objective reason; ...>
- deprecated_risk: none | present | blocking
- domain_index_status: current | suspected_stale | not_applicable
- scope_evidence: <none | missing anchor/file | outside-domain target | bounded fallback result>
- symbols verified: <csv>
- sac_perf: <elapsed_ms>ms (aggregate)
- pause/codes: <none | filepath_*>
- mcp: route_sac / get_sac_context / get_sac_constraints
- next: edit under ARCH/REGR/DEPRECATED gate | answer from task-scoped constraints
```

## Onde esta skill vive

| Uso | Path |
| :--- | :--- |
| Repositório SAC (standalone) | `skills/sac-execution-overlay/SKILL.md` |
| Projeto alvo com skills instaladas | `.claude/skills/sac-execution-overlay/SKILL.md` (ou `.context/skills/...`) |
