# Create or resume Work

Contents: Enter when; Execute; Technology clarification; Progress and durable choices; Sessions and transfer; Exit when; If blocked; Continuity snapshots and process evidence.

## Enter when

Bootstrap reports `select`, or an existing Work must be resumed. Never repeat intake merely because a session or agent changed.

## Execute

Fill the actual request in a newly allocated CAO requirement before `cao start`.
An untouched numbered template is rejected with `REQUIREMENT_CONTENT_REQUIRED`;
edit that same file and retry. An existing task with this defect keeps its Work
and needs reviewed reanchoring after the description is filled, not new intake.
Explicit credential/authentication statements in the requirement body add a
security minimum during path assessment even if the Agent omits the risk flag.

1. Inspect `cao list` and `cao requirement list`; use the existing applicable Work/requirement.
2. Resume with `cao resume --host <host> --session <real-session-id>`. Reactivate suspended work with `cao resume --work <id> --reactivate`, then resolve blockers. Do not invent missing runtime IDs.
3. Before adding technology choices to a new requirement, apply the technology clarification flow below. For a new inline requirement, run `cao requirement next-id --title "<short title>"`. Fill the returned numbered path under `.orchestrator/requirements/`, then run `cao start --requirement <returned-path>`.
4. If a requirement file already exists, including a native SDD requirement, use that file directly. Do not create a duplicate or move it solely for CAO. Provider output directories being writable is not a direction to create a second intake document there.
5. Use `--title` for readable Work titles when native filenames are fixed (e.g. `SPEC.md`). Save project context first; empty runtime products must complete project setup/check before start; existing products reuse actual entries and legacy plans as applicable.
6. Rerun bootstrap after start/resume. Complete an empty product's controlled project setup without a temporary Work. Business writes require active Work; existing Work preparation follows its own checks. CAO requirement intake and provider-native outputs stay writable without Work; direct managed-state edits remain denied. Never move product code into native outputs to bypass the guard.

### Technology clarification before planning or scaffolding

Restore the current Work, original user instructions, recorded decisions and handoff first. Restarting a host does not erase confirmed choices or authorize new ones. Choosing BMAD/OpenSpec/Spec Kit chooses a process, not a product language or framework.

| Available evidence | Next action |
| --- | --- |
| User explicitly specified a choice | Use it; ask only about remaining material choices. Specifying Java does not also select Spring Boot, Maven or a database. |
| Existing product manifests/source/tests establish a stack | Preserve it and cite actual paths. Ask before a material change. Host assets, SDD installations and files generated for this request are not evidence of an established product stack. |
| User explicitly delegated selection, e.g. “你来选” | Choose within the delegated scope and record the original wording. “继续”, restarting and selecting an SDD provider are not delegation. |
| Agent recommendation, unknown choice, or unsupported “confirmed” label | Mark pending. Ask one bundled question with a concrete recommendation and wait for the answer. If unable to ask, report `TECH_STACK_CLARIFICATION_REQUIRED` and stop stack-dependent planning/scaffolding/implementation. |

Example: “这是新项目。技术栈是否有要求？建议 Java + Spring Boot + Maven + JUnit 5；可以采用这套方案，或由你指定，也可以明确授权我选择。” Adapt the recommendation to actual needs; do not ask again about confirmed choices or require an exhaustive list of minor implementation details.

An Agent-written requirement, native SPEC, POM or decision cannot turn its proposal into user authorization. Keep relevant project choices pending and complete project setup before product Work start; do not finalize a technology-dependent architecture, generate scaffolding or implement against an unconfirmed choice. Preserve native formats; no extra CAO artifact is required.

Before creating new Work, complete project scaffold preparation and actual project verification checks; plan-only is insufficient. Existing active Work repairs its baseline without restarting intake. Save authorized project choices before Work with `cao project context set`; use observed user evidence IDs or established product paths from `cao project inspect`. See [Project context](project-context.md). Work decisions remain local implementation choices, never the project technology source. A pending proposal stays pending in the requirement/handoff. Recover original evidence for unsupported old “confirmed” notes instead of assuming approval or restarting intake.

### Progress and durable choices

After completing a meaningful slice, update CAO:

```bash
cao checkpoint \
  --step "<current step>" \
  --next "<specific next action>" \
  --summary "<what is complete and what remains>"
```

Record durable architectural or product choices immediately:

```bash
cao decision --decision "<choice>" --reason "<reason>"
```

