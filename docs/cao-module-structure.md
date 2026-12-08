# CAO Python module boundaries

`scripts/cao.py` is the source-checkout entry point and a compatibility facade.
It reexports the original function objects, constants, and policy helpers so
existing `from scripts import cao` callers continue to work. Argument parsing,
dispatch, restart checks, and error rendering live in `cao_cli.py`. The console
entry point remains `scripts.cao:main`.

New implementation code should import the owning module directly. Do not add
business logic to the facade, import it from implementation modules, forward
its mutable globals, or load source text into a shared namespace.

## Responsibilities

All filenames below are relative to `scripts/`.

| Module | Responsibility |
| --- | --- |
| `cao_defaults.py` | Shared configuration, provider catalog, and execution profiles |
| `cao_runtime.py` | JSON/configuration helpers, repository discovery, identifiers, transaction decorators |
| `cao_snapshot.py` | Source, rule, and verification fingerprints |
| `cao_work_store.py` | Authoritative Work Items, revision checks, index recovery, audit event outbox |
| `cao_requirements.py` | Requirement discovery, evidence, numbered documents, requirement commands |
| `cao_provider_workflows.py` | Provider-owned paths, native Skill discovery, entrypoint validation |
| `cao_language.py` | User language and native provider language files |
| `cao_instructions.py` | Installed resources, project instructions, host adapter setup |
| `cao_providers.py` | Provider discovery, prerequisites, installation, host detection and integration selection |
| `cao_path.py` | Execution profiles, risk minimums, assessment and gate commands |
| `cao_plans.py` | Scoped native task plans and aggregate completion observations |
| `cao_artifacts.py` | Artifact references, confirmation, refresh, and commands |
| `cao_native_sync.py` | Native state reconciliation, route approval, implementation guards |
| `cao_completion.py` | Evidence freshness, acceptance inputs, completion decisions and recovery instructions |
| `cao_guidance.py` | Ordered prerequisites, next actions, rendered context, resume payloads |
| `cao_sessions.py` | Session observation, activity, registration, handoff history |
| `cao_bootstrap.py` | Initialization, bootstrap, host setup commands |
| `cao_workflow_commands.py` | Native workflow selection/execution/completion, spec binding, review commands |
| `cao_verification.py` | Verification configuration, lock-free execution, guarded result commit |
| `cao_work_commands.py` | Work start/resume/checkpoint/block/reopen/done and inspection commands |
| `cao_tool_policy.py` | Tool effects, shell classification, protected paths, setup write exemptions |
| `cao_host_events.py` | Host lifecycle events, session observation, mutation decisions, hook output |
| `cao_cli.py` | CLI argument tree, handler dispatch, restart barrier, error output |

The existing `route_input_commands.py` and `sdd_acceptance_commands.py` import
specific domain functions instead of receiving the entire CLI module as a
service locator. The Dashboard also imports the owners directly.

## Dependencies and state

Configuration/defaults and persistence remain below orchestration. Higher-level
command handlers compose the domain modules. Some feedback paths (for example,
plan observation invoking native reconciliation, or native synchronization
requesting current guidance) use explicit function-local imports to avoid
import-time cycles. Fresh-process import tests ensure no module relies on the
facade having been imported first.

The extraction preserves command options, defaults, handler selection, JSON
responses, decorators, state paths, verification anchors, and audit durability.
State mutations still go through `cao_work_store.py` and the existing
`state_store.repo_transaction` lock. Verification and native external commands
retain their original prepare/execute/commit lock boundaries.

The shell policy must identify `scripts/cao.py` as the trusted entry script.
Moving `_readonly_tokens` must not grant that exemption to its new module.
Source resource lookup continues to resolve the same repository root, and the
wheel includes all modules through the existing `scripts` package.

## Tests and mocking

Patch the dependency where the caller looks it up. For example, inject a runner
failure with `patch("scripts.cao_verification.run_script", ...)`, or a persistence
failure with `patch("scripts.cao_work_store.save_json", ...)`. Replacing a facade
export does not replace the owning module's globals. For a function-local import,
patch the exporting domain module. Prefer temporary environment fixtures when
host detection must agree across multiple consumers.

`tests/test_cao_module_boundaries.py` checks function-object compatibility,
independent imports, the facade boundary, and trusted script classification.
`tests/installed_package_smoke.py` imports the responsibility modules from the
installed wheel and exercises provider/host flows outside the checkout.


Runtime recording is separate from `cao_runtime.py` (configuration/general CLI
utilities). `runtime_store.py` owns safe fact persistence and quotas;
`runtime_logs.py` owns incremental redaction and bounded streams;
`runtime_execution.py` integrates controlled execution and owner locks;
`runtime_host.py` handles best-effort observations and call routing;
`runtime_queries.py`, `runtime_retention.py`, and `runtime_commands.py` implement
queries, disposable projection rebuilding, explicit pruning, and CLI registration.
None decides gate acceptance. See [runtime-records.md](../references/runtime-records.md).

