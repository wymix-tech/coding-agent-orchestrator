# Process conformance and project knowledge

Contents: [Review preparation](#native-review-preparation-and-recovery) · [Knowledge](#optional-knowledge-collection)

SDD providers own functional code review. CAO checks their declared process,
artifacts, approvals, scope and current evidence. Review records remain descriptive and do not satisfy technical gates.
Native SPEC approval and design evidence satisfy only their corresponding gates.
Unmapped requirements (including security-specific requirements), verification and
acceptance remain required. Never turn an absent or stale native result into a pass.

Use `cao conformance show --work <id>` for the current requirement/evidence matrix,
including ownership, contract sources and blockers. `cao conformance check` exits 2
when blocked. Required artifacts must exist and contain content. The contract is
computed from current lifecycle/provider declarations; stored summaries are not
completion authority. Completion uses the same evidence checks.

For new Work, follow the [native lifecycle](native-lifecycle.md). Conformance checks
precede formal baseline verification and have no dependency on a future run.

## Review records

SDD and Host own review execution. In the main session announce planned metadata and record actual results using [SDD review records](sdd-review-records.md). Review status never grants or blocks CAO execution, repair, verification or completion.

## Optional knowledge collection

Knowledge collection may follow reported SDD reviews and task
completion. Starting a Work retries pending collection. Knowledge never supplies
approval, acceptance or completion authority; failure is recorded as `pending` and
can be retried with `cao knowledge refresh` without reopening completed Work.
Run `cao knowledge configure --enabled false` to disable collection/context use.

Commands: `cao knowledge collect --work <id>`, `cao knowledge list --work <id>`,
`cao knowledge show --id <id>`, and `cao knowledge refresh`. Inspect CLI `--help` for
candidate import and inactive-record options. External candidates stay inferred,
Work-scoped suggestions; a model statement cannot create project authorization.

The bounded atomic store at `.orchestrator/knowledge/store.json` records source
paths/hashes, scope, authority and origin Work. Accepted project configuration and
verification commands are observed project facts. Approved frozen constraints remain
Work-scoped; code-map file entries may be project-scoped. Changed or unavailable
sources become stale, contradictory current facts become conflicted, and neither is
injected as active knowledge. Context excerpts are bounded and checked against their
sources on read. Knowledge files do not become part of the reviewed product snapshot.

This first implementation uses existing lifecycle contracts for all providers and
adds explicit native evidence mapping/dispatch for BMAD. It does not infer arbitrary
new provider contracts or promote candidate summaries automatically.
