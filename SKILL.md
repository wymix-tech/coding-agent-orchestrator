---
name: coding-agent-orchestrator
description: Coordinate non-trivial repository coding work across sessions and agents. Use before starting, resuming, changing, implementing, verifying, handing off or completing a requirement. CAO persists Work state, next actions, decisions, blockers and verification; the selected SDD provider owns native artifacts and workflow.
---

# Coding Agent Orchestrator

## Start here

1. Use the actual CAO invocation installed in project instructions; do not guess paths.
   `cao` in this Skill and its references is shorthand for that invocation.
2. Run `cao bootstrap` before repository coding work. It reports current Work and next action;
   it does not create a Work or repeat intake because the session changed.
3. Read the current output's `guidance.read_before_action` files, then execute its `next`
   (`bootstrap`) or `action` (`next`). If guidance resources are missing, repair the installation;
   do not invent the missing instructions or bypass gates.
4. Read the current stage and Provider guides. Links resolve relative to this Skill root.
5. After resolving startup/setup, rerun bootstrap. During execution follow `cao next` and the
   installed native workflow. After meaningful slices checkpoint; after material changes refresh
   only applicable invalidated evidence. A resumed Work continues from its current phase.

## Load on demand

| Condition | Read before acting |
| --- | --- |
| `sdd_select`, `sdd_install_required`, language/host installation trouble | [Startup](references/startup.md) |
| `project_setup`, missing background, module scope, project technology migration | [Project context](references/project-context.md) |
| No current Work, select/resume requirement, session transfer | [Work intake and continuity](references/work-intake.md) |
| Handoff | [Continuity](references/task-continuity.md) |
| `verification_setup`, changed scripts/capabilities/`timeout_seconds` or wrappers | [Verification baseline](references/verification-setup.md) |
| Missing assessment, native workflow/plan/scope work | [Execution path and scope](references/execution.md) |
| Current Provider is BMAD and native workflow action is needed | [BMAD](references/provider-bmad.md) |
| Current Provider is OpenSpec and native workflow action is needed | [OpenSpec](references/provider-openspec.md) |
| Current Provider is Spec Kit and native workflow action is needed | [Spec Kit](references/provider-speckit.md) |
| Native completion, evidence binding or old Work migration | [Native lifecycle](references/native-lifecycle.md) |
| Process/artifact conformance and project knowledge | [Conformance and knowledge](references/conformance-knowledge.md) |
| Review/verification/final acceptance/close | [Completion](references/completion.md) |
| Blockers, requirement changes, stale evidence, missing sources or abandoned runs | [Recovery](references/recovery.md) |
| Declare/repair a native route (`NATIVE_ROUTE_*`); not workflow/SPEC preparation | [Native route contract](references/native-route-contract.md) |
| BMAD dispatch Open Questions, approval or paused implementation | [BMAD approval](references/bmad-approval.md) |
| BMAD dispatch review metadata/results | [BMAD dispatch review](references/bmad-review-dispatch.md) |
| BMAD oneshot review metadata/results | [BMAD oneshot review](references/bmad-review-oneshot.md) |
| Legacy contract-1 independent acceptance fields | [Acceptance protocol](references/sdd-acceptance-protocol.md) |
| Legacy acceptance executor mode is `command` | [Command acceptance](references/sdd-acceptance-command.md) |
| Legacy acceptance executor mode is `skill` | [Skill acceptance](references/sdd-acceptance-skill.md) |

Read current stage files. Native rendering loads instructions; it is not execution.

## Execution flow

Resume current state; native instructions determine workflow order.

```mermaid
flowchart LR
    A[bootstrap] --> B[Project and Work ready]
    B --> C[Native execution]
    C --> D[Key checkpoints and bind reports]
    D --> G[conformance]
    G --> E[verify]
    E --> F[done]
```

Contract 2 keeps native tests/reviews/acceptance/finalize in implementation.
Then `cao lifecycle bind --report <native-report>`, `cao conformance check`,
`cao verify` (project baseline), `cao done`. See [native lifecycle](references/native-lifecycle.md)
for risk evidence and legacy migration. Only contract 1 uses a separate acceptance
executor. Preserve native Commit/approval order; commit alone needs no reanchor.

## Always preserve these boundaries

- CAO owns Work, execution state, next actions, decisions, blockers, sessions, handoffs and evidence
  freshness. The selected SDD owns PRD/spec/design/tasks/stories and native workflow. Store native
  references; do not copy artifacts just to make their format uniform.
