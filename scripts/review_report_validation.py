"""Read-only report checks using the submission contract and an isolated state copy."""
from copy import deepcopy
from scripts.review_diagnostics import ReviewValidationError, read_report, report_shape, resolution_schema
from scripts.path_guard import repo_file


def check(repo, work, layer, report_path):
    from scripts.cao_snapshot import code_snapshot
    from scripts.native_obligations import dispatch, resolve_review, submit_review, complete_report_metadata
    run = ((work.get('sdd') or {}).get('native_reviews') or {}).get(layer) or {}
    try:
        from scripts.review_report_registry import assert_registered
        assert_registered(repo, work, layer, report_path)
        report = complete_report_metadata(run, read_report(repo_file(repo, report_path)))
    except (ValueError, OSError, RuntimeError) as exc:
        return {'ok': False, 'error': str(exc), 'diagnostics': getattr(exc, 'diagnostics', []),
                **({'next_commands': exc.next_commands} if getattr(exc, 'next_commands', None) else {}),
                **({'freshness': exc.receipt_explanation} if getattr(exc, 'receipt_explanation', None) else {})}
    errors = []
    try:
        if not dispatch(work) or 'findings' in report:
            report_shape(report, dispatch=dispatch(work))
        else:
            resolution_schema(report)
    except ReviewValidationError as exc:
        errors.extend(exc.diagnostics)
    if errors:
        return {'ok': False, 'error': 'NATIVE_REVIEW_REPORT_INVALID', 'diagnostics': errors}
    try:
        handler = resolve_review if dispatch(work) else submit_review
        handler(repo, deepcopy(work), layer, report_path, code_snapshot)
    except (ValueError, OSError, KeyError, TypeError, RuntimeError) as exc:
        return {'ok': False, 'error': str(exc),
                **({'next_commands': exc.next_commands} if getattr(exc, 'next_commands', None) else {}),
                **({'freshness': exc.receipt_explanation} if getattr(exc, 'receipt_explanation', None) else {}),
                'diagnostics': getattr(exc, 'diagnostics', None) or [
            {'code': str(exc).split(':', 1)[0], 'field': '$', 'stage': 'submission',
             'expected': 'current submission contract', 'actual': None,
             'finding_id': None, 'next': 'Repair the named prerequisite and check the same report again.'}]}
    return {'ok': True, 'report': report_path, 'route': 'resolve' if dispatch(work) else 'submit'}
