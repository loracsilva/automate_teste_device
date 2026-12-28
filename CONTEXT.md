# Contexto do projeto (Artemis QA)

Arquivo de memória para retomar o trabalho em outro ambiente/sessão sem perder contexto.

## O que é

Clone customizado do "Artemis" (framework de automação de testes mobile/web do Google),
com front-end próprio (`apps/showcase_ui`) e backend próprio (`apps/admin_console`).

- `apps/showcase_ui`: Angular 22 standalone components, componentes/`@if`/`@for`, signals.
- `apps/admin_console`: FastAPI, routers modulares registrados em `server.py`.
- `artemis/`: motor de automação (drivers Android/iOS/Web, agentes, memória, ferramentas).
- `third_party/mobile_use/`: runner de agente vendorizado.

Idioma de trabalho com o usuário: **PT-BR**. UI também deve estar em PT-BR (tradução em andamento,
ver seção "Pendências" abaixo).

## Repositório / branch

- Upstream original: `https://github.com/google/artemis.git` (remote `origin`).
- Fork de trabalho do usuário: `https://github.com/loracsilva/automate_teste_device`
  (remote local `loracsilva`), repo privado, branch `main` só tinha um README inicial
  (histórico não relacionado ao do `origin` — foi feito merge `--allow-unrelated-histories`).
- Branch desta leva de trabalho: `feature/app-site-target-and-ux-polish`.
- PR aberto: `https://github.com/loracsilva/automate_teste_device/pull/1` (para `main`).
- Push feito via HTTPS com PAT embutido na URL (sem `gh` CLI disponível no ambiente,
  sem SSH key cadastrada para GitHub, keychain sem credencial e sem TTY para prompt).

## Ciclo de verificação (sempre fazer antes de reportar algo como "pronto")

```bash
# Frontend
cd apps/showcase_ui
source ~/.nvm/nvm.sh && nvm use v22.23.4   # Node 18 default é velho demais p/ Angular CLI
npm run build

# Daemon (macOS)
cd ..   # raiz do repo
chflags -R nohidden .venv/lib/python3.12/site-packages   # bug UF_HIDDEN do macOS/iCloud
~/.local/bin/uv run artemis restart
```

Depois, validar via `curl`/logs (backend) ou screenshot headless com Playwright Python
(`.venv/bin/python3 -I /tmp/.../script.py`, já que não há MCP Playwright neste ambiente).

### Checks de CI (replicar localmente antes de push)

```bash
~/.local/bin/uv run ruff format --check .      # ou sem --check para corrigir
~/.local/bin/uv run ruff check .
~/.local/bin/uv run python scripts/quality_ratchet.py   # ratchet de except genérico / type:ignore
~/.local/bin/uv run pyright --project pyright-core.json
cd apps/showcase_ui && npm test -- --watch=false --browsers=ChromeHeadless
npm run build
```

`.quality-baseline.json` trava a contagem de `except Exception`/`except:` genéricos e de
`# type: ignore`. Se adicionar handlers novos (mas logados, não silenciosos), é ok subir o
número no baseline — só NÃO pode haver handler silencioso novo (corpo só com `pass`; ver
`scripts/quality_ratchet.py`).

## Trabalho feito nesta leva (branch `feature/app-site-target-and-ux-polish`)

1. **Alvo App x Site inline**: toggle discreto (ícones pequenos `phone_android`/`public`)
   dentro do rodapé do composer de Tarefa (ao lado de Flash/Pro) e dentro do card
   "Pendências no sistema e ambiente" no Início — não é mais aba separada (uma versão
   anterior criou uma aba "Jornadas" e foi revertida a pedido do usuário).
   - Campo de pacote Android / URL do site expande inline com animação CSS
     (`width/opacity` + classe `.expanded`), nunca `@if`/`@else` condicional.
   - Prompt customizado "Executar como App ou Site?" quando nenhum pacote/URL foi definido
     (não usa `confirm()` nativo).
   - Default configurável em Configurações (`/configuracao`, `home.component.ts`), persistido
     em `localStorage` (`artemis_default_target_platform/_package/_url`), lido por
     `workspace.component.ts` e `landing.component.ts` no `ngOnInit`.
2. **Driver Web (Playwright)**: `artemis/drivers/web/playwright_driver.py`.
   - `connect()` navega automaticamente quando `device_id` é uma URL.
   - `_SNAPSHOT_JS` emite `bounds` no formato Android (`"[l,t][r,b]"`) para compatibilizar
     com `artemis/utils/visualization.py::parse_bounds` (regex estrito, só aceita string).
3. **Execução sequencial**: `ARTEMIS_CONCURRENCY_MODE=global` setado via
   `os.environ.setdefault(...)` em `apps/admin_console/server.py`, reaproveitando
   `DeviceExecutionLock`/`resolve_env_concurrency()` já existente em
   `artemis/runtime/device_lock.py`. Testado ao vivo: duas tasks em devices diferentes
   rodam uma de cada vez, não concorrente.
4. **Botão "matar tudo"**: `.btn-kill-all` em `chat-interface.component.html`, chama
   `stopTasks(true)` (já existia, só faltava botão), que usa `POST /api/stop?all=true` →
   `TaskQueueService._stop_all_tasks()`.
5. **Tradução PT-BR**: painel de Fila de Tarefas/Notas, inspeção detalhada de passos em
   `agent-stream.component.html` (labels, badges de status, recording states, retries de LLM).
6. **CI**: corrigido `ruff format`, baseline do `quality_ratchet.py`, e um teste Karma
   (`agent.service.spec.ts`) que quebrou porque `runTask()` passou a chamar
   `openVideoPlayer()` automaticamente e o teste usa um objeto fake
   (`Object.create(AgentService.prototype)`, sem construtor rodado) — resolvido com
   `spyOn(service, 'openVideoPlayer')`.

## Pendências / próximos passos

- **Não traduzido ainda**: `getActionTitle`/`getActionInputLabel`/`getToolTitle`/
  `getToolInputLabel` (prováveis em `action-formatter.util.ts`/`tool-formatter.util.ts`) —
  geram labels dinâmicos tipo "Tap"/"Type text"/"Swipe" em inglês. Escopo maior, deixado de fora
  de propósito.
- Confirmar merge do PR #1 depois que os checks de CI passarem (estavam rodando na última
  verificação). O usuário atribuiu o GitHub Copilot ao PR também — cuidado com push
  simultâneo/conflito se o Copilot também commitar na mesma branch.

## Convenções do código

- Backend: todo arquivo em `apps/admin_console` tem import duplo
  `try: from admin_console.X import ... except ImportError: from apps.admin_console.X import ...`.
- Repositórios SQLite: `apps/admin_console/database/repositories/*_repository.py`,
  `db_session()` como context manager, `_ensure_table()` idempotente por chamada.
- Padrão de campo expansível inline (CSS puro): elemento sempre no DOM, `width:0; opacity:0;
  overflow:hidden; transition: width .28s cubic-bezier(.4,0,.2,1), opacity .2s, margin .28s;`
  mais classe `.expanded` via `[class.expanded]`.
- `localStorage` como mecanismo de "configuração padrão" entre páginas (mesmo padrão já usado
  para `artemis_selected_profile` do toggle Flash/Pro).
- Nunca commitar/pushar sem pedido explícito do usuário. Nunca usar `--force`/`--no-verify`
  sem pedido explícito.
