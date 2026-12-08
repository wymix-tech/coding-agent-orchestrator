# Receipt-backed native completion reports

## Provider-owned coordination policy

For `provider-owned-v1`, keep native provider reports in their original format.
After a successful captured native check, use the default managed draft:

Reuse a current receipt when it already proves the required checks. If capture
is still needed, use an existing configured verification wrapper. An unbound
command response includes `next_commands` with admitted invocations; select the
check that actually covers the duty. Keep machine-specific JDK/environment setup
in that project wrapper instead of rewriting the native SPEC to admit a spelling
of the same test. Capture once after the final repair and native completion.

Technical runner outputs such as `target/surefire-reports/` remain in their
original directories. Reference them through the captured execution and its log;
do not relocate them into the provider document directory to satisfy binding.
Direct XML binding is not a supported replacement for an execution receipt.
Failed checks and changed inputs still require repair or a fresh capture.

Under `provider-owned-v1`, native task wording may change during SDD. CAO retains
the observed baseline and revisions without stopping native synchronization.
At final acceptance, a removed/reworded source item still needs an explicit
mapping to the actual native criterion: obtain its `src-...` ID with
`cao acceptance criteria` and include it in that criterion's `covers` array in
the native acceptance declaration. A corrected criterion can cover the earlier
identity; do not restore inaccurate prose. The criterion still needs passed,
current execution evidence. This mapping records coverage, not user approval
for a substantive scope reduction; preserve the provider's actual approval
reference for such changes.

```sh
cao lifecycle report-draft --log <captured-native-log>
cao lifecycle report-record --draft <returned-draft-path> --input -
cao lifecycle bind --report <returned-revision-path>
```

Default draft and bind cover native duties such as `sdd_acceptance` and
`integration_verification`. Project baseline duties such as `tests` remain the
responsibility of `cao verify`; do not repeat all Work gates as bind flags.
Explicit `bind --gate` flags request additional report coverage and cannot turn
an execution log or pending check into a pass. A missing-gate response includes
`gate_navigation` with requested, covered and missing gates, the gate origin,
default native duties and project baseline duties. Omit unintended extra flags
and bind the current revision normally. If the extra declaration is intentional,
use its `report-draft --log <current-canonical-log> --gate <missing-duty>` command,
inspect the results, record supported judgments and bind the returned revision.
The command is conditional guidance, not an instruction to expand native scope.

The draft lives under `.orchestrator/evidence/<work>/<generation>/` and lists
the required native check duties with pending results. Supply JSON on stdin to
`report-record`, for example `{"checks":[{"id":"native-sdd_acceptance","status":"passed"}]}`,
using the actual IDs returned by the draft and only conclusions supported by
the completed native checks. Omitted checks retain their prior status. Each
revision is a new file; its receipts, input identity and gate coverage cannot
be replaced through this command. Bind the returned revision, then run
conformance, project verification and done. No prepare step or hand-edited
code snapshot is needed for managed outputs.

For an existing custom JSON native report, `lifecycle bind --report <native-file>
--mapping <mapping.json>` reads JSON Pointer selectors without modifying the
source. The mapping object has `outcome`, optional `identities`, and `checks`.
Each check contains an ID, description, a `status` pointer, applicable `gates`,
and evidence objects with actual receipt `path` and `sha256`. Use `criterion_id`
or `criteria` to associate existing native acceptance criteria. `--mapping -`
reads this object from stdin. Optional `source_sha256` pins the source bytes.
Prefer stdin when adding a mapping after validation so transport does not create
a new file in the product input tree. Mapping cannot override failed native metadata, wrong Work identity or an
outdated execution. Unsupported results stay unknown. Existing Markdown and
runner-log adapters continue to work without a mapping.

## Compatible provider-directory outputs

Reserve a new provider-owned JSON output **before** executing native validation:

```sh
cao lifecycle report-prepare --output openspec/security-check.json
cao lifecycle execute --command 'python security_checks.py' --report openspec/security-run.log
cao lifecycle report-draft --output openspec/security-check.json --log openspec/security-run.log --check-id security-1 --description 'Native security criterion' --gate security_verification
```

Use the active provider's output directory and the actual declared validation
command. Preparation records the output path so creating the report does not
invalidate its own code snapshot. Existing source files cannot be registered
retroactively; repeated preparation of the same reserved output is idempotent.
Drafting requires a current successful execution receipt for the referenced log.
The draft's overall and individual check statuses remain `pending`.

Inspect actual criterion results, complete the report judgments and evidence,
then bind the report through `cao lifecycle bind --report <path>`. Conformance
still validates scope, hashes, gates and receipt freshness. Draft generation
never grants a pass, overwrites an existing judgment, or fabricates old receipts.

For an old unsupported report, retain it, reserve a new output, execute current
validation and create a new draft. Failed validation stays failed and must be
repaired before producing passing evidence. Continue `cao conformance check`,
`cao verify`, and `cao done` only when each command's prerequisites hold.
