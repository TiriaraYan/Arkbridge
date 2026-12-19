---
description: "Ship flow: inventory → pipeline mapping → doc sync → security audit → syntax & test gate → commit → cleanup → self-review"
---

# /ship — Structured Pre-commit Ship Flow

Follow every step in order. Do NOT skip steps. If a step produces a BLOCKER, stop and fix it before continuing.

This flow assumes the project has a `.claude/pipelines.json` registry (see README for setup). If the registry does not exist yet, skip Steps 2-3's pipeline-specific parts and run the generic checklist instead — but consider setting one up afterward.

**Verify-as-you-go principle**: Step 4 is the FINAL syntax/build check, not the ONLY one. As you work, verify each file compiles/parses right after editing it — don't save all verification for the end. Catching a syntax error 5 files in is much cheaper than catching it after you've written 10 files that depend on the broken one.

---

## Step 0 — Inventory

```bash
git status --short
git diff --stat
git diff --cached --stat
```

Partition output into two buckets:
- **(a) This session's work** — files you modified in this conversation.
- **(b) Foreign / unrelated changes** — files you did not touch. Could be from another branch, person, or session.

Rules:
- NEVER stage foreign changes into your commit. Leave them alone.
- If zero changes exist, say "Nothing to ship" and stop.
- Note any foreign changes for Step 7.

**Multi-session awareness**: If you see foreign changes (bucket b), it means someone else (or another Claude session) is working in the same repo. This is normal but dangerous — mixing their half-done work into your commit is how silent bugs happen. Partition carefully. When in doubt about whether a file is yours, check `git log --oneline -1 <file>` or ask the user.

**Session-branch inventory** (if you committed incrementally on a session branch per Step 4.5): your work spreads across TWO sources — the branch's committed history AND any remaining dirty. Meanwhile, if the mainline lives in a **separate checkout** from your session branch, its `git status` shows a THIRD bucket: foreign changes from other sessions. Inventory each explicitly — the mainline's status alone structurally hides everything your session branch already committed:

```bash
# Session branch (dirty + committed ahead of mainline)
git status --short
git log --stat origin/main..HEAD

# Mainline foreign (only if separate checkout from the session branch)
git -C <mainline-path> status --short
```

Print the partition to the user before moving on.

**Host state outside git**: every gate below reads `git status` / `git diff`, so production behavior outside git is invisible to them. Ask: did this work touch crontabs, `/etc/logrotate.d/`, systemd units, container env files, or any directory a service scans at startup?
- If your project snapshots host config into git, update the snapshot and include it in this commit.
- Otherwise list every out-of-git change in the Ship Summary along with whether it is backed up or versioned.
- Never leave `.bak` / backup copies inside a directory that a service scans (such as `logrotate.d/`, `conf.d/`, `cron.d/`): the service will parse the backup as live config. Put backups outside the scanned directory.

---

## Step 1 — Pipeline Mapping

Run the deterministic mapper — do not eyeball-glob:

```bash
git status --short | python3 .claude/scripts/map_pipelines.py
```

The mapper reads `.claude/pipelines.json`, matches changed files to pipelines via glob patterns, and outputs:
- per-pipeline hit lists with role (`owner` via `paths`, `dependency` via `dependency_paths`, or legacy `inherited` via `parent`), docs, and inline `RULE:` lines — `/ship` treats `owner ∪ dependency` as touched (prune dependency hits by judgment)
- a deduped `RULE_FILE:` list (standalone rule markdown files from pipeline `rule_files` or `.claude/rules/**/*.md` matching frontmatter `paths:`) for Steps 2 and 3
- a `test consumers` candidate list (test files referencing touched source modules) for Step 4
- an `unregistered` bucket for files with no owning pipeline (consider adding them to `pipelines.json`)

Filter the output down to THIS session's files (Step 0 partition).

**Session-branch input** (if you committed incrementally): mapper input must cover the branch's committed diff AND any dirty. If you only pipe the mainline's `git status`, you structurally miss every pipeline your committed work touched — Steps 2/3/4 will then anchor to the wrong scope (docs sync, audit rules, and test tier all silently point at the foreign changes instead of your work):

```bash
{
  git diff --name-only origin/main..HEAD | sed 's|^|M  |'   # committed ahead of mainline
  git status --short                                         # dirty
} | python3 .claude/scripts/map_pipelines.py
```

