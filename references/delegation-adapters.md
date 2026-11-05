# Delegation belongs to the installed plugin

Pi does not supply a universal subagent or workflow protocol. CAO prepares
immutable reviewer prompts and validates observed independent sessions and
original outputs. A project explicitly selects its installed plugin contract;
registration alone does not prove installation, version, tools, isolation, or
execution success. Inspect the plugin's effective schema and child hooks first.

Use `cao sdd review prepare --external-session --instructions <native-file>`
for implementations that do not use the supported Markdown agent-definition
format. `--agent-definition` inspects that specific format, not every plugin's
configuration. Independent reviewers must still use the CAO host adapter.

`cao delegation register --manifest <repo-relative-json>` records a declarative
adapter. During pending review, use `cao delegation register --manifest-json '<contract-json>'`
to validate and save the same contract without a preparatory file write. The two
input options are mutually exclusive. Use a literal JSON argument with proper
shell quoting; pipelines, `/dev/stdin`, and `--manifest -` are not supported.
Do not invent plugin fields such as `operation: dispatch`: inspect the actual
installed tool schema. For a single-call tool, a match such as `agent: reviewer`
can identify the explicitly selected agent without adding unsupported fields.

`cao delegation show` lists registered contracts. Then use
`cao delegation launch --plugin <id> --agent <installed-agent> --work <id>` to
obtain the exact tool name and input to execute. It emits only unbound, running
review layers; retain existing bindings when resuming. All final outputs must
be collected before classification. CAO never silently launches a plugin.

Use `cao delegation schema` to inspect supported fields and
`cao delegation validate --manifest-json '<contract-json>'` to validate a
contract without writing the registry. Validation confirms the adapter shape;
it cannot confirm that the named plugin is installed or that the declared
concurrency matches its actual host behavior.

This is an illustrative contract, **not a shipped or auto-detected Pi plugin**:

```json
{
  "version": 1,
  "plugin": "my-installed-plugin-version",
  "tool": "delegate_jobs",
  "match": {"operation": "dispatch"},
  "request": {},
  "tasks_path": "jobs",
  "prompt_field": "message.text",
  "agent_field": "worker.name",
  "blocking_path": "execution.mode",
  "blocking_value": "wait",
  "forbidden_task_fields": ["detached"],
  "result_fields": {"run_id": "job.handle", "session_id": "observer.session"}
}
```

Dotted paths address object fields. Another plugin may use `subagent`,
`args.tasks`, `task`, `agent`, and `async: false`; register those fields only if
that is its actual contract. Matching must be unambiguous. Explicit blocking
mode, frozen prompt bytes, and forbidden per-task overrides are checked before
review dispatch. Unregistered review transports fail with actionable guidance.
Script-only workflows cannot be represented by this data adapter; use observed
independent external sessions instead of guessing a script API. No plugin is
installed, enabled, or required merely because the host is Pi.

`cao delegation decode --plugin <id> --result <json>` maps returned identifiers
without binding them. A plugin run handle is not a CAO session ID. Attach only
independent sessions observed by the host, preserving original reviewer outputs;
a mapped ID or plugin-provided success flag never grants completion authority.

For a plugin that exposes one task per call, explicitly select `"task_mode":
"single"` and omit `tasks_path`. Each generated request places `prompt_field` and
`agent_field` directly in the request object. `delegation launch` returns a
`requests` list; execute the requests through that plugin's supported scheduling
and collect all final outputs. Use optional `max_calls_per_turn` (integer 1–32)
to configure a CAO adapter limit. When absent, CAO uses a safety default of 32
review launch calls per primary user prompt; this does not claim a plugin limit.
Validation and launch schedules report `limit_source` as `cao_configured_adapter`
or `cao_safety_default`. The pre-tool hook resets the count only on the next
primary user prompt, so restarting a review does not reset its budget.
Accepted launches reserve each work/layer/run/input ticket in the coordinator
session. Duplicate tickets remain blocked across prompt resets, coordinator
sessions and adapter changes; already-bound tickets cannot be relaunched.
A deliberately restarted review has a new ticket. Current product/intent inputs
must still match the prepared ticket before launch. Rejected requests spend no
quota. Reservations neither bind reviewer sessions nor prove execution success,
and generating launch requests is read-only. Host admission requires an observed
coordinator and reserves the ticket only after deciding to allow the call;
plugin prompt fields such as `content` do not turn an exact frozen review task
into a product patch. The launch response includes a
`schedule` summary. A batch schema remains the default and requires an explicit
`tasks_path`. Neither schema presumes a workflow facility.

`delegation show`, help, register, launch and decode are CAO control operations
and remain reachable during pending native review classification. Registration
never executes the plugin or classifies its review. Frozen prompts must be passed
verbatim; shortening them after a transport rejection invalidates their contract.

Register and inspect the adapter before creating review tickets when possible.
If registration is missing after tickets exist, use inline registration and retain
those tickets. Do not try alternate file writers, encodings, or repository roots
after a gate rejection. Restarting the host loads changed extensions but does not
register a delegation contract or bind a reviewer.

CAO appends a frozen input contract to every new layer prompt, including native
instructions that have no diff placeholder. It identifies the layer's exact diff,
required content reads and observed phases, authorized instruction files, frozen
product inventory, and permitted search roots. References to the current working
tree in native instructions mean that frozen diff. Blind prompts expose no product
inventory or source claims; edge source access remains gated by the observed diff
read and the native tracing order; gap inspection stays within its frozen product
inventory and declared search roots. A root search is not a substitute for reading
the listed inputs.

Both generated delegation requests and the pre-tool launch gate check the frozen
package before reviewer creation. Missing required files, unreachable authorized
inputs, impossible phases, or inconsistent prompt hashes return
`NATIVE_REVIEW_CONTEXT_PREFLIGHT` with the conflicting path or phase and reason.
Correct the package preparation inputs before launching. Adapters map only task
and transport fields; manual and external-session reviewers use the same frozen
`prompt_file` verbatim. Existing prompt packages retain their original bytes.

Review output continuity is keyed by CAO ticket and the observed reviewer session,
not by a plugin run ID or agent name. A plugin may return a new transport run ID
when resuming, but must preserve provable session identity. Resume tasks must name
the exact missing inputs and require rechecking and returning complete findings.
Do not restart a reviewer merely because a confirmation message followed findings.

## Frozen prompt transport

Use `delegation launch` to obtain the exact registered plugin request. A plugin
schema declaring a text `task` field does not imply support for `prompt_file` or
`task_file`; CAO must not invent those parameters or introduce another executor.
On a frozen prompt mismatch, the gate reports the prompt file, normalized
expected/actual digests and first differing line without echoing prompt content.
Recover the exact payload, preserving dates, paths and instructions. A rejected
payload consumes no launch reservation; a bound/reserved ticket is not relaunched.
