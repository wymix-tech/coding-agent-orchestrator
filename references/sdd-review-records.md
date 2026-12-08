# SDD review records

The project runs its own `.agents/skills/coding-agent-orchestrator/cao` launcher.
Do not call a development checkout or select a global CAO by PATH.

SDD owns review types, scope, findings, classification, repairs, retries and conclusions.
The Host owns agents, models, concurrency, prompts and context. CAO does not launch,
reserve, attach, authenticate or gate reviewers. Reviewers do not need CAO hooks.

In the **main session**, announce planned metadata when preparing a review:

Announce before starting the Host review calls and record after they return.
Late records remain supported and informational. Prefer `--input -` with JSON
stdin for announcement/results to avoid creating temporary transport files.
Use the Host's documented agent names, parallel argument structure and resume
identifiers; CAO does not validate or supply those implementation details.

Have the native implementation workflow retain a pre-change snapshot for review
when no VCS baseline exists. If no preimage is available, label the review as an
audit of current files; a diff against an empty file is not a change-only review.
Reuse business decisions already confirmed by the user when entering native
planning, and ask only about unresolved choices. None of these recommendations
is a CAO execution or completion gate.

```sh
.agents/skills/coding-agent-orchestrator/cao sdd review announce --work WORK --input metadata.json
```

```json
{"request_id":"round-1","provider":"bmad","reviews":[{"key":"edge","name":"Edge cases","scope":"User CRUD"}]}
```

The returned review IDs correlate records; they are not launch credentials. Execute
the SDD reviews immediately using any supported Host workflow. Do not wait for a
CAO approval. Afterward the main session records the actual result:

```sh
.agents/skills/coding-agent-orchestrator/cao sdd review record --work WORK --review REVIEW_ID --input result.json
```

```json
{"request_id":"edge-result-1","status":"completed","outcome":"changes_requested","summary":"Two pagination defects returned to SDD for repair.","references":[{"path":"_bmad-output/reviews/edge.md"}]}
```

Statuses are completed, failed or cancelled; outcomes are approved,
changes_requested or inconclusive. Summary and request_id are required. File
references are optional and their absence never requires rerunning a review.
Use native SDD artifacts; CAO stores references and readable-file hashes, not report bodies.

Repeated identical requests are idempotent. Use a new request_id for a revision;
the result appends history and supersedes the previous result for that review ID.
A record without an announcement is permitted and marked late_recorded. Metadata
can accompany that result. Manual CLI use is marked manual; known child sessions
cannot mutate coordinator records. These provenance labels do not certify review
quality or independence.

`cao sdd review status --work WORK` shows current results and historical imports.
Missing, failed, cancelled and negative results are informational, never passed
technical checks and never CAO review gates for tools, patches, verify or done.
Ordinary requirement approval, product write protection and technical verification
remain in force. SDD decides whether to repair, retry or complete its workflow.

Old prepare/begin/attach/launch/classify/resolve/submit commands are retired. Do
not regenerate tickets, frozen prompts or CAO reports. Existing native reviews
remain historical. Preview migration with `cao sdd review migrate --work WORK
--check`, then use `--apply` to record the policy with an original-state backup.
Migration does not reopen a completed Work or fabricate successful reviews.

## Review input and finding verification

The main session announces each planned review before dispatch and records each
actual result afterward, including failed or cancelled attempts. Keep the real
round, input source, conclusion and failure details in native review artifacts
and reference them from the record. If an announcement was missed, record the
actual result late; never invent an earlier announcement or a successful review.
Late records remain informational and introduce no CAO gate.

Use a reliable preimage to mechanically generate a diff, including newly added
and untracked files in the review scope. Verify that the diff represents the
actual file contents and covers the intended file list. A parser's zero exit
code alone does not establish content fidelity or coverage. Do not handwrite a
summary as a patch, invent hunk ranges, or substitute ellipses for source/test
bodies. Without a reliable preimage, explicitly request a current-state audit
of the real files and tests, preserving the reviewed file list and input source.

Triage each finding against its triggering input and observable output. Reproduce
it or supply specific counterevidence from the actual implementation and relevant
requirements. Distinguish a suggested repair from a claimed existing guard:
the absence of the suggested guard does not refute the reported behavior. When
review material misrepresents source bytes, correct the material and reassess
the finding against the real files; keep that failure in the review history.
SDD and Host own review methods, reviewers and retry decisions.
