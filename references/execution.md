# Execution path and native scope

Before a native workflow selects or changes the product stack, apply [technology clarification](work-intake.md#technology-clarification-before-planning-or-scaffolding). Installed provider defaults and an Agent-written requirement/SPEC are not user authorization. Keep unknown choices pending and wait for the user before technology-dependent plans or scaffolding; preserve previously authorized choices across host restarts.

Contents:

- [Enter when](#enter-when)
- [Execute](#execute)
- [Workflow evidence](#workflow-evidence)
- [Entire requirement scope](#entire-requirement-scope)
- [Progress and observed gates](#progress-and-observed-gates)
- [Exit when](#exit-when)
- [If blocked](#if-blocked)

## Enter when

Start from the active Work and current native action. Under `provider-owned-v1`, assessment and baseline preparation guide execution and final acceptance; they are not repeated write permits. Resume existing decisions unchanged.

## Execute

After creating a Work Item, assess the minimum safe workflow before making code changes. Keep this
assessment lightweight: read the requirement and only the relevant project context, then choose one
profile. Do not create a scorecard, fact inventory, provenance model, or evidence graph.

```text
light          clear, local, low-risk, reversible; targeted verification
standard       ordinary feature/fix requiring some analysis/design, tests and review
comprehensive  major uncertainty, cross-system or high-risk change; explicit planning and stronger gates
```

`light` uses a minimal native SPEC with explicit criteria (or recognized BMAD oneshot Intent) plus fresh project verification. It does not require manufacturing workflow records, plans/no-plan or independent final acceptance. Finish every task in native plans that actually exist before CAO verification, including on light. Standard/comprehensive retain the full native workflow and independent acceptance contract.

Record the assessment in the Work Item:

```bash
cao path assess --profile light --reason "Clear, local, reversible change"
```

Supported risk flags (repeat `--risk-flag` as needed): `security`, `data-migration`,
`irreversible-change`, `cross-system`, `major-ambiguity`, `external-contract`, `multi-module`,
`compatibility`. CAO deterministically upgrades `security`, `data-migration`, `irreversible-change`,
`cross-system`, and `major-ambiguity` to at least `comprehensive`; contract, multi-module, and
compatibility risks require at least `standard`. The saved assessment reports both the requested and
effective profile and adds the relevant gates.

`major-ambiguity` asks for user clarification, then a fresh `cao path assess` after incorporating the answer.
Missing/stale assessment is a navigation and final acceptance issue under `provider-owned-v1`. An unresolved authorization or scope question still requires the user’s answer. Legacy Work retains its earlier write checks. If the requirement changes, explicitly re-anchor before reassessment. Never hand-edit CAO state.

The selected SDD Provider supplies profile-specific native-workflow guidance. Follow BMAD, OpenSpec,
Spec Kit, or another provider's own commands, artifacts, and mandatory preconditions; CAO does not
invent a duplicate SDD lifecycle. Reassess only when scope, requirement, or risk materially changes.
The profile never bypasses the project's configured Verification scripts or provider-native gates.

Immediately after assessment, bind any required security-verification capability through the verification setup guide. Plan and review verification wrappers together so a known security risk does not cause a late extra approval cycle.

For SDD reviews, the main session announces review metadata with `cao sdd review announce`, follows the Host/SDD review workflow, and records results with `cao sdd review record`. See `sdd-review-records.md`. Missing announcements can be recorded afterward; CAO does not issue tickets or control review execution.

### Workflow evidence

For `provider-owned-v1`, record key native artifacts and completion without registering each
internal step or obtaining CAO permission to implement. `sdd workflow complete` may record
actual native completion directly; no fake shell receipt is needed for a Skill invocation.
Real tests still require independently observed execution. The select/execute examples below
remain compatible record interfaces, not mandatory pre-implementation gates.

For **standard/comprehensive** profiles with an installed SDD provider, selecting a
path is not proof that its native workflow ran. Before implementation, record the actual provider-native
workflow and entrypoint, then execute it using that provider's installed instructions:

```bash
cao sdd workflow select --name "<native workflow name>" --entrypoint "<native workflow command or skill>"
```

After actually executing the workflow, record the run itself:

```bash
cao sdd workflow execute --command "<command actually run>" --exit-code <code> [--output "<tail>"]
```

Then record existing provider-owned outputs and every related plan: repeat `--artifact` and `--plan <path>`;
shared BMAD sprint work requires `--plan-item '<path>#<story-id-or-epic-N>'`. Use audited `--no-plan` only when no plan applies;
Unresolved execution scope cannot certify completion; preserve prior associations when recording later outputs.

```bash
cao sdd workflow complete --artifact <repo-relative-file>
```

For light, use `cao sdd spec bind --spec <native-spec> --criteria-section <heading>`;
do not manufacture a workflow or plan. Never use a placeholder entrypoint as proof;
product source files are not native reports.

Final acceptance checks the entire native scope, required sources and current real technical
results. Native files stay in their provider-owned directories; product source is not a native
report. Do not fabricate commands, artifacts or success. Unknown formats can use read-only
`lifecycle bind --mapping -`; use managed `report-draft` and `report-record` for derived judgments.
See [report guidance](native-report-drafts.md).

Legacy Work may retain historical `--allow-unverified` records. Preserve them as facts;
do not introduce an exception to bypass missing evidence in a new-policy Work. Upgrade
active/suspended Work explicitly using [policy migration](orchestration-policy.md).

### Entire requirement scope

Associate ALL native execution units belonging to the current Work; never treat one completed story/change as the whole requirement. For BMAD, use `cao sdd plan bind --plan-item <sprint-status.yaml-or-yml>#<story-id-or-epic-N>` for every associated story or entire epic. For OpenSpec/Spec Kit, default task files beside the Work's associated change/feature are captured automatically; add split changes/features with repeated `cao sdd plan bind --plan <native-task-file>`. For OpenSpec custom schemas, use actual tracked outputs from native apply instructions, optionally a quoted tracked-file glob to include new shards. Do not use a global change/feature list or Spec Kit quality checklists as completion evidence.

Finish ALL associated native tasks before `cao verify`; a CLI script override cannot skip this check. Preserve known task IDs/files and existing associations; restore removed work or handle a confirmed requirement revision instead of shrinking scope, marking unrelated work done, or inventing no-plan. New tasks, files or status regressions invalidate earlier verification. Continue direct development tests and CAO/SDD artifact writes while native implementation is unfinished. Native light/oneshot without an execution plan remains available; final close still requires `cao done`.
For an accepted BMAD Direct Build route, finish every task in its bound SPEC Tasks & Acceptance sections; `--no-plan` only means no separate plan file. Bind related sprint items explicitly; unrelated historical project sprints do not belong to this Work merely because their files exist.

### Progress and observed gates

Follow the selected Provider guide and installed native instructions. CAO profile and native route are separate: a direct native route does not downgrade CAO quality gates. Bind the actual outputs and preserve associated task IDs/files across later recordings. Run `cao sdd sync` at transitions when hooks are unavailable; source synchronization observes progress, not approval or completion.

Record meaningful slices with `cao checkpoint --step "<step>" --next "<next action>" --summary "<done and remaining>"`; record durable choices with `cao decision --decision "<choice>" --reason "<why>"`.

Only mark gates actually observed by the Agent with `cao gate satisfy --gate <gate> --evidence "<what was done>"`; inspect `cao gate show`. Verification/tests/security and `sdd_acceptance` derive from their real configured runs, never manual satisfaction. Human evidence binds the requirement hash and assessment revision.

## Exit when

Every associated native task and applicable pre-verification review obligation is complete. Read completion guidance before formal verification; perform any later native Commit at its required close step.

## If blocked

Unresolved ambiguity requires clarification and fresh assessment. A stale requirement, route, approval or review requires its own recovery; never restart intake or shrink known execution scope to clear a gate.


## Execution diagnostics

CAO automatically retains task-scoped runtime facts. Use `cao runtime status`,
`events`, `runs`, and `recover --check` to inspect interruptions; continue to
record progress through checkpoint/decision rather than writing JSON. Read
[runtime-records.md](runtime-records.md) for log limits, sources, and recovery
semantics. Runtime facts never replace verification or approval contracts.

New Work follows the [native lifecycle](native-lifecycle.md): native reviews/tests/acceptance remain implementation activities. Complete native duties, bind actual reports, check conformance and run the project baseline. Only legacy contract-1 Work configures a separate task acceptance executor before review preparation.

Implementation artifacts may be registered incrementally with `cao evidence attach --kind <kind> --path <native-artifact>`. These are process declarations, including failed/unknown outcomes; they do not grant completion. See the continuity section in [Work intake](work-intake.md) before transfer.

For request switching, strictly read-only previews, process evidence archives and run recovery, follow [Task continuity](task-continuity.md).

## Project architecture Skills

Before planning, scaffolding or business implementation, inspect `cao project
architecture show --scope <scope>`. Read every returned Skill path, including
inherited root rules. Use accepted package identity and scope paths. For missing
rules follow [architecture selection and adoption](project-architecture.md).
Do not infer DDD merely from Spring Boot. Plans must place files by responsibility;
provider review must cite applicable ARCH rule IDs and assess semantic boundaries.
Resume, switching and child agents preserve the Work architecture binding. Changed
rules require reviewed `project bind --refresh`; never reset Work progress.
