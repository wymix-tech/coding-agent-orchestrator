# Historical CAO review-controller tests

The `legacy_review_*.py` files preserve the retired ticket, frozen-prompt, model-binding, quota, report-registry and resolution controller tests as migration history. They are not collected by unittest discovery. Mixed test modules keep superseded methods under `historical_` while ordinary approval, product protection, technical evidence, knowledge and output tests remain active.

The current contract is exercised by `test_project_local_review_records.py`, `test_retired_review_commands.py`, the review scaffold/conformance tests and lifecycle completion tests: SDD/Host own execution; CAO only records coordinator metadata and results. No old assertion is retained as a compatibility gate.