Output: the list of touched pipelines (with their docs and inline rules), the `RULE_FILE:` list, and `test consumers`.

If `pipelines.json` does not exist, manually determine what areas the changes touch (frontend / backend / database / infra / docs) and proceed.

---

## Step 2 — Documentation Sync (per touched pipeline)

For EACH touched pipeline, check its documentation layers (configured in `pipelines.json`):

### Layer 1 — Project docs (`docs` field)
For each doc file listed in the pipeline's `docs` array:
- Does the architecture / flow / API description still match the code after this change?
- Are constant tables, config references, or example outputs still accurate?
- Update stale docs NOW, before proceeding.

### Layer 2 — External docs (`external_docs` field, optional)
If the pipeline has external documentation (wiki, design docs, Notion, GitHub docs):
- Are invariants / state overviews / cross-system references still accurate?
- Does this change deserve a decision record or changelog entry?
- **Retirement**: if this work replaces or retires an older mechanism, mark the old decision record `superseded by <new-id> (<commit>)` and back-reference it from the new record so stale docs don't stay labeled "active".

### Layer 3 — Status tracking (`keywords` field)
If the project uses a memory system, task tracker, or changelog:
- Grep `keywords` against the tracking system. Does any entry need its status updated?
- If the project uses Claude Code memory: update BOTH the index line AND the body file (a common mistake is updating one but not the other).

### Signature change summary

If this change modifies any **public interface** (API endpoints, function signatures, database schema, config format, message contracts), generate a one-line summary per change:

```
Signature change [api]: POST /users now requires `email` field (was optional)
Signature change [database]: users table adds NOT NULL column `verified_at`
```

Include these in the commit message body (Step 5) and cross-check: does the corresponding doc actually describe the new signature, not just "something was updated"?

### Rules compliance (`rules` and `RULE_FILE:` list)
Verify each inline rule listed for the pipeline — and **read every `RULE_FILE:` from Step 1 in full** — checking that every rule was honored by this change. Rules are project-specific invariants — e.g., "migration files must be idempotent", "API changes need version bump".

Fix all sync gaps BEFORE proceeding.

---

## Step 2.4 — Data Contract Alignment

If this change touches a **data boundary** — any point where two systems exchange data under an agreed format — verify the contract is still honored.

Data boundaries include:
- **API**: request/response schema (field names, types, required vs optional, enums)
- **Database**: column types, NOT NULL constraints, CHECK constraints, enum values
- **Inter-service**: message formats between frontend and backend, or between microservices
- **State machine**: valid state transitions (e.g., order status, user lifecycle)
- **Config**: .env keys, feature flags, compose service names

For each data boundary this change crosses, answer three questions:

1. **Contract honored?** Does the new code still produce/consume data in the agreed format? Watch for: renamed fields, changed types, new required fields without defaults, removed enum values, altered state transitions.

2. **All consumers updated?** If the contract DID change, are ALL systems on both sides of the boundary aware? A backend API change needs a frontend update. A DB schema change needs an ORM/model update. **List every consumer and verify each one.**

3. **Contract tested?** Is there a test, schema validation, or type check that would catch a future violation? If not, note it as a gap in the ship summary.

If a contract is broken and the other side is NOT updated → **BLOCKER**. Fix before proceeding.

If no data boundaries are touched, say so and move on.

---

## Step 2.5 — Review Tier

Pick the review tier **once** — it applies to both parallel review agents (`code-reviewer` and `security-auditor`) in Step 3. Judge by **difficulty, not file count**. File count is a hint, never the switch — sixteen identical one-line edits across sixteen files are still a light review, while a single-file change to a state machine is not.

- **Deep review** — any of:
  - logic changes: branches, state machines, concurrency, caching
  - contract changes: API fields, function signatures, DB schema, config formats, prompt semantics
  - any touched pipeline with `criticality: "high"` in `pipelines.json` (auth, database, payments) — even a single-file change
  - cross-module coupling: one place's correctness depends on another module's behavior
- **Light review** — shape-only cleanup, the same pattern repeated across N places, plain field additions, config / copy edits, test-only changes.
- **Skip** — doc-only changes, however many files.

