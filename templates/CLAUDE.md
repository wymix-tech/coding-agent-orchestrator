<!-- CAO:BEGIN v2 -->
# Coding work bootstrap

Use CAO first for non-trivial repository coding work. Invoke its installed command exactly:

```
{{CAO_COMMAND}}
```

1. Run `{{CAO_COMMAND}} bootstrap --repo . --host claude-code` before code changes.
   Host `CAO_IMPLEMENTATION_BOUND` (not a child label or agent-written claim):
   use SPEC; do not rerun coordinator bootstrap or register workflow.
2. Read the returned `guidance.skill` once, then only `guidance.read_before_action` for the current
   stage. Paths are resolved by CAO; do not guess installation paths or preload all references.
3. Follow bootstrap's `next`; use `{{CAO_COMMAND}} next` during execution and follow its `action`.
   After startup/setup changes rerun bootstrap. If the command/resources are missing, report and
   repair the installation; do not substitute an invented path or workflow.
4. For `mode: sdd_select`, ask the user which Provider they want and wait for explicit selection
   before installing/selecting. A recommendation is not authorization.
5. Resume current Work across sessions; pass project preparation before creating Work.
   Empty products finish `project setup` first. Use project inputs for baseline checks, not task acceptance.
6. Preserve SDD-native prerequisites, approvals, whole-requirement scope and independent reviews.
   Read installed native Skills fully; rendering loads instructions, not completed execution.
7. Record progress/decisions and explicit handoffs. Only successful `{{CAO_COMMAND}} done` closes
   Work; native done or passing tests alone cannot. Never push without authorization.

Everything under `.orchestrator/` except `requirements/` and the active Work's exact
`inputs/WORK_ID/route.json` and the exact prepared `inputs/project-SCOPE/setup.json` and explicitly prepared `scripts/verification/` inputs is derived state (`config.json`, `index.json`,
`work/`, `sessions/`, `handoffs/`, `lifecycle/`); never edit those files by hand. Use CAO commands.
Follow the user's explicit instructions and configured `language.user` for communication/documents.
Reload Host after adapter updates; use explicit resume/checkpoint/handoff meanwhile.
Supported hosts: claude-code, codex, pi. Project custom instructions outside this block remain owned
by the user. Preview legacy upgrades with `{{CAO_COMMAND}} instructions update --host claude-code`.
Use only this project’s CAO copy. SDD and Host own reviews; the main session announces metadata and records results. CAO does not gate reviewers, models, prompts, repairs or completion.
New Work preserves pause and actual writer conflicts; validate evidence and project checks at completion.
Upgrade historical Work explicitly; see the policy upgrade guide.
<!-- CAO:END -->
