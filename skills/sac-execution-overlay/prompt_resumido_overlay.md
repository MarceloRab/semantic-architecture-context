Antes de editar <arquivo>, ative sac-execution-overlay. Contrato COR-GATE (tags = SSOT; MCP = cérebro de busca):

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
12. Reportar `sac_scope`, `context_domains_loaded` (0|1|2), `search_scope`, `files_scanned` separado de arquivos abertos+motivo, `deprecated_risk`, `domain_index_status`.
13. Não invente tags. Se MCP+CLI falharem neste path tagueado → NO-GO.
14. Pós-edição: executar L4 Gate (diff-check + validate).
