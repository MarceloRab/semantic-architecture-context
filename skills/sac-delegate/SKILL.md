---
name: sac-delegate
description: "Arquiteto/pedreiro para escrita SAC: o orquestrador (Opus/Sonnet) decide e certifica; o pedreiro Haiku só aplica linhas SAC de uma tabela congelada. Invocação manual apenas, ao modificar escopo SAC; não usar para ler domínios, corrigir bugs ou escalar."
disable-model-invocation: true
---

# SAC Delegate

Playbook manual de custo para escrita SAC. Compõe `sac-onboard` (`DISPATCH`, `TAG_DELTA`, `ONBOARD`) sem substituí-lo: gramática, gates e DoD de tags vivem lá. Invocar esta skill é o pedido explícito de despacho (Subagent Gate). Nada aqui entra no fluxo padrão nem no `sac_scan.py`.

`SD` = `python <skill>/sac_delegate.py` (por exemplo `skills/sac-delegate/sac_delegate.py` ou `.claude/skills/sac-delegate/sac_delegate.py`).

## Gatilho

- Usar: criar ou alterar tags SAC em volume, a pedido do operador.
- Não usar: leitura de domínios para bugfix ou escala (`sac-execution-overlay`), `ASSESS` read-only.

## Papéis

| Etapa | Arquiteto (Opus/Sonnet) | Propositor (Haiku, runner) | Pedreiro (Haiku, `sac-mason`) |
|---|---|---|---|
| Escopo, `signals --json`, candidatos | sim | não | não |
| Proposta de linha por candidato | revisa | `sac_dispatch.py` | não |
| Tabela TAG_DELTA aprovada e congelada | sim | não | não |
| Aplicar a tabela no fonte | `SD apply` (direto, sem despacho) ou confere | não | sim, `Edit` guardado pelo hook |
| Spec da gaveta / tabela `directives:` | escreve e aprova | não | não |
| Gaveta + linha do manifesto | não: `sac_scan.py drawer-apply` (CLI) | não | não |
| `lint-tag` (no `freeze`), `brief`, `check`, `gate` | roda (CLI) | não | não |

O pedreiro tem `tools: Read, Edit`, não lê CLAUDE.md nem skills (`omitClaudeMd`) e só vê o `brief`: lê a janela de 3 linhas de cada item (`Read` offset/limit) e copia `old_string`/`new_string`.

## Ligar e desligar

- `SD on`: instala `.claude/agents/sac-mason.md`, cria `.claude/sac-delegate.settings.json` (sem sobrescrever o seu) e põe os dois em `.git/info/exclude` (fora de commit). Imprime o comando de lançamento.
- Lançar a sessão com `claude --settings .claude/sac-delegate.settings.json`. Esse arquivo fixa `model: opus`, `CLAUDE_CODE_SUBAGENT_MODEL=haiku`, `FORCE=1`, `FORK_SUBAGENT=0` e `deny Agent(fork)`; vale só para essa sessão. Chaves próprias (como `PORT`) o operador acrescenta no arquivo.
- `SD status`: `ready: yes` exige agente instalado e `FORCE`+`haiku` ativos no ambiente. Exit 0 só se pronto.
- `SD off`: remove o agente (só se gerido por `sac_delegate.py`), limpa o estado congelado e tira o agente do `.git/info/exclude`. O arquivo de launch fica inerte e continua excluído enquanto existir.

## Fluxo

