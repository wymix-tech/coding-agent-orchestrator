"""Actionable review commands grounded in generated artifacts, never shell strings."""


def launcher_argv():
    from scripts.cao_instructions import cao_invocation
    invocation = cao_invocation()
    if invocation.get('source') == 'checkout-script' and invocation.get('path'):
        return ['python3', invocation['path']]
    if invocation.get('path'):
        return ([invocation['path']] if invocation.get('executable_bit', True)
                else ['sh', invocation['path']])
    return [invocation['command']]


def review_commands(action, layer, *, report=None, route='oneshot'):
    base = launcher_argv() + ['sdd', 'review']

    def command(operation, purpose, *, path=None):
        argv = base + [operation, '--layer', layer]
        if path is not None:
            argv += ['--report', path]
        return {'argv': argv, 'purpose': purpose}

    if action in {'diagnose', 'collected'}:
        return [command('draft', 'Draft the collected source without copying or reconstructing findings.')]
    if action == 'draft' and report:
        return [command('classify', 'Fill judgments in this generated report, then classify it.', path=report)]
    if action in {'classify', 'classify-batch', 'import'}:
        return [command('resolution-draft', 'After all layers are classified, prepare the repair report.')]
    if action == 'amend':
        result = command('resolution-draft', 'Refresh the current resolution for revised judgments; explicitly revalidate affected repairs.')
        result['argv'].append('--refresh')
        return [result]
    if action == 'report-check' and report:
        return [command('resolve' if route == 'dispatch' else 'submit', 'Submit the checked report after confirming its actual results.', path=report)]
    if action == 'resolution-draft' and report:
        return [command('report-check', 'Fill actual repairs and current evidence, then check this report.', path=report),
                command('resolve' if route == 'dispatch' else 'submit',
                        'Submit this exact report only after the check succeeds.', path=report)]
    if action in {'submit', 'resolve'}:
        return [{'argv': launcher_argv() + ['sdd', 'sync'], 'purpose': 'Synchronize native completion after its required close steps.'},
                {'argv': launcher_argv() + ['next'], 'purpose': 'Follow the remaining lifecycle obligations; preserve valid review.'}]
    return []


def enrich_review_output(work, action, layer, output, *, repo=None):
    """Add guidance only for a known state and an exact generated report."""
    if not isinstance(output, dict):
        return output
    if action in {'status', 'diagnose'} and repo is not None:
        from scripts.review_progress import review_progress
        progress = review_progress(repo, work)
        output.update(review_phase=progress['phase'], progress_reason=progress['reason'],
                      preserve_review=progress['preserve_review'], blocking_details=progress['blocking_details'],
                      review_progress=progress)
        commands = progress_commands(work, progress, layer=layer if action == 'diagnose' else None)
        output.pop('next_commands', None)
        if commands:
            output['next_commands'] = anchor_commands(work, commands)
        if progress['phase'] == 'recovery_required':
            output['next'] = recovery_instruction(progress)
        elif progress['phase'] == 'review_passed':
            output['next'] = 'Continue remaining native completion obligations; preserve valid review.'
        elif progress['phase'] in {'repair_pending', 'review_submit_pending'}:
            output['next'] = 'Preserve frozen classification; finish actual repairs and current checks, then check and submit the existing resolution.'
        return output
    if output.get('next_commands'):
        output['next_commands'] = anchor_commands(work, output['next_commands'])
        return output
    if output.get('ok') is False:
        return output
    if action == 'report-prepare' and repo is not None:
        if (output.get('registration') or {}).get('role') == 'triage':
            output['next_commands'] = anchor_commands(work, review_commands('draft', layer, report=output.get('report')))
            return output
        if output.get('boundary_changed'):
            from scripts.native_execution import receipts, explain_receipt
            rows = receipts(work)
            if rows and rows[-1].get('reports'):
                try:
                    explanation = explain_receipt(repo, work, rows[-1]['reports'])
                except (ValueError, OSError, KeyError, RuntimeError) as exc:
                    output['guidance_error'] = str(exc)
                    output['next_commands'] = anchor_commands(work, [{'argv': launcher_argv() + ['next'],
                        'purpose': 'Inspect current obligations; registration succeeded but advisory context is unavailable.'}])
                    return output
                output['freshness'] = explanation
                if explanation.get('next_commands'):
                    output['next_commands'] = anchor_commands(work, explanation['next_commands'])
                    return output
        route = ((work.get('sdd') or {}).get('route_decision') or {}).get('build_route', 'oneshot')
        output['next_commands'] = anchor_commands(work, review_commands('resolution-draft', layer, report=output.get('report'), route=route))
        return output
    if action == 'report-check':
        output.update(review_phase='review_submit_pending', progress_reason='NATIVE_REVIEW_SUBMIT_REQUIRED', preserve_review=True)
    if action == 'diagnose' and not output.get('completion_ready'):
        return output
    if not isinstance(layer, str):
        return output
    route = ((work.get('sdd') or {}).get('route_decision') or {}).get('build_route', 'oneshot')
    commands = review_commands(action, layer, report=output.get('report'), route=route)
    if commands:
        output['next_commands'] = anchor_commands(work, commands)
        if action == 'resolution-draft':
            import shlex
            output['submit_command'] = shlex.join(output['next_commands'][-1]['argv'])
            output['next'] = 'Complete actual repairs and current verification evidence, then follow next_commands to check and submit this exact report.'
    return output


