"""Render native layer prompts and enforce observed reviewer input boundaries."""
import hashlib
import json
import re
import shlex
from pathlib import Path
from scripts.path_guard import repo_file


def layer_prompt(content, layer):
    headers = list(re.finditer(r'(?m)^####[^\n]*\(`?([a-z][a-z0-9-]*)`?\)[^\n]*\n', content))
    selected = next((m for m in headers if m[1] == layer), None)
    if not selected:
        raise ValueError('NATIVE_REVIEW_LAYER_NOT_ACTIVE')
    tail = content[selected.end():]
    stop = re.search(r'(?m)^#{1,4} |^If a layer.s instruction requires subagents', tail)
    body = tail[:stop.start()] if stop else tail
    prefix = re.search(r'Launch a context-free subagent with this prompt:\s*\n', body)
    return (body[prefix.end():] if prefix else body).strip()


def render(repo, work, run, instructions, manifest):
    from scripts.review_dispatch import bundle_root
    from scripts.review_observation import task_marker
    from scripts.review_changes import unified_diff
    from scripts.state_store import atomic_json
    root = bundle_root(repo, work, run['layer'], run)
    root.mkdir(parents=True, exist_ok=True)
    diff = root / 'changes.diff'
    diff.write_text(unified_diff(repo, work, manifest), encoding='utf-8')
    # Native patch/finalize may refresh its working diff; reviewer input stays immutable.
    (root / 'current-changes.diff').write_bytes(diff.read_bytes())
    source = repo_file(repo, instructions)
    content = source.read_text()
    prompt = layer_prompt(content, run['layer'])
    claims = ((work.get('sdd') or {}).get('route_decision') or {}).get('primary_artifact')
    prompt = prompt.replace('{diff_file}', str(diff))
    if '{claims_file}' in prompt:
        if run['layer'] != 'edge-case-hunter' or not claims:
            raise ValueError('NATIVE_REVIEW_CLAIMS_CONTEXT_INVALID')
        prompt = prompt.replace('{claims_file}', str(repo_file(repo, claims)))
    # Keep global language/model rules without exposing the coordinator's other layers.
    rules = re.search(r'(?ms)^## RULES\s*\n(.*?)(?=^## |\Z)', content)
    global_rules = rules[1].strip() if rules else ''
    prompt_path = root / 'reviewer-prompt.md'
    allowed = {diff.relative_to(repo).as_posix(), prompt_path.relative_to(repo).as_posix()}
    # Only references in THIS layer's prompt are reviewer instruction inputs.
    for raw in re.findall(r'`([^`\n]+\.md)`', prompt):
        if '{' in raw:
            continue
        path = repo_file(repo, raw)
        if path.is_file() and path.relative_to(repo).as_posix() != claims:
            allowed.add(path.relative_to(repo).as_posix())
    products = [row['path'] for row in manifest['files']]
    required_reads = [diff.relative_to(repo).as_posix()]
    required_phases = ['diff_content_observed', 'final_output_observed']
    if run['layer'] == 'edge-case-hunter' and claims:
        required_reads.append(claims)
        required_phases.append('claims_content_observed')
    if run['layer'] == 'verification-gap':
        required_phases.append('product_content_observed')
    # Search roots are derived from the frozen product file list and retained
    # only when they contain no unlisted files at package creation time.
    candidates = {name.split('/')[0] for name in products if '/' in name}
    search_roots = []
    for name in sorted(candidates):
        path = repo_file(repo, name)
        if path.is_dir() and not path.is_symlink():
            actual = {p.relative_to(repo).as_posix() for p in path.rglob('*') if p.is_file() and not p.is_symlink()}
            if actual and actual <= set(products):
                search_roots.append(name)
    policy = {'version': 2, 'layer': run['layer'], 'prompt': prompt_path.relative_to(repo).as_posix(),
              'diff': diff.relative_to(repo).as_posix(), 'allowed': sorted(allowed),
              'product_paths': products if run['layer'] != 'blind-hunter' else [],
              'required_reads': required_reads,
              'required_phases': required_phases,
              'product_search_roots': search_roots if run['layer'] != 'blind-hunter' else [],
              'claims': claims if run['layer'] == 'edge-case-hunter' else None,
              'files': {},
              'join_required': True, 'launch_mode': 'synchronous',
              'limitations': 'Observed tool paths/order are enforced; tracing quality and hidden backend context are not semantically certified.'}
    task = (task_marker(run, run['layer']) + '\n\n' + (global_rules + '\n\n' if global_rules else '') +
            prompt + '\n\n' + input_appendix(policy) + '\n')
    prompt_path.write_text(task, encoding='utf-8')
    policy['prompt_sha256'] = hashlib.sha256(task.encode()).hexdigest()
    policy['files'] = {name: hashlib.sha256(repo_file(repo, name).read_bytes()).hexdigest() for name in allowed}
    if policy['claims']:
        policy['files'][claims] = hashlib.sha256(repo_file(repo, claims).read_bytes()).hexdigest()
    policy_path = root / 'context-policy.json'
    atomic_json(policy_path, policy)
    run['context_package'] = {'path': policy_path.relative_to(repo).as_posix(), 'sha256': hashlib.sha256(policy_path.read_bytes()).hexdigest()}
    return {'prompt_file': policy['prompt'], 'prompt_sha256': policy['prompt_sha256'],
            'diff_file': policy['diff'], 'native_diff_file': (root / 'current-changes.diff').relative_to(repo).as_posix(), 'launch': {'mode': 'synchronous', 'wait_for_all': True, 'transport': 'explicit_plugin_adapter'},
            'context_package': run['context_package']}


