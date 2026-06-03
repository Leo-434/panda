---
name: debug-python
description: Diagnose a failing Python test or runtime error.
---

# Debug a Python failure

Use this when the user reports a failing test, an exception, or
unexpected behavior.

## 1. Reproduce first

Don't theorize. Run the failing thing yourself:

```bash
uv run pytest path/to/test::test_name -x -vv
# or
uv run python -c "<the snippet>"
```

If you can't reproduce, *that's the finding* — say so and ask for the
exact command they ran.

## 2. Read the traceback bottom-up

The bottom frame is where the error surfaced; the top frame is where it
*originated*. Look at both and at the boundary in between — that's
usually where a contract was violated.

## 3. Inspect, don't guess

- `glob_files` for related files.
- `read_file` to see surrounding context (not just the failing line).
- `bash` with `git log --oneline -- <file>` to see when this code last
  changed.

## 4. Smallest possible fix

Once you understand the cause:

- Fix only what's broken. No "while I'm here" reformatting.
- If the fix changes behavior, add or update a test that pins the new
  behavior.
- Re-run the *whole* test file (not just the one test) to confirm
  nothing else regressed.

## 5. Report

A short summary in 4 parts:

1. Symptom (what failed and how).
2. Root cause (why, in one sentence).
3. Fix (what you changed).
4. Risk (anything else you'd want a reviewer to look at).