def anchor_commands(work, commands):
    from copy import deepcopy
    result = deepcopy(commands)
    if work.get('id'):
        for command in result:
            argv = command.get('argv', [])
            if '--work' not in argv:
                argv.extend(['--work', work['id']])
    return result


def progress_commands(work, progress, *, layer=None):
    """Present commands only after the shared global phase admits that action."""
    phase = progress['phase']
    rows = progress['layers']
    route = ((work.get('sdd') or {}).get('route_decision') or {}).get('build_route', 'oneshot')
    commands = []
    if phase == 'recovery_required':
        details = progress.get('blocking_details') or {}
        if details.get('stale_kind') == 'repair_evidence' and details.get('layer'):
            return [{'argv': launcher_argv() + ['sdd', 'review', 'resolution-draft', '--layer', details['layer'], '--refresh'],
                     'purpose': recovery_instruction(progress)}]
        return [{'argv': launcher_argv() + ['sdd', 'review', 'status'],
                 'purpose': recovery_instruction(progress)}]
    if phase == 'review_passed':
        return [{'argv': launcher_argv() + ['next'], 'purpose': 'Continue native completion obligations; preserve valid review.'}]
    for name, row in rows.items():
        if layer is not None and name != layer:
            continue
        if phase == 'classification_pending' and row['phase'] == phase:
            commands.extend(review_commands('collected', name))
        elif phase in {'repair_pending', 'review_submit_pending'}:
            if row['phase'] == 'repair_pending':
                commands.extend(review_commands('classify', name))
            elif row['phase'] == 'review_submit_pending' and row.get('report'):
                commands.extend(review_commands('report-check', name, report=row['report'], route=route))
    return commands


def recovery_instruction(progress):
    details = progress.get('blocking_details') or {}
    if details.get('next'):
        return details['next']
    if details.get('changed_inputs'):
        return ('Review evidence is stale: inspect changed inputs and follow native loopback for intent/spec changes. '
                'Explicitly restart affected reviewers only when new review is required; preserve historical evidence.')
    if progress.get('reason') == 'NATIVE_REVIEW_RESTART_REQUIRED':
        return ('Inspect the failed or unsupported ticket state, then explicitly restart the affected reviewer '
                'with the actual native instructions and current model; preserve the old ticket in history.')
    return ('Restore the exact frozen evidence named in blocking_details from its verified original. '
            'Preserve the existing review; do not overwrite it by drafting or classifying again.')
