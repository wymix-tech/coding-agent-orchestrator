"""Read-only review phase projection shared by navigation and completion gates.

This module evaluates evidence, never launches reviewers or writes Work. Frozen
classification deliberately survives code repairs; integrity failures take
precedence over pending layers.
"""

REASONS = {
    'implementation': 'NATIVE_IMPLEMENTATION_CONTINUE',
    'review_missing': 'NATIVE_REVIEW_MISSING',
    'review_running': 'NATIVE_REVIEW_RUNNING',
    'classification_pending': 'NATIVE_REVIEW_CLASSIFICATION_REQUIRED',
    'repair_pending': 'NATIVE_REVIEW_REPAIR_REQUIRED',
    'review_submit_pending': 'NATIVE_REVIEW_SUBMIT_REQUIRED',
    'review_passed': 'NATIVE_REVIEW_PASSED',
    'loopback_required': 'NATIVE_REVIEW_LOOPBACK_REQUIRED',
}


def review_progress(repo, work, *, snapshot=None):
    """Project current evidence without consulting presentation/navigation APIs."""
    from scripts.native_obligations import active_layers, review_integrity
    from scripts.native_review_navigation import initial_implementation_pending
    from scripts.review_observation import diagnose
    records = (work.get('sdd') or {}).get('native_reviews') or {}
    rows = {}
    preserved = any(isinstance(run, dict) and run.get('status') in {'classified', 'passed'}
                    for name, run in records.items() if name != '_contract')

    def result(phase, *, reason=None, details=None):
        return {'phase': phase, 'reason': reason or REASONS[phase], 'layers': rows,
                'preserve_review': preserved, 'blocking_details': details or {},
                'ready': phase == 'review_passed'}

    try:
        layers = active_layers(repo, work)
        if not layers:
            return result('recovery_required', reason='NATIVE_REVIEW_INSTRUCTIONS_REQUIRED',
                          details={'field': 'active_layers'})
        integrity = review_integrity(repo, work, snapshot)
        # Even on a damaged round retain each layer's recorded stage for recovery.
        for name in layers:
            run = records.get(name) or {}
            status = run.get('status')
            phase = ('review_missing' if not run else 'review_passed' if status == 'passed'
                     else 'repair_pending' if status == 'classified' else 'review_running')
            rows[name] = {'phase': phase, 'reason': REASONS[phase], 'run_id': run.get('id')}
        if not integrity['ready']:
            return result('recovery_required', reason=integrity['reason'], details=integrity)
        if any((records.get(name) or {}).get('loopback_required') for name in layers):
            return result('loopback_required')
        if initial_implementation_pending(repo, work):
            return result('implementation')
        for name in layers:
            run = records.get(name) or {}
            if run.get('status') == 'passed' and not run.get('execution_binding'):
                return result('recovery_required', reason='NATIVE_REVIEW_EXECUTION_UNBOUND', details={'layer': name})
            if run.get('status') == 'running':
                observation = diagnose(repo, work, name)
                if observation.get('completion_ready'):
                    rows[name].update(phase='classification_pending', reason=REASONS['classification_pending'])
            # Classified reports remain repair_pending until a successful
            # explicit report-check response. Submission validation can explain
            # executions and re-enter lifecycle gates, so it must never run here.
        # Incomplete layers always precede repair; a single classification never
        # admits global patches or conceals an uncollected required reviewer.
        for phase in ('review_missing', 'review_running', 'classification_pending', 'repair_pending', 'review_submit_pending'):
            if any(row['phase'] == phase for row in rows.values()):
                return result(phase)
        return result('review_passed')
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        return result('recovery_required', reason=str(exc).split(':', 1)[0], details={'detail': str(exc)})
