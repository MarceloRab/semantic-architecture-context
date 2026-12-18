# Prompt canônico — SAC Onboard

Este arquivo é o harness completo apontado por `prompt_resumido.md`. Ler também o `SKILL.md` irmão antes de qualquer ação.

## Contrato de boot

```text
Ative sac-onboard.

MODOS:
- mode=ONBOARD: criação/montagem autônoma de domínio sob pedido do operador. Insere tags canônicas de alta densidade (sem prosa/verbosidade, alvos limpos sem pontuação, granularidade adequada), indexa no índice de domínios (drawer-apply) e valida (gate); uma proposta (tabela de tags + spec da gaveta) e uma aprovação literal `APROVAR SAC ONBOARD <domain_id>` antes de qualquer escrita.
- mode=DISPATCH: trabalho de volume — o orquestrador fatia o escopo e despacha workers `sac-tagger` (padrão Haiku) que devolvem tabela TAG_DELTA; o orquestrador valida e aplica.
- mode=ASSESS: read-only sob demanda quando solicitado explicitamente.
- mode=TAG_DELTA: ajuste cirúrgico de tags específicas.

Não criar relatório, auditoria, handoff ou arquivo auxiliar. Handoff somente no chat, salvo path pedido literalmente pelo humano.
```

## Input contratual

```text
mode: ONBOARD | ASSESS | TAG_DELTA
requested_domains: <IDs exatos ou derivados do recurso>
intent_by_domain: <uma linha por ID>
candidate_scope: <paths/símbolos explícitos ou um domain_id existente>
```

Regras:

1. Se o usuário solicitar criar ou montar um domínio para um recurso/função, usar `mode=ONBOARD`.
2. Se `candidate_scope` faltar e não for possível derivar dos módulos do recurso, solicitar os arquivos mínimos.
3. Não fazer scan global fora do escopo do recurso.
4. Processar os IDs literais do input.

## mode=ONBOARD — Criação e Registro Autônomo

Uma proposta, uma aprovação, depois execução de ponta a ponta sem novas pausas:

0. Proposta: tabela TAG_DELTA (passada no `lint-tag --table`) + spec da gaveta (diff do `drawer-apply --spec`); parar até `APROVAR SAC ONBOARD <domain_id>`.
1. Mapear os arquivos e símbolos do recurso/função.
2. Inserir tags canônicas `// SAC:ARCH` e `// SAC:REGR` (com triggers válidos e `verify:` se aplicável) acima dos símbolos:
   - Respeitar concisão extrema (< 25 palavras, sem prosa ou termos narrativos como "guardião de"). O consumidor das tags é outra LLM.
   - Alvos em `verify:` devem conter apenas identificadores/basenames válidos sem pontuação terminal (`.`).
   - Cobertura por sinal: `python src/sac_scan.py signals --path <arquivo>` lista os `candidates`; cada candidato recebe tag ou justificativa no handoff.
3. Registrar o domínio via `drawer-apply --spec` em `.sac/domains.md` (ou `SAC_domains.md`) com `intent`, `files:`, `anchor_symbols` e `coverage_claims`.
4. Validar nos gates automáticos:
   - `python src/sac_scan.py validate --strict --root .` (zero órfãos e zero violações de qualidade/verbosidade/alvos inexistentes com exit 0; warnings `untagged_signal_symbol`/`constraint_unresolved_identifier` exigem tag ou justificativa no handoff).
   - `python src/sac_scan.py list-domains --domain <id> --root .` (zero warnings no parser).
   - `python src/sac_scan.py discover --domain <id> --root .` (tags localizadas).
5. Reportar handoff no chat com a síntese das tags e o status dos gates.

## mode=DISPATCH — volume via Haiku

Papéis: **orquestrador** = o agente da sessão decide, roda os scripts e é o único que escreve. **Worker** = modelo barato de contexto limpo (padrão Haiku, `--model` troca) que só propõe.

