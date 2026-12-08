"""Return an incomplete native check report grounded in a current receipt."""
import json


def command(args):
    from scripts.cao_runtime import repo_root, sha256_file
    from scripts.cao_work_store import resolve_work, save_work
    from scripts.state_store import repo_transaction
    from scripts.path_guard import provider_artifact
    from scripts.cao_provider_workflows import provider_output_dirs
    from scripts.native_execution import receipt_matches, resolve_report
    from scripts.lifecycle_contract import inputs
    repo = repo_root(args.repo)
    with repo_transaction(repo):
        work = resolve_work(repo, args.work)
        if not work or work.get('status') != 'active':
            raise ValueError('ACTIVE_WORK_REQUIRED')
        from scripts.orchestration_policy import enabled as provider_owned
        managed = provider_owned(work) and not args.output
        if managed:
            from scripts.derived_evidence import allocate
            target = allocate(repo, work)
        elif not args.output:
            raise ValueError('NATIVE_REPORT_OUTPUT_REQUIRED')
        else:
            from scripts.derived_evidence import resolve
            target = resolve(repo, work, args.output)
        if target.suffix.lower() != '.json':
            raise ValueError('NATIVE_REPORT_JSON_OUTPUT_REQUIRED')
        output = target.relative_to(repo).as_posix()
        outputs = work['sdd'].setdefault('native_completion_report_outputs', [])
        if getattr(args, 'prepare', False):
            if output not in outputs:
                if target.exists():
                    raise ValueError('NATIVE_REPORT_OUTPUT_EXISTS: choose a new report path; existing sources cannot be excluded')
                outputs.append(output)
                save_work(repo, work)
            print(json.dumps({'ok': True, 'output': output, 'next': 'Execute native validation, then run lifecycle report-draft with this output and the captured log.'}))
            return 0
        if output not in outputs and not managed:
            raise ValueError('NATIVE_REPORT_OUTPUT_UNREGISTERED: run lifecycle report-prepare before native execution')
        if target.exists():
            raise ValueError('NATIVE_REPORT_OUTPUT_EXISTS: preserve existing judgments; choose and register a new output for a new draft')
        path = provider_artifact(repo, resolve_report(repo, work, args.log), provider_output_dirs(work['sdd']['provider'], repo))
        ref = {'path': path.relative_to(repo).as_posix(), 'sha256': sha256_file(path)}
        if not receipt_matches(repo, work, [ref]):
            raise ValueError('NATIVE_COMPLETION_REFERENCE_EXECUTION_REQUIRED')
        from scripts.lifecycle_contract import NATIVE_VERIFICATION_GATES
        gates = args.gate or sorted(set((work.get('path_assessment') or {}).get('required_gates', [])) & NATIVE_VERIFICATION_GATES) or ['verification']
        checks = ([{'id': args.check_id, 'description': args.description or 'Native result requires confirmation',
                    'status': 'pending', 'gates': gates, 'evidence': [ref]}] if args.check_id else
                  [{'id': 'native-' + gate, 'description': 'Confirm native ' + gate + ' result',
                    'status': 'pending', 'gates': [gate], 'evidence': [ref]} for gate in gates])
        if managed:
            criteria = (((work.get('sdd') or {}).get('acceptance') or {}).get('declaration') or {}).get('criteria', [])
            checks.extend({'id': 'criterion-' + item['id'], 'criterion_id': item['id'],
                           'description': item.get('description') or item['id'], 'status': 'pending',
                           'gates': ['sdd_acceptance'], 'evidence': [ref]} for item in criteria)
        report = {'work_id': work['id'], 'provider': work['sdd']['provider'],
                  'requirement_sha256': work['requirement']['sha256'], 'code_snapshot': inputs(repo, work)['code_snapshot'],
                  'evidence_type': 'acceptance_result', 'status': 'pending',
                  'checks': checks}
        from scripts.state_store import atomic_json
        atomic_json(target, report)
    from scripts.review_guidance import launcher_argv
    commands = ([{'argv': launcher_argv() + ['lifecycle', 'report-record', '--work', work['id'], '--draft', output, '--input', '-'],
                  'purpose': 'Record actual native check judgments as JSON stdin; the returned immutable revision is the bind input.'}]
                if managed else [])
    print(json.dumps({'ok': True, 'report': output, 'draft': report, 'next_commands': commands,
                      'next': 'Confirm actual native criterion results. For managed evidence use report-record and bind the returned revision. No passing result is inferred.'}))
    return 0
