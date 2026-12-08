# Orchestration policy upgrades and recovery

New Work defaults to `provider-owned-v1`. CAO supports long tasks, switching, pause
and recovery; SDD/Host own implementation, native sequence and reviews. Record
checkpoint milestones and main-session review announcements/results. After native
completion, bind original evidence, run conformance, project verification and done.
Native stage labels, literal prompts, child registration and review outcomes are
not CAO execution permits. Required technical evidence remains real and current.

Use only the project's `.agents/skills/coding-agent-orchestrator/cao`. Preview
`cao project-install --repo PROJECT --host pi`, then apply with `--apply` and reload
Pi once. Installation does not migrate Work. Preserve completed history, including
old failures and unverified exceptions; do not reinterpret it as newly certified.

## Explicit policy migration

Policy migration is independent of `lifecycle_contract`. Missing policy means legacy;
unknown policy versions are errors. Only active/suspended Work can migrate.

```bash
cao orchestration preflight --work WORK
cao orchestration migrate --work WORK --check
cao orchestration migrate --work WORK
cao orchestration rollback --work WORK --check
cao orchestration rollback --work WORK
```

Preflight/check are read-only. Migration records the original Work, source fingerprints,
planned update and journal before controlled writes; it increments generation and keeps
progress, requirements, SDD state, failure records, unresolved runs and historical
exceptions. It does not mark evidence passed or resolve an outstanding process.
Completed Work stays on its existing policy. No bulk or implicit migration is performed.

If interrupted, retry the same migration command and Work: it repairs/reuses its journal,
not a new migration. Changed inputs or later progress produce a recovery conflict; inspect
actual current Work and sources rather than overwriting them. Rollback succeeds only while
source fingerprints and progress still match the recorded checkpoint. It preserves the
migration journal and uses a new generation; it cannot roll back product code or erase
later work. Repeat a failed rollback only after inspecting the reported conflict.

## Pause, actual conflicts and resume

For a real current host-observed user input, `cao request intent --work WORK --source
USER_SOURCE --intent pause` durably records pause before session updates. A status question
does not clear pause. A later authorized execute intent clears it; do not classify a
question or new scope as permission to continue. See [continuity](task-continuity.md).

Read/checkpoint/pause remain available during unknown writes. Before conflicting writes,
activation or final seal, inspect actual pending calls/runs across the project. An active
session label is not proof of a running writer. A late result stays with its original Work
and generation and can block another Work when it establishes an unresolved writer.

```bash
cao runtime runs --work WORK
cao runtime effects --work WORK --pending
cao runtime settle-effect --work WORK --host pi --session SESSION --call CALL \
  --resolution observed-stopped --reason "Actual inspection" --evidence -
```

The stdin inspection must match host/session/call/resolution and include nonempty
observations. Check actual process and files first; this is a declaration of inspection,
not a command to kill a process or a successful test receipt. Never replay unknown effects.

## Final evidence

Preserve native reports in place. `lifecycle bind --report PATH --mapping -` supplies
JSON Pointer interpretation without masking original failure, wrong identity or corrupt
references. Unknown stays unknown. Successful receipt hashes, scope and input freshness
are checked separately from declarations.

`lifecycle report-draft --log CAPTURED_LOG` creates pending gate/criterion checks in
`.orchestrator/evidence/WORK/GENERATION/EVENT.json`. `report-record --draft PATH --input -`
records actual judgments as a new immutable revision. Bind the returned path. Reports do
not change the product snapshot; code, tests and runtime configuration still invalidate it.
See [native reports](native-report-drafts.md). Missing/negative review records remain
informational and cannot replace required technical results or block tools by themselves.
