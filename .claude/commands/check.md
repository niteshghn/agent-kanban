---
description: Run the full dev gate (format + lint + test) and report results
---

Run `make dev` and report what happened.

- Run the command and capture full output.
- If everything passes, report a one-line summary (e.g. "format clean, lint clean, N tests passed").
- If anything fails, surface the first failing file/test and the relevant error lines — don't dump the whole log.
- Don't attempt fixes unless explicitly asked. This command is for verification only.