def input_appendix(value):
    """Describe the same layer boundary enforced by guard and collection."""
    lines = ['## CAO frozen input contract',
             'All paths below are relative to the repository root.',
             'Instructions to inspect the current working tree refer to this layer’s frozen diff.',
             'Read order: read the frozen diff first: `' + value['diff'] + '`.']
    if value.get('product_paths'):
        lines.append('Then inspect the frozen product files as required by the native instructions:')
        lines.extend('- `' + name + '`' for name in value['product_paths'])
    if value.get('claims'):
        lines.append('The declared source `' + value['claims'] + '` unlocks after the diff content is read; '
                     'complete the native tracing instructions before reading it.')
    lines.append('Required content reads:')
    lines.extend('- `' + name + '`' for name in value['required_reads'])
    lines.append('Required observed phases: ' + ', '.join(value['required_phases']) + '.')
    lines.append('Allowed instruction/input files:')
    lines.extend('- `' + name + '`' for name in value['allowed'])
    roots = value.get('product_search_roots', [])
    lines.append('Allowed search roots: ' + (', '.join('`' + name + '`' for name in roots) if roots else 'none') + '.')
    lines.append('Use explicit listed paths; repository-root inspection is outside this layer’s scope. '
                 'Return findings only after completing the required reads and phases.')
    return '\n'.join(lines)


