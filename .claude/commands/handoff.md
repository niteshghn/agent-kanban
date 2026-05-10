---
description: Refresh docs/HANDOFF.md with the current repo + workflow state
---

Update `docs/HANDOFF.md` so a fresh Claude Code session can resume cleanly.

Steps:

1. Gather current state in parallel: `git status`, `git log --oneline -10`, current branch, `git rev-parse HEAD`, whether HEAD is pushed (`git log @{u}.. --oneline` if upstream exists).
2. Read the existing `docs/HANDOFF.md` to preserve sections that aren't state-dependent (decisions locked in, phasing, data model, adapter protocol, self-review fixes).
3. Update only the volatile sections:
   - **"Where we are right now"** — branch, latest commit SHA + subject, push status, working-tree status.
   - **"Where the brainstorming flow stopped"** / **"How to resume"** — reflect what just happened in the session (which task in the flow is active, what the next user verdict is).
4. Don't invent decisions. If you're not sure what changed, ask the user before writing.
5. After editing, show a diff summary of what changed in HANDOFF.md. Don't commit unless asked.
