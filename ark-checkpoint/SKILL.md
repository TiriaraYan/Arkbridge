---
name: checkpoint
description: Keep a compact write-ahead checkpoint for an active task so any coding agent can resume safely after context compaction, interruption, or restart. Use when invoked as /checkpoint, on resume after compaction, for multi-phase engineering work, and before irreversible or external actions.
---

# Checkpoint

Keep one durable write-ahead record per task so a resumed session can tell completed, pending, and uncertain work apart without relying on chat history. Announce the checkpoint path before writing it.

## Location

Default path (configure per project or global instructions):

`.checkpoints/<client>/YYYY-MM-DD_<slug>.md`

- For single-agent setups, `.checkpoints/YYYY-MM-DD_<slug>.md` is sufficient.
- When multiple coding agents share a workspace (for example, Claude Code, Codex, Antigravity, Cursor), isolate each client in its own subdirectory (`claude/`, `codex/`, `antigravity/`, etc.) and never overwrite another client's directory.
- Add `.checkpoints/` to `.gitignore` (or store checkpoints outside the repo) so scratch recovery files do not pollute commits.
- Reuse the existing record for the same task instead of creating per-turn files.

## Required shape

~~~markdown
# <task>

Status: active
Status note: <optional one line>
Updated: <ISO-8601 timestamp with timezone offset, e.g. 2026-04-18T14:30:00Z>
Objective: <one-line outcome>
In-flight state: none

## Scope and non-goals
## Context stamp
## Completed and evidence
## In flight
- Action:
- Expected effect:
- Verification:
- Retry safety:
## Decisions
## Hazards and unrelated state
## Next safe action
## Verification remaining
~~~

`Status` is exactly one of `active`, `complete`, `abandoned`; put any explanation on the `Status note` line.

For repository work, `Context stamp` includes:
- repository and module/pipeline (if applicable)
- branch, `HEAD`, and upstream
- working-tree ownership snapshot (your files vs. foreign/unrelated changes)
- authoritative documents read
- baseline (tests/build status before changes)
- intended file scope

## Write-ahead cycle

Run the write-ahead cycle before each **irreversible or external action**: commit, push, deployment, service restart or recreate, database migration or write, package/system-level change, long-running command, or approval wait.

Ordinary file edits inside a working tree do **not** need the cycle; record them at the next phase boundary.

1. Refresh the live branch, `HEAD`, working-tree status, and file ownership when repository or remote state is involved.
2. Record **exactly one** intended action, its expected effect, how to verify it, and whether retrying is safe (`idempotent` / `check-before-retry` / `do-not-retry`).
3. Set `In-flight state: armed` and update the timestamp.
4. Execute the action.
5. Verify the real state with an idempotent, read-only check.
6. Record the concrete evidence, clear the `In flight` fields, set `In-flight state: none`, and write one concrete `Next safe action`.

Do not begin a second irreversible/external action while the checkpoint is stale. At each phase boundary, update completed evidence, decisions, hazards, and the next safe action.

## Recovery after compaction, interruption, or restart

Read the active checkpoint **before** any other task document. Treat `In-flight state: armed` or `unknown` as an **unknown outcome**:

- Do **not** blindly rerun the recorded action.
- Revalidate live Git and external state with read-only commands first.
- Reconcile any partial effects and record only what is proven by evidence.
- Set `In-flight state: none` only after evidence identifies the true outcome.
- Continue from `Next safe action`, or replace it with the newly safe action.

If no checkpoint exists, reconstruct state only from live evidence and authoritative documents, and state uncertainty explicitly instead of guessing.

## Completion

Record final verification and remaining risks, set `Status: complete` (or `abandoned` with a `Status note`), and leave `In-flight state: none`.

If dated follow-up checks remain (for example, checking a scheduled job or live telemetry days later), list them in your final reply and optionally run `/followup` (if installed) to record them in your project tracker; the checkpoint file itself is **not** a reminder channel.

## Boundaries

- Never record secrets, credentials, environment dumps, raw log dumps, or unrelated user data.
- A checkpoint never grants write ownership or replaces live Git checks.
- Skip checkpoint overhead for short read-only questions or trivial one-step edits.