def preflight(repo, run):
    """Reject inconsistent frozen inputs before a reviewer is created."""
    try:
        value = policy(repo, run)
    except (OSError, KeyError, ValueError) as exc:
        raise ValueError('NATIVE_REVIEW_CONTEXT_PREFLIGHT: ' + str(exc)) from exc
    if value is None:
        return None

    def conflict(name, reason):
        raise ValueError('NATIVE_REVIEW_CONTEXT_PREFLIGHT: ' + str(name) + ': ' + reason)

    available = set(value.get('allowed', [])) | set(value.get('product_paths', []))
    if value.get('claims'):
        available.add(value['claims'])
    for name in value.get('required_reads', []):
        if name not in available:
            conflict(name, 'required input is not authorized')
        if not repo_file(repo, name).is_file() or name not in value.get('files', {}):
            conflict(name, 'required input is missing or has no frozen hash')
    prompt = repo_file(repo, value['prompt']).read_text()
    if hashlib.sha256(prompt.encode()).hexdigest() != value.get('prompt_sha256'):
        conflict(value['prompt'], 'prompt_sha256 does not match frozen prompt')
    for name in value.get('product_paths', []):
        if not repo_file(repo, name).is_file():
            conflict(name, 'frozen product is missing')
    phases = set(value.get('required_phases', []))
    supported = {'diff_content_observed', 'claims_content_observed', 'product_content_observed', 'final_output_observed'}
    for phase in sorted(phases - supported):
        conflict(phase, 'required phase cannot be observed')
    if ('diff_content_observed' in phases or value.get('version', 1) >= 2) and value.get('diff') not in value.get('required_reads', []):
        conflict(value.get('diff'), 'diff_content_observed requires a required frozen diff')
    if 'claims_content_observed' in phases and (not value.get('claims') or value['claims'] not in value.get('required_reads', [])):
        conflict('claims_content_observed', 'no required source can satisfy this phase')
    if 'product_content_observed' in phases and not value.get('product_paths'):
        conflict('product_content_observed', 'no frozen product can satisfy this phase')
    if value.get('claims') == value.get('diff'):
        conflict(value['claims'], 'source unlock depends on itself')
    if value.get('version', 1) >= 2 and input_appendix(value) not in prompt:
        conflict(value['prompt'], 'input instructions disagree with frozen authorization policy')
    return value


def policy(repo, run, *, check_claims=True):
    ref = run.get('context_package')
    if not ref:
        return None
    path = repo_file(repo, ref['path'])
    if hashlib.sha256(path.read_bytes()).hexdigest() != ref['sha256']:
        raise ValueError('NATIVE_REVIEW_CONTEXT_PACKAGE_CHANGED: ' + ref['path'])
    value = json.loads(path.read_text())
    for name, sha in value['files'].items():
        if name == value.get('claims') and not check_claims:
            continue
        if hashlib.sha256(repo_file(repo, name).read_bytes()).hexdigest() != sha:
            raise ValueError('NATIVE_REVIEW_CONTEXT_INPUT_CHANGED: ' + name)
    return value


def prompt_matches(repo, run, prompt):
    value = policy(repo, run)
    return value is None or repo_file(repo, value['prompt']).read_text().strip() == prompt.strip().removeprefix('Task: ')


def prompt_mismatch(repo, run, prompt):
    """Locate copy errors without exposing prompt content or weakening admission."""
    from itertools import zip_longest
    value = policy(repo, run)
    expected = repo_file(repo, value['prompt']).read_text().strip()
    actual = prompt.strip().removeprefix('Task: ')
    line = next((index for index, (left, right) in enumerate(
        zip_longest(expected.splitlines(), actual.splitlines()), 1) if left != right), None)
    return ('NATIVE_REVIEW_PROMPT_PACKAGE_REQUIRED: use the exact frozen payload from cao delegation launch; '
            'do not rewrite dates, paths or instructions. prompt_file=' + value['prompt'] +
            ' first_difference_line=' + str(line) +
            ' expected_sha256=' + hashlib.sha256(expected.encode()).hexdigest() +
            ' actual_sha256=' + hashlib.sha256(actual.encode()).hexdigest())


