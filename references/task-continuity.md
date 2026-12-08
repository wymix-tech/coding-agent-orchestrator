# Task continuity and evidence transfer

Contents: Requests; Checkpoints; Recovery; Interrupted implementation; Switches; Evidence; Host coverage.

## Requests

“Continue” resumes the current Work. A question or status request is not a new
requirement. For a new request with unclear priority, offer three choices:
suspend/switch, queue as todo, or amend current scope when related. Honor an
explicit user choice immediately; do not ask again. Record the user's request
and the chosen action. Relatedness alone is not authorization to expand scope.

```bash
cao start --defer --requirement <filled-request-file>
cao list --status todo
cao switch --to <work-id> --check
cao switch --to <work-id> --reason "<chosen priority>"
```

Queueing does not run native workflows or occupy the active slot. Activation
checks current project preparation, provider/restart readiness and unresolved
blockers. For actual requirement changes prepare a candidate document, then:

```bash
cao amend --work <id> --requirement <candidate> --request "<original request>" --check
cao amend --work <id> --requirement <candidate> --request "<original request>" --apply --expected-token <expected_token>
```

The original document bytes and Work history remain in the operation journal.
Changed requirements are never silently adopted by `start --replace`.
The preview token binds the candidate bytes and business state; host observation
revisions alone do not invalidate it. If the source was edited in place, explicit
amend can recover the retained anchored original; legacy Work without retained
bytes needs its exact original restored from an audited source. Provider selection remains explicit.

## Checkpoints

For a retryable main-session checkpoint, supply `--event-id <request-id>`.
The ID is scoped to its Work: identical retries do not append notes again,
and changed content under the same ID is rejected. Recording failures return
the event ID and a retry instruction; they never certify completion.

Under `provider-owned-v1`, an explicit observed pause intent is stored on the
Work before updating session continuation metadata. It survives session changes
and questions. An explicit current-user execute intent can clear it; merely
inspecting/resuming context cannot. This records user intent, not termination
of an outstanding process. Activation and continuation use actual running or
unknown writer facts; an active child session label alone is not a live writer.

SDD remains the native task authority. CAO coordination items do not mark native
tasks done. Inspect source-qualified native unit IDs using `resume --check`.

```bash
cao checkpoint --summary "<done and next>" --unit <native-unit-id> --read <required-file>
cao checkpoint --item "<coordination item>"
cao checkpoint --resolve <item-id>
cao checkpoint --cancel <item-id>
cao handoff --reason "<transfer reason>"
cao handoff accept --id <handoff-id> --work <id> --host <host> --session <real-session-id>
```

Handoff v2 captures actual product/requirement observations, native unit/source
references, provider Skill hashes, evidence domains, unresolved runs and workspace
location. `capture_complete: false` and source diagnostics mean information is
missing. Reception records are observations, not approval or proof of understanding.
Old handoffs remain readable; their missing fields are never fabricated.

## Recovery

`cao resume --work <id> --check` and `cao handoff --work <id> --check` are strictly
read-only. They do not repair indexes, guards, outboxes or native files. A prepared
state guard must first be resolved by the existing explicit lifecycle recovery.
Normal resume diagnoses unresolved runs before session attachment. Contract 2 also blocks a new verification while its previous run remains unresolved; contract 1 keeps its historical executor semantics until explicit lifecycle migration. It never
invents a host session ID, replays an unknown side effect or turns a projection
into a passed result. Completed Work stays historical until explicit reopen.

```bash
cao runtime show --work <id> --run <run-id>
cao runtime finalize --work <id> --run <run-id>
cao runtime cancel --work <id> --run <run-id> --reason "<why stop>"
```

Finalize only commits a complete controlled verification receipt and its sealed
admission candidate after rechecking identity, command receipts, generation,
sequence and inputs. It never executes commands. Legacy acceptance/host-only
runs lacking this evidence remain diagnostic and require actual inspection/new
execution through their native protocol. Cancellation is cooperative: the live
executor cleans its own process group; a request is not proof of termination.
Unknown/remote owners are not killed by PID. After inspecting an abandoned contract-2 run, use `runtime abandon --run <id> --evidence <inspection-file> --reason <basis>` to preserve outcome_unknown, fence late results and permit a new attempt; this is an inspection declaration, not proof of termination.

If an observed host tool has no matching completion, inspect actual artifacts
and processes. After establishing the result, record the inspection with
`runtime settle-effect --work <id> --host <host> --session <session> --call <call>
--evidence <inspection-file> --reason <basis> --resolution observed-complete`
(or `observed-stopped`). This is explicitly an agent declaration, not a process
receipt or gate approval. Never declare an active process stopped merely to switch.

### Interrupted implementation

Host interruption/recovery context separates tool-reported successful targets,
failed/unfinished calls with unknown side effects, and current files confirmed
against the existing Work-start or Git baseline. A failed tool may already have
changed files. No final output never means no changes. Baseline changes may
include other writers and do not establish which child caused them. NO_VCS uses
the retained Work-start baseline; missing baselines, disabled observations,
quotas and scan/window limits are disclosed, never reported as a clean tree.

