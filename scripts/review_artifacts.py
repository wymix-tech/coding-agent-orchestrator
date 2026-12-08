"""Exact CAO review evidence paths, excluded from product inputs and checked separately."""
import re
from scripts.path_guard import provider_artifact


def outputs(repo, work):
    from scripts.review_dispatch import bundle_root
    from scripts.cao_provider_workflows import provider_output_dirs
    sdd = work.get('sdd') or {}
    if sdd.get('provider') != 'bmad':
        return set()
    records = [r for k, r in sdd.get('native_reviews', {}).items() if k != '_contract']
    records += [r['review'] for r in sdd.get('native_review_history', []) if isinstance(r.get('review'), dict)]
    result = set()
    fixed = {'input-manifest.json', 'context-policy.json', 'reviewer-prompt.md', 'changes.diff', 'current-changes.diff',
             'dispatch.json', 'findings.md', 'findings.json',
             'recovered-original-message.txt', 'recovered-findings.md'}
    for run in records:
        if not isinstance(run, dict) or not run.get('id') or not run.get('layer'):
            continue
        try:
            root = bundle_root(repo, work, run['layer'], run)
        except (ValueError, OSError):
            continue
        # Historical reports keep their narrow output boundary, but registry
        # identities and versions no longer grant or deny execution authority.
        registry = run.get('report_registry') or {}
        for entry in registry.get('entries', []) if isinstance(registry, dict) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
                continue
            try:
                path = provider_artifact(repo, entry['path'], provider_output_dirs('bmad', repo))
                if path.is_relative_to(root) and path.suffix.lower() in {'.md', '.json', '.txt', '.log'}:
                    result.add(path.relative_to(repo).as_posix())
            except (ValueError, OSError):
                continue
        editable_legacy = {'report.json', 'resolution.json'} if not run.get('report_registry_version') else set()
        result.update((root / name).relative_to(repo).as_posix() for name in fixed | editable_legacy)
        if root.is_dir():
            for path in root.iterdir():
                if (re.fullmatch(r'(?:original-message|message-findings|findings)-[a-f0-9]{64}\.(?:txt|md|json)', path.name)
                        or re.fullmatch(r'original-message-[a-f0-9]{24}\.txt|message-findings-[a-f0-9]{24}\.md', path.name)
                        or re.fullmatch(r'recovered-original-message-[a-f0-9]{64}\.txt|recovered-findings-[a-f0-9]{64}\.md', path.name)
                        or (not run.get('report_registry_version') and re.fullmatch(r'resolution-refresh(?:-(?:[2-9]|[1-9][0-9]+))?\.json', path.name))):
                    result.add(path.relative_to(repo).as_posix())
        # Historical frozen references keep their old exact boundary; new tickets
        # never turn arbitrary submission references into generated outputs.
        legacy_refs = set() if run.get('report_registry_version') else {*run.get('triage_hashes', {}), *run.get('evidence_hashes', {})}
        for name in legacy_refs:
            try:
                path = provider_artifact(repo, name, provider_output_dirs('bmad', repo))
            except ValueError:
                continue  # Changed product references must remain product inputs.
            if path.suffix.lower() in {'.md', '.json', '.txt', '.log'}:
                result.add(path.relative_to(repo).as_posix())
    return result