When unsure, go deep. State the tier and the one-line reason in the Ship Summary; the user can always upgrade a change to deep. Re-review rounds after fixing findings can step down to a lighter model, even on a deep-tier ship.

One review focus worth naming explicitly: **patch-by-instance**. When the change fixes a structural bug and the same root mechanism can hit a finite, enumerable set of other targets (fields, endpoints, enum values), prefer normalizing — an allowlist plus a shared helper — over patching only the instance that broke. List the universe; state why any neighbor is deliberately excluded.

---

## Step 3 — Parallel Code Review + Security Audit

Tell the user: `"Starting code review + security audit (tier: <tier>)"` — never run it silently. (If Step 2.5 chose `skip`, state why and proceed to Step 4.)

If the project has `.claude/agents/code-reviewer.md` and `.claude/agents/security-auditor.md`, spawn **both in parallel** and pass each:
- The Step 0 (a) file list and the active branch/worktree path
- The **inline pipeline rules** (`RULE:` lines) and the deduped **`RULE_FILE:` list** from Step 1
- For `code-reviewer` additionally: a one-line statement of intent, plus any spec / design references to check against

`code-reviewer` covers logic correctness (intent, spec drift, dead paths, consumer completeness, fabricated comments, patch-by-instance); `security-auditor` covers security, robustness, credential egress, and pipeline rules. Both read the diff cold (no author bias) and return `[BLOCKER|WARN|NOTE]` findings plus `REVIEW:` / `AUDIT:` verdicts.

**Harness fallback**:
- If your harness has a subagent tool without named agent types, spawn a generic subagent with the full text of the agent definition file inline at the top of the prompt, followed by the brief.
- If no subagent tool is available, run both checklists inline yourself and note that in the Ship Summary.

**Rules reconciliation**: when `RULE_FILE:` paths were passed, each agent's `Rules read:` line must list every one of them (read in full, not truncated). Missing or partial → rerun that agent. This holds for re-reviews too.

If no dedicated auditor agent exists, run the inline security checklist below:

### Secrets & credentials
- [ ] No API keys, tokens, passwords, or connection strings hardcoded in source
- [ ] No `.env`, `.pem`, `.key`, credential files staged for commit
- [ ] No secrets in log/print/console statements
- [ ] Scan `git diff --cached` for high-entropy strings or patterns (`sk-`, `AKIA`, `ghp_`, `-----BEGIN`, `password=`)
- [ ] Requests carrying your credentials go only to the service that expects them (no client or interceptor that adds a key to every request regardless of host; no third-party call carrying your own key; custom headers survive cross-host redirects)

### Injection & input handling
- [ ] No raw string interpolation in SQL (use parameterized queries)
- [ ] No unescaped user content in HTML templates (XSS)
- [ ] No `eval()` / `exec()` / `os.system()` / `subprocess(shell=True)` with user input
- [ ] No unsanitized file paths from user input (path traversal)

### Error handling
- [ ] Error responses don't expose stack traces, internal paths, or raw exceptions
- [ ] No `detail=str(e)`, `message: err.stack`, `res.send(error)` in user-facing handlers

### Network & access control
- [ ] New endpoints have auth checks (or explicit justification for being public)
- [ ] Service ports bind `127.0.0.1` unless intentionally public
- [ ] No debug routes, test endpoints, or dev backdoors left enabled
- [ ] CORS not set to `*` in production paths

