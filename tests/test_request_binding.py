"""Observed request binding must not consume unrelated startup questions."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.project_sources import observe_prompt
from scripts.startup_request import capture_request, pending_request


class RequestBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.requirement = {'path': 'requirements/json.md', 'sha256': 'a' * 64}

    def test_file_start_does_not_bind_unrelated_pending_question(self):
        from scripts.request_binding import select_source
        capture_request(self.repo, 'What exists?', 'pi', 's')
        result = select_source(self.repo, self.requirement, None, ('pi', 's'))
        self.assertEqual('requirement-file', result['kind'])
        self.assertNotIn('quote', result)
        self.assertTrue(pending_request(self.repo))

    def test_explicit_observed_source_binds_exact_requirement(self):
        from scripts.request_binding import select_source
        source = observe_prompt(self.repo, 'Develop JSON formatter', 'pi', 's')
        result = select_source(self.repo, self.requirement, source, ('pi', 's'))
        self.assertEqual(source, result['source_id'])
        self.assertEqual(self.requirement, result['requirement'])
        self.assertEqual('host-user-input', result['kind'])

    def test_invalid_and_foreign_sources_are_rejected(self):
        from scripts.request_binding import select_source
        source = observe_prompt(self.repo, 'Develop JSON formatter', 'pi', 's')
        for reference, identity in [('../state', ('pi', 's')), (source, ('pi', 'other')), (source, None)]:
            with self.subTest(reference=reference, identity=identity):
                with self.assertRaisesRegex(ValueError, 'REQUEST_SOURCE_'):
                    select_source(self.repo, self.requirement, reference, identity)

    def test_install_recovery_can_preserve_original_across_restart(self):
        from scripts.request_binding import select_source
        source = observe_prompt(self.repo, 'Build app', 'pi', 'old')
        capture_request(self.repo, 'Build app', 'pi', 'old', source_id=source, installation=True)
        from scripts.provider_restart import require_restart, observe_start
        require_restart(self.repo, 'bmad', ['pi'])
        observe_start(self.repo, 'pi', 'new', primary=True, source='startup')
        for reference in (None, source):
            result = select_source(self.repo, self.requirement, reference, ('pi', 'new'))
            self.assertEqual(source, result['source_id'])
            self.assertEqual('installation-recovery', result['association'])
            self.assertEqual({'host': 'pi', 'session_id': 'new'}, result['received_by'])

    def test_restart_without_resource_reload_cannot_transfer_pending_source(self):
        from scripts.request_binding import select_source
        from scripts.provider_restart import observe_start, require_restart
        source = observe_prompt(self.repo, 'Build app', 'pi', 'old')
        capture_request(self.repo, 'Build app', 'pi', 'old', source_id=source, installation=True)
        require_restart(self.repo, 'bmad', ['pi'])
        observe_start(self.repo, 'pi', 'new', primary=True, source='resume')
        for reference in (None, source):
            with self.assertRaisesRegex(ValueError, 'SESSION_MISMATCH'):
                select_source(self.repo, self.requirement, reference, ('pi', 'new'))

    def test_foreign_consumed_and_identityless_install_recovery_stays_bounded(self):
        from scripts.request_binding import select_source
        from scripts.provider_restart import require_restart, observe_start
        from scripts.startup_request import consume_request
        source = observe_prompt(self.repo, 'Build app', 'pi', 'old')
        capture_request(self.repo, 'Build app', 'pi', 'old', source_id=source, installation=True)
        require_restart(self.repo, 'bmad', ['pi'])
        observe_start(self.repo, 'pi', 'new', primary=True, source='reload')
        self.assertEqual('requirement-file', select_source(self.repo, self.requirement, None, None)['kind'])
        for identity in (('codex', 'new'), ('pi', 'unobserved')):
            with self.assertRaisesRegex(ValueError, 'SESSION_MISMATCH'):
                select_source(self.repo, self.requirement, source, identity)
        consume_request(self.repo, 'used', source_id=source, require_match=True)
        with self.assertRaisesRegex(ValueError, 'SESSION_MISMATCH'):
            select_source(self.repo, self.requirement, source, ('pi', 'new'))


class RequestBindingIntegrationTests(unittest.TestCase):
    def test_only_an_accepted_current_work_handoff_can_restore_original_source(self):
        from tests.repair_helpers import RepairCase
        from scripts import cao
        from scripts.recovery_plan import accept
        case = RepairCase('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        wid = case.start()
        source = observe_prompt(case.repo, 'Develop formatter', 'pi', 'old')
        rc, bound = case.run_cli('request', 'bind', '--source', source, '--host', 'pi', '--session', 'old')
        self.assertEqual(0, rc, bound)
        work = cao.load_work(case.repo, wid)
        cao.register_session(case.repo, work, 'old', 'pi')
        handoff = cao.create_handoff(case.repo, work, 'old', 'pi', reason='transfer')
        cao.register_session(case.repo, work, 'new', 'pi')
        args = ('request', 'bind', '--source', source, '--host', 'pi', '--session', 'new')
        self.assertEqual(2, case.run_cli(*args)[0])
        accept(case.repo, cao.load_work(case.repo, wid), handoff['id'], 'pi', 'new')
        rc, result = case.run_cli(*args)
        self.assertEqual(0, rc, result)
        binding = cao.load_work(case.repo, wid)['request_binding']
        self.assertEqual('old', binding['session_id'])
        self.assertEqual('handoff-recovery', binding['association'])
        self.assertEqual({'host': 'pi', 'session_id': 'new'}, binding['received_by'])
        self.assertNotIn('execution_intent', cao.load_session(case.repo, 'new', host='pi'))
        changed = cao.load_work(case.repo, wid)
        changed['execution_generation'] = (changed.get('execution_generation') or 0) + 1
        cao.save_work(case.repo, changed)
        self.assertEqual(2, case.run_cli(*args)[0], 'A stale reception must not bind a later execution generation')

    def test_replace_existing_work_preserves_source_history(self):
        import os
        import subprocess
        import sys
        from tests.repair_helpers import RepairCase, ROOT, HOST_KEYS
        from scripts.cao_work_store import load_work
        case = RepairCase('runTest')
        case.setUp()
        self.addCleanup(case.doCleanups)
        wid = case.start()
        first = observe_prompt(case.repo, 'Develop formatter', 'pi', 'session')
        second = observe_prompt(case.repo, 'Continue formatter with existing scope', 'pi', 'session')
        rc, result = case.run_cli('request', 'bind', '--source', first, '--host', 'pi', '--session', 'session')
        self.assertEqual(0, rc, result)
        old = load_work(case.repo, wid)['request_binding']
        env = {k: v for k, v in os.environ.items() if k not in HOST_KEYS}
        env.update(PI_SESSION_ID='session', CAO_HOST='pi')
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/cao.py'), 'start', '--replace',
            '--requirement', load_work(case.repo, wid)['requirement']['path'], '--request-source', second,
            '--repo', str(case.repo)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        work = load_work(case.repo, wid)
        self.assertEqual(second, work['request_binding']['source_id'])
        self.assertIn(old, work['request_binding_history'])
        self.assertEqual(work['requirement'], work['request_binding']['requirement'])
