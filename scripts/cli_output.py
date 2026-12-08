"""Compact JSON presentation with original status, errors and process exit code."""
import hashlib
import json

AGENT_OUTPUT_BYTES = 24 * 1024

OUTPUT_FLAGS = frozenset({'--compact-json', '--agent-json', '--full-json'})


def strip_output_flags(arguments):
    """Global presentation flags are accepted anywhere by the CLI."""
    return [item for item in arguments if item not in OUTPUT_FLAGS]


def summarize(value):
    if not isinstance(value, dict):
        return value
    def compact(item):
        if isinstance(item, dict):
            result = {}
            for key, val in item.items():
                if key in {'stdout', 'stderr', 'stdout_tail', 'stderr_tail'} and isinstance(val, str) and len(val) > 4000:
                    result[key] = val[-4000:]
                    result[key + '_truncated'] = True
                else:
                    result[key] = compact(val)
            return result
        if isinstance(item, list):
            return [compact(val) for val in item]
        return item
    return compact(value)


def emit_summary(text):
    try:
        value = json.loads(text)
    except ValueError:
        print(text, end='')
    else:
        print(json.dumps(summarize(value), ensure_ascii=False))


def json_bytes(value):
    # Match emit_agent's serialization, including its trailing newline.
    return len(json.dumps(value, ensure_ascii=False).encode('utf-8')) + 1


def collection_summary(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True).encode('utf-8')
    sample = list(value)[:3]
    # Samples are descriptive, never command fragments.
    sample = [str(item)[:160] for item in sample]
    return {'count': len(value), 'digest': hashlib.sha256(encoded).hexdigest(),
            'sample': sample, 'inspect': 'Repeat this command with --full-json'}


def bound_agent_output(value):
    """Reduce descriptive subtrees, retaining complete navigation and identities."""
    if json_bytes(value) <= AGENT_OUTPUT_BYTES:
        return value
    if not isinstance(value, dict):
        value = {'data': value, 'presentation': {'mode': 'agent'}}
    protected = {'ok', 'error', 'exit_code', 'status', 'ready', 'fresh', 'freshness',
                 'id', 'work', 'work_id', 'run_id', 'layer', 'phase', 'review_phase', 'path', 'sha256',
                 'reason', 'reason_code', 'next', 'next_commands', 'argv', 'command',
                 'reports', 'canonical_reports', 'canonical_report', 'report', 'blockers', 'blocking_details',
                 'execution_status', 'completion_bind_ready', 'evidence_usage', 'preserve_review', 'progress_reason'}

    def contains_control(item):
        if isinstance(item, dict):
            return any(k in protected or contains_control(v) for k, v in item.items())
        if isinstance(item, list):
            return any(contains_control(v) for v in item)
        return False

    while json_bytes(value) > AGENT_OUTPUT_BYTES:
        candidates = []

        def visit(item):
            if isinstance(item, dict):
                for key, child in item.items():
                    if key == 'presentation':
                        continue
                    if key in protected:
                        # Protect the controls, not every descriptive descendant
                        # of a blocker. In particular changed_paths may be huge.
                        if key not in {'next_commands', 'argv', 'command', 'reports', 'canonical_reports', 'report'} and isinstance(child, (dict, list)):
                            visit(child)
                        continue
                    if not contains_control(child) and json_bytes(child) > 512:
                        candidates.append((json_bytes(child), item, key, child))
                    else:
                        visit(child)
            elif isinstance(item, list):
                for child in item:
                    visit(child)
        visit(value)
        if not candidates:
            break
        _, parent, key, child = max(candidates, key=lambda row: row[0])
        parent[key] = collection_summary(child) if isinstance(child, (dict, list)) else {
            'omitted': True, 'bytes': json_bytes(child),
            'inspect': 'Repeat this command with --full-json'}
    if json_bytes(value) > AGENT_OUTPUT_BYTES:
        # Even a command or mandatory identity may exceed the whole transport.
        # Return a complete inspection command, never a clipped executable argv.
        result = {key: child for key, child in value.items()
                  if key in protected and key not in {'next', 'next_commands', 'argv', 'command'}
                  and json_bytes(child) < 1024}
        # A long diagnostic must not erase the primary failure code.
        for key in ('error', 'reason', 'reason_code'):
            if key in value and key not in result:
                original = value[key]
                result[key] = original[:256] if isinstance(original, str) else {'omitted': True}
                result[key + '_truncated'] = True
        from scripts.review_guidance import launcher_argv
        work = value.get('work') if isinstance(value.get('work'), dict) else {}
        work_item = value.get('work_item') or work.get('work_item') or work
        work_id = value.get('work_id') or (work_item.get('id') if isinstance(work_item, dict) else None)
        inspect = launcher_argv() + ['next']
        if isinstance(work_id, str) and len(work_id.encode('utf-8')) < 1024:
            result['work_id'] = work_id
            inspect.extend(['--work', work_id])
        original_commands = value.get('next_commands')
        if original_commands and json_bytes(original_commands) + json_bytes(result) < AGENT_OUTPUT_BYTES - 1024:
            result['next_commands'] = original_commands
        else:
            result['next_commands'] = [{'argv': inspect}]
        result['presentation'] = {'mode': 'agent', 'oversized': True,
                                  'full': 'Repeat the original command with --full-json'}
        # Many individually small mandatory fields can also exceed the budget.
        if json_bytes(result) > AGENT_OUTPUT_BYTES:
            result = {key: result[key] for key in ('ok', 'error', 'error_truncated', 'reason', 'exit_code', 'status', 'work_id')
                      if key in result and json_bytes(result[key]) < 1024}
            result.update(next_commands=[{'argv': inspect}],
                          presentation={'mode': 'agent', 'oversized': True})
        return result
    return value


