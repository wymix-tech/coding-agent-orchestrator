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
    if output.get('next_commands'):
        output['next_commands'] = anchor_commands(work, output['next_commands'])
        return output
    if output.get('ok') is False:
        return output
    if action == 'status' and repo is not None:
        from scripts.native_obligations import review_integrity
        if not review_integrity(repo, work)['ready']:
            return output
        from scripts.review_observation import diagnose
        records = (work.get('sdd') or {}).get('native_reviews') or {}
        layers = {name: row for name, row in records.items() if name != '_contract' and isinstance(row, dict)}
        all_classified = bool(layers) and all(row.get('status') in {'classified', 'passed'} for row in layers.values())
        commands = []
        for name, run in layers.items():
            if run.get('status') == 'running' and diagnose(repo, work, name).get('completion_ready'):
                commands.extend(review_commands('collected', name))
            elif all_classified and run.get('status') == 'classified':
                commands.extend(review_commands('classify', name))
        if layers and all(row.get('status') == 'passed' for row in layers.values()):
            commands = [{'argv': launcher_argv() + ['next'], 'purpose': 'Continue completion obligations without restarting valid review.'}]
        if commands:
            output['next_commands'] = anchor_commands(work, commands)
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