def targets(raw):
    from scripts.cao_tool_policy import _collect_path_strings, _event_key, SHELL_TOOLS
    tool = _event_key(raw, 'tool_name', 'toolName', 'tool', 'name').lower()
    payload = raw.get('tool_input') or raw.get('input') or raw.get('arguments') or {}
    if tool in SHELL_TOOLS:
        command = payload.get('command') or payload.get('cmd') or ''
        if re.search(r'[;&|<>`$\n]', command):
            return tool, [], False
        try:
            words = shlex.split(command)
        except ValueError:
            return tool, [], False
        if not words or words[0] not in {'cat', 'sed', 'head', 'tail', 'wc', 'rg', 'grep', 'ls', 'find'}:
            return tool, [], False
        program, args = words[0], words[1:]
        if program == 'sed':
            if len(args) < 3 or args[0] != '-n' or not re.fullmatch(r'[1-9][0-9]*(?:,[1-9][0-9]*)?p', args[1]):
                return tool, [], False
            return tool, args[2:], True
        if program in {'rg', 'grep'}:
            flags = {'-n', '-i', '-F', '-S', '-l', '--fixed-strings', '--line-number', '--ignore-case', '--files-with-matches'}
            while args and args[0] in flags:
                args = args[1:]
            if len(args) < 2 or args[0].startswith('-'):
                return tool, [], False
            paths = args[1:]
            return tool, paths, not any(p.startswith('-') for p in paths)
        if program not in {'cat', 'head', 'tail', 'wc'}:
            return tool, [], False
        paths, index = [], 0
        while index < len(args):
            word = args[index]
            if program in {'head', 'tail'} and word in {'-n', '-c'}:
                index += 1
                if index >= len(args) or not re.fullmatch(r'[1-9][0-9]*', args[index]):
                    return tool, [], False
            elif word.startswith('-'):
                allowed = {'--'} | ({'-n', '-b', '-E', '-T'} if program == 'cat' else {'-l', '-c', '-m'} if program == 'wc' else set())
                if word not in allowed:
                    return tool, [], False
            else:
                paths.append(word)
            index += 1
        return tool, paths, True
    return tool, _collect_path_strings(payload), True


def guard(repo, work, session, raw):
    if not session or not session.get('review_ticket'):
        return None
    run = (work.get('sdd', {}).get('native_reviews') or {}).get(session['review_ticket']['layer']) or {}
    if (run.get('execution_binding') or {}).get('session_id') != session['id']:
        return 'NATIVE_REVIEW_EXECUTION_UNBOUND: bind the ticket before inspection'
    value = policy(repo, run)
    if value is None:
        return None
    tool, paths, supported = targets(raw)
    if tool == 'contact_supervisor':
        return None
    if tool not in {'read', 'read_file', 'ls', 'find', 'grep', 'search_code', 'bash', 'shell', 'exec_command', 'write', 'write_file'} or not supported:
        return 'NATIVE_REVIEW_CONTEXT_TOOL_UNSUPPORTED: use explicit scoped read/search tools; request coordinator checks when needed'
    allowed = set(value['allowed']) | set(value['product_paths'])
    if value['claims'] and value['diff'] in session.get('review_read_paths', []):
        allowed.add(value['claims'])
    if tool in {'write', 'write_file'}:
        from scripts.review_dispatch import bundle_root
        root = bundle_root(repo, work, run['layer'], run)
        # Reviewers may emit findings, never alter their frozen input package.
        for raw_path in paths:
            path = repo_file(repo, raw_path)
            if path.parent != root or path.name not in {'findings.md', 'findings.json'}:
                return 'NATIVE_REVIEW_PRODUCT_WRITE_FORBIDDEN: return findings or write the designated findings file'
        return None if paths else 'NATIVE_REVIEW_CONTEXT_PATH_REQUIRED'
    observed = []
    for raw_path in paths:
        try:
            path = repo_file(repo, raw_path)
        except (ValueError, OSError):
            return 'NATIVE_REVIEW_CONTEXT_PATH_FORBIDDEN'
        if path.exists():
            name = path.relative_to(repo).as_posix()
            if path.is_dir() and tool in {'ls', 'find', 'grep', 'search_code', 'bash', 'shell', 'exec_command'} and value['layer'] != 'blind-hunter':
                # Recursive inspection is safe only inside an explicitly
                # frozen root whose complete contents belong to the product manifest.
                if name not in value.get('product_search_roots', []):
                    return 'NATIVE_REVIEW_CONTEXT_PATH_FORBIDDEN: ' + name
                actual = {p.relative_to(repo).as_posix() for p in path.rglob('*') if p.is_file() and not p.is_symlink()}
                if not actual or not actual <= set(value['product_paths']):
                    return 'NATIVE_REVIEW_CONTEXT_PATH_FORBIDDEN: ' + name
            elif name not in allowed:
                return 'NATIVE_REVIEW_CONTEXT_PATH_FORBIDDEN: ' + name
            observed.append(name)
    if not observed:
        return 'NATIVE_REVIEW_CONTEXT_PATH_REQUIRED: specify an allowed input/product path'
    return None