1. Preflight: `SD status`. Se `ready: no` → HALT com a instrução do `status`; não improvisar.
2. Escopo: `sac_scan.py signals --path <arquivo> ... --json` (ou `--domain <id>`). Sem recorte objetivo → `HALT_MISSING_SCOPE`. Domínio existente: `sac_scan.py context --domain <id> --root .` uma vez; com `directives_status: adopted`, `directives[]` + `rules[]` são a fonte semântica das tags (erro `domain_directives_invalid` → HALT).
3. Padrão: fluxo completo (freeze → brief → pedreiro). Com até 5 candidatos o operador pode pedir `aplicar direto`: depois do `freeze` (passo 5), o arquiteto roda `SD apply` em vez do brief/pedreiro (sem `SD on`/`status`). Ele grava baseline+tabela byte a byte (EOL incluído), não faz nada no arquivo já aplicado, recusa tudo com `apply_base_drift` se um arquivo da tabela mudou desde o `freeze` e termina no `SD check`; `gate` continua obrigatório. Nunca editar tag à mão (`Edit`, `sed`, `awk`). Propostas em volume: `python src/sac_dispatch.py --path <arquivo> ... --model haiku`.
4. Revisar a tabela: cada `ADD` contra o código real e contra `directives[]`/`rules[]` do passo 2. Linha que contradiz uma diretiva ou regra, ou que afirma regra sem fonte nelas nem no código, é rejeitada (o propositor Haiku só vê gramática e trechos). Linha rejeitada → re-despachar a fatia no máximo 1 vez (ou, se o operador autorizar, o arquiteto corrige a linha). Remover linhas `SKIP`. Pré-checagem opcional: `sac_scan.py lint-tag --table <arquivo> --root .` (mesmas regras do `validate`; nunca script próprio).
5. Gate de aprovação: apresentar a tabela inteira no chat (domínio novo: junto com a spec da gaveta) e parar até o operador responder `APROVAR SAC TAG_DELTA <domain_id>` (domínio existente) ou `APROVAR SAC ONBOARD <domain_id>` (domínio novo); sem a aprovação literal, nada é congelado. Gravar a tabela aprovada em arquivo fora do repo (temp) e congelar: `SD freeze --table <arquivo>` (com claim nova ou arquivo novo no domínio: `--spec <gaveta aprovada>`, que o `lint-tag` usa no lugar da gaveta atual). O comando roda o `lint-tag` (recusa com `lint_failed` e a lista de linhas FAIL), valida que cada linha resolve em exatamente uma linha do fonte e grava o baseline byte a byte.
6. `SD brief` → JSON com um item por linha (arquivo, linha, janela de leitura, `old_string`/`new_string` exatos, EOL). Despachar `sac-mason` (Agent tool, `subagent_type: sac-mason`, `model: haiku`) com esse JSON, até 15 itens por despacho. Despachos independentes podem ir em paralelo se tocarem arquivos diferentes.
7. Certificar: `SD check`. `PASS` exige cada arquivo da tabela igual, byte a byte (EOL incluído), ao baseline com a tabela aplicada e nenhum outro arquivo mudado. `eol_mismatch` = linha escrita com EOL diferente do arquivo. `FAIL` → um único despacho de correção ao pedreiro com a lista de problemas; segunda falha → parar (Anti-Loop) e reportar.
8. Gaveta e manifesto (domínio novo, `REGISTER`, `directives:` ou campos escalares em lote, ajustes do preâmbulo do índice): o arquiteto escreve a spec da gaveta inteira (`sac-onboard`, ONBOARD passo 3), a tabela `| domain_id | D001, D006 |`, a tabela `| domain_id | field | value |` ou os pares `key=value`, e roda `sac_scan.py drawer-apply --spec <md>` (ou `--directives-table <md>`, `--field-table <md>`, `--meta key=value`) `--root .`: sai o diff com `approval_required`; com essa frase literal do operador, repetir com `--write`. Nunca Read + Edit de gaveta ou manifesto.
9. Gate único (exit 0): `sac_scan.py gate --domain <id> --root .` (validate + discover + context + capillarity quando houver claims).
10. Handoff único no chat. Sugerir `SD off`. Nenhum relatório em arquivo.

## Proibido

- Pedreiro escrever fora da tabela congelada, ou escrever índice/domínio; o hook `guard` bloqueia e o `check` certifica independente do hook.
- Reformular linha aprovada; reverter tag por resultado de capillarity.
- Ler ou editar `.sac/domains.md` (`SAC_domains.md`) ou `.sac/domains/*` à mão (escrita só por `drawer-apply`); script próprio de lint; scan global; relatório em arquivo.
- Gravar `model` ou chaves alheias ao SAC no `settings`; usar `Write` do pedreiro.

## Limites da v0

- Hooks de frontmatter de projeto são ignorados sem erro se o trust do workspace não foi aceito; por isso o `check` é obrigatório.
- O modelo do pedreiro é garantido pelo `FORCE` do launch; sem ele o `status` acusa `INACTIVE`.
- `ADD` insere logo acima da assinatura, depois de eventuais linhas SAC já existentes; a ordem `ARCH → REGR → DEPRECATED` é verificada pelo `validate`.

## DoD

| # | Critério | Evidência |
|---|---|---|
| D1 | Preflight `ready: yes` (só no caminho do pedreiro; `SD apply` dispensa) | saída de `SD status` |
| D1b | `APROVAR SAC TAG_DELTA <domain_id>` ou `APROVAR SAC ONBOARD <domain_id>` antes do `freeze` | mensagem do operador no chat |
| D2 | Fonte == baseline + tabela byte a byte, nada fora dela | `SD check` PASS |
| D3 | Gaveta/manifesto só por `drawer-apply` | saída do `drawer-apply --write` |
| D4 | `gate --domain <id>` PASS (validate strict, discover/context sem warnings, capillarity PASS se houver claims) | saída do comando |
| D5 | Pedreiro sem `Write` e sem CLAUDE.md | frontmatter de `agents/sac-mason.md` |
