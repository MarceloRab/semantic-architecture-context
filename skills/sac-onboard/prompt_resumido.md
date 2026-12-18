Antes de qualquer ação, resolva o harness sem heurística: leia integralmente o [`PROMPT.md`](./PROMPT.md) irmão deste arquivo (mesmo workspace do `SAC_ROOT` aberto), e depois o [`SKILL.md`](./SKILL.md) irmão.

## Gatilho natural (1 linha do usuário → contrato)

Interpretar a mensagem do usuário:

| Frase (exemplos) | Derivar automaticamente |
|---|---|
| `Criar/montar domínio para <recurso/função>` ou `Novo domain <id>` | `mode=ONBOARD`: proposta única (tabela de tags + spec da gaveta) → `APROVAR SAC ONBOARD <id>` → execução de ponta a ponta (tagging canônico + `drawer-apply` + `gate`) |
| `Taguear em volume <escopo>` / muitos arquivos | `mode=DISPATCH`: orquestrador roda `sac_dispatch.py` (worker padrão Haiku) |
| `Atualizar domain <id>` / `Atualizar domains <id>` | `mode=ONBOARD` para os IDs indicados |
| `Avaliar domain <id>` / `mode=ASSESS` | `mode=ASSESS` (read-only sob demanda) |
| Só `Ler …/prompt_resumido.md` (sem recurso/domain_id) | **PAUSE** — perguntar: **«Qual o recurso/função ou nome do domínio a ser criado/atualizado?»** |

Nenhum gate humano manual é exigido para criação solicitada diretamente pelo usuário: a integridade e estabilidade são asseguradas automaticamente por `validate --strict` (regex + regras determinísticas de qualidade).

## Modos (resumo)

- **`ONBOARD`**: Modo padrão quando o usuário solicita criação ou montagem de domínio. Nada é escrito antes de `APROVAR SAC ONBOARD <id>` sobre a proposta única. Executa mapeamento do escopo, inserção física das tags canônicas de alta densidade (sem prosa, alvos de verify sem pontuação, cobertura pelos `candidates` do `signals`), registro no índice de domínios (`.sac/domains.md` ou `SAC_domains.md`) e verificação nos gates (`validate --strict` + `discover` + `context` [e `capillarity` se declarar coverage_claims]).
- **`ASSESS`**: Modo read-only para quando o usuário pedir explicitamente análise prévia sem modificações.
- **`TAG_DELTA`**: Modo para ajustes cirúrgicos pontuais em tags pré-existentes.
- **`DISPATCH`**: Volume. Worker limpo (padrão Haiku) propõe tabela TAG_DELTA por fatia via `sac_dispatch.py`; o orquestrador aplica e roda `validate --strict` uma vez.

DoD cristalino: tags canônicas inseridas + índice atualizado + `validate --strict` exit 0 (+ `capillarity` exit 0 se houver coverage_claims) + `context` com zero erro de contrato. Sem turno 2 de auditoria redundante.
Proibido abrir todos os `files:`. Nunca criar relatório/auditoria/handoff em arquivo; handoff somente no chat.