Inspect actual files and the existing child/plugin status before resuming the
approved native task. An active Session is not a live-process certificate; a
failed parent tool result is not a child shutdown receipt. Do not launch a second
writer, replay unknown effects, reset the Work or automatically roll back partial
changes. Preserve the original request, approval and native evidence boundaries.
The last recorded verification is historical until its freshness is rechecked.
Diagnostic recovery summaries grant no test, review, acceptance or write rights.
Calls present only in an interrupted assistant response are unconfirmed metadata,
not tool-start facts; their paths never establish that execution occurred.
Use `cao runtime events --work <id> --limit 20` for paged original observations.

If the implementation launch returned/was interrupted before any child could be
observed, inspect the plugin run and actual files, then explicitly record:

```bash
cao runtime settle-launch --work <id> --host pi --session <coordinator> --call <launch-call> --resolution observed-stopped --evidence <inspection.json> --reason "<actual checks>"
```

The JSON inspection uses the same host/session_id/tool_call_id/resolution and
observations fields as settle-effect. This preserves an agent declaration, not
process termination or completion proof. A known active child cannot be declared
stopped this way. The command does not execute a retry; unfinished child effects
still require their own inspected settle-effect resolution. Existing completed
tool calls keep settle-effect's already_resolved behavior.

## Switches

`start --replace` uses the same recoverable switch service. It validates targets
before suspending the source and writes a handoff. Known live/unknown source
runs and uncompleted host effects block switching. Resolve or wait first.

An unfinished journal blocks business writes and normal Work mutations. Recover
with `cao switch recover --operation <id>`. The engine validates journal intent,
all involved Work before/after states and captured product/config inputs before
finishing missing writes. Unknown concurrent changes cause a conflict, never an
overwrite. Prepared operations whose inputs remain unchanged can be inspected/aborted with `cao switch abort --operation <id> --check` and then without `--check`; applying operations must be recovered. Do not delete the journal or state lock. Late results stay attached to
the original task; old sessions must explicitly reattach before new task writes.

The default is one active Work in a shared workspace. Handoffs record dirty files
and fingerprints; returning to A after B requires reviewing the input differences.
No automatic stash/reset, branch overwrite or code push is performed by CAO.
Managed worktree isolation remains the separately planned optional P6 enhancement.
Stop old unsupported CAO writers before adopting this protocol; guards are not an
operating-system filesystem sandbox.

## Evidence

```bash
cao evidence attach --kind test --path <original-native-report> --unit <native-unit-id>
cao evidence attach --kind fix --path <original-fix-report> --supersedes <old-evidence-id>
cao evidence list --limit 50 --cursor 0
cao evidence show --id <evidence-id>
cao lifecycle bind --evidence <id> --evidence <id>
```

Artifacts stay in their native format. CAO retains original report bytes in a
content-addressed archive and immutable metadata whose digest is bound by Work.
`show` returns small archived bodies as base64, including after source overwrite. Large bodies are omitted from console output; use `--output <new-provider-file>` to export the original format without overwriting an existing file.
Old declarations without retained bytes report historical content unavailable.
Executable source files are not excluded from product verification inputs.

`--session/--host` can bind a real producer (including a no-shell reviewer whose
coordinator attaches its output); `--run` requires an existing generation-matched
runtime receipt. Without those sources the attachment remains an agent declaration.
Use `--tool-call` with the real producer session to correlate an observed native tool result, or `--attempt` for an explicitly declared native attempt ID. Late reports for suspended Work may be attached with `--historical`; these entries cannot grant current completion. The attachment-time input fingerprint is never called an execution-time snapshot.
Final selection rechecks inputs and current original reports; later unresolved
failures cannot be hidden by choosing an old success. Process registration grants
no gates. Finish all native duties, bind actual completion evidence, check
conformance, run project baseline verification and then close Work.

## Host coverage

Pi supports its installed `session_before_compact` event; CAO saves a handoff
before compaction. Existing Session/turn/tool events remain supported for Pi,
Claude Code and Codex. Hosts lacking a compaction event use explicit checkpoint,
handoff and resume; no imaginary hook capability is advertised. Automated host
fixtures and installed CLI smoke are separate from real model/provider dialogue.

## Project architecture Skills

Before planning, scaffolding or business implementation, inspect `cao project
architecture show --scope <scope>`. Read every returned Skill path, including
inherited root rules. Use accepted package identity and scope paths. For missing
rules follow [architecture selection and adoption](project-architecture.md).
Do not infer DDD merely from Spring Boot. Plans must place files by responsibility;
provider review must cite applicable ARCH rule IDs and assess semantic boundaries.
Resume, switching and child agents preserve the Work architecture binding. Changed
rules require reviewed `project bind --refresh`; never reset Work progress.

## Switch diagnostics and invocation identity

Trusted CAO control invocations use lifecycle records rather than ordinary
pending product effects. Absolute installed launchers follow the same recognition
rules as the tool gate. Compound commands containing product operations still
retain their effects; a basename alone does not establish trust.

