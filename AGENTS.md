# Repository Guidelines

## Project Structure & Module Organization

CAO is an agent-neutral Python CLI with host integrations. `scripts/` contains domain logic; `scripts/cao.py` is a compatibility entry point, and `cao_cli.py` owns parsing and dispatch. Add implementation to the owning module documented in `docs/cao-module-structure.md`, importing that module directly. Host adapters live in `hosts/` and `hooks/`; schemas in `protocol/`; instruction and architecture templates in `templates/`; operational guidance in `references/`; tests in `tests/`; and release tooling in `tools/release/`.

## Build, Test, and Development Commands

Use Python 3.10+ and, for Pi development, Node.js 22.18+. Substitute `python3` if your environment lacks `python`.

- `python -m pip install -e .`: install the CLI from the checkout; verify with `cao --help`.
- `make check`: compile Python sources to catch syntax errors.
- `make test`: run `python -m unittest discover -s tests -v`.
- `npm ci --ignore-scripts --no-audit --no-fund`: install Pi development dependencies.
- `npm run check:pi` and `npm run test:pi`: check TypeScript and run adapter tests.
- `python tools/release/build_release.py --check`: validate release contents. Use `--version v0.1.0 --output dist` instead of `--check` to build archives.

## Coding Style & Naming Conventions

Use four-space Python indentation, `snake_case` functions/modules, and `PascalCase` classes. Match surrounding TypeScript conventions in `hosts/pi/`. No dedicated formatter or linter is configured; preserve local formatting. Keep core policy agent-neutral, avoid duplicating domain rules in adapters, and keep business logic out of the CLI facade.

## Testing Guidelines

Use Python `unittest` in `tests/test_*.py` and Node’s test runner for `tests/test_pi_adapter.mjs`. Add regression tests for behavior changes, especially state transitions, evidence freshness, verification exits, and host hooks. Integration tests use Git and temporary repositories without requiring network access or a real SDD installation. Patch dependencies in their caller modules. No fixed coverage percentage is prescribed; verification thresholds remain project-configurable.

## Commit & Pull Request Guidelines

Recent history uses prefixes such as `fix:` with specific, imperative descriptions. Follow that pattern. PR descriptions should explain affected behavior, list validation performed, and link relevant issues. Include screenshots for visible UI changes. See `CONTRIBUTING.md` for further guidance.

## Configuration & Runtime State

Do not commit secrets, caches, local environments, or `.orchestrator/` runtime state. `.orchestrator/config.json` is intentionally trackable. Preserve native SDD artifacts and store references rather than copies.