def _content_observation(raw, tool):
    """Return whether the successful host event inspected content and searched it."""
    payload = raw.get('tool_input') or raw.get('input') or raw.get('arguments') or {}
    if tool in {'read', 'read_file'}:
        return True, False
    if tool in {'grep', 'search_code'}:
        if payload.get('output_mode') in {'files_with_matches', 'files_without_match', 'files', 'filenames', 'count', 'counts'}:
            return False, False
        return True, True
    if tool not in {'bash', 'shell', 'exec_command'}:
        return False, False
    command = payload.get('command') or payload.get('cmd') or ''
    try:
        words = shlex.split(command)
    except ValueError:
        return False, False
    if not words:
        return False, False
    program = Path(words[0]).name
    if program in {'cat', 'sed', 'head', 'tail'}:
        return True, False
    if program in {'rg', 'grep'}:
        # Successful filename/count/quiet searches expose no matching content.
        # They may inspect an authorized scope without satisfying content phases.
        no_content = {'-l', '-L', '--files', '--files-with-matches', '--files-without-match',
                      '-c', '--count', '--count-matches', '-q', '--quiet', '--silent'}
        for argument in words[1:]:
            if not argument.startswith('-'):
                break
            if argument in no_content:
                return False, False
        return True, True
    return False, False


def observe_reads(repo, work, session, raw):
    if guard(repo, work, session, raw):
        return
    run = work['sdd']['native_reviews'][session['review_ticket']['layer']]
    value = policy(repo, run)
    if value is None:
        return
    tool, paths, _ = targets(raw)
    if tool in {'write', 'write_file', 'contact_supervisor'}:
        return
    content_read, content_search = _content_observation(raw, tool)
    names, search_roots = [], []
    for name in paths:
        try:
            path = repo_file(repo, name)
            if path.is_file() and content_read:
                names.append(path.relative_to(repo).as_posix())
            elif path.is_dir() and content_search and name in value.get('product_search_roots', []):
                search_roots.append(path.relative_to(repo).as_posix())
        except (ValueError, OSError):
            continue
    session['review_read_paths'] = sorted(set(session.get('review_read_paths', [])) | set(names))
    session['review_search_roots'] = sorted(set(session.get('review_search_roots', [])) | set(search_roots))
    phases = set(session.get('review_completed_phases', []))
    if value['diff'] in session['review_read_paths']:
        phases.add('diff_content_observed')
    if value.get('claims') in session['review_read_paths']:
        phases.add('claims_content_observed')
    if set(names) & set(value['product_paths']) or set(search_roots) & set(value.get('product_search_roots', [])):
        phases.add('product_content_observed')
    session['review_completed_phases'] = sorted(phases)
    if value['diff'] in session['review_read_paths']:
        session['review_trace_paths'] = sorted(set(session.get('review_trace_paths', [])) | (set(names) & set(value['product_paths'])))
    from scripts.cao_sessions import save_session
    save_session(repo, session)