A switch invoked through host hooks retains its observed coordinator identity
for the transaction. Without that context use `--host <host> --session <native-id>`
or an existing host session environment identity. Multiple invoking candidates
require an explicit choice. Idle sessions alone never establish the caller.
All supported shell tool aliases use the same trusted-launcher parsing, including
`exec_command` and `shell_command`. Both `--to <id>` and `--to=<id>` work in a
compound control command such as `cao status && cao switch --to=<id>`. Global
JSON presentation flags may precede or follow the command. The observed working
directory and explicit `--repo` select the project; another project's command
does not rebind this project's session. Expired invocation context requires an
explicit `--host/--session` instead of silently omitting the session binding.
Source suspension, target activation and session binding share the recoverable
operation. Do not end the coordinator session before switching. Old results keep
their original start-time Work binding.

Inspect exact pending calls with:

```sh
cao runtime effects --work <source-id> --pending --limit 20
cao switch --to <target-id> --check
```

`runtime status` also includes pending-effect counts. An ended session does not
prove a call stopped. A known live execution must finish or be cancelled using
its actual executor/plugin capability. An unknown legacy call requires explicit
inspection; no arbitrary test log can settle it. `settle-effect --evidence` now
requires a JSON inspection record matching `host`, `session_id`, `tool_call_id`,
`resolution` and a nonempty `observations` string describing the exact checks.
The record is an agent declaration, not a process-termination certificate or
passing execution receipt. Already finished/settled calls return
`already_resolved` without changing state.

A blocked switch returns structured JSON even when every prior Work is suspended
and no source Work is active. Its next step follows the first actual blocker:
requirement reconciliation, project preparation, SDD installation, host restart,
runtime run inspection, exact host effects, or active child sessions. Inspecting
host effects is only relevant when that is the recorded blocker.

Switch/handoff previews and handoff creation show bounded summaries by default.
Use `--full-json` to inspect complete snapshots; full durable handoffs and operation
journals retain original manifests. Default overflow navigation uses a complete
bounded `next --work <id>` command, not an automatic full-state dump. A status for
non-active Work retains that selected identity. Child bootstrap/status/next always
show only the observed assignment, even with `--full-json`; this is navigation,
not a way to acquire coordinator or write authority. Installation files and unrelated historical
files may remain in conservative freshness manifests; hiding them in the summary
does not remove them from evidence or silently relax invalidation rules.

Native design continuity: keep confirmed requirements and design in the selected provider's actual SPEC; generic brainstorming does not require a duplicate design artifact. Before referencing extra documents, verify their successful writes under current permissions. Required context must exist inside repository boundaries; ordinary prose references remain diagnostics. Recompute the current action after routing instead of retaining a planning-only restriction.

### Observed request sources and compaction

Prompt guidance exposes the current host-observed `user-...` source ID. Select
its actual development request with `cao start --requirement <file>
--request-source <id>`. A status question is not the original development
request. Installation recovery retains its original source across restart only
when a pending provider restart was actually acknowledged by the new primary
startup/reload session. Same-host identity, resume/new-session events and “continue”
alone do not establish reception; explicit `--request-source` uses the same check
as the default recovery branch. Consumed pending requests cannot be reused this way.
Legacy/unbound file starts retain `requirement-file` provenance instead of
consuming an unrelated pending message.

A received handoff can preserve the original source only for the same Work,
requirement, current execution generation and active primary receiving session.
The association retains the original owner and separate reception identity. This
is source provenance, never continuation intent, scope change or native approval.

Repair an association through `cao request bind --work <id> --source <id>`.
Use the current host session environment, or explicit `--host <host>
--session <native-session-id>`; sources from unrelated sessions are rejected.
The command retains prior associations and does not amend requirement scope.

After selecting the Work and understanding the latest user instruction, declare
its current execution scope with `cao request intent --work <id> --source <id>
--intent execute` (or `plan`, `query`, `pause`). The source must be the current
observed input in the same primary session and real user turn. This is an
agent declaration about continuation only, never user approval or gate evidence.
Use execute only for an actual request to implement/continue the existing task;
unknown intent and any question/pause must not be labeled execute. A new user
input or an observed question answer invalidates the prior declaration; declaring again does not reset the
one-correction-per-turn budget. A later “continue” may refer to the existing
request, but never grants new scope or approval.

Pi restores current Work navigation after successful compaction. Summaries and
old preparation restrictions are background; current user instructions and
current domain action determine what happens next. Normal unfinished Work only
produces a reminder. A real user turn explicitly declared execute may receive
one continuation after a route transition or compaction, only during initial
native workflow and with no waiting question, actual writer conflict,
pause, blocker or abort. An active child label alone does not establish process liveness. Missing host capability or turn identity falls back to the
reminder. Automatic retries and compaction do not create a new user turn.

For a completed Work, the current continuity view gives the historical completion
result and no further native action. Repeating `cao done --work <same-id>`
acknowledges `already_completed` without rerunning checks or closing again.
This acknowledges the original result; it does not certify later filesystem
changes. Use explicit reopen or a new Work for further product changes.
