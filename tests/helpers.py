"""Real, pre-start verification standards for CAO integration tests."""
import json
import os
import pathlib
import shlex
import subprocess
import sys
import time


def configure_verification(repo, command=None):
    """Provision a genuine unittest, or an explicitly general verification script."""
    repo = pathlib.Path(repo)
    gates = []
    if command is None:
        tests = repo / "acceptance-tests"
        tests.mkdir(exist_ok=True)
        (tests / "test_acceptance.py").write_text(
            "import unittest\nclass Acceptance(unittest.TestCase):\n"
            "    def test_ok(self): self.assertEqual(1 + 1, 2)\n", encoding="utf-8")
        argv = [sys.executable, "-m", "unittest", "discover", "-s", "acceptance-tests", "-v"]
        command = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)
        gates = ["tests"]
    path = repo / ".orchestrator/config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg.setdefault("verification", {})["scripts"] = [
        {"name": "script-1", "command": command, "required": True, "gates": gates}
    ]
    cfg["verification"]["configured_at"] = int(time.time())
    path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    seed_project_preparation(repo)


def verify_via_config(repo, run):
    """Execute the existing standard without altering it or fabricating its age."""
    return run(repo, "verify")


def bind_light_spec(repo, run, path, wid=None):
    """Bind an explicit local-fixture criterion without native workflow registration."""
    target = pathlib.Path(repo) / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('# Fixture SPEC\nBounded local fixture.\n## Acceptance\n- The fixture check passes.\n', encoding='utf-8')
    args = ['sdd', 'spec', 'bind', '--spec', path, '--criteria-section', 'Acceptance']
    if wid:
        args += ['--work', wid]
    result = run(repo, *args)
    assert result[0] == 0, result


def complete_acceptance(repo, run, wid=None, prepare_only=False):
    """Real CLI final acceptance for local fixtures, not a real provider/reviewer test.

    Preserves previously observed manual reviews across the initial explicit anchor.
    The executor runs the fixture unittest and reports its actual result.
    """
    repo = pathlib.Path(repo)
    if wid is None:
        wid = json.loads((repo / '.orchestrator/index.json').read_text())['active_work']
    work = json.loads((repo / f'.orchestrator/work/{wid}.json').read_text())
    provider = work['sdd']['provider']
    directory = {'bmad': '_bmad-output', 'openspec': 'openspec', 'speckit': 'specs'}[provider]
    def checked(*args):
        result = run(repo, *args, '--work', wid)
        assert result[0] == 0, result
        return result[1]
    if not work['sdd'].get('acceptance'):
        binding = work['sdd'].get('spec_binding') or {}
        spec = (binding.get('spec') or {}).get('path') or f'{directory}/fixture-acceptance.md'
        (repo / directory).mkdir(exist_ok=True)
        if not binding:
            (repo / spec).write_text('# Local fixture acceptance\n- The fixture unittest passes.\n', encoding='utf-8')
        script = 'fixture-final-acceptance.py'
        (repo / script).write_text('''import json, os, subprocess, sys
r = json.loads(os.environ['CAO_SDD_ACCEPTANCE_REQUEST'])
p = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'acceptance-tests', '-v'], stdout=sys.stderr, stderr=sys.stderr)
print(json.dumps({'run_id': r['run_id'], 'input_sha256': r['input_sha256'], 'provider': r['provider'], 'items': [{'id': 'AC-FIXTURE', 'check': {'criterion_id': 'AC-FIXTURE', 'run_id': r['run_id'], 'selector': 'Acceptance.test_ok', 'assertion': 'fixture unittest succeeds', 'observed': 'actual fixture unittest execution'}, 'status': 'passed' if p.returncode == 0 else 'failed', 'evidence': [{'path': 'acceptance-tests/test_acceptance.py', 'reason': 'Actual fixture unittest execution'}]}]}))
sys.exit(p.returncode)
''', encoding='utf-8')
        argv = [sys.executable, script]
        command = subprocess.list2cmdline(argv) if os.name == 'nt' else shlex.join(argv)
        declaration = {'spec': spec, 'criteria': [{'id': 'AC-FIXTURE', 'source': spec, 'kind': 'requirement', 'description': 'Fixture unittest passes'}], 'executor': {'mode': 'command', 'entrypoint': command}}
        from scripts.acceptance_trace import criteria
        declaration['criteria'][0]['covers'] = [item['id'] for item in criteria(repo, work)]
        (repo / 'fixture-acceptance.json').write_text(json.dumps(declaration), encoding='utf-8')
        checked('sdd', 'acceptance', 'configure', '--declaration', 'fixture-acceptance.json')
        checked('reopen', '--reanchor', '--reason', 'Reviewed local fixture acceptance')
        for gate, record in work.get('gate_status', {}).items():
            if record.get('satisfied'):
                checked('gate', 'satisfy', '--gate', gate, '--evidence', record['evidence'])
    if prepare_only and work['sdd'].get('acceptance'):
        from scripts.acceptance_trace import criteria, coverage
        if coverage(repo, work)['missing']:
            declaration = work['sdd']['acceptance']['declaration']
            declaration['criteria'][0]['covers'] = [item['id'] for item in criteria(repo, work)]
            (repo / 'fixture-acceptance.json').write_text(json.dumps(declaration))
            checked('sdd', 'acceptance', 'configure', '--declaration', 'fixture-acceptance.json', '--replace')
            checked('reopen', '--reanchor', '--reason', 'Reviewed changed local fixture source mapping')
    if prepare_only:
        return
    checked('verify')
    checked('sdd', 'acceptance', 'run')