def list_view(value):
    """Presentation only: retain internal summaries for indexing and full JSON."""
    from scripts.review_guidance import launcher_argv
    rows = value['work_items']
    active = value.get('active_work')
    projected = []
    for row in rows:
        route = row.get('native_route') or {}
        projected.append({key: row.get(key) for key in ('id', 'title', 'status', 'step', 'verification')})
        projected[-1]['title'] = str(row.get('title') or '')[:240]
        projected[-1].update(profile=row.get('execution_profile'),
                             route={key: route.get(key) for key in ('id', 'route', 'build_route')},
                             blocker_count=len(row.get('blockers') or []),
                             next_commands=[{'argv': launcher_argv() + ['next', '--work', row['id']]}])
    # Prioritize the active identity before filling the bounded transport.
    projected.sort(key=lambda row: row['id'] != active)
    result = {**value, 'work_items': [], 'work_items_total': len(rows), 'work_items_truncated': len(rows)}
    result['next_commands'] = projected[0]['next_commands'] if projected else []
    for row in projected:
        candidate = {**result, 'work_items': result['work_items'] + [row]}
        if json_bytes(candidate) > AGENT_OUTPUT_BYTES - 1024:
            break
        result['work_items'].append(row)
        result['work_items_truncated'] -= 1
    return result


def agent_view(value):
    """Bound navigation output; full machine JSON remains explicitly available."""
    if isinstance(value, dict) and isinstance(value.get('work_items'), list):
        value = list_view(value)
    history_keys = {'native_review_history', 'route_history', 'completion_evidence_history', 'lifecycle_migrations',
                    'review_protocol_migrations', 'handoff_history', 'history'}
    manifests = {'product', 'native_sources', 'native_dependencies', 'files', 'domains', 'inputs', 'provenance'}
    def walk(item, key=None):
        if isinstance(item, dict):
            if 'task_binding_version' in item and 'input_sha256' in item:
                return {k: walk(item[k], k) for k in ('id', 'round_id', 'status', 'layer', 'raw_count', 'classified_count',
                        'model_source', 'input_manifest', 'context_package', 'resolution_binding_version') if k in item}
            if key == 'native_gate_evidence':
                return {gate: {k: walk(row[k], k) for k in ('requirement_id', 'owner') if k in row}
                        for gate, row in item.items()}
            if key == 'native_reviews':
                return {layer: {k: walk(row[k], k) for k in ('id', 'round_id', 'status', 'raw_count', 'classified_count',
                        'model_source', 'input_manifest', 'context_package', 'resolution_binding_version') if k in row}
                        for layer, row in item.items() if layer != '_contract' and isinstance(row, dict)}
            if key in {'inputs', 'domains', 'provenance'} and len(json.dumps(item, ensure_ascii=False).encode('utf-8')) > 2048:
                return collection_summary(item)
            if key in {'completion_evidence', 'native_completion_evidence', 'native_completion', 'task_acceptance'}:
                return {k: walk(v, k) for k, v in item.items() if k in {'ready', 'fresh', 'state', 'reason', 'error', 'next',
                        'id', 'at', 'version', 'gates', 'inputs', 'domains', 'provenance',
                        'reports', 'pending_gates', 'covered_gates', 'evidence_protocol', 'changed_inputs', 'changed_domains',
                        'changed_paths', 'affected_evidence', 'still_valid_evidence', 'owner',
                        'freshness', 'next_commands', 'diagnostics', 'available_execution',
                        'changed_paths_total', 'changed_paths_truncated', 'review_impact',
                        'refresh_code_review', 'refresh_native_completion', 'refresh_project_baseline',
                        'output_boundary_changed', 'output_boundary_only', 'output_boundary_paths',
                        'output_boundary_paths_total'}}
            result = {}
            for name, val in item.items():
                if name in history_keys:
                    result[name + '_count'] = len(val) if isinstance(val, (list, dict)) else 0
                elif name in manifests and isinstance(val, (dict, list)) and len(val) > 8:
                    result[name] = collection_summary(val)
                elif name in {'stdout', 'stderr', 'stdout_tail', 'stderr_tail', 'output_tail'} and isinstance(val, str) and len(val) > 1200:
                    result[name] = val[-1200:]
                    result[name + '_truncated'] = True
                elif name in {'source_refs', 'observations'}:
                    result[name + '_count'] = len(val) if isinstance(val, (list, dict)) else 0
                elif name == 'observed' and isinstance(val, dict):
                    result[name] = {k: walk(v, k) for k, v in val.items() if k in {'ready', 'state', 'reason', 'next', 'pending_gates', 'pending_plan_items'}}
                else:
                    result[name] = walk(val, name)
            return result
        if isinstance(item, list):
            if key in {'native_host_executions', 'completion_executions'}:
                return {'total': len(item), 'latest': [{k: row.get(k) for k in ('run_id', 'status', 'command', 'reason', 'reports')} for row in item[-3:]], 'inspect': 'cao lifecycle executions'}
            return [walk(row, key) for row in item]
        return item
    result = walk(summarize(value))
    if isinstance(result, dict):
        result['presentation'] = {'mode': 'agent', 'full': 'Repeat this command with --full-json; review status --history lists prior rounds.'}
    return bound_agent_output(result)


def emit_agent(text):
    try:
        value = json.loads(text)
    except ValueError:
        print(text, end='')
    else:
        print(json.dumps(agent_view(value), ensure_ascii=False))
