---
name: review
description: Run a careful code review of the most recent change.
---

# Review

When the user asks you to "review" or "check" recent changes, run through
this routine. Don't take shortcuts — the point is to catch things the
diff alone misses.

## 1. Locate the change

```bash
git log --oneline -n 5
git diff HEAD~1 --stat
```

Identify which files moved, by how much, and whether any are typically
"high-trust" (config, security boundary, package manager files,
migrations).

## 2. Read the full files (not just the diff)

For each touched file, `read_file` the whole thing. The diff hides:

- Imports that became unused
- Sibling functions whose contracts changed implicitly
- Tests that should have been updated but weren't

## 3. Specifically check

- **Type hints**: do new public functions have full annotations?
- **Error paths**: does every new exception either get caught by a caller
  or surface a useful message?
- **Tests**: is there at least one test exercising the new behavior?
- **Docs**: if this was a behavior change, did `docs/` get updated? See
  `docs/04-conventions.md` § J ("docs travel with code").
- **Layer boundaries**: services should not import LangChain
  (`docs/04-conventions.md` § A).

## 4. Output

A plain-text review with three sections:

- **Looks good** — what works.
- **Worth fixing** — concrete, actionable issues with file:line refs.
- **Optional** — nits and ideas you wouldn't block on.

Keep it under 400 words.
