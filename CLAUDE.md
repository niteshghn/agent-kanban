# agent-kanban — Claude guidance

Read these companion docs before starting work:

- `docs/HANDOFF.md` — current session state, what's locked in, where the brainstorm/spec/plan flow stopped.
- `docs/superpowers/specs/2026-05-08-agent-kanban-design.md` — full design spec (all phases).
- `docs/superpowers/plans/2026-05-09-p1a-agent-kanban-backend.md` — P1a backend implementation plan.

## What this is

Local, single-user FastAPI + SQLite tool that orchestrates Claude Code / Codex / OpenCode CLIs through a Kanban pipeline (code → review → test → PR). Python backend only; React UI and Tauri packaging are later phases.

**Current scope is P1 only.** Don't pull P2 (ingestion), P3 (PR-review agent), or P4 (packaging) into changes unless explicitly asked.

## Commits

- **Never add `Co-Authored-By: Claude` or any AI attribution trailer.** Author is `Nitesh Verma <nitesh@mightybot.ai>` only. The `git log` is uniform — keep it that way.
- Conventional-commit style with scope: `feat(api): ...`, `test(e2e): ...`, `feat(scheduler): ...`. Match the existing `git log` voice.
- Per-commit discipline: every commit must be green. Run `ruff format src tests && ruff check src tests --fix && pytest -q` before committing. Don't commit in red.
- Create new commits rather than amending unless explicitly asked.

## Dev loop

Use the Makefile targets — they pin the venv interpreter:

- `make test` → `.venv/bin/pytest -q`
- `make lint` → `.venv/bin/ruff check src tests`
- `make format` → `.venv/bin/ruff format src tests`
- `make dev` → format + lint + test (use this before declaring work done)
- `make run` → uvicorn dev server on `127.0.0.1:8765`

Python 3.12+, ruff (line-length 100, target py312), pytest with `asyncio_mode = "auto"`.

## Code conventions

- Source under `src/agent_kanban/`, tests split into `tests/unit/` and `tests/integration/`.
- Async FastAPI endpoints with sync SQLAlchemy sessions inline (see plan §architecture).
- Stage runs are append-only — `stage_runs` rows are never overwritten.
- IDs are ULIDs via `agent_kanban.ulid`.
- Agent CLIs are abstracted behind the `AgentAdapter` Protocol; tests use `tests/fakes/fake_adapter.py` rather than spawning real CLIs.

## Workflow expectations

- Use the `superpowers:*` skills the project is already organized around (brainstorming → writing-plans → executing-plans / subagent-driven-development → verification-before-completion). Specs live in `docs/superpowers/specs/`, plans in `docs/superpowers/plans/`.
- Verify before claiming done: run `make dev` and report the actual output, not "should pass".
- Don't invent features beyond the spec. If something feels missing, ask before adding.
