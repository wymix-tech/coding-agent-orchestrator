# Review report updates and judgment amendments

Use generated reports rather than reconstructing source paths, hashes or reviewer
identities. `review draft` and `review resolution-draft` return the exact report
path and its byte `sha256`. Use that digest as `expected_sha256`; a concurrent
edit rejects the update instead of overwriting another author's work.

## Before classification

Inspect each original finding and verify its claim before selecting a judgment.
Supply semantic fields only:

```sh
cao sdd review report-update --layer blind-hunter --report <generated-report> --patch-json '{"expected_sha256":"<draft-sha256>","findings":[{"id":"finding-1","verdict":"false","disposition":"reject","evidence":"Verified the claim against the actual source."}]}'
```

Replace IDs and reasons with actual findings and observations. `--patch-file`
accepts the same JSON object from an existing file; it is mutually exclusive with
`--patch-json`. Inline patches avoid creating a new authoring file while product
writes are blocked. They still pass through normal CLI/coordinator checks.

`report-update` returns a new `sha256`. It never classifies or submits a report.
Run `review classify` explicitly after completing all judgments.

## Repair evidence after classification

Generate `review resolution-draft --layer <layer>`. Make real repairs and run an
admitted check through `lifecycle execute`. A successful execution during repair
is evidence for the resolution; it does not imply completion binding is ready.

Example semantic patch:

```json
{
  "expected_sha256": "<current-draft-sha256>",
  "resolutions": [{
    "id": "finding-1",
    "explanation": "Corrected the boundary condition.",
    "changes": [{"path": "src/validator.py", "reason": "Reject the invalid boundary."}],
    "verification": [{
      "kind": "test",
      "assertion": "The invalid boundary is rejected.",
      "observed": "The boundary regression passed.",
      "execution_id": "<actual-passed-execution-run-id>"
    }]
  }]
}
```

Test/static checks select an observed, fresh execution from the current Work.
Manual checks use `"kind":"manual"` and `"path":"<inspected-file>"` instead of
`execution_id`. CAO calculates file hashes and snapshot references; the author
remains responsible for assertions and observed results. Supplied arrays replace
those arrays. Untouched verification assertions become stale after product edits
and must be explicitly revalidated.

Run `review report-check`, then its returned `submit` or `resolve` command. Only
the successful explicit check response reports `review_submit_pending`; ordinary
read-only status remains conservatively `repair_pending` until submission. It
does not rerun submission validation or cache a potentially stale pass.

## Correct a classified judgment

Do not edit frozen triage bytes. For an intact classified review, use
`review amend --layer <layer> --report <current-triage> --patch-json <object>` with:

```json
{
  "expected_sha256": "<current-triage-sha256>",
  "expected_revision": 1,
  "reason": "The original classification was contradicted by direct inspection.",
  "evidence": ["src/validator.py"],
  "findings": [{"id":"finding-1","verdict":"false","disposition":"reject","evidence":"Explain the verified counterexample."}]
}
```

The initial judgment revision is 1. Amendment returns the next revision and its
immutable report. It preserves raw output, reviewer identity and original report
bytes. Run `resolution-draft --refresh` to reconcile older drafts; affected repair
entries must be supplied again, while unaffected repairs remain intact.

Damaged frozen evidence must first be restored from a verified original. Passed
reviews cannot be amended through this command. Real intent changes require
native loopback; explicitly replacing a classified review after repair requires
`--restart-reason` and retains the previous round in history.

## Navigation and output

Use `review_phase`, `progress_reason`, `preserve_review`, and `next_commands` to
continue the current stage. Legacy broad error codes remain available. Execution
responses distinguish `execution_status`, `evidence_usage` and
`completion_bind_ready`. An execution pass never certifies semantic correctness.

Agent navigation JSON is bounded to 24 KiB in UTF-8. Large manifests become
count/digest/sample summaries; complete evidence remains stored and inspectable
with `--full-json`. Host protocol and report-authoring payloads keep their full
schema. Prefer the bounded view for normal navigation.