### Robustness
- [ ] No blocking I/O inside locks or mutexes (use short timeout + skip)
- [ ] Batch / scan jobs have memory bounds (don't OOM a small server)
- [ ] Import paths verified — `from x.y import z` actually resolves (grep for the definition)

Verdict:
- Any `[BLOCKER]` → fix, then re-review (below). Do not commit with known blockers.
- `[WARN/NOTE]` → fix, or explicitly accept with a stated reason in the Ship Summary.

### Final-tree re-review

The committed tree must be one that **both** agents passed. After any round, if anything that triggers review changes, rerun both agents in parallel (a lighter model is fine) until a PASS round is followed by no further triggering change:

- **Triggers re-review**: code logic (finding fixes and incidental edits alike); prompt or instruction strings; runtime-visible docstrings / schemas; code generators; a rebase with hand-resolved conflicts.
- **Does not trigger re-review**: pure docs and code comments; docstrings confirmed not read at runtime; test-only edits (`tests/`); generated artifacts whose generator did not change and whose check passes; commit messages; a clean rebase whose upstream commits do not touch any of this change's files. When unsure, treat as triggering.
- **Re-review brief**: include the prior findings, what changed for each (`file` + `function`), and ask the reviewers to focus on regressions introduced by the fixes — while keeping the scope on the **full file list**, not only files touched since the last round.
- **Commit trailer**: record `Review-rounds: <N> (re-review findings: <k>)` (omit when review was skipped), where `N` is total rounds both agents ran (including failed rounds) and `k` counts **only** `BLOCKER` + `WARN` first reported in round 2 or later (`NOTE`s and round-1 findings never count).

---

## Step 4 — Syntax, Build & Test Gate

Run language-appropriate checks on ALL changed files:

| Language | Check |
|----------|-------|
| Python | `python -m py_compile <file>` per changed `.py` |
| TypeScript | `npx tsc --noEmit` or project typecheck script |
| JavaScript | Project lint (`npm run lint`, `eslint`) |
| Go | `go vet ./...` |
| Rust | `cargo check` |
| Java/Kotlin | `./gradlew compileJava` (watch memory on small servers) |
| Docker | `docker compose config -q` if compose files changed |
| YAML/JSON | Parse-validate changed files |

If any check fails → fix before continuing.

**Smoke test**: Beyond syntax, verify the changed code path doesn't crash on import or startup. For backend changes, confirm the server can start. For frontend changes, confirm the dev server renders the changed page. State what was smoked and the result.

**Out-of-band baseline / hash guards**: If your project runs a scheduled check (CI or nightly cron) that tracks file hashes, registry baselines, or prompt/contract snapshots for files this change touches, run that guard locally with its baseline-check flag (e.g. `--check-baseline`) before committing. Never rely on the scheduled job to tell you tomorrow that a hash drifted.

**Test gate**: If the project has a test suite, pick the tier that matches what actually changed — and state in the ship summary which tier you picked and why. The real cost of always running everything isn't wall-clock; it's the attention spent parsing unrelated failures and arguing about whose red is whose.

1. **Skip** — the diff is docs / comments / log-wording only: no executable code, no config the runtime reads. Syntax checks + smoke are enough. Stronger still: if you can prove the compiled artifacts are byte-identical to the pre-change tree (e.g. comparing compiled code objects), cite that proof.
2. **Targeted (default)** — run the tests that own the changed code: start from the `== test consumers ==` candidate list emitted by `map_pipelines.py`, plus `grep -rn <symbol>` across tests for any changed function/class/pinned text (never rely on filename resemblance alone). A red in a targeted run is by definition yours: fix it (or, if you intentionally changed a contract, update the test assertion and add a positive assertion for the new contract). There is no "someone else's red" exemption here.
3. **Full** — required when the change touches a contract (function signature, API endpoint, DB schema), a config/serialization format, template or prompt text that tests assert on, a cross-module refactor, a migration, or the test files themselves.

**Full-run reds follow "no new reds", not "all green".** In repos with parallel sessions or people, some failures predate your change. Attribute every failure mechanically — re-run the exact failing test on the unchanged tree at the same HEAD:

- **New red** (fails with your change, passes without) → halt; fix before commit.
- **Pre-existing red** (fails identically without your change) → does not block this ship. List the failing tests plus the clean-tree reproduction in the ship summary, and make sure an owner or tracked task exists for them. Attribution must be reproduction evidence — never the impression that "this one isn't mine". That impression is exactly the self-serving judgment a shipping agent must not make alone.

**Precondition for the narrow tiers**: something out-of-band still runs the full suite on a schedule (CI, a daily cron with alerting on state flips). If nothing does, keep running the full suite at every ship — the gate is the only net you have.

- **Don't let one broken file mask the whole suite.** A single import/collection error can abort the entire run before any test executes (pytest: pass `--continue-on-collection-errors`), and that failure looks identical to "the suite never ran". The error still fails the gate — the flag only stops it from hiding the other results.
- **Report proof of execution.** Include the tier picked, pass/fail/skip counts, and wall time in the ship summary even when green — when "failed" and "never ran" look the same, the numbers are the evidence.

If there is no test suite, say so explicitly in the ship summary rather than silently skipping.

**Container-bound tests — mount awareness** (session-branch scenario): if your tests run inside a container via `<runtime> exec` (Docker/Podman/etc.), and that container's code mount is anchored to a fixed path — typically the mainline deployment tree — then your session branch may be INVISIBLE inside the container. The container then imports the mainline's old code, and a `passed` verdict proves nothing about the diff you're trying to ship. This is one of the silent forms of "proof of execution against the wrong tree".

Sentinel to verify: create a new symbol in your session branch, then run inside the container `docker exec <container> python -c "import <new_module>"`. Success = branch visible; `ModuleNotFoundError` (or the equivalent for your language) = the mount doesn't cover your branch.

Common fix, when the container's mount is the mainline path AND your session branch lives in a subdirectory under it (a git worktree, for instance): prepend the session-branch path to the language's module search path AND set the working directory to it:

```bash
BRANCH_PATH="$(git rev-parse --show-toplevel)"
docker exec -e PYTHONPATH="$BRANCH_PATH:<default paths>" -w "$BRANCH_PATH" <container> \
  python -m pytest <tests> ...
```

**Refactor / module-move trap**: if this change **deleted, moved, or renamed** a module, do **not** append the mainline path after `$BRANCH_PATH` in `PYTHONPATH` — otherwise a deleted module silently resolves against the mainline copy and tests report a false green. Point `PYTHONPATH` exclusively at `$BRANCH_PATH` (and its own source subdirectories) and scan test consumers by the moved module's name as well.

If the mount doesn't cover your branch at all (branch is elsewhere on the filesystem), you either need to remount, run tests outside the container, or stage code into the container's mount path temporarily.

State what was checked and the result — honestly. Don't claim "all checks pass" without actually running them.

---

## Step 4.5 — Squash-on-ship prep (optional, for session-branch workflows)

**When this applies**: You committed incrementally during work — either directly on a session branch or inside a per-session worktree — and the mainline should record ONE milestone commit per shipped unit rather than the full incremental trail. **Skip this step** if you did not commit during work (dirty tree at ship time → go straight to Step 5's commit sub-steps), or if this repo is low-volume enough that every incremental commit stands on its own.

The idea: preserve the incremental commits as a **history branch** for audit and blame drill-down, and squash them into ONE milestone commit on mainline. Mainline stays legible; the detail is preserved on a side branch.

Assumes: session work happened on a branch you own (e.g., `session-<TAG>`), rebased onto `origin/main` is safe (no shared collaborators mid-branch), and force-pushing your own session branch is acceptable.

### 4.5.0 Upstream sanity gate (pre-flight before rebase)

Pre-flight check: if your session branch has an upstream, it MUST be the mainline you're targeting (or unset). A branch tracking a stale/renamed/deprecated ref is a landmine — bare `git push` silently updates the wrong remote branch, and Step 4.5.a's rebase wastes minutes before Step 5's push fails or (worse) recreates the deprecated ref on origin.

```
UPSTREAM=$(git rev-parse --abbrev-ref @{upstream} 2>/dev/null || echo "no-upstream")
```

- `origin/main` (the mainline you're targeting) → continue to 4.5.a.
- `no-upstream` (unset) → continue. Step 4.5 uses explicit refspec on push (`origin <branch>:main`), so no upstream is needed.
- Anything else (e.g., `origin/<deprecated>`, `origin/<renamed>`) → **abort ship** with a clear migration message:

  ```
  ❌ Wrong upstream: <UPSTREAM>
     Your branch tracks a ref that isn't the target mainline.
     Migrate:
       git branch --unset-upstream
     Then re-run ship — Step 4.5's explicit refspec doesn't need an upstream.
  ```

**Why this gate exists**: pre-existing session branches created before a mainline rehab (branch rename, cut-over from a long-lived feature branch back to main) still carry the old upstream. Without this check, the branch's bare `git push` silently reaches for the stale ref — recreating deprecated branches on origin, or (if the ref is gone) failing loudly only after the expensive rebase in 4.5.a. The gate fails fast with an actionable fix.

**Optional defense-in-depth — repo-level pre-push hook**: a `.git/hooks/pre-push` script that rejects push to any deprecated ref name pattern serves as a universal fence for tools that bypass this gate (direct command-line push, third-party clients that don't run the ship flow). Since `.git/hooks/` is not tracked in git, ship a template into a tracked path (e.g. `scripts/git_hooks/pre-push`) plus an installer script that copies it into every fresh clone's `.git/hooks/`. Escape hatch via an env var (e.g. `ALLOW_STALE_PUSH=1`) audited in commit messages.

### 4.5.a Fetch and auto-rebase onto mainline

```
git fetch origin main
git rebase origin/main
```

If rebase conflicts → **abort ship**, resolve conflicts manually in the working tree, then retry `/ship`. Do NOT auto-continue — a half-rebased state is not shippable, and silent conflict resolution hides real intent collisions.

### 4.5.b Count commits ahead

```
N=$(git rev-list --count origin/main..HEAD)
```

- **N=0** → error "nothing to ship (0 commits ahead of mainline)". Abort.
- **N=1** → skip squash logic (single commit already IS the milestone). If the commit is missing the Step 4.5.e trailers (`Session:`, `Review-rounds:`, etc.), amend it with `-F <message-file>` **before** pushing the history branch in 4.5.d, then jump to Step 5's push.
- **N>1** → continue with 4.5.c–e.

### 4.5.c Net-zero diff detection (N>1)

```
git diff origin/main..HEAD --quiet
```

Exit 0 means the commits mutually revert — N commits, zero net change. Warn: "N=X commits, diff net-zero. Push milestone anyway? [y/N]" default No. Answer No → abort (the "shipment" is empty). Answer Yes → continue, and flag it in the ship summary as an exploratory milestone (explicit user override, recorded so future audits see this wasn't a bug).

### 4.5.d Push history branch (all N ≥ 1)

```
git push origin <session-branch>:refs/heads/history/session-<TAG>
```

Preserves the pre-squash commit trail for audit / blame drill-down. Push even for N=1 so every ship has a corresponding history branch — mainline `Session:` trailers stay grep-symmetric (every trailer resolves to a real branch).

Retention: history branches accumulate. Add a periodic prune (e.g., a weekly cron that deletes `history/session-*` refs older than N months, with a `keep/` prefix as opt-out). Otherwise `refs/heads` grows unboundedly.

### 4.5.e Squash into one milestone (N>1 only)

Capture the pre-squash range for the trailer:
```
FIRST_SHA=$(git log --format=%h origin/main..HEAD | tail -1)
LAST_SHA=$(git log --format=%h -1 HEAD)
LAST_MSG=$(git log --format=%B -1 HEAD)
```

Soft-reset to mainline (keeps changes staged in one lump) and commit as one milestone with trailers written to a temporary message file (`mktemp` or a per-worktree scratch file — never a shared path, and use `-F` rather than `--edit` so non-interactive terminals with `GIT_EDITOR=true` work reliably):
```bash
MSG_FILE=$(mktemp)
cat <<EOF > "$MSG_FILE"
$LAST_MSG

Squashes: $FIRST_SHA..$LAST_SHA ($N commits)
Session: <TAG>
Review-rounds: <rounds> (re-review findings: <k>)
EOF
git reset --soft origin/main
git commit -F "$MSG_FILE"
rm -f "$MSG_FILE"
```

Start from the last commit's message and rewrite it if needed so it summarizes the whole milestone rather than reading like a fixup. Omit `Review-rounds:` when review was skipped.

The `Squashes:`, `Session:`, and `Review-rounds:` trailers give grep-free provenance: mainline commits point back to their history branch, their commit range, and whether post-review fixes introduced new findings.

### 4.5.f Verify before Step 5

```
git log HEAD -1 --format="%h %s"
git log HEAD -1 --format="%B" | tail -5
```

Expected:
- HEAD is **exactly 1 commit ahead** of `origin/main`
- Message contains `Squashes:` and `Session:` trailers
- Subject is descriptive (not `tmp:`, `wip`, or a placeholder)

Any mismatch → abort ship, fix manually, retry.

---

## Step 5 — Commit

> **If Step 4.5 ran**: the milestone commit is already composed. Skip sub-steps 5a–5d — Step 5 becomes just "push the milestone Step 4.5 produced, per the 5f push policy".

### 5a. Stage explicitly
`git add <file>` for each file individually. NEVER `git add .` or `git add -A` — those pick up unintended files.

### 5b. Verify staging
`git status` — confirm only this change's files are staged. Unstage anything unexpected.

### 5c. Commit message
- **First line**: imperative mood, ≤72 chars, states WHAT + WHY (not HOW)
- **Body** (optional): context that is not obvious from the diff — design tradeoffs, what was intentionally left out, what depends on this change

### 5d. One logical unit = one commit
Finish a coherent piece of work before committing. Anti-patterns:
- `fix A` → `fix A again` → `actually fix A this time` (碎 commit 链 — should have been one commit)
- Committing half a feature, then scrambling to add the other half
- Mixing a bug fix with an unrelated refactor in the same commit

If you realize mid-session you have two unrelated changes, split them into two commits.

### 5e. Commit
If a pre-commit hook fails: fix the issue, re-stage, create a NEW commit. Do NOT `--amend` (that modifies the previous commit, which may not be yours).

### 5f. Push policy — safety is the machine's job, timing is the human's

The old rule here was "push is a separate decision — ask the user." That gets the division of labor wrong. By the time a commit reaches this step it has passed every mechanical gate the flow provides (review, audit, tests, squash, hooks); asking a human to re-approve what machines already verified is ceremony. Worse, a commit sitting unpushed while you wait for an answer is fragile — in multi-session setups another session's `reset` can silently erase it. The one step that genuinely deserves a human is activation, and even there the question is *when*, not *whether*.

**Prerequisite: push-is-activatable.** If your environment deploys from a shared tree — or any setup where landed code can be activated by any operator's restart at any moment — then pushing IS publishing to production-adjacent space. Treat push as the commitment point: "this code is safe to activate right now." Everything the code depends on (env vars, migrations, companion services, cron entries) must be in place BEFORE you push. For the rare change where code and a DB migration — or an **incompatible on-disk file-format change** — must switch over in the same instant, use backward-compatible formats/migrations, or ask about activation timing *before* pushing and perform land-and-activate in one breath.

With that invariant held:

1. **Push — don't ask.** Fast-forward push of the vetted commit, immediately. Exception that always stops for a human: force push, non-fast-forward, or any branch surgery.
2. **Update the deploy tree — don't ask** (where applicable). Landed code is safe by the invariant above; the documented failure mode is landing *too late*, not too early.
3. **Restart / activation — the only step worth asking about, and it's a timing question.** Restarting interrupts in-flight requests, clears in-memory state, and cold-starts caches. Three branches:
   - Change is file-read-only at runtime (prompts, config read per call) → no restart needed; say so in the summary.
   - The invocation explicitly said to deploy → restart and smoke-test, no question.
   - Otherwise ask once: "code is landed and safe to activate — restart now, or you pick the time?" If deferred, flag it in the summary so the next session sees it — and note that any other operator's restart will activate it meanwhile (safe by the invariant, but worth knowing).
4. **Restart through an in-flight gate — never by hand.** Whichever branch applies, the restart itself goes through one wrapper script that checks for in-flight work and, *in the same process*, only then restarts: if the check fails, the restart line is unreachable. Check at least (a) open request/turn traces in the service log (a "started" line with no matching "finished/failed" line, with an age cap so traces that never close expire), (b) worker processes currently executing *inside* the container (e.g. cron jobs launched via `exec`) — a restart kills them just like a live request, and (c) recent log activity as a catch-all. Give it a bounded wait mode (poll until idle), a mutual-exclusion lock so two sessions can't both conclude "idle" and restart back to back, and a post-check that the service really restarted (start time changed, healthy). Point every runbook and the restart step here at that script. Why a script rather than a rule: "check, then restart" kept as two steps in an operator's head fails in practice — the check gets chained into the same command as the restart and its output is never read, and a written reminder does not stop that from recurring.

---

## Step 6 — Post-commit Cleanup

```bash
git status --short
```

Three outcomes:

| Outcome | Action |
|---------|--------|
| **(a) Clean** | Working tree clean. Proceed to Step 7. |
| **(b) Your leftovers** | Files you forgot. Add a follow-up commit or explicitly report what's left and why. Nothing "small" silently stays — not a config tweak, not a doc update, not a cleanup. If it's yours, commit it or explain why you're leaving it. |
| **(c) Foreign changes** | Not yours. Report them to the user but don't touch them. Mention who/what they might belong to if you can tell. |

If Step 2 promised doc/status updates, verify they actually landed — grep the updated line, don't just trust your memory that you did it. A common failure mode: you updated a doc body but forgot to update the corresponding index/reference that points to it, leaving them out of sync.

---

## Step 7 — Self-Review (the three questions)

Before reporting "done," answer three questions **honestly and thoroughly**. These catch a class of problems that tests and audits cannot: hidden assumptions, missing work, and silent spec drift.

### Question 1 — Hidden assumptions
> "Is there anything I assumed the user already knows, and just ran with it without telling them?"

You are looking for decisions you made silently. Examples:
- "I chose fallback strategy X without asking — the user may have preferred Y"
- "I assumed the migration runs before the new code deploys"
- "I assumed this endpoint is internal-only and skipped rate limiting"
- "I drew a scope boundary here (only touched file A, not B) without explaining why"
- "I assumed existing tests cover the behavior I changed"

List every instance. If none, say so.

### Question 2 — Uncovered work
> "Is there extra work that this flow didn't execute, but now — looking at the finished change — I think should be done?"

You are looking for work that fell outside the steps above but matters. Examples:
- "This change affects the caching layer, but we never discussed cache invalidation"
- "I see a related function in another file that probably needs the same fix"
- "The deploy config may need updating but I didn't check"
- "There are stale comments in a neighboring file that now describe old behavior"
- "The system has parallel instances meant to stay symmetric (tenants, regions, environments) — did this change update only one?" Per-instance config rows (permissions, registry entries) are the easiest to change for just one. A "try it on one instance first" needs a stated condition for rolling out to the rest, not an open-ended state.

### Question 3 — Spec / design completeness
> "Walk every requirement in the spec, design doc, or task list against the code — did anything land half-wired or deviate?"

Watch specifically for **"built the lower layer, never wired the consumer"**: for cross-layer features (schema → storage → retrieval → API/UI render), every layer needs its own deliverable and verification; proving only the bottom layer works is not end-to-end verification.

Record **every deviation** from a spec table, list, label, suffix, or directory scope as an explicit `Deviation:` line:
```
Deviation: <spec value> -> <actual value> (<reason>)
```

Don't say "I think it's fine." Run commands, grep for related code, show evidence — or say what you DIDN'T check.

If any question surfaces issues, report them with severity and recommended action. Do NOT fix silently — list them for the user to decide.

### Feedback loop — growing smarter

If either question produced a non-trivial finding, consider: **should this become a rule?**

For example, if Question 2 surfaced "this change affects caching but we didn't check TTL" and the project has a `caching` or `api` pipeline, propose adding a rule like `"Changes touching cached endpoints must verify TTL and invalidation logic"` to that pipeline's `rules` array in `pipelines.json`.

Don't add rules silently — propose them to the user in the ship summary. The user decides whether to adopt. Over time, each ship makes the next ship smarter because the rules accumulate real lessons.

---

## Ship Summary

```
Shipped:    <one-line description>
Commit:     <hash>
Pipelines:  <touched pipelines from Step 1 (owner / dependency)>
Docs:       <what was updated in Step 2, or "no updates needed">
Review:     <deep/light/skip + one-line reason + REVIEW: PASS/FAIL (n warns, n notes)>
Audit:      <deep/light/skip + AUDIT: PASS/FAIL (n warns, n notes)>
Rules:      <N/N rule files read, or "inline only">
Final tree: <round N PASS; edits after: none | doc-only | tests-only | generated (<files>)>
Syntax:     <what was checked, result>
Tests:      <tier picked (skip/targeted/full) + pass/fail/skip counts + wall time, or "no suite">
Host state: <out-of-git config touched, or "none">
Deviations: <spec -> actual (reason) lines, or "none">
Open items: <anything from Steps 2/6/7, or "None">
```

**Additional fields when Step 4.5 ran (squash-on-ship workflow):**

```
Session:    <TAG>                                        # session/branch identifier
Squashed:   N commits → 1 milestone                      # or "N=1 direct, no squash"
History:    origin/history/session-<TAG>                 # detail archive branch
```

If Step 4.5.c net-zero override was accepted, append to the `Shipped:` line: `(net-zero diff milestone, accepted by user override)` — never let an empty-effect milestone slip into the log unmarked.
