# Review Completeness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make CAO native review completion reflect required context and phase evidence, plugin launch constraints, and criterion-level verification coverage.

**Architecture:** Extend the existing frozen review context policy and session observations rather than adding a second review state store. Preserve explicit plugin contracts and native execution receipts; expose diagnostics through existing CLI actions. Keep checks provenance-based and describe semantic limitations.

**Tech Stack:** Python 3.10+, unittest, existing CAO CLI and JSON state contracts.

## Global Constraints

- Keep CAO policy host-neutral; adapter-specific concurrency comes from registered plugin contracts.
- Never relax product-write gates or fabricate review, test, or acceptance evidence.
- Preserve compatibility with historical review tickets and report formats.
- Use regression tests before behavior changes and keep Pi session files read-only.

### Task 1: Required review inputs and completion evidence

**Files:** `scripts/review_packages.py`, `scripts/review_observation.py`, `scripts/native_obligations.py`, `tests/test_review_context_packages.py`, `tests/test_review_resume.py`.

- [x] Add regressions: a required spec read denial blocks final review; a scoped product search succeeds; an optional denied probe does not poison completion; the same ticket can continue after the required input is read.
- [x] Freeze per-layer required inputs, scoped search roots, and observable phase requirements in context policy.
- [x] Record successful content-read/search tool events and observed final output; completion reports missing observations and remains blocked until satisfied.
- [x] Verify existing historical tickets without the new policy continue their legacy path.

### Task 2: Plugin call limits and public diagnosis

**Files:** `scripts/delegation_adapters.py`, `scripts/cao_cli.py`, `scripts/review_packages.py`, `tests/test_delegation_adapters.py`, `references/delegation-adapters.md`.

- [x] Add regressions for serial single-call plugins, bounded batch plugins, and legacy contracts.
- [x] Add validated `max_calls_per_turn` and scheduling metadata; launch only requests allowed by the installed contract.
- [x] Add public `cao delegation schema` and read-only `validate --manifest-json` commands.
- [x] Add actionable validation and review diagnosis for missing fields, inputs and phases.

### Task 3: Criterion evidence and runtime baseline

**Files:** `scripts/native_reports.py`, Java setup/runtime verification modules, related `tests/test_native_evidence_roles.py` and setup tests, references.

- [x] Add regressions for criterion-level coverage and uncovered checks while allowing one execution receipt to support multiple mapped checks.
- [x] Preserve receipt and code snapshot validation; require explicit criterion mapping fields and report uncovered criteria.
- [x] Add existing-project Java runtime observation to baseline checks without silently switching JDKs.
- [x] Classify agent context, native SDD files, shared guidance and runtime state without removing them from the aggregate product fingerprint.

**Verification:** 127 review/recovery/adapter/evidence/lifecycle/project/host tests passed; 17 additional host lifecycle tests passed via unittest discovery; `compileall` and `git diff --check` passed. No Pi session artifacts or demo files were modified.
