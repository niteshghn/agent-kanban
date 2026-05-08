# agent-kanban — Design Spec

- **Author:** Nitesh Verma
- **Date:** 2026-05-08
- **Status:** Draft, ready for user review
- **Repo:** [niteshghn/agent-kanban](https://github.com/niteshghn/agent-kanban)

---

## 1. Goals

A local, single-user system that:

1. Tracks software-engineering tasks across a Kanban board with stages tied to a real agent pipeline: **Todo → In Progress → Code Review → Testing → Ready to Ship → Completed**.
2. **Orchestrates** Claude Code, Codex, and OpenCode CLIs to perform the work — not just observes them.
3. Keeps a human in the loop on every consequential decision (review failures, test failures, draft-to-Todo promotion, draft PR comments) — agents propose, the user disposes.
4. Pulls candidate work from the user's existing surfaces (Granola, Slack, Google Drive) into a **draft Inbox**.
5. Provides a standalone PR-review agent trained on the user's own past review comments, separate from the task lifecycle.
6. Is **standalone** — its own repo, its own data, no coupling to the user's day-job codebases beyond pointing the agents at them.

### Non-goals (for now)

- Multi-user / team collaboration
- Cloud-hosted version
- Custom model fine-tuning
- Replacing the existing CLI agents — this is an orchestrator, not a new agent

## 2. Phasing

Implementation is split into four phases. The full architecture below is designed coherently across all four (so we don't paint ourselves into a corner), but the **first implementation plan only covers P1**. Each later phase gets its own brainstorm → spec → plan cycle when reached.

| Phase | Scope | Why |
|---|---|---|
| **P1 — Core** | Kanban + agent orchestration + worktrees + target-repo registration + hourly GitHub poll for ship signal | The spine. Nothing else works without this. |
| **P2 — Ingestion** | Granola / Google Drive / Slack scrapers → draft Inbox lane | Independent module. Touches new tables only. |
| **P3 — PR review agent** | Standalone tab; one-time scrape of past reviews → RAG → draft inline comments | Genuinely separate feature with its own training-data step. |
| **P4 — Packaging** | Tauri-wrap as a macOS `.app` + `launchd` auto-start on login | Pure packaging; meaningless until P1 works. |

## 3. Architecture

```
                ┌──────────────────────────────────┐
                │    Frontend (React / Vite)       │
                │  Inbox │ Kanban │ Review │ Cfg   │
                └──────────────┬───────────────────┘
                               │  REST + SSE (live logs)
                ┌──────────────▼───────────────────┐
                │  Backend  (FastAPI + SQLite)     │
                │                                  │
                │  ┌────────────┐ ┌──────────────┐ │
                │  │ Task API   │ │ Inbox API    │ │
                │  └────────────┘ └──────────────┘ │
                │  ┌────────────┐ ┌──────────────┐ │
                │  │Review API  │ │ Events / SSE │ │
                │  └────────────┘ └──────────────┘ │
                │  ┌────────────┐ ┌──────────────┐ │
                │  │ Repos API  │ │ Settings API │ │
                │  └────────────┘ └──────────────┘ │
                └─┬────────┬─────────┬─────────┬───┘
                  │        │         │         │
          ┌───────▼──┐ ┌───▼──────┐ ┌▼────────┐ ┌▼─────────────┐
          │ Agent    │ │ Worktree │ │ GitHub  │ │ Scheduler     │
          │ runner   │ │ manager  │ │ poller  │ │ (APScheduler) │
          └───┬──────┘ └──────────┘ └─────────┘ └──┬────────────┘
              │                                     │
   spawns subprocess                       triggers periodic jobs:
   (claude / codex / opencode               - GitHub PR poll (1h)
    in worktree dir)                        - Granola scrape (15m)
                                            - Slack scrape (15m)
                                            - GDrive scrape (1h)

          ┌──────────────────────────────────────┐
          │  PR Review Agent  (P3, standalone)   │
          │   • style RAG      (sqlite-vec)      │
          │   • style_guide.md (hand-edited)     │
          │   • draft generator                  │
          └──────────────────────────────────────┘
```

A single FastAPI process hosts the API, the agent runner, the schedulers, and (in P3) the review agent. SQLite is the only persistent store. No external services beyond the agent CLIs and the third-party APIs (`gh`, Granola MCP, Slack MCP, Google Drive MCP).

### Why one process

For a single-user local app, in-process schedulers + SQLite is dramatically simpler than Celery/Redis/Postgres and loses nothing meaningful. APScheduler covers cron jobs; FastAPI BackgroundTasks (or asyncio tasks) cover agent runs. We can always graduate later if we need to.

## 4. Data model

SQLite schema. P1 tables in **bold**, P2 in *italic*, P3 in `monospace`. P2/P3 schemas are sketched here so P1 migrations don't paint us into a corner; the actual tables get created by their phase's migrations.

### **`repos`** (P1)

Registered target repos that agents operate on (NOT the agent-kanban repo itself).

```
id                          INTEGER PK
name                        TEXT       -- display label, unique
path                        TEXT       -- absolute path, validated to exist + be a git repo
default_base_branch         TEXT       -- detected from origin/HEAD on registration
github_remote               TEXT       -- "owner/name", parsed from `git remote get-url origin`
default_code_agent          TEXT       -- nullable, falls back to global default
default_review_agent        TEXT
default_test_agent          TEXT
created_at                  TIMESTAMP
last_used_at                TIMESTAMP
last_validated_at           TIMESTAMP
```

### **`tasks`** (P1)

```
id                          TEXT PK    -- short ULID, used in branch names + worktree paths
title                       TEXT
description                 TEXT
repo_id                     INTEGER FK → repos
base_branch                 TEXT       -- copy from repos.default_base_branch at create time
branch_name                 TEXT       -- "agent/<id>"
worktree_path               TEXT       -- "~/agent-workspaces/<repo.name>/<id>"
code_agent                  TEXT       -- "claude" | "codex" | "opencode"
review_agent                TEXT
test_agent                  TEXT
state                       TEXT       -- see state machine
needs_attention             BOOLEAN    -- flag, orthogonal to state
attention_reason            TEXT       -- nullable, set when needs_attention=true
pr_url                      TEXT
pr_number                   INTEGER
inbox_item_id               INTEGER FK → inbox_items, nullable
created_at                  TIMESTAMP
updated_at                  TIMESTAMP
```

### **`stage_runs`** (P1)

One row per execution of one stage. Pause-and-retry creates new rows; we never overwrite history.

```
id                          INTEGER PK
task_id                     TEXT FK → tasks
stage                       TEXT       -- "code" | "review" | "test"
agent                       TEXT       -- "claude" | "codex" | "opencode"
status                      TEXT       -- "running" | "passed" | "failed" | "inconclusive" | "cancelled"
prompt                      TEXT       -- full prompt sent to the agent
log_path                    TEXT       -- "~/.agent-kanban/logs/<id>.log"
verdict_summary             TEXT       -- one-liner from the RESULT: line
exit_code                   INTEGER
tokens_in                   INTEGER    -- nullable; depends on adapter
tokens_out                  INTEGER
cost_usd                    REAL
commit_sha                  TEXT       -- HEAD of the worktree after the run
started_at                  TIMESTAMP
finished_at                 TIMESTAMP
```

### **`events`** (P1)

Append-only audit log feeding the timeline panel on each task.

```
id                          INTEGER PK
task_id                     TEXT FK → tasks, nullable
kind                        TEXT       -- "task.created", "stage.started", "stage.passed", "pr.opened", ...
payload_json                TEXT
created_at                  TIMESTAMP
```

### *`inbox_items`* (P2)

```
id                          INTEGER PK
source                      TEXT       -- "granola" | "gdrive" | "slack" | "manual"
source_ref                  TEXT       -- granola meeting id, gdrive file id, slack {channel,ts}
raw_quote                   TEXT       -- the exact span the LLM picked up
suggested_title             TEXT
suggested_description       TEXT
confidence                  REAL       -- 0..1
status                      TEXT       -- "pending" | "promoted" | "dismissed"
dedup_hash                  TEXT       -- sha256(source + source_ref + suggested_title), unique
created_at                  TIMESTAMP
decided_at                  TIMESTAMP
```

### `style_examples` (P3)

```
id                          INTEGER PK
source_pr_url               TEXT
file_path                   TEXT
diff_hunk                   TEXT
comment_body                TEXT
embedding                   BLOB       -- sqlite-vec
created_at                  TIMESTAMP
```

### `review_drafts` / `review_draft_comments` (P3)

```
review_drafts
  id, pr_url, status (drafting | ready | submitted | cancelled),
  created_at, submitted_at

review_draft_comments
  id, review_draft_id FK, file_path, line, side ("LEFT"|"RIGHT"),
  body, accepted (BOOLEAN, nullable),
  retrieved_examples_json    -- which style_examples were used, for traceability
```

## 5. State machine

```
                approve     start
   inbox_items ────────► TODO ───► IN_PROGRESS ──► CODE_REVIEW ──► TESTING
   (separate                               code            review        │
    table)                                 passed          passed        │
                                                                         │ test passed,
                                                                         │ PR opened
                                                                         ▼
                                                                  READY_TO_SHIP
                                                                         │
                                                                         │ gh poll
                                                                         │ PR merged
                                                                         ▼
                                                                    COMPLETED

  any of {IN_PROGRESS, CODE_REVIEW, TESTING} ──fail / inconclusive──► sets needs_attention=true
                                                                       (state stays where it is)
                                                                          │
                                                                user retries with notes
                                                                          ▼
                                                       re-enters the failing stage
                                                       (notes appended to prompt;
                                                        new stage_run row created)
```

### Design decisions

- **`NEEDS_ATTENTION` is a flag, not a column.** Stored on `tasks.needs_attention`. Rendered as a sticky red-badge swimlane on the affected card in whichever column it last lived in. Avoids a 7th column that's mostly empty but visually loud when it isn't.
- **Inbox items live in their own table** (`inbox_items`), not in `tasks`. Promoting an inbox item creates a `tasks` row with `inbox_item_id` pointing back. Dismissed items are retained — useful negative training data later.
- **`READY_TO_SHIP` is a buffer state**, distinguishing "tests passed, PR open, waiting on merge" from "merged but not yet detected by the poller". Prevents a card from disappearing into Completed before the user has even seen the PR was opened.
- **Tasks auto-start on creation.** Creating a task transitions it directly to `IN_PROGRESS` and queues the code stage. There is no separate "Start" button; the user already expressed intent by clicking Create. To pause work without discarding, the user can set `needs_attention=true` manually from the task card.
- **PR opening is the test runner's post-stage action**, not a separate state. After a `test` stage passes, the runner pushes the branch (`git push -u origin <branch_name>`) and opens the PR via `gh pr create` before transitioning the task to `READY_TO_SHIP`. If `git push` or `gh pr create` fails, the task stays in `TESTING` with `needs_attention=true` and `attention_reason` set to the failure cause. The user can retry from the task card.

## 6. Agent runner & CLI adapters

### Adapter protocol

```python
class AgentAdapter(Protocol):
    name: str  # "claude" | "codex" | "opencode"

    def build_command(self, prompt: str, cwd: Path) -> list[str]:
        """Argv to spawn. Working directory is the worktree."""

    def parse_verdict(self, stdout: str, exit_code: int) -> StageVerdict:
        """Extract pass/fail + summary + tokens + cost from agent output."""
```

```python
@dataclass
class StageVerdict:
    status: Literal["passed", "failed", "inconclusive"]
    summary: str
    tokens_in: int | None
    tokens_out: int | None
    cost_usd: float | None
    commit_sha: str | None  # HEAD after the run
```

One adapter per CLI; the runner is generic. Adding a new agent later is a drop-in.

### One stage run, end to end

```
runner.run_stage(task, stage):
  1. transition state, create stage_runs row (status=running)
  2. ensure worktree exists (only on first 'code' stage of the task)
  3. build prompt = stage_template(stage)
                    + task.title, task.description
                    + prior_stage_context  (see below)
  4. argv = adapter.build_command(prompt, worktree_path)
  5. spawn subprocess; stream stdout/stderr to:
        - {log_dir}/{stage_run_id}.log     (durable)
        - in-memory ring buffer            (live SSE → UI)
  6. on exit:
        verdict = adapter.parse_verdict(stdout, exit_code)
  7. update stage_run row (verdict, tokens, cost, commit_sha)
  8. post-stage actions:
        - if stage == "test" and verdict.passed:
            push branch, `gh pr create`; on failure set needs_attention
        - on verdict.failed/inconclusive: set needs_attention with reason
  9. update task.state per state machine
 10. emit event for the timeline
```

**`prior_stage_context`** is the structured input the next stage gets from the previous one. Built from the latest passed `stage_runs` row for the previous stage of the same task:

| Stage being run | Context included |
|---|---|
| `code` | (none — this is the first stage) |
| `review` | `code` stage's `verdict_summary`, `commit_sha`, list of files changed (from `git diff --name-only`) |
| `test` | `code` stage's `verdict_summary` + files changed; `review` stage's `verdict_summary` (so the test agent knows what the reviewer flagged) |

When a stage retries from `needs_attention`, the user's **retry notes** are appended to `prior_stage_context` as a "Reviewer notes from human" section.

### Verdict signal — the fragile part

Agent CLIs don't reliably encode "did the work succeed" in their exit code. Convention: every stage prompt ends with

> *"Conclude with a final line in this exact format: `RESULT: PASS — <one-line summary>` or `RESULT: FAIL — <one-line summary>`. Anything else will be treated as failure."*

Runner regex-matches `^RESULT: (PASS|FAIL) — (.+)$` against the last 50 lines of stdout. Missing/malformed → `inconclusive` → routes to `needs_attention=true`. Crude but observable. We can graduate to structured tool-use output without changing the state machine.

### Stage prompt templates (sketch)

```
[code]
You are implementing a feature in the current git worktree.

Task: {task.title}
Description: {task.description}

The current directory is a fresh git worktree at {worktree_path}, branched
from {base_branch}. Implement the feature, run any local lints, and commit
your work to the current branch.

Conclude with: RESULT: PASS — <summary>  or  RESULT: FAIL — <reason>

[review]
You are reviewing the diff produced by another agent for the same task.

Task: {task.title}
Description: {task.description}
Code agent's report: {prior_code_run.verdict_summary}

Review `git diff {base_branch}..HEAD`. Look for correctness, security,
clarity, missing tests, missing edge cases, and adherence to the project's
existing patterns.

Conclude with: RESULT: PASS — <summary>  or  RESULT: FAIL — <issues>

[test]
You are validating the change made for this task.

Task: {task.title}
Description: {task.description}

Step 1 — write tests for the change and run them.
Step 2 — exercise the feature end-to-end (CLI / HTTP / browser as appropriate).

Conclude with: RESULT: PASS — <evidence>  or  RESULT: FAIL — <what broke>
```

### Concurrency

- Default cap: **2 simultaneous `stage_runs` across all tasks**, configurable in settings. Prevents accidentally spinning up 8 Claude sessions at once. API rate limits and cost are the binding constraints, not CPU.
- Tasks above the cap queue in their current state with `running=false`; runner picks them up FIFO when a slot frees.

## 7. Worktree lifecycle

```
~/agent-workspaces/
  mightybot/
    01HZ4F9X3KTAR1.../              ← task_id
    01HZ4F9X3KTAR2.../
  some-personal-project/
    01HZ4F9X3KTAR3.../
```

| Event | Action |
|---|---|
| Task → `IN_PROGRESS` (first time) | `git -C <repo.path> worktree add ~/agent-workspaces/<repo.name>/<task.id> -b agent/<task.id> <task.base_branch>` |
| Stage runs | All subprocess `cwd` is the worktree dir |
| Test passed | Push branch, open PR via `gh pr create` (with title=task.title, body=stage_run summaries) |
| `COMPLETED` (PR merged) | `git worktree remove --force <path>` + `git branch -D agent/<task.id>` |
| User clicks "Discard task" | Same cleanup as Completed; task state → `archived` |
| "Open in editor" button | Shells out: `code <worktree_path>` (configurable: `cursor`, `idea`, etc.) |

## 8. Target repos (the "where to work" question)

Two distinct repos:

| | What | Where |
|---|---|---|
| **The app's own code** | The agent-kanban tool itself | `~/projects/agent-kanban/` (this repo) |
| **Target repos** | The codebases agents operate on | N repos registered by the user (e.g. `~/projects/mightybot`, `~/projects/personal-thing`) |

### Registration flow (one-time per repo)

1. **Settings → + Add target repo** (or "+ Add new" entry in the task-creation dropdown).
2. Pick a directory via the OS file picker, or paste an absolute path.
3. App validates:
   - Path exists, is a git repo (`.git` present)
   - Has a remote named `origin` with a parseable GitHub URL
   - `gh auth status` succeeds for that host
   - Detects default base branch from `git symbolic-ref refs/remotes/origin/HEAD`
4. Optional: set per-repo default agents (e.g. "always use Claude for code on mightybot, Codex for review").

### Task creation form (used by both manual + Inbox approval)

```
Title           [____________________]
Description     [____________________]
                [____________________]
Target repo     [ mightybot       ▼ ]   ← required, dropdown of registered repos + "+ Add new"
Base branch     [ develop          ]   ← defaults from repo, editable
Code agent      [ Claude          ▼ ]   ← defaults from repo > global default
Review agent    [ Codex           ▼ ]
Test agent      [ Claude          ▼ ]

                            [Cancel]   [Create task]
```

## 9. P2 — Ingestion

In-process APScheduler drives three pollers; all funnel into `inbox_items`.

| Scraper | Cadence | Source | Mechanism |
|---|---|---|---|
| Granola | 15 min | Granola MCP — `query_granola_meetings`, `get_meeting_transcript` | Fetch transcripts since `last_seen_at` |
| Slack | 15 min | Slack MCP — searches mentioning user, last 24h | Dedup on `(channel, ts)` |
| Google Drive | 1 hr | GDrive MCP — `list_recent_files` filtered to Meeting Notes types | Read content if changed since last poll |

Each scraper feeds the same **extraction LLM call**:

> *"Extract concrete action items where the owner is Nitesh. Return JSON: `[{title, description, source_quote, confidence: 0..1}]`. Empty list if none."*

Dedup key = `sha256(source + source_ref + suggested_title)`. Already-seen items are skipped. New items insert into `inbox_items` with `status=pending`.

### UI

**Inbox tab** with cards showing:
- Source badge (Granola / Slack / GDrive)
- Raw quote (collapsible)
- Suggested title + description (editable)
- Confidence indicator
- Three buttons: **Approve** (opens prefilled task-creation form), **Edit**, **Dismiss**

Dismissed items remain in the table; useful negative examples for later prompt tuning.

## 10. P3 — PR review agent

Standalone tab in the dashboard. **Not part of the task lifecycle.**

### One-time bootstrap

```
bootstrap_style.py:
  for repo in configured_repos:
    gh api graphql --paginate --query '
      ... PR review comments authored by viewer ...'
    for each comment:
      capture { source_pr_url, file_path, diff_hunk, comment_body, created_at }
      embed(comment_body + " ::: " + diff_hunk) using sentence-transformers locally
      insert into style_examples
```

Refreshable from settings. Embedding model is local so we don't ship the user's PR comments to a third party.

### Hand-edited style guide

`~/.agent-kanban/style_guide.md` — short doc (a few hundred lines max) capturing things that don't surface from comments alone:

- "I never approve PRs that touch DB migrations and route handlers in the same change"
- "I always ask for tests on new public API endpoints"
- "I push back on `dict[str, Any]` in service layer signatures — prefer typed schemas"

### Draft generation flow

```
[Paste PR URL] ──► gh pr diff <url> --json
                       │
                       ▼
            split into hunks (file, lines, before, after)
                       │
        for each hunk:
          ├─ embed(hunk) → top-K style_examples by cosine
          ├─ prompt = system(style_guide.md)
          │         + few-shot(top-K examples)
          │         + user("Review this hunk: <hunk>. Return 0+ inline
          │                 comments as JSON [{file, line, side, body}],
          │                 or [] if no issue.")
          ├─ collect candidate comments
                       │
                       ▼
   review_drafts row + review_draft_comments rows
                       │
                       ▼
   UI: split-diff view, comments alongside,
       each with Accept / Edit / Reject toggle
                       │
                       ▼
        [Submit review] ──► gh api repos/.../pulls/N/reviews
                            (single review payload, all accepted comments)
```

Each accept / edit / reject is logged on the comment row — over time this is a feedback signal we can use to improve retrieval and prompting.

## 11. P4 — Packaging & auto-start

- **macOS app:** wrap with [Tauri](https://tauri.app). Frontend stays React. Backend is bundled as a [PyInstaller](https://pyinstaller.org) sidecar binary that Tauri spawns on launch and kills on quit. Single `.app`, no Docker, no manual `uvicorn`.
- **Auto-start on login:** `~/Library/LaunchAgents/com.niteshghn.agent-kanban.plist` with `RunAtLoad=true` pointing at the bundled binary. Ship a `make install-launchagent` target.

Until P4 ships, day-to-day use is `make dev` from the repo (concurrently runs `uvicorn` and `vite`).

## 12. GitHub poller (P1)

Hourly APScheduler job:

```
for task in tasks.where(state in [TESTING, READY_TO_SHIP, IN_PROGRESS] AND pr_url is not null):
    pr = gh pr view {task.pr_url} --json state,mergedAt,reviewDecision,closedAt
    if pr.state == "MERGED":
        → COMPLETED, cleanup worktree, emit pr.merged event
    elif pr.state == "CLOSED":  # closed without merge
        → set needs_attention=true, attention_reason="PR closed without merge"
```

P3 may extend this poller to also watch arbitrary PRs the user has reviewed (so the review agent can learn from outcomes), but that is **not in P1**.

## 13. Configuration

Single settings file at `~/.agent-kanban/config.toml`. Edited via Settings tab in the UI; the file is the source of truth and the UI is a viewer/editor.

```toml
[runtime]
db_path     = "~/.agent-kanban/db.sqlite"
log_dir     = "~/.agent-kanban/logs"
worktree_root = "~/agent-workspaces"

[concurrency]
max_parallel_stage_runs = 2

[agents]
default_code_agent   = "claude"
default_review_agent = "codex"
default_test_agent   = "claude"

[agents.claude]
binary = "claude"
extra_args = ["--permission-mode", "bypassPermissions"]

[agents.codex]
binary = "codex"
extra_args = []

[agents.opencode]
binary = "opencode"
extra_args = []

[github]
poll_interval_seconds = 3600

[editor]
open_command = "code"   # "cursor" | "idea" | etc.

[scrapers.granola]   # P2
enabled = false
poll_interval_seconds = 900

[scrapers.slack]     # P2
enabled = false
poll_interval_seconds = 900

[scrapers.gdrive]    # P2
enabled = false
poll_interval_seconds = 3600

[review_agent]       # P3
enabled = false
embedding_model = "all-MiniLM-L6-v2"
top_k = 5
```

Secrets (Slack token, GitHub token if not using `gh auth`) live in macOS Keychain, accessed via the `keyring` Python library. Never written to the config file or the DB.

## 14. Open questions

1. **Agent CLIs in non-interactive mode.** Each CLI has a different "headless" invocation; need to verify reliable JSON / structured output for token + cost reporting. Worst case, P1 ships without per-stage cost tracking and we add it as a follow-up.
2. **Long-running stage runs.** What's a reasonable timeout? Proposal: configurable per-stage default (code=20m, review=10m, test=20m), with a "force kill" button in the UI. Open: should we soft-warn before killing?
3. **Worktree disk pressure.** A repo like mightybot is large; 10 active task worktrees = 10× the repo. Mitigation: `git worktree` already shares object DB, so the cost is the working tree only. Document as a known characteristic; revisit only if it bites.
4. **Slack scraper signal-to-noise.** "Mentions of Nitesh" is a wide net. May need to scope to specific channels or DM with specific people. Decide during P2 design.

## 15. Out of scope

- Writing the actual implementation (that's the next plan)
- Any agent fine-tuning
- A web-hosted version
- Mobile / iOS app
- Multi-user / team mode
- Built-in time tracking, billing, or sprint planning

## 16. Glossary

- **Task** — A unit of work; one row in `tasks`; corresponds to one branch + worktree + (eventually) one PR.
- **Stage** — One of `code`, `review`, `test`. A task moves through all three in order.
- **Stage run** — One execution of one stage by one agent. Failures create a new stage run, not an overwrite.
- **Inbox item** — A candidate task extracted from an external source (Granola / Slack / GDrive). Lives in `inbox_items`. Promoted, edited, or dismissed by the user.
- **Target repo** — A registered git repo that the agents operate on. Distinct from the agent-kanban app's own repo.
- **Worktree** — A `git worktree`-managed directory at `~/agent-workspaces/<repo>/<task-id>/` where one task's agents do their work in isolation from other tasks.
- **`needs_attention`** — A boolean flag on a task signalling that human input is required. Orthogonal to `state`. Cleared when the user retries or discards.