## Native completion lifecycle

`lifecycle_contract.py` owns contract-2 native evidence binding, pre-verification
process checks and completion precedence. `native_completion.py` aggregates
provider completion; `native_reports.py` reads original result declarations and
runner logs. `evidence_domains.py` owns exact invalidation manifests and declared
native dependencies; `completion_repairs.py` bounds retries of unchanged failed
bindings. `lifecycle_migration.py` owns read-only preflight, checkpoint migration
and rollback. `lifecycle_guard.py` protects persisted authority, interrupted writes
and recovery with quarantine. Legacy executor logic stays in `sdd_acceptance_*`;
new Work never requires that executor. CLI, host and dashboard consume the shared
lifecycle policy.

`native_review_navigation.py` separates the initial native Implement action from
closing review obligations. It changes navigation only while no review ticket
exists and native state still permits implementation; verification stays strict.
`review_progress.py` projects evidence into shared read-only phases for status,
diagnostics and closing obligations. It does not call submission validation or
execution guidance; this prevents receipt/navigation recursion.

`review_packages.py` generates policy-derived input instructions and launch
preflight. `review_observation.py` records immutable output events and temporal
qualification; `review_resume.py` selects and recovers those sources.
`review_resolution.py` creates route-ready repair reports, while
`review_report_validation.py` provides read-only checks through the same domain
submit/resolve validators. `review_diagnostics.py` owns shared field diagnostics.
`native_execution.py` captures immutable per-run reports and request selectors;
`native_host_execution.py` shares monotonic execution ordering with the CLI.

`review_report_registry.py` owns editable report identity, exact output paths and
explicit legacy adoption. Snapshot consumers use the same registry independently
of current report contents. `review_guidance.py` formats resolved argv/purpose
steps without granting evidence authority. `native_execution.explain_receipt`
is the common read-only receipt admission explanation; `receipt_matches` keeps
its boolean compatibility API. Completion, repair and agent views consume that
explanation rather than implementing separate freshness rules.

`review_report_editing.py` applies optimistic, atomic semantic report patches and
derives mechanical evidence references. `review_amendment.py` validates explicit
judgment revisions while retaining immutable triage and reviewer identity.
`cli_output.py` bounds agent presentation independently of stored evidence.

`implementation_handoff.py` binds literal native implementation dispatches to
actual host-observed children, preserving route/intent/contract and single-writer
boundaries. `implementation_recovery.py` projects partial tool effects and current
baseline changes into bounded diagnostic context; it never grants gate authority.
`runtime_host.py` retains bounded repository-relative effect targets without source
contents. Pi supplies actual assistant/settled outcomes without inferring who cancelled.

`request_binding.py` associates host-observed input references with requirements
and retains explicit rebinding history. `startup_request.py` retains installation
recovery candidates and actual provider-reload reception contexts; it is not a
latest-prompt task selector. Cross-session source reuse requires that observed
reload or a matching current-generation handoff reception, not just the same host.
`setup_navigation.py` selects compatible initialization conveniences from accepted
technology and preserves existing identity answers, separately from architecture rules.
`spec_diagnostics.py` locates unresolved native business details as advisory warnings,
without replacing native clarification/approval. `child_context.py` provides read-only
assigned-task views before bootstrap/status/next can attach or load coordinator context.
`session_continuation.py` handles explicitly declared per-turn execution intent
and at most one initial-implementation navigation correction. It never grants
native gates. Pi supplies genuine user-turn identities and compaction/wait/abort
observations; host event code restores current navigation after compaction.

- `project_installation.py`: runtime release-file installation, manifest validation and project-local entry routing.
- `sdd_review_records.py`: coordinator-reported metadata/results, immutable history and legacy migration; no execution authority.

`orchestration_policy.py` owns explicit coordination-policy version selection, read-only migration preflight, durable migration/rollback and CLI registration. It does not change evidence lifecycle contracts or rewrite historical facts.
`runtime_conflicts.py` normalizes recorded running/unknown writer facts and evaluates target conflicts; provider instructions and active session labels never grant process-liveness authority.

`checkpoint_records.py` owns checkpoint request identity and coordinator event envelopes; `json_inputs.py` owns bounded JSON file/stdin transport, without reference authority.
`native_evidence_mapping.py` reads original native sources and explicit JSON pointers into evidence observations; it shares criterion coverage with `native_reports.py` and never creates execution receipts.
`derived_evidence.py` owns exact managed output registration and immutable judgment revisions under `.orchestrator/evidence/`; it never registers arbitrary pre-existing product inputs as outputs.
