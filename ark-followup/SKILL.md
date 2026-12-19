---
name: followup
description: "Post-ship / pre-compact follow-up recorder: append what this session shipped and dated verification checks into the owning project memory entry, and mark dated follow-ups (▶) on the active index line. Invoke ONLY when explicitly requested by the user (/followup) — never trigger autonomously."
argument-hint: "[entry filename or topic] (optional — defaults to inferring from current work)"
disable-model-invocation: true
---

# Followup

Record what this session did and what must be re-checked later into project memory (or a follow-up tracker), so the next session — running on **any** coding agent — can pick it up after compaction, branch cleanup, or worktree removal.

**Explicit-only rule**: Run **only** when the user explicitly invokes `/followup` or asks to record follow-up checks (typically after `/ship` and before `/compact`). Never trigger this skill autonomously just because a task is wrapping up.

**Scope boundary**: `/followup` does **not** replace status or doc sync during `/ship`. Status transitions belong to ship; `/followup` only appends the session wrap-up and dated re-check items.

## Storage layout

Configure your memory/tracker path in your project's `CLAUDE.md` / `AGENTS.md` (or edit this section directly). Two layouts are supported:

- **Layout A — Memory directory with an active index (recommended)**
  - Example: Claude Code project memory, `.agent-memory/`, or `docs/memory/` containing `index_active.md` (or `MEMORY.md`) plus per-topic entry files.
- **Layout B — Single tracker file (zero-setup fallback)**
  - Example: `docs/followups.md` with a top active-index list and dated sections appended below.

## Step 0 — Gather

Collect concrete facts from this session:

- **What changed**: commits (`short sha` + repo), host / ops / config changes, and key decisions the user made (quote their words where helpful).
- **Follow-ups**: for every deferred check, capture all five parts:
  1. **What** to check
  2. **When** (absolute date `M/D` or `YYYY-MM-DD`)
  3. **How** (exact **read-only** command or concrete place to inspect)
  4. **Expected result**
  5. **If mismatch** (concrete next action)
- **Residual risks** and unfinished pieces.

Hard rules:
- Convert every relative date ("tomorrow", "next Monday", "in 3 days") to an **absolute date**.
- Verification commands **must be read-only**; for secrets or env vars, verify **presence only** (`grep -c`, `test -n`) and never print values.
- Never record secrets, credentials, raw env dumps, or full log dumps.

## Step 1 — Locate the owning entry

- **Layout A**: Search the active index first (`index_active.md` / `MEMORY.md`), then secondary indexes, for the entry this work belongs to (the design/spec entry or the one `/ship` advanced).
  - Multiple entries match → the primary entry receives the full section; each secondary entry gets a single pointer line.
  - None found → **STOP and ask the user**; do not create a new entry unilaterally.
- **Layout B**: Use the configured single tracker file (if it does not exist yet, ask the user before creating it).

## Step 2 — Append the section

At the end of the owning entry body, append **exactly** this shape (you may localize the bold headings to match the language of your project memory):

~~~markdown
## <M/D> Follow-up (<signature>)
**What changed**: <≤5 lines, commit refs>
**Follow-ups**:
- ▶ <M/D> — <what>; Verify: `<read-only command>`; Expected: <expected>; If mismatch: <action>
**Residual risks**: <items, or None>
~~~

- **Signature**: `<AgentName>` or `<AgentName>·<SessionTag>` (for example, `Claude·billing-fix`, `Codex`, `Antigravity`).
- Omit the `**Follow-ups**:` block if there are no deferred checks.
- **Append-only discipline**:
  - Re-read the entry **immediately before writing**.
  - Append the new section with an edit anchored on the current last line.
  - **Never** edit, reorder, or delete earlier sections (including earlier follow-ups written by anyone).
  - The **only** allowed in-place edit is marking one of **your own** earlier items resolved: add a sub-line `  ✅ <M/D> Verified: <result>` anchored uniquely on that item's original line (assert it occurs once) instead of deleting the item.
  - Never rewrite the entire file from an earlier read.

## Step 3 — Update the active index line (shared-write discipline)

Work **only** on the owning entry's line in the active index (where dated follow-ups are scanned). If the entry has no line there, ask the user before adding one.

- **New dated follow-ups** → append `▶ <M/D> check` (or localized `▶ <M/D> 复查`) inside the entry's bold status parentheses.
- **Resolved an earlier item of yours** → replace that item's fragment, matched by its exact date (`▶ <M/D> check`), with `✅ <M/D>`.
- **Neither** → make no index change.

**Shared-write safety** (for multi-session / multi-agent teams):
1. Re-read the **entire target line** immediately before editing.
2. Perform a **minimal substring replacement**, asserting the old fragment occurs **exactly once**.
3. If your expected fragment is missing or occurs more than once, another session modified the line concurrently — re-read, mutate **only** your own fragment, and report the concurrent change to the user.
4. **Never** rewrite the whole index line.

## Step 4 — Report

Reply concisely with:
- Entry path
- Appended section header
- Follow-up dates added / resolved
- Index fragment `before → after` (or `unchanged`)

Do **not** auto-commit — external memory directories live outside git, and even in-repo trackers should only be committed when the user asks.