def bind_fixture_reviewer(repo, ticket, layer, model, reviewer_cli=None):
    """Exercise the real attach CLI in a newly registered independent process session."""
    import uuid
    session_id = 'fixture-reviewer-' + uuid.uuid4().hex
    env = {**os.environ, 'CAO_HOST': 'pi', 'PI_SESSION_ID': session_id, 'PI_MODEL': model}
    launcher = ([str(reviewer_cli)] if reviewer_cli else
                [sys.executable, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts/cao.py')])
    def invoke(*args, payload=None):
        result = subprocess.run([*launcher, *args, '--repo', str(repo)],
                                input=json.dumps(payload) if payload else None,
                                text=True, capture_output=True, env=env, timeout=30)
        assert result.returncode == 0, (result.stdout, result.stderr)
        return json.loads(result.stdout)
    prompt = __import__('scripts.review_observation', fromlist=['task_marker']).task_marker(ticket, layer)
    if ticket.get('context_package'):
        from scripts.review_packages import policy
        prompt = (pathlib.Path(repo) / policy(pathlib.Path(repo), ticket)['prompt']).read_text()
    invoke('host-event', '--host', 'pi', payload={'event': 'subagent_start',
           'session_id': 'fixture-parent', 'subagent_id': session_id, 'model': model,
           'prompt': prompt})
    out = invoke('sdd', 'review', 'attach', '--layer', layer, '--run', ticket['id'],
                 '--input-sha256', ticket['input_sha256'], '--model', model)
    return out['review']['execution_binding']['reviewer']


def fixture_native_review_source(repo):
    """Stable rendered fixture shared by route binding and reviewer execution."""
    repo = pathlib.Path(repo)
    source = repo / '_bmad/render/cao-fixture/step-oneshot.md'
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text('### Review\n#### Blind Hunter (`blind-hunter`)\nRun an independent fixture inspection.\n### Classify\nRecord each finding.\n### Commit\nCommit when Git is available.\n')
    return source


def fixture_native_review(repo, run, wid=None, reviewer_cli=None):
    """Recorded, independently executed local review fixture; not a real model review."""
    import tempfile
    repo = pathlib.Path(repo)
    source = fixture_native_review_source(repo)
    args = ['sdd','review','begin','--restart','--layer','blind-hunter','--model','fixture-model','--instructions',source.relative_to(repo).as_posix()]
    if wid: args += ['--work',wid]
    rc,out = run(repo,*args);assert rc==0,out
    ticket=out['review'];directory=repo/'_bmad-output/review-fixture';directory.mkdir(parents=True,exist_ok=True)
    reviewer = bind_fixture_reviewer(repo, ticket, 'blind-hunter', 'fixture-model', reviewer_cli)
    with tempfile.TemporaryDirectory() as d:
        script=pathlib.Path(d)/'reviewer.py'
        script.write_text("from pathlib import Path\nimport sys\np=Path(sys.argv[1])\nassert p.is_dir()\nprint('- F1: Independently inspect the local fixture source and verification setup.')\n")
        findings=subprocess.check_output([sys.executable,str(script),str(repo)],text=True)
    raw=directory/'findings.md';raw.write_text(findings)
    publish_fixture_review(repo, reviewer, findings, reviewer_cli)
    draft_args = ['sdd', 'review', 'draft', '--layer', 'blind-hunter']
    if wid: draft_args += ['--work', wid]
    rc, draft = run(repo, *draft_args)
    assert rc == 0, draft
    report = repo / draft['report']
    value = json.loads(report.read_text())
    for finding in value['findings']:
        finding.update(verdict='false', disposition='reject',
            evidence='A separate local Python process inspected the fixture directory; this fixture does not assert expert semantic review.')
    report.write_text(json.dumps(value))
    args=['sdd','review','submit','--layer','blind-hunter','--report',report.relative_to(repo).as_posix()]
    if wid:args+=['--work',wid]
    rc,out=run(repo,*args);assert rc==0,out
    return report


def provision_bmad(repo):
    """Install explicit native assets for tests that used a bare BMAD marker.

    Generic lifecycle fixtures exercise the retained legacy workflow protocol;
    fixtures already exposing Build get its stable runtime prerequisites too.
    Real upstream rendering is covered separately against the source checkout.
    """
    from pathlib import Path
    repo = Path(repo)
    def write(relative, text):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(text, encoding='utf-8')
    skill = next((repo / root / 'bmad-build' for root in ('.agents/skills', '.claude/skills', '.codex/skills', 'skills')
                  if (repo / root / 'bmad-build/SKILL.md').is_file()), None)
    write('_bmad/bmm/config.yaml', 'communication_language: English\n')
    if skill is None:
        write('_bmad/bmm/workflows/fixture/workflow.yaml', 'name: fixture\ninstructions: Follow the test native workflow.\n')
        write('_bmad/config.toml', '[core]\ncommunication_language="English"\ndocument_output_language="English"\n')
        return
    write('_bmad/config.toml', '[core]\ncommunication_language="English"\ndocument_output_language="English"\n')
    write('_bmad/scripts/render_skill.py', '# Test fixture renderer; actual official renderer is tested separately.\n')
    write('_bmad/scripts/config_utils.py', '# Fixture runtime config loader.\n')
    for name in ('workflow.md', 'step-01-clarify-and-route.md', 'step-02-plan.md', 'step-03-implement.md',
                 'step-04-review.md', 'step-05-present.md', 'step-oneshot.md', 'customize.toml'):
        write(str(skill.relative_to(repo) / name), '# Stable fixture contract\n')
    write(str(skill.relative_to(repo) / 'spec-template.md'), "---\nroute: dispatch\nstatus: draft\n---\n")


def provision_fixture_background(repo):
    """Explicit background for legacy workflow fixtures, scoped to their test harness.

    These fixtures test pre-existing workflow contracts; new project setup tests
    use the unmodified CLI directly and do not call this helper.
    """
    from scripts.project_context import commit_context, load_context
    from scripts.project_sources import observe_prompt, user_evidence
    from scripts.project_verification import verification_binding
    repo = pathlib.Path(repo)
    if load_context(repo):
        return
    (repo / 'acceptance-tests').mkdir(exist_ok=True)
    (repo / 'acceptance-tests/pyproject.toml').write_text('[project]\nname = \"existing-fixture\"\nversion = \"0.1.0\"\n')
    ref = observe_prompt(repo, 'Fixture uses Python, unittest and setuptools.', 'fixture', 'fixture-setup')
    values = {'language': 'Python', 'build_tool': 'setuptools', 'test_framework': 'unittest'}
    context = {'schema_version': 1, 'scopes': {'root': {'paths': ['acceptance-tests'],
               'technology': {key: {'value': value, 'status': 'accepted'} for key, value in values.items()}}},
               'evidence': [user_evidence(repo, ref, values)], 'active_changes': []}
    commit_context(repo, context, None)
    path = repo / '.orchestrator/config.json'
    cfg = json.loads(path.read_text())
    # This helper models projects initialized before architecture adoption.
    cfg.pop('architecture_policy', None)
    cfg.setdefault('lifecycle_contract', 1)
    cfg.setdefault('verification', {})['context_binding'] = verification_binding(repo)
    if not cfg['verification'].get('scripts'):
        baseline = repo / 'acceptance-tests/test_acceptance.py'
        if not baseline.exists():
            baseline.write_text('import unittest\nclass Acceptance(unittest.TestCase):\n def test_ok(self): self.assertEqual(1 + 1, 2)\n')
        cfg['verification']['scripts'] = [{'name': 'test-1',
            'command': shlex.join([sys.executable, '-m', 'unittest', 'discover', '-s', 'acceptance-tests', '-v']),
            'required': True, 'gates': ['tests']}]
    path.write_text(json.dumps(cfg, ensure_ascii=False))
    # Legacy workflow fixtures start after project preparation. Seed only the
    # project-owned readiness record; Work verification is still unpopulated.
    seed_project_preparation(repo)


def publish_fixture_review(repo, reviewer, text, reviewer_cli=None):
    """Publish a local fixture reviewer's actual output via the real host event API."""
    env = {**os.environ, 'CAO_HOST': 'pi', 'PI_SESSION_ID': reviewer['session_id'], 'PI_MODEL': reviewer['model']}
    payload = {'event': 'turn_end', 'kind': 'subagent', 'subagent_id': reviewer['session_id'],
               'last_assistant_message': text}
    launcher = [str(reviewer_cli)] if reviewer_cli else [sys.executable, str(pathlib.Path(__file__).resolve().parents[1] / 'scripts/cao.py')]
    # Synthetic reviewers perform real frozen-input reads before publishing.
    # Missing-read tests use explicit host events instead of this complete fixture.
    from scripts.cao_work_store import load_index, load_work
    from scripts.cao_sessions import load_session
    from scripts.review_packages import policy
    session = load_session(pathlib.Path(repo), reviewer['session_id'], host='pi') or {}
    ticket = session.get('review_ticket') or {}
    wid = load_index(pathlib.Path(repo)).get('active_work')
    work = load_work(pathlib.Path(repo), wid) if wid else {}
    run = (work.get('sdd', {}).get('native_reviews') or {}).get(ticket.get('layer')) or {}
    package = policy(pathlib.Path(repo), run, check_claims=False) if run.get('context_package') else None
    if package:
        names = list(package.get('required_reads', []))
        if 'product_content_observed' in package.get('required_phases', []) and package.get('product_paths'):
            names.append(package['product_paths'][0])
        for index, name in enumerate(dict.fromkeys(names)):
            body = (pathlib.Path(repo) / name).read_text()
            for event in ('pre_tool', 'post_tool'):
                read_event = {'event': event, 'session_id': reviewer['session_id'],
                              'tool_name': 'read', 'toolCallId': 'fixture-read-' + str(index),
                              'tool_input': {'path': name}, 'tool_result': body, 'is_error': False}
                read_result = subprocess.run([*launcher, 'host-event', '--host', 'pi', '--repo', str(repo)],
                                            input=json.dumps(read_event), text=True, capture_output=True,
                                            env=env, timeout=30)
                assert read_result.returncode == 0, (read_result.stdout, read_result.stderr)
    result = subprocess.run([*launcher,
        'host-event', '--host', 'pi', '--repo', str(repo)], input=json.dumps(payload),
        text=True, capture_output=True, env=env, timeout=30)
    assert result.returncode == 0, (result.stdout, result.stderr)


def seed_project_preparation(repo):
    """Mock only historical project preparation for unrelated lifecycle fixtures.

    Dedicated bootstrap integration tests use real commands and never this seed.
    """
    from scripts.project_context import load_context
    from scripts.verification_probe import project_result_path, project_standard
    from scripts.state_store import atomic_json
    if load_context(repo):
        from scripts.project_baseline import materialize
        materialize(repo)
        atomic_json(project_result_path(repo, 'root'), {'status': 'passed',
            'purpose': 'unit-test-fixture', 'standard': project_standard(repo, 'root')})


def bind_fixture_finding_content(repo, report_path):
    """Build valid digest metadata when hand-authoring a synthetic triage fixture."""
    import hashlib
    from scripts.native_obligations import load_findings, digest
    path = pathlib.Path(report_path)
    report = json.loads(path.read_text())
    source = pathlib.Path(repo) / report['findings_file']
    report['source_sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
    originals = {f['id']: digest(f) for f in load_findings(source)}
    for finding in report['findings']:
        finding['content_sha256'] = originals[finding['id']]
    path.write_text(json.dumps(report))


def bind_fixture_resolution(repo, work, layer, report_path, changed_paths, assertion):
    """An explicit native manual check for synthetic lifecycle fixtures."""
    import hashlib
    from scripts.native_obligations import review_inputs
    from scripts.cao_snapshot import code_snapshot
    repo = pathlib.Path(repo)
    current = review_inputs(repo, work, code_snapshot)['code_snapshot']
    run = work['sdd']['native_reviews'][layer]
    refs = [{'path': name, 'sha256': hashlib.sha256((repo / name).read_bytes()).hexdigest(),
             'reason': assertion} for name in changed_paths]
    path = pathlib.Path(report_path)
    report = json.loads(path.read_text())
    report['code_snapshot'] = current
    report['resolutions'] = [{'id': f['id'], 'content_sha256': f['content_sha256'], 'changes': refs,
        'verification': [{'kind': 'manual', 'code_snapshot': current, 'assertion': assertion,
                          'observed': 'Inspected the exact changed fixture bytes', 'evidence': refs}]}
        for f in run['findings'] if f['disposition'] == 'patch']
    path.write_text(json.dumps(report))
