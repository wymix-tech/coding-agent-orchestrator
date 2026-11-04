# Session Recovery Repair Plan

Goal: recover pending native reviews without relaxing product-write gates, preserve explicit choice evidence, and verify the selected Java runtime.

- [x] Add failing regressions for inline adapter registration through real CLI/host controls, invalid registration atomicity, and unbound review recovery.
- [x] Add mutually exclusive file/inline manifest registration using the existing validator and transaction. Keep paths confined for file manifests.
- [x] Return actionable launch instructions for unbound tickets without manufacturing bindings or restarting tickets.
- [x] Verify request-bound confirmation options authorize exact values while plain confirmation does not; document the supported interview flow.
- [x] Add runtime assertions to generated Java baseline tests and verify both scaffold variants.
- [x] Run affected suites, full Python discovery, Pi checks when dependencies are available, and review the diff.

Validation scope: CAO Python/CLI and host-event fixtures. The demo repository and archived Pi sessions are reproduction evidence and are not edited. No deployment or plugin installation is part of this change.

Validation results:
- 116 affected CAO checks passed; final expanded review/adapter/identity/architecture suite: 50 passed.
- Syntax compilation and git diff whitespace checks passed.
- Full discovery completed: 1,316 tests, initially 6 failures/9 errors/4 skips. Thirteen failures/errors passed after resolving test environment restrictions and replacing two obsolete root-AGENTS absence assertions with template source checks.
- Remaining: provider cancellation expects 130 but receives 125 (reproduced against unchanged HEAD implementation); optional Maven toolchain blocked by cache lock permissions. These are not reported as passing.
- Pi TypeScript checks not run: no host TypeScript was changed and local Node dependencies are absent.
- Independent read-only review found Java 8 specification-version compatibility issue; added red/green regression and normalized its legacy `1.8` value.