def review_launch_request(repo, raw):
    """Identify normalized ticket launches after launch_guard has validated them."""
    from scripts.cao_tool_policy import _event_key
    from scripts.delegation_adapters import normalize
    tool = _event_key(raw, 'tool_name', 'toolName', 'tool', 'name').lower()
    payload = raw.get('tool_input') or raw.get('input') or raw.get('arguments') or {}
    if tool in {'read', 'write', 'edit', 'apply_patch', 'bash', 'exec_command',
                'ls', 'grep', 'find', 'search_code', 'contact_supervisor'}:
        return False
    try:
        tasks = normalize(repo, tool, payload)
    except ValueError:
        return False
    return bool(tasks) and all(re.search(r'(?m)^CAO_REVIEW_TICKET (\{[^\n]+\})[ \t]*$', task['task'])
                               for task in tasks)


def launch_guard(repo, work, raw, *, session=None, reserve=True):
    """Validate reviewer payloads; reserve only after other host guards accept them."""
    from scripts.cao_tool_policy import _event_key
    tool = _event_key(raw, 'tool_name', 'toolName', 'tool', 'name').lower()
    payload = raw.get('tool_input') or raw.get('input') or raw.get('arguments') or {}
    # Ordinary artifact writes and non-review plugin operations are not launches.
    if tool in {'read', 'write', 'edit', 'apply_patch', 'bash', 'exec_command',
                'ls', 'grep', 'find', 'search_code', 'contact_supervisor'} or 'CAO_REVIEW_TICKET' not in json.dumps(payload):
        return None
    from scripts.delegation_adapters import call_limit, get, normalize, registry
    try:
        tasks = normalize(repo, tool, payload)
    except ValueError as exc:
        return str(exc)
    if tasks is None:
        return ('NATIVE_REVIEW_PLUGIN_ADAPTER_REQUIRED: inspect the installed plugin contract, then use '
                'cao delegation register --manifest-json <contract-json> without creating a file; '
                'use cao delegation launch to obtain exact frozen requests. Do not change product files or retry alternate write methods.')
    matched = [row for row in registry(repo) if row['tool'].lower() == tool.lower() and
               all(type(get(payload, key)) is type(value) and get(payload, key) == value
                   for key, value in row['match'].items())]
    budget = call_limit(matched[0])
    limit = budget['max_calls_per_turn']
    ticket_tasks = []
    records = (work.get('sdd') or {}).get('native_reviews') or {}
    for task in tasks:
        prompt = task['task']
        markers = re.findall(r'(?m)^CAO_REVIEW_TICKET (\{[^\n]+\})[ \t]*$', prompt)
        if len(markers) != 1:
            return 'NATIVE_REVIEW_TASK_MISMATCH: each review task must contain exactly one ticket'
        marker = markers[0]
        try:
            ticket = json.loads(marker)
            run = records[ticket['layer']]
        except (ValueError, KeyError, TypeError):
            return 'NATIVE_REVIEW_TASK_MISMATCH'
        if (not isinstance(ticket, dict) or ticket.get('run_id') != run.get('id') or
                ticket.get('input_sha256') != run.get('input_sha256') or
                ticket.get('layer') != run.get('layer')):
            return 'NATIVE_REVIEW_TASK_MISMATCH'
        try:
            preflight(repo, run)
            matches = prompt_matches(repo, run, prompt)
        except ValueError as exc:
            return str(exc)
        if not matches:
            return prompt_mismatch(repo, run, prompt)
        if run.get('status') != 'running':
            return 'NATIVE_REVIEW_STALE: reviewer launch requires a running ticket'
        if 'inputs' in run:
            from scripts.cao_snapshot import code_snapshot
            from scripts.native_obligations import review_inputs
            try:
                current = review_inputs(repo, work, code_snapshot)
            except (ValueError, OSError, RuntimeError, KeyError) as exc:
                return 'NATIVE_REVIEW_STALE: ' + str(exc)
            changed = sorted(key for key in set(current) | set(run['inputs'])
                             if current.get(key) != run['inputs'].get(key))
            if changed:
                return 'NATIVE_REVIEW_STALE: changed inputs: ' + ', '.join(changed)
        if run.get('execution_binding'):
            return 'NATIVE_REVIEW_DUPLICATE_LAUNCH: ticket already has an observed reviewer binding'
        ticket_tasks.append({'work_id': work['id'], 'layer': ticket['layer'],
                             'run_id': ticket['run_id'], 'input_sha256': ticket['input_sha256']})
    if any(ticket in ticket_tasks[:index] for index, ticket in enumerate(ticket_tasks)):
        return 'NATIVE_REVIEW_DUPLICATE_LAUNCH: repeated ticket in request'
    if ticket_tasks and session is not None:
        calls = session.get('review_launch_calls', 0)
        if type(calls) is not int or calls >= limit:
            authority = 'CAO configured adapter' if budget['limit_source'] == 'cao_configured_adapter' else 'CAO safety default'
            return ('NATIVE_REVIEW_PLUGIN_CALL_LIMIT: ' + authority + ' allows ' + str(limit) +
                    ' review launch call(s) per primary prompt; limit_source=' + budget['limit_source'])
        from scripts.cao_sessions import list_sessions
        reservations = session.get('review_launch_reservations', [])
        prior_reservations = [ticket for coordinator in list_sessions(repo)
                              for ticket in coordinator.get('review_launch_reservations', [])]
        if any(ticket in reservations or ticket in prior_reservations for ticket in ticket_tasks):
            return 'NATIVE_REVIEW_DUPLICATE_LAUNCH: ticket already reserved; restart the review to obtain a new ticket'
        if not reserve:
            return None
        session['review_launch_reservations'] = reservations + ticket_tasks
        session['review_launch_calls'] = calls + 1
        from scripts.cao_sessions import save_session
        save_session(repo, session)
    return None


