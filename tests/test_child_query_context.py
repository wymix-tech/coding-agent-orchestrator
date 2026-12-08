"""Child queries stay on assigned inputs instead of reloading coordinator state."""
import copy
import json
import unittest

from scripts import cao
from tests import test_implementation_handoff as fixtures


class ChildQueryContext(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ImplementationHandoffTests('runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.prepare()
        self.case = self.fixture.case

    def bind(self):
        self.assertEqual('allow', self.fixture.launch()['decision'])
        self.fixture.start_child()
        self.case.env.update(CAO_HOST='pi', PI_SESSION_ID='child-1')

    def test_child_bootstrap_status_and_next_are_minimal_even_with_explicit_full_json(self):
        self.bind()
        work = self.case.work()
        work.setdefault('resume', {})['summary'] = 'COORDINATOR_REQUEST_SECRET'
        work.setdefault('decisions', []).append({'decision': 'COORDINATOR_OTHER_REVIEW_SECRET'})
        cao.save_work(self.case.repo, work)
        for command in ('bootstrap', 'status', 'next'):
            for flags in ((), ('--full-json',)):
                with self.subTest(command=command, flags=flags):
                    result = self.case.run_cli(*flags, command)
                    self.assertEqual('assigned_task', result.get('mode'), result)
                    self.assertEqual(work['id'], result['work_id'])
                    self.assertEqual('implementation', result['assignment']['kind'])
                    self.assertTrue(result['assignment']['bound'])
                    self.assertEqual(self.case.spec, result['assignment']['spec'])
                    self.assertNotIn('work_items', result)
                    self.assertNotIn('COORDINATOR_', json.dumps(result))
                    self.assertLess(len(json.dumps(result).encode()), 8192)
        session = cao.load_session(self.case.repo, 'child-1', host='pi')
        self.assertEqual(work['id'], session['work_item_id'])
        rejected = self.case.run_cli('status', '--work', 'foreign', expected=2)
        self.assertEqual('STALE_CHILD_WORK', rejected['error'])

    def test_active_slot_change_does_not_attach_child_to_another_work(self):
        self.bind()
        original = self.case.work()
        original['status'] = 'suspended'
        cao.save_work(self.case.repo, original)
        other = copy.deepcopy(original)
        other.update(id='foreign-work', title='FOREIGN_COORDINATOR_SECRET', status='active', state_revision=0)
        cao.save_work(self.case.repo, other)
        index = cao.load_index(self.case.repo)
        index['active_work'] = other['id']
        cao.save_index(self.case.repo, index)
        result = self.case.run_cli('bootstrap')
        self.assertEqual(original['id'], result.get('work_id'), result)
        self.assertNotIn('FOREIGN_COORDINATOR_SECRET', json.dumps(result))
        self.assertEqual(original['id'], cao.load_session(self.case.repo, 'child-1', host='pi')['work_item_id'])

    def test_unbound_child_gets_assignment_diagnostic_not_full_startup(self):
        self.fixture.start_child()
        self.case.env.update(CAO_HOST='pi', PI_SESSION_ID='child-1')
        result = self.case.run_cli('bootstrap')
        self.assertEqual('assigned_task', result.get('mode'), result)
        self.assertFalse(result['assignment']['bound'])
        self.assertEqual('HOST_OWNED_ASSIGNED_TASK', result['assignment']['reason'])
        self.assertNotIn('context', result)
        self.assertNotIn('project_context', result)

    def test_primary_bootstrap_keeps_its_existing_schema(self):
        self.case.env.update(CAO_HOST='pi', PI_SESSION_ID='primary-fixture')
        result = self.case.run_cli('bootstrap')
        self.assertNotEqual('assigned_task', result.get('mode'))
        self.assertIn('guidance', result)
        self.assertIn('context', result)


class ReviewerQueryContext(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ImplementationHandoffTests('runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.prepare()
        self.fixture.start_child(child='readonly-child', prompt='Host-owned review')
        self.t = self.fixture.case
        session = cao.load_session(self.t.repo, 'readonly-child', host='pi')
        session['review_ticket'] = {'layer': 'historical', 'run_id': 'old-run'}
        cao.save_session(self.t.repo, session)
        self.t.env.update(CAO_HOST='pi', PI_SESSION_ID='readonly-child')

    def test_inherited_reviewer_queries_use_host_task_without_ticket_validation(self):
        for command in ('bootstrap', 'status', 'next'):
            with self.subTest(command=command):
                result = self.t.run_cli(command)
                self.assertEqual('assigned_task', result.get('mode'))
                assignment = result['assignment']
                self.assertEqual('review', assignment['kind'])
                self.assertTrue(assignment['bound'])
                self.assertEqual('historical', assignment['historical_ticket']['layer'])
                self.assertNotIn('context_package', assignment)
                self.assertNotIn('work_items', result)
                self.assertNotIn('native_reviews', json.dumps(result))
                self.assertLess(len(json.dumps(result).encode()), 8192)

    def test_stale_reviewer_ticket_does_not_expose_a_new_package(self):
        session = cao.load_session(self.t.repo, 'readonly-child', host='pi')
        session['review_ticket']['run_id'] = 'previous-run'
        cao.save_session(self.t.repo, session)
        result = self.t.run_cli('status')
        self.assertEqual('review', result['assignment']['kind'])
        self.assertEqual('SDD_REVIEW_HOST_OWNED', result['assignment']['reason'])
        self.assertNotIn('context_package', result['assignment'])