- Agent-authored CAO inputs are `requirements/` and only the active Work's exact
  `.orchestrator/inputs/WORK_ID/route.json` returned by `next`. The exact prepared `.orchestrator/inputs/project-SCOPE/setup.json` and explicitly prepared `.orchestrator/scripts/verification/` files are also Agent-editable. Other `.orchestrator/` files are derived state. Never edit config,
  index, Work, sessions, handoffs or lifecycle files by hand; use their CAO commands.
- Respect the current user's instructions and language. Read `language.user` through `cao language
  show`; apply an ongoing changed preference with `cao language set --language <locale>`. Write
  native artifacts in that language while preserving code/API names, commands and required tokens.
- Empty products complete exact scope-owned `project setup` without Work. After ready, create/resume Work before business code. Existing products and active Work reuse their setup; see [project initialization](references/project-initialization.md). New
  inline requirements use `cao requirement next-id`; use an existing requirement file directly.
- Save project background with `project context set`, establish actual verification entries and run project preparation checks before starting a product Work; plan-only does not establish readiness. Project technology is independent of Work decisions. Confirm material technology choices before stack-dependent planning/scaffolding. Preserve the existing product stack or explicit user choices/delegation; ask and wait for missing choices. Agent-written requirements/SPECs alone do not authorize choices. Restore recorded choices after restart; see the intake guide.
- Prepare project checks before creating/resuming Work. Baseline preparation exposes project inputs
  and pending Work ID/status only; defer task context until ready. Work-level adoption approves
  inheritance of a project standard. SDD owns task-specific behavior tests and acceptance.
- Keep CAO profile (`light`, `standard`, `comprehensive`) separate from native route. Light still
  follows native prerequisites, actual task scope and required independent reviews. Do not
  manufacture workflow/plan/no-plan records merely for light. Prove actual native Intent/criteria behavior with current task acceptance evidence.
- Associate ALL this requirement's execution units. `--plan-item` selects related BMAD stories/epics;
  repeated plans cover split changes/features. `--no-plan` cannot waive actual SPEC tasks.
- Never invent approvals, independent reviewers, execution, artifacts or passing evidence. Only
  observed manual gates use `gate satisfy`; tests/security/verification and final acceptance derive
  from actual configured runs. A placeholder entrypoint or product source file is not SDD evidence.
- Missing tools/dependencies or zero tests must block/fail. Preserve the user's stack/runner and
  delivery choices. Configure required tests using `verification configure --test-script`; no fake
  `echo`/`true` pass, automatic dependency installation, script overwrite or `init --force` shortcut.
- Requirement/intent/route/rule/baseline changes require the applicable review, `--reanchor`, binding
  or reassessment. Do not recover by restarting intake, replacing Work or shrinking observed scope.
- `cao checkpoint`, `cao decision` and explicit blockers/handoffs preserve continuity. Native done,
  generated documents and successful tests cannot close Work. Only successful `cao done` is final.
  Follow native local Commit obligations; never push without authorization.

Inspect `cao acceptance status` before closing. Project baseline and complete native evidence must be current. Standards are inherited; prior Work results are not.

### Native planning and continuity

Use the selected Provider's actual SPEC for design; keep it self-contained and verify writes before referencing documents. See [BMAD](references/provider-bmad.md). Route restrictions expire when their conditions change: follow the returned current action after acceptance.

For observed request IDs, `cao request bind`, per-turn `cao request intent`, and compaction recovery, read [Task continuity](references/task-continuity.md).

## Project runtime and SDD reviews

Always invoke this project’s `.agents/skills/coding-agent-orchestrator/cao`. Install/update with `cao project-install --repo <project> --apply --host <host>`; preview without `--apply`. Never register the development repository. Reload the Host once after updating.

SDD reviews are informational: in the main session announce planned review metadata, then record actual outcomes. Read [SDD review records](references/sdd-review-records.md). CAO does not select or gate reviewers, models, prompts, classification or repairs; missing/negative results never block tools, verify or done.

New Work uses `provider-owned-v1`: native stages, handoffs, child registration and prompts
do not gate writes. Preserve pause, scope, actual conflicts and state integrity; validate
real evidence at completion. [Explicit policy upgrades](references/orchestration-policy.md)
preserve historical Work.
