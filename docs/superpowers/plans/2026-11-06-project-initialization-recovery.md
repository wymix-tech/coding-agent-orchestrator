# Project Initialization Recovery Implementation Plan

> **For agentic workers:** Use executing-plans inline; execute each task through failing regression, minimal fix and verification.

**Goal:** Unblock the demo initialization failure without weakening architecture acceptance or business Work gates.

**Architecture:** Reuse domain-owned architecture input validation in host mutation policy. Treat Maven display names separately from technical identifiers. Keep recovery guidance aligned with the actual identity interview.

**Tech Stack:** Python 3.10+, unittest, existing Pi TypeScript adapter and Node tests.

## Global Constraints

- Preserve all pre-existing worktree changes; no commit or demo state modification.
- Keep policy host-neutral and business logic outside CLI facades.
- No temporary business Work, forced draft overwrite, inferred approval or repeated architecture confirmation.
- Maven names allow printable Unicode with no surrounding whitespace; technical identifier validation stays intact.

### Task 1: Architecture input recovery

**Files:** `scripts/cao_host_events.py`, `scripts/cao_tool_policy.py`, `scripts/project_architecture.py`, `references/project-architecture.md`, `tests/test_project_initialization_recovery.py`.

**Interfaces:** `project_architecture.writable_input(repo, target)` returns a bounded path permission; `tool_effect(raw, repo)` supplies all targets/diagnostics. Existing `draft`, `validate_instance`, `accept` remain authoritative.

- [x] Add a temporary-project CLI regression: draft layered, observe a real DDD question answer, request host permission for the exact input edit, edit, validate/diff/apply with that evidence, assert accepted DDD and no Work.
- [x] Add rejection cases for accepted rules, receipt/state/product paths, mixed patch targets, links, child sessions and unclassified commands. Run `TMPDIR=/private/tmp PYTHONPATH="$PWD/tests:$PWD" .venv/bin/python -m unittest tests.test_project_initialization_recovery -v` and observe the legitimate edit fail.
- [x] Compute the architecture exemption using a recognized file-edit tool, `kind == 'primary'`, no diagnostics, nonempty targets and `all(architecture_input(repo, target) for target in targets)`. Apply it consistently to protected-state and no-Work checks. Reject nonregular and multiply-linked input files in the domain predicate. Shell commands (including hidden substitutions), delete and move tools cannot borrow this permission.
- [x] Keep duplicate draft non-destructive and include the exact input path plus edit/validate/diff/apply guidance in its diagnostic. Document reuse of the chosen evidence. Run new and existing architecture/host policy tests.

### Task 2: Maven display names and identity diagnostics

**Files:** `scripts/setup_rules.py`, `scripts/identity_interview.py`, `scripts/project_recovery.py`, `references/project-initialization.md`, `tests/test_project_initialization_recovery.py`.

**Interfaces:** `validate_identity(rule, identity, partial=False, framework=None)` validates field semantics; `collect(repo, args)` persists proven answers; `setup_recovery(repo, args, code)` reports the owning input and action.

- [x] Add a real bound-question Chinese-name regression, resume it, assert saved value/source and next field. Add ordinary/Spring Boot POM parsing tests and invalid control/technical identifier cases.
- [x] Add a failed interview recovery assertion: `next.instruction` names `project setup identity`, diagnostic input is `.orchestrator/project/identity/root.json`, diagnostic field is the submitted field. Observe failures.
- [x] Accept Java Maven `name` only if `value == value.strip()` and `value.isprintable()` after existing nonempty validation; keep all other rules. Include escaped `<name>` in ordinary Maven scaffold and explain display versus technical names in field guidance.
- [x] Route identity validation errors back to the interview and its exact field guidance, preserving valid saved answers. Re-run the tests and surrounding identity/framework/refinement suites.

### Task 3: Verification and review

**Files:** validation report under `docs/` and this plan's progress checkboxes.

- [x] Run affected architecture, identity, recovery, host effect and project setup regressions using Python 3.11 in `.venv` and canonical `/private/tmp`.
- [x] Run `PATH="$PWD/.venv/bin:$PATH" make check`, `npm run check:pi`, `TMPDIR=/private/tmp CAO_TEST_PYTHON="$PWD/.venv/bin/python" npm run test:pi`, `.venv/bin/python tools/release/build_release.py --check`, and `git diff --check`.
- [x] Review new diffs against the initial worktree snapshot, fix evidenced issues, and record commands/results and remaining limitations. Leave all changes reviewable in the current worktree.

Validation: 234 Python regressions and 46 Pi adapter tests passed; compile, TypeScript, release manifest (226 files), and diff checks passed. Details: `docs/2026-11-06-project-initialization-recovery-validation.md`.
