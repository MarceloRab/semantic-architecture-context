# sac-delegate — passo a passo

Uso manual: o orquestrador (Opus/Sonnet) decide e certifica; o pedreiro Haiku (`sac-mason`) só aplica linhas SAC de uma tabela congelada. Nada roda sem você ligar. Regras completas: `SKILL.md`.

## Onde digitar cada coisa

Dois lugares diferentes. Digitar `on` ou `off` sozinho no chat não faz nada: são argumentos de um script Python.

- **TERMINAL** = shell comum, fora do Claude Code, com a pasta atual na **raiz do repositório alvo**.
- **CHAT** = a caixa de mensagem do Claude Code. O prefixo `!` roda um comando do terminal sem sair da sessão; `/nome` chama uma skill.

| # | Comando | Onde | Quando |
|---|---|---|---|
| 1 | `python install.py --target <repo>` (do repositório SAC) | TERMINAL | uma vez, para instalar `.sac/`, hooks e skills |
| 2 | `python <skills_dir>/sac-delegate/sac_delegate.py on` | TERMINAL, raiz do repo | ligar, **antes** de abrir o Claude |
| 3 | `claude --settings .claude/sac-delegate.settings.json` | TERMINAL, raiz do repo | abrir a sessão ligada |
| 4 | `! python <skills_dir>/sac-delegate/sac_delegate.py status` | CHAT | conferir `ready: yes` |
| 5 | `/sac-delegate <escopo>` | CHAT | iniciar o trabalho |
| 6 | `! python <skills_dir>/sac-delegate/sac_delegate.py check` | CHAT | opcional: conferir o diff (o modelo já roda) |
| 7 | `! python <skills_dir>/sac-delegate/sac_delegate.py off` | CHAT ou TERMINAL | desligar, ao terminar |
| 8 | `claude` (sem `--settings`) | TERMINAL | voltar ao uso normal |

## Passo a passo

### Uma vez
1. Instale ou clone o SAC no repositório alvo (`install.py --target <repo>`) e disponibilize esta pasta `sac-delegate/` em `.claude/skills/sac-delegate/` (ou `skills/sac-delegate/` no próprio repo SAC).
2. O projeto precisa ser repositório git e ter o scanner disponível em `src/sac_scan.py` (ou `sac-context/src/sac_scan.py`).

### Ligar (a cada trabalho)
3. **TERMINAL, na raiz do filho:** comando 2. Ele instala `.claude/agents/sac-mason.md` e cria `.claude/sac-delegate.settings.json`. Se esse arquivo já existe, não é sobrescrito; chaves suas (como `PORT`) ficam nele.
4. **TERMINAL, mesma pasta:** comando 3. Se já havia uma sessão do Claude aberta, feche antes. O `--settings` vale só para essa sessão: `model: opus`, subagentes forçados para Haiku, fork desligado.
5. **CHAT:** comando 4. Deve aparecer `ready: yes`. Se aparecer `INACTIVE`, a sessão foi aberta sem `--settings`: feche e repita o passo 4.

### Usar
6. **CHAT:** `/sac-delegate <escopo>` (arquivos, ou `domain_id`). O padrão é o fluxo com pedreiro; com até 5 candidatos você pode acrescentar `aplicar direto` (o modelo roda `apply` no lugar de `brief` + pedreiro; `check` continua obrigatório).
7. O modelo faz o resto sozinho, sem você digitar comandos:
   - lista os candidatos (`signals`) e pede propostas ao Haiku (`sac_dispatch.py`);
   - revisa, monta a tabela TAG_DELTA e congela (`freeze`, que roda o `lint-tag` antes);
   - gera o `brief` e despacha o `sac-mason` (até 15 itens por vez; ele lê só 3 linhas por item);
   - certifica com `check` (byte a byte, EOL incluído), aplica gaveta/manifesto com `drawer-apply` e roda `gate --domain <id>`.
8. Confira no handoff do chat: `check: PASS` e `gate: PASS`.

### Desligar
9. **CHAT ou TERMINAL:** comando 7. Remove o agente e limpa o estado congelado. O arquivo de launch fica e não tem efeito sem `--settings`.
10. **TERMINAL:** feche a sessão e reabra com `claude` sem `--settings`. O env do `--settings` só some quando a sessão fecha.

## Formato da tabela congelada

Montada pelo modelo, não por você. Serve para entender o que o pedreiro pode fazer.

```
| Operação | Arquivo | Assinatura real | Linha atual literal | Linha nova literal | Justificativa |
|---|---|---|---|---|---|
| `ADD` | lib/a.dart | void save() { | `none` | `// SAC:ARCH: RULE - save: MUST persist atomically` | evidência |
| `REPLACE` | lib/a.dart | void load() {} | `// SAC:ARCH: ...` | `// SAC:ARCH: ...` | mudança comprovada |
| `REMOVE` | lib/a.dart | void drop() {} | `// SAC:ARCH: ...` | `none` | decisão humana |
```

- Só linhas que contêm `SAC:`; cada linha resolve em exatamente uma linha do fonte, senão o `freeze` recusa.
- `ADD` insere logo acima da assinatura. Linhas `SKIP` são ignoradas.

## Se algo falhar

| Sintoma | Causa provável | Ação |
|---|---|---|
| `ready: no` / `INACTIVE` | sessão aberta sem `--settings` | feche; TERMINAL: comando 3 |
| `ready: no` e `agent: absent` | faltou o `on` | TERMINAL: comando 2, depois comando 3 |
| `guard BLOCKED: no frozen table` | falta o `freeze` | o modelo roda `freeze --table <arquivo>`; ou peça a ele |
| `guard BLOCKED: edit does not match any frozen row` | pedreiro desviou da tabela | um despacho de correção; segunda falha → parar e reportar |
| Pedreiro não consegue escrever nada | formato do input do hook inesperado (o guard falha fechado) | reporte a mensagem exata |
| `check: FAIL` | diff diferente de baseline + tabela, ou outro arquivo mudou | leia as linhas `expected`/`current`; corrija via pedreiro, não à mão |
| `.claude/agents/sac-mason.md ... not managed` | já existia um agente com esse nome | renomeie o seu; o `on` não sobrescreve |

## Limites da v0

- O pedreiro só escreve tags; gaveta e manifesto são escritos pelo `drawer-apply` (CLI) a partir da spec aprovada.
- Hooks de frontmatter são ignorados sem erro se o workspace não foi confiado; por isso o `check` é obrigatório.
- Não foi observado em sessão real: o formato exato do JSON do hook, o `env` do `--settings` chegando ao Bash e o modelo efetivo do pedreiro. Reporte o que `status` e o primeiro `guard` mostrarem.