1. O orquestrador fixa o escopo (`files:`, `anchor_symbols`, intent). Isso não vai para o worker.
2. O orquestrador roda o runner (caminho padrão; worker limpo, sem CLAUDE.md/AGENTS.md/hooks/MCP/ferramentas):

   ```text
   python src/sac_dispatch.py --domain <id> [--slice-size 5] [--model haiku] [--dry-run]
   python src/sac_dispatch.py --path <arquivo> [--path <arquivo>] ...
   ```

   - Lê `signals --json`, fatia os `candidates` por arquivo (no máximo `--slice-size` por fatia; nenhum candidato em duas fatias).
   - Brief por fatia = corpo de `agents/sac-tagger.md` + seções "Normalização fechada" e "Regras de linha" deste `PROMPT.md` + trecho numerado de código por candidato.
   - Chama `claude -p --model haiku --setting-sources "" --strict-mcp-config --tools "" --no-session-persistence` por fatia.
   - `--dry-run` imprime os briefs sem chamar o modelo.
   - Sem CLI `claude` (Cursor, Codex, outro runtime): `--dry-run` → rodar cada brief no worker disponível → salvar as tabelas num arquivo → `--check <tabela.md>` aplica as mesmas checagens do item 3.
3. O runner rejeita: registro fora de `candidates`, candidato ausente ou repetido, linha `ADD` que não parseia como SAC do símbolo, e qualquer aviso de contrato/qualidade do `validate` (trigger, `verify:`, verbosidade, alvo/identificador inexistente, sobrecarga). Fatia rejeitada volta ao worker uma vez com os motivos; o que restar sai como `ISSUES` e exit 1 → o orquestrador decide.
4. Saída: tabela TAG_DELTA unificada (`ADD`/`SKIP`) + linha por fatia com `PASS|ISSUES`, tokens e custo. O runner nunca escreve no código.

Alternativa sem runner: subagente `sac-tagger` em `.claude/agents/`. Herda o contexto da sessão; usar só quando o runner não estiver disponível.
5. Linhas aprovadas formam um único write-set congelado; o orquestrador aplica conforme mode=TAG_DELTA (`SD freeze --table <md>` → `SD apply` → `SD check`, nunca edição manual de tag) e roda `validate --strict` uma vez. Proibido write→avaliar→reverter.
6. Handoff no chat: candidatos tagueados, `SKIP` com motivo, status do validate.

## mode=ASSESS — zero Write

Executar:

1. `list_sac_domains()` uma vez.
2. Para domínio existente único, carregar `get_sac_context(domain_id)`; usar Discover/Verify somente quando necessário.
3. Para domínio novo, inspecionar somente `candidate_scope`. Tags existentes fora do índice podem ser verificadas por CLI `lookup --pre-onboard --path <arquivo>`.
4. Verificar cobertura existente, warnings, anchors e sobreposição.
5. Classificar:
   - `REGISTER_READY`: tags existentes já cobrem o domínio;
   - `TAG_DELTA_REQUIRED`: existe add/replace/remove comprovado;
   - `NO_OP`;
   - `HALT`.
6. Capillarity aplicável → `assess_sac_capillarity({domain_id})` ou CLI `capillarity --domain <id> --json` **uma vez após Discover**; nunca no boot; **nunca** para reverter tags já escritas. Interpretar eixos A/B/C; `quality_status=PASS` ≠ onboard completo se `files_listed > files_tagged`.
7. Gate `files_listed` vs `files_tagged` vs `claims_listed`: mismatch → `TAG_DELTA_REQUIRED`; `REGISTER_READY` proibido até alinhar.
8. Entregar `coverage_strategy: full | representative | phased | none` — humano escolhe em correção/update.
9. Entregar **tabela literal de claims** (executor nunca inventa após aprovação):

```text
context_scenarios: SUMMARY, EXTEND, REGRESSION[, MIGRATION]
coverage_claims:
  <claim_id>|SUMMARY|ARCH|<symbol>|<filepath>
  ...
```

- Claim sem tag física → `TAG_DELTA_REQUIRED` + tabela TAG_DELTA literal integral.
- Metadata-only (tags ok; falta índice/capillarity) → `REGISTER_READY`; write = somente o índice (`SAC_domains.md`; em `split-v1`, também `docs/domains/<id>.md`).
8. Não editar nenhum arquivo.

