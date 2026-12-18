# Project Directives

Fonte semântica das diretrizes duráveis do projeto (modelo v5.1 do SAC). Contrato:

- Três níveis por contagem: regra de 1 domínio → item `rules:` da gaveta; regra de 2 ou mais domínios → linha `shared` desta tabela, citada em `- directives:` de cada gaveta afetada; regra do app inteiro → linha `global`. `python src/sac_scan.py directives-lint --root .` verifica a classificação.
- Uma escrita nesta tabela só conta com `python src/sac_scan.py directives-lint --base HEAD --root .` com `RESULT PASS`.
- Rule, Forbidden, Scope e Why completo mudam só por supersessão (linha nova com `Supersedes` e a antiga `superseded`), a pedido do operador; nunca por edição no lugar.
- Gaveta (`.sac/domains/<domain_id>.md` ou `sac-context/docs/domains/<domain_id>.md`) muda só pelo `sac-onboard`, com a aprovação literal do operador.
- `GAP:operator` em Why, Forbidden ou Validation marca uma lacuna que só o operador fecha.

| ID | Status | Scope | Date | Applies_to | Rule | Forbidden | Validation | Source | Why | Supersedes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

Exemplo (fora da tabela): uma linha da tabela e um item de `rules:` de gaveta que passam no `directives-lint`.

```text
| D001 | active | global | 2026-11-29 | - | Toda escrita remota passa pelo backend | Escrita direta do cliente no banco remoto | proof: `python tools/check_backend_writes.py` ; manual: revisar o diff de regras | docs/arquitetura.md §Escritas | Evidence: incidente de escrita direta registrado em docs/arquitetura.md | - |
  - PAY-IDEMPOTENT | active | 2026-11-29 | Webhook de pagamento é idempotente por event.id | Processar o mesmo event.id duas vezes | manual: reenviar o mesmo evento e conferir um só registro | docs/pagamentos.md §Webhook | Evidence: reentrega do provedor documentada em docs/pagamentos.md | -
```
