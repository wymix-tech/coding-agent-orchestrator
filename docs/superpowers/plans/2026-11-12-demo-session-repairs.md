# Demo session repairs implementation plan

> Execute with subagent-driven-development; preserve existing uncommitted edits.

**Goal:** Implement the approved five-part solution from the November 12 session analysis.

**Architecture:** CAO owns request navigation and evidence diagnostics. SDD/Host owns review inputs, triage and informational records. Demo owns contact normalization. Preserve native lifecycle and evidence gates.

**Tech Stack:** Python unittest, Pi TypeScript tests, Java 17 Maven/JUnit.

## Global constraints

- Preserve current dirty workspace; no broad commits or resets.
- Use project-local CAO for demo; never edit derived state manually.
- Preserve default native gate scope and project baseline checks; never infer passing judgments.
- No VCS preimage means current-file audit, not fabricated change diff.
- Files outside writable roots require sandbox approval before applying.

## Tasks

- [ ] T1: Add failing prompt/start regressions, repair active Work navigation, filter installed requirement candidates, expose configured verification commands. Own cao_host_events/cao_work_commands/cao_requirements. Run relevant unittest modules.
- [ ] T2: Add failing binding-diagnostic regression; report requested, covered and missing gates plus explicit/default origin and actionable repair. Preserve default draft/bind scope. Update native-report and provider review instructions, including announce/record and triage evidence. Run relevant unittest modules.
- [ ] T3: In isolated demo copy, add failing Java tests for trim-empty optional contacts in validators and all domain paths plus API/persistence. Normalize consistently, run Java 17 Maven tests. Apply through authorized project workflow and filesystem approval.
- [ ] T4: Review the actual per-task diff against /private/tmp/cao-20261112-before, resolve important findings. Run make check/test, Pi check/test and release check.
- [ ] T5: Preview project-local installation, apply with filesystem approval, validate installed files and resume behavior without replaying completed business actions. Host reload is required for active extension adoption.

## Acceptance

Continuation preserves the active Work and never repeats intake; new requests remain explicitly selectable. Review inputs match actual files. U+0000 contact handling agrees across utility/domain/API/persistence. Default binding uses native duties; explicit extra gates retain strict evidence checks with useful diagnostics. Reviews retain informational history. Record commands, actual results and limitations in a validation document.