Saída obrigatória:

```text
SAC ASSESS
- mode: ASSESS
- domain_id: <id>
- intent: <linha>
- result: REGISTER_READY | TAG_DELTA_REQUIRED | NO_OP | HALT
- capillarity_status: UNRATED | INVALID_CONTRACT | INSUFFICIENT | SUFFICIENT | N/A
- capillarity_fitness: TOO_THIN | UNFIT | OVER_SELECT | FIT | N/A
- capillarity_quality: PASS | FAIL | N/A
- existing_coverage: <symbols>
- files_listed: <n>
- files_tagged: <n>
- claims_listed: <n>
- coverage_strategy: full | representative | phased | none
- overlap: none | HALT_<code>
- proposed_context_scenarios: <csv literal ou none>
- proposed_coverage_claims: <tabela literal ou none>
- proposed_write_set: index only (SAC_domains.md [+ docs/domains/<id>.md em split-v1]) | exact TAG_DELTA table | none
- persistent_artifacts: none
- approval_required: APROVAR SAC ONBOARD <id> | APROVAR SAC REGISTER <id> | APROVAR SAC TAG_DELTA <id> | APROVAR SAC DIRECTIVES <ids> | APROVAR SAC FIELDS <ids> | APROVAR SAC META <chaves> | none (escrita por `drawer-apply`: exatamente o `approval_required` do dry-run)
```

**Congelamento:** após aprovação literal, scenarios/claims/operações congelados; divergência na execução → HALT. **Anti-thrashing:** zero Write em ASSESS; proibido write→capillarity→revert.

**PARE.** ASSESS nunca continua para Write no mesmo turno sem o comando literal exigido.

## Correção de domínio existente (update)

Quando `domain_id` já onboardado com drift (`files:` > tags ou claims desalinhados):

1. `mode=ASSESS` obrigatório — não tratar como criação greenfield.
2. Inventário via expand + discover + contagem tags físicas.
3. Propor `coverage_strategy` + TAG_DELTA e/ou ajuste de `files:` — **PAUSE**.
4. Executar **um** ciclo após `APROVAR SAC TAG_DELTA` / `APROVAR SAC REGISTER` literal.

## DoD (binário — colar no chat)

```text
Hot path: list_sac_domains → get_sac_context(missing=[]) → responder/editar. Capillarity proibido.
Onboard: validate --strict exit 0 + O5 files==tagged==claims. Revert=FAIL.
```

## mode=REGISTER — somente índice

Pré-condição: proposta `REGISTER_READY` + `APROVAR SAC REGISTER <domain_id>` literal. Scenarios/claims aprovados congelados; divergência → HALT.

Write autorizado: somente o índice: `.sac/domains.md` (`SAC_domains.md`) ou, em `format: split-v1`, a gaveta `.sac/domains/<domain_id>.md` + a linha do manifesto (`files_count` e intent truncado em 50 coerentes com a gaveta; `validate` bloqueia `DOMAIN_INDEX_*`).

Bloco contém `intent`, `onboarded`, referências de drawer já existentes/confirmadas, `anchor_symbols`, `files`, `on_edit`, `known_gaps` e — se aprovados na proposta ASSESS — `context_scenarios` + `coverage_claims` literais. Metadata-only: diff persistente = **somente** `.sac/domains.md`. Não escrever `tag_count`: Discover deriva essa métrica.

Proibido:

- criar, alterar, mover ou remover tags;
- editar drawer;
- criar relatório/auditoria/handoff em arquivo;
- versionar arquivos derivados (`repo_map.md`, `ui_map.json`);
- fechar com warning, orphan ou anchor ausente.

DoD literal:

1. Diff persistente = somente o índice (`.sac/domains.md`; em `split-v1`, + `.sac/domains/<id>.md`).
2. Catalog encontra o ID/intent sem `files`/`tag_count`.
3. Expand retorna somente os `files` aprovados.
4. Context retorna `missing_anchors=[]` e `warnings=[]`.
5. Discover fica scoped; sua contagem não é copiada ao manifesto.
6. Validate `--strict` não retorna orphan/`UNMAPPED_ANCHOR_SYMBOL` nem violações de qualidade no recorte.
7. Handoff apenas no chat.