def require_collected(repo, work):
    from scripts.cao_sessions import load_session
    records = (work.get('sdd') or {}).get('native_reviews') or {}
    for layer in (records.get('_contract') or {}).get('layers', []):
        run = records.get(layer) or {}
        if not run.get('context_package') or run.get('status') in {'classified', 'passed'}:
            continue
        binding = run.get('execution_binding') or {}
        session = load_session(repo, binding.get('session_id'), host=binding.get('host')) or {}
        if not session.get('review_output_sha256'):
            raise ValueError('NATIVE_REVIEW_ALL_OUTPUTS_REQUIRED: wait for final output from ' + layer)
        package = policy(repo, run, check_claims=False)
        if package:
            observed = set(session.get('review_read_paths', []))
            missing = [name for name in package.get('required_reads', []) if name not in observed]
            if missing:
                raise ValueError('NATIVE_REVIEW_REQUIRED_INPUT_MISSING: ' + layer + ' must read ' + ', '.join(missing))
            phases = set(session.get('review_completed_phases', []))
            missing_phases = sorted(set(package.get('required_phases', [])) - phases)
            if missing_phases:
                raise ValueError('NATIVE_REVIEW_REQUIRED_PHASE_MISSING: ' + layer + ' must complete ' + ', '.join(missing_phases))
        # Later reads cannot retroactively qualify an earlier findings event.
        # Canonical selection also honors the report's immutable event pin.
        from scripts.review_resume import canonical_source
        canonical_source(repo, work, layer)


def launch_payload(repo, work):
    """Build host-neutral review tasks from frozen prompt bytes."""
    records = (work.get('sdd') or {}).get('native_reviews') or {}
    layers = (records.get('_contract') or {}).get('layers', [])
    if not layers or any(not (records.get(layer) or {}).get('context_package') for layer in layers):
        return None
    tasks = []
    for layer in layers:
        run = records[layer]
        if run.get('status') != 'running' or run.get('execution_binding'):
            continue
        package = preflight(repo, run)
        tasks.append({'task': (repo / package['prompt']).read_text()})
    return {'tasks': tasks} if tasks else None