A blocker that prevents useful continuation should be explicit. Use `--suspend` when the work
should leave the active slot:

```bash
cao block --reason "<why blocked>" --suspend
```

### Sessions and transfer

Use `cao sessions list` and `cao sessions show --id <id> --host <host>` to inspect runtime Session records. Session state is stored only in `.orchestrator/sessions/`; Work Item progress remains in the Work Item file. A stale activity label does not mean the Session has ended.

Host adapters create Sessions automatically, but only when the adapter is actually installed. `cao bootstrap`
and `cao start` therefore attach the runtime Session as a fallback whenever the host and its native session id
are visible to the process (`CAO_HOST`, `CLAUDE_CODE_SESSION_ID`, `CODEX_THREAD_ID`, `PI_SESSION_ID`). If those
are absent, CAO records nothing rather than inventing an `unknown` Session. Prefer `cao resume --host <host>
--session <id>` so the Session is bound explicitly.

Stop/turn_end may save a Handoff but do not end a Session; before_settle normally only reminds. Pi supports one explicitly scoped correction as described in [Task continuity](task-continuity.md#observed-request-sources-and-compaction). Actual session_end
(or distinct subagent_stop) ends it. Claude Code uses SessionEnd and Pi 1.1.0 uses session_shutdown;
Codex has no verified native exit hook. Missing native IDs report diagnostics, never a shared default Session.
For an intentional transfer, create an explicit handoff; on actual exit add `--end-session` if needed:

```bash
cao handoff --session <id> --host <host> --reason "transfer to another agent"
```

Every handoff is retained as an immutable history record. Inspect history with `cao handoff list`
and a specific snapshot with `cao handoff show --id <handoff-id>`. The next Agent should consume the
latest handoff through `cao resume` rather than rebuilding context from chat history. Switching hosts
does not create a new Work Item.

## Exit when

The current Work and handoff are loaded. Continue from its state, decisions, blockers and next action.

## If blocked

For a missing explicit requirement path, restore/create that intended file; do not guess another path. Use the recovery guide for actual scope changes.

### Continuity snapshots and process evidence

New handoffs use version 2 and retain the recorded native route, scope, workflow,
review/completion references, current requirement observation and Git location.
A handoff is historical context, never permission to overwrite current Work or
claim native completion. Resume/context shows bounded completed/pending lists,
handoff identity, omitted counts and the exact command to inspect its full record.
A suspended Work may be inspected without reactivating it.

During native implementation, preserve original artifacts incrementally:

```bash
cao evidence attach --work <id> --kind test --path <native-report>
cao evidence attach --work <id> --kind handoff --path <native-handoff>
cao evidence list --work <id>
```

Attachments are declarations at attachment time. They can retain failed or
unrecognized outputs and never grant gates. `--unit` is a descriptive native
reference, not verified scope coverage. Changed or missing original bytes appear
in evidence listing; the original hash is retained. Complete the native workflow
and use the existing `cao lifecycle bind --report ...` for final admission.

For request switching, strictly read-only previews, process evidence archives and run recovery, follow [Task continuity](task-continuity.md).

### Clarification without intake loops

CAO assesses initial scope/risk and binds the original request; SDD owns detailed
business clarification and planning. A short request alone is not a reason to
finish all provider discovery in CAO. Use major-ambiguity only when an unresolved
choice prevents a safe route/scope decision. Once that choice is resolved,
reassess without major-ambiguity and continue at the provider's native step.
Never silently shrink the user request to avoid a gate.

Do not edit an already bound requirement in place when incorporating answers.
Write a separate candidate, run `cao amend --work <id> --requirement <candidate>
--request <original-request> --check`, inspect the result, and apply with
`--apply --expected-token <expected_token>`. Storage revisions can advance during
host tool observations; do not predict revision increments or bypass hooks.
An actual changed business-state token requires inspection and a new preview.
The new requirement invalidates affected evidence and requires fresh assessment.

## Keep design in the selected native workflow

After selecting BMAD, clarify and design through that workflow and write the real native SPEC. Generic brainstorming may inform thinking without requiring duplicate docs/superpowers output. Create/select the Work before nonexempt writes. Include every confirmed behavior and constraint in native Intent and Implementation Notes, even for compact oneshot work. Extra user-requested documents require existing write permission and a confirmed successful write before reference; a rejected write requires repairing the named condition. No generic design directory receives a write exemption.