## mode=TAG_DELTA — atualização completa de linhas

Pré-condição: proposta literal + `APROVAR SAC TAG_DELTA <domain_id>`. Tabela/operações congeladas após aprovação; divergência → HALT.

Tabela obrigatória:

| Operação | Arquivo | Assinatura real | Linha atual literal | Linha nova literal | Justificativa |
|---|---|---|---|---|---|
| `ADD` | path | assinatura | `none` | linha completa | evidência |
| `REPLACE` | path | assinatura | linha completa | linha completa | mudança comprovada |
| `REMOVE` | path | assinatura | linha completa | `none` | remoção aprovada |

Sem tabela integralmente aprovada → HALT. O executor não completa campos, escolhe operação nem reformula linha.

### Normalização fechada

```text
// SAC:ARCH: RULE|CONSTRAINT - <Symbol>: <constraint com MUST|NEVER|ONLY>
// SAC:REGR: WARNING|CRITICAL - <Symbol>: <obrigação>; MUST verify: <symbol_or_basename>[, ...]
// SAC:DEPRECATED: WARNING|CRITICAL - <Symbol>: <constraint>; replacement: <symbol|none>
```

Regras de linha:

- Somente `ARCH`, `REGR`, `DEPRECATED` e triggers acima.
- Símbolo = nome exato da assinatura seguinte.
- Bloco contíguo imediatamente acima da assinatura: `ARCH → REGR → DEPRECATED`.
- `REGR verify:` = lista separada por vírgula de tokens sem espaço que casem `[A-Za-z_][A-Za-z0-9_.$-]*`; frase narrativa ou pontuação terminal (`.`) é proibida.
- Constraints = concisas (<= 25 palavras), imperativas (`MUST`, `NEVER`, `ONLY`), técnicas e livres de prosa explicativa ou termos metafóricos.
- `REPLACE` preserva todas as obrigações existentes, salvo remoção semântica literal aprovada.
- `REMOVE` remove somente a linha atual aprovada.
- Nenhuma tag “útil”, densidade adicional ou linha fora da tabela.

Aplicação:

- `ADD`: inserir literalmente.
- `REPLACE`: substituir a linha atual literal pela nova literal.
- `REMOVE`: remover a linha atual literal.

Gate antes do índice de domínios:

1. `ADD/REPLACE`: lookup `found=true`, texto equivalente e zero warnings.
2. `REPLACE/REMOVE`: linha antiga ausente.
3. Bloco remanescente canônico e espacialmente válido.
4. Validate sem orphan/`UNMAPPED_ANCHOR_SYMBOL` causado pelo delta.
5. Contagem executada por operação = contagem aprovada.

Somente após `tag_delta_gate: PASS`, atualizar `.sac/domains.md` se necessário. Drawer e relatório continuam proibidos sem autorização literal separada.

DoD literal:

1. Diff de fonte contém exatamente ADD/REPLACE/REMOVE aprovados.
2. Nenhuma linha adicional foi criada, reformulada ou movida.
3. Cada operação possui evidência.
4. Context/Discover não retornam warnings canônicos.
5. `.sac/domains.md` só muda quando anchors/files/intent/gaps exigirem.
6. Nenhum relatório, auditoria, drawer ou arquivo auxiliar foi criado.
7. Handoff somente no chat.

## Handoff único

```text
SAC COMPLETE | NO_OP | HALT
- mode: ASSESS | REGISTER | TAG_DELTA
- domain_id: <id>
- approved_command: <literal | none>
- operations: add=<n> replace=<n> remove=<n>
- persistent_diff: <paths>
- domain_gate: PASS | N/A | HALT
- tag_delta_gate: PASS | N/A | HALT
- warnings: none | <codes>
- validation: <evidência compacta>
- persistent_report: none
```

## Referências locais

- Engine e docs: `src/`, `docs/`.
- MCP Node: `mcp/server.mjs`.
- Skill `sac-onboard`: `skills/sac-onboard/SKILL.md`.
