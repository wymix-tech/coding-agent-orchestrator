# Historical retired CAO review-controller contract; not part of unittest discovery.
"""Cross-session recovery does not recreate rounds or rewrite judgments."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.review_resume import archived_message, canonical_source
from scripts.review_observation import artifact_record
from tests import test_conformance_knowledge as fixtures


class ArchiveRecovery(unittest.TestCase):
    def test_only_bound_session_assistant_message_matching_observed_hash_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'native.jsonl'
            text = '- Original finding\n\n```acceptance-report\n{}\n```'
            session = {'host': 'pi', 'host_session_id': 'bound-child', 'review_output_sha256': hashlib.sha256(text.strip().encode()).hexdigest()}
            def write(identity, role):
                path.write_text(json.dumps({'type': 'session', 'id': identity}) + '\n' + json.dumps({'type': 'message', 'message': {'role': role, 'content': [{'type': 'text', 'text': text}]}}) + '\n')
            write('other-child', 'assistant')
            self.assertIsNone(archived_message(root, session, [str(path)]))
            write('bound-child', 'toolResult')
            self.assertIsNone(archived_message(root, session, [str(path)]))
            write('bound-child', 'assistant')
            self.assertEqual(text, archived_message(root, session, [str(path)]))


class ResumeCLI(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.SessionConformance()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.t = self.fixture.t
        self.packages = self.fixture.prepare('--external-session')['reviews']

    def collect(self, package, text):
        from tests.helpers import bind_fixture_reviewer, publish_fixture_review
        run = self.t.work()['sdd']['native_reviews'][package['layer']]
        reviewer = bind_fixture_reviewer(self.t.repo, run, package['layer'], 'fixture-model')
        publish_fixture_review(self.t.repo, reviewer, text)
        return reviewer

    def test_pending_review_can_register_inline_through_real_host_without_product_writes(self):
        import shlex
        from scripts.delegation_adapters import REGISTRY
        from tests.test_native_route_sync import ROOT
        row = {'version': 1, 'plugin': 'single-observed', 'tool': 'subagent',
               'match': {'agent': 'reviewer'}, 'task_mode': 'single',
               'prompt_field': 'task', 'agent_field': 'agent',
               'blocking_path': 'async', 'blocking_value': False}
        before = self.t.work()['sdd']['native_reviews']
        contract = json.dumps(row)
        command = f'{ROOT / "cao"} delegation register --manifest-json {shlex.quote(contract)}'
        rejected = self.t.product_write()
        self.assertEqual('deny', rejected['decision'])
        self.assertIn('CLASSIFY_REQUIRED', rejected['reason'])
        allowed = self.t.hook('pre_tool', tool_name='bash', toolCallId='register-adapter',
                              tool_input={'command': command})
        self.assertEqual('allow', allowed['decision'])
        self.t.run_cli('delegation', 'register', '--manifest-json', contract)
        self.t.hook('post_tool', tool_name='bash', toolCallId='register-adapter', tool_input={'command': command})
        self.assertIn(row, json.loads((self.t.repo / REGISTRY).read_text()))
        self.assertEqual(before, self.t.work()['sdd']['native_reviews'])
        self.assertEqual('deny', self.t.product_write()['decision'])

    def test_resume_recovers_bound_output_and_leaves_unbound_ticket_for_launch(self):
        bound, unbound = self.packages[:2]
        self.collect(bound, '- Preserved original finding')
        before = self.t.work()['sdd']['native_reviews']
        result = self.t.run_cli('sdd', 'review', 'resume', expected=2)
        rows = {row['layer']: row for row in result['layers']}
        self.assertEqual('drafted', rows[bound['layer']]['phase'])
        self.assertEqual('launch_required', rows[unbound['layer']]['phase'])
        after = self.t.work()['sdd']['native_reviews']
        self.assertEqual(before[bound['layer']]['execution_binding'], after[bound['layer']]['execution_binding'])
        self.assertEqual(before[unbound['layer']], after[unbound['layer']])
        self.assertEqual(before['_contract'], after['_contract'])

    def test_status_guidance_launches_unbound_tickets_before_resuming_outputs(self):
        from scripts.native_obligations import dispatch_review_next
        records = self.t.work()['sdd']['native_reviews']
        layer = self.packages[0]['layer']
        result = dispatch_review_next(records, [layer], records[layer]['inputs'])
        self.assertIn('delegation register --manifest-json', result)
        self.assertIn('delegation launch', result)
        self.assertIn('unbound', result)

    def test_unbound_ticket_returns_launch_action_without_replacing_round(self):
        before = self.t.work()['sdd']['native_reviews']
        result = self.t.run_cli('sdd', 'review', 'resume', expected=2)
        self.assertFalse(result['ok'])
        self.assertEqual(before, self.t.work()['sdd']['native_reviews'])
        for row in result['layers']:
            self.assertEqual('launch_required', row['phase'])
            self.assertIn('delegation register --manifest-json', row['next'])
            self.assertIn('delegation launch', row['next'])
            self.assertIn('prompt_file', row)
        self.assertIn('unbound', result['next'])

    def test_resume_drafts_canonical_bytes_and_preserves_existing_triage_and_round(self):
        for package in self.packages:
            self.collect(package, '- Actual original finding')
        before = self.t.work()['sdd']['native_reviews']
        out = self.t.run_cli('sdd', 'review', 'resume')
        self.assertTrue(all(row['phase'] == 'drafted' for row in out['layers']))
        report_path = self.t.repo / out['layers'][0]['report']
        report = json.loads(report_path.read_text())
        report['findings'][0].update(verdict='false', disposition='reject', evidence='Original claim refuted by inspected guard')
        report_path.write_text(json.dumps(report))
        self.t.run_cli('sdd', 'review', 'resume')
        self.assertEqual(report, json.loads(report_path.read_text()))
        self.assertEqual(before, self.t.work()['sdd']['native_reviews'])
        package = self.packages[0]
        blocked = self.t.run_cli('sdd', 'review', 'begin', '--layer', package['layer'], '--instructions', self.fixture.instructions, '--model', 'fixture-model', '--restart', expected=2)
        self.assertEqual('NATIVE_REVIEW_EVIDENCE_RECOVERY_REQUIRED', blocked['error'])

    def test_legacy_full_transcript_recovery_and_other_layer_waiting(self):
        from scripts.cao_sessions import load_session, save_session
        package = self.packages[0]
        text = '- Original legacy finding\n\n```acceptance-report\n{}\n```'
        reviewer = self.collect(package, text)
        child = load_session(self.t.repo, reviewer['session_id'], host='pi')
        child.pop('review_message_artifact')
        save_session(self.t.repo, child)
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'child.jsonl'
            archive.write_text(json.dumps({'type': 'session', 'id': reviewer['session_id']}) + '\n' + json.dumps({'type': 'message', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}}) + '\n')
            result = self.t.run_cli('sdd', 'review', 'resume', '--layer', package['layer'], '--transcript', str(archive))
        row = result['layers'][0]
        self.assertEqual('drafted', row['phase'])
        self.assertEqual('- Original legacy finding', (self.t.repo / row['source']).read_text())
        self.assertEqual(package['run_id'], self.t.work()['sdd']['native_reviews'][package['layer']]['id'])

    def test_draft_without_source_uses_collected_artifact(self):
        package = self.packages[0]
        self.collect(package, '- Original output')
        out = self.t.run_cli('sdd', 'review', 'draft', '--layer', package['layer'])
        self.assertEqual(1, len(out['findings']))

    def test_resume_repairs_source_pointer_without_changing_judgments(self):
        package = self.packages[0]
        self.collect(package, '- Original output')
        drafted = self.t.run_cli('sdd', 'review', 'draft', '--layer', package['layer'])
        path = self.t.repo / drafted['report']
        report = json.loads(path.read_text())
        report['findings'][0].update(verdict='false', disposition='reject', evidence='Original claim refuted by guard')
        copied = self.t.repo / '_bmad-output/copied.md'
        copied.write_text('- Original output')
        report['findings_file'] = copied.relative_to(self.t.repo).as_posix()
        path.write_text(json.dumps(report))
        copied.write_text('damaged external copy')
        result = self.t.run_cli('sdd', 'review', 'resume', '--layer', package['layer'])
        updated = json.loads(path.read_text())
        self.assertEqual(report['findings'], updated['findings'])
        self.assertEqual(result['layers'][0]['source'], updated['findings_file'])
        self.assertNotEqual(report['findings_file'], updated['findings_file'])

    def test_multi_layer_resume_failure_returns_a_diagnostic_instead_of_crashing(self):
        from scripts.cao_work_store import load_work, save_work
        work = load_work(self.t.repo, self.t.wid)
        work['sdd']['native_reviews']['_contract']['sources'] = ['missing-native-instructions.md']
        save_work(self.t.repo, work)
        result = self.t.run_cli('sdd', 'review', 'resume', '--layer', self.packages[0]['layer'], expected=2)
        self.assertFalse(result['ok'])
        self.assertIn('error', result)


    def test_resume_restores_pinned_archive_even_with_another_valid_candidate(self):
        from tests.helpers import publish_fixture_review
        from scripts.cao_sessions import load_session
        package = self.packages[0]
        reviewer = self.collect(package, '- Pinned original finding')
        draft = self.t.run_cli('sdd', 'review', 'draft', '--layer', package['layer'])
        report_path = self.t.repo / draft['report']
        report = json.loads(report_path.read_text())
        publish_fixture_review(self.t.repo, reviewer, '- Different subsequent finding')
        session = load_session(self.t.repo, reviewer['session_id'], host='pi')
        pinned = next(row for row in session['review_output_history'] if row.get('event_id') == report['source_event_id'])
        (self.t.repo / pinned['path']).unlink()
        (self.t.repo / pinned['original_message']['path']).unlink()
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'pinned-session.jsonl'
            archive.write_text(json.dumps({'type': 'session', 'id': reviewer['session_id']}) + '\n' +
                               json.dumps({'message': {'role': 'assistant', 'content': '- Pinned original finding'}}) + '\n')
            result = self.t.run_cli('sdd', 'review', 'resume', '--layer', package['layer'], '--transcript', str(archive))
        self.assertEqual(report, json.loads(report_path.read_text()))
        self.assertEqual(pinned['path'], result['layers'][0]['source'])


class OutputHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.run = {'id': 'run', 'layer': 'blind-hunter', 'input_sha256': 'input',
                    'task_binding_version': 1, 'context_package': {'version': 1},
                    'execution_binding': {'session_id': 'child', 'host': 'pi'}}
        self.work = {'sdd': {'native_reviews': {'blind-hunter': self.run}}}
        from scripts.review_observation import ticket
        self.session = {'id': 'child', 'review_ticket': ticket(self.run, 'blind-hunter')}
        self.package = {'required_reads': ['changes.diff'],
                        'required_phases': ['diff_content_observed', 'final_output_observed']}
        for target, replacement in [
            ('scripts.review_observation.save_session', lambda *args: None),
            ('scripts.cao_sessions.load_session', lambda *args, **kwargs: self.session),
            ('scripts.review_packages.policy', lambda *args, **kwargs: self.package),
            ('scripts.review_dispatch.bundle_root', lambda *args: self.repo / 'outputs')]:
            stub = patch(target, replacement)
            stub.start()
            self.addCleanup(stub.stop)

    def emit(self, text, identity):
        from scripts.review_observation import observe
        observe(self.repo, self.work, self.session,
                {'event_id': identity, 'last_assistant_message': text}, 'turn_end')

    def reads(self):
        self.session.update(review_read_paths=['changes.diff'],
                            review_completed_phases=['diff_content_observed'])

    def test_confirmation_preserves_qualified_findings_and_immutable_history(self):
        from scripts.review_observation import diagnose
        self.reads()
        self.emit('- Finding', 'finding')
        selected = dict(self.session['review_message_artifact'])
        self.emit('I have read the remaining inputs.', 'ack')
        self.assertEqual(selected, self.session['review_message_artifact'])
        self.assertEqual(2, len(self.session['review_output_history']))
        self.assertTrue(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])

    def test_same_hash_reemission_qualifies_only_new_observation(self):
        from scripts.review_observation import diagnose, validate_source
        self.emit('- Finding', 'early')
        self.reads()
        state = diagnose(self.repo, self.work, 'blind-hunter')
        self.assertFalse(state['completion_ready'])
        with self.assertRaisesRegex(ValueError, 'OUTPUT_BEFORE_REQUIRED_READS'):
            validate_source(self.repo, self.run, self.repo / state['artifacts'][0]['path'])
        self.emit('Read all inputs.', 'ack')
        self.assertFalse(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])
        self.emit('- Finding', 'reissued')
        history = self.session['review_output_history']
        self.assertEqual(3, len(history))
        self.assertNotEqual(history[0]['observation_sequence'], history[2]['observation_sequence'])
        self.assertEqual(history[0]['message_sha256'], history[2]['message_sha256'])
        self.assertFalse(history[0]['eligible'])
        self.assertTrue(history[2]['eligible'])
        self.assertTrue(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])

    def test_duplicate_host_event_is_idempotent_and_different_outputs_are_candidates(self):
        from scripts.review_observation import diagnose
        self.reads()
        self.emit('- First finding', 'one')
        self.emit('- First finding', 'one')
        self.emit('- Second finding', 'two')
        self.assertEqual(2, len(self.session['review_output_history']))
        self.assertEqual(2, len(diagnose(self.repo, self.work, 'blind-hunter')['candidates']))

    def test_plain_acknowledgement_and_legacy_unknown_timing_are_not_ready(self):
        from scripts.review_observation import diagnose, validate_source
        self.reads()
        self.emit('Read all inputs.', 'ack')
        self.assertFalse(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])
        self.session.pop('review_output_history')
        self.session.pop('review_output_history_version')
        output = self.repo / 'legacy.md'
        output.write_text('- Legacy finding')
        self.session['review_message_artifact'] = artifact_record(self.repo, output)
        self.session['review_output_sha256'] = hashlib.sha256(output.read_bytes()).hexdigest()
        self.assertFalse(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])
        with self.assertRaisesRegex(ValueError, 'OUTPUT_TIMING_UNPROVEN'):
            validate_source(self.repo, self.run, output)

    def test_distinct_candidates_require_source_and_report_pins_event(self):
        self.reads()
        self.emit('- First finding', 'one')
        self.emit('- Second finding', 'two')
        with self.assertRaisesRegex(ValueError, 'SOURCE_AMBIGUOUS'):
            canonical_source(self.repo, self.work, 'blind-hunter')
        chosen = self.session['review_output_history'][0]
        report = self.repo / 'outputs/report.json'
        report.write_text(json.dumps({'source_sha256': chosen['sha256'], 'source_event_id': chosen['event_id']}))
        self.assertEqual(chosen['path'], canonical_source(self.repo, self.work, 'blind-hunter'))

    def test_early_source_path_stays_unqualified_after_same_bytes_are_reissued(self):
        from scripts.review_observation import validate_source
        self.emit('- Finding', 'early')
        early = self.session['review_output_history'][0]
        self.reads()
        self.emit('- Finding', 'later')
        with self.assertRaisesRegex(ValueError, 'OUTPUT_BEFORE_REQUIRED_READS'):
            validate_source(self.repo, self.run, self.repo / early['path'])
        later = self.session['review_output_history'][-1]
        self.assertEqual(later['event_id'], validate_source(self.repo, self.run, self.repo / later['path'])['event_id'])

    def test_recovery_preserves_event_timing_and_does_not_invent_observation(self):
        from scripts.review_observation import recover_message
        self.emit('- Finding', 'early')
        early = self.session['review_output_history'][0]
        self.reads()
        with self.assertRaisesRegex(ValueError, 'OUTPUT_BEFORE_REQUIRED_READS'):
            recover_message(self.repo, self.work, 'blind-hunter', '- Finding')
        self.assertEqual(1, len(self.session['review_output_history']))
        self.assertFalse(early['eligible'])
        with self.assertRaisesRegex(ValueError, 'OUTPUT_SOURCE_MISMATCH'):
            recover_message(self.repo, self.work, 'blind-hunter', '- Invented finding')

    def test_explicit_zero_findings_are_valid_but_empty_output_is_not(self):
        from scripts.review_observation import diagnose
        self.reads()
        self.emit('   ', 'empty')
        self.assertFalse(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])
        self.emit('[]', 'zero')
        self.assertTrue(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])

    def test_original_message_tampering_invalidates_extracted_findings(self):
        from scripts.review_observation import diagnose, validate_source
        self.reads()
        self.emit('- Finding', 'one')
        observed = self.session['review_output_history'][0]
        (self.repo / observed['original_message']['path']).write_text('tampered')
        self.assertFalse(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])
        with self.assertRaisesRegex(ValueError, 'COLLECTED_EVIDENCE_CHANGED'):
            validate_source(self.repo, self.run, self.repo / observed['path'])

    def test_collection_gate_uses_observation_timing_instead_of_later_reads(self):
        from scripts.review_packages import require_collected
        self.work['sdd']['native_reviews']['_contract'] = {'layers': ['blind-hunter']}
        self.emit('- Finding', 'early')
        self.reads()
        self.emit('I have now read all inputs.', 'ack')
        with self.assertRaisesRegex(ValueError, 'OUTPUT_BEFORE_REQUIRED_READS|FINDINGS_INVALID'):
            require_collected(self.repo, self.work)

    def test_archive_recovery_prefers_qualified_history_over_latest_acknowledgement(self):
        self.session.update(host='pi', host_session_id='native-child')
        self.reads()
        self.emit('- Qualified finding', 'finding')
        self.emit('Read all inputs.', 'ack')
        archive = self.repo / 'native-child.jsonl'
        archive.write_text('\n'.join(json.dumps(record) for record in [
            {'type': 'session', 'id': 'native-child'},
            {'message': {'role': 'assistant', 'content': '- Qualified finding'}},
            {'message': {'role': 'assistant', 'content': 'Read all inputs.'}}]) + '\n')
        self.assertEqual('- Qualified finding', archived_message(self.repo, self.session, [archive]))

    def test_readiness_requires_unambiguous_or_pinned_candidate(self):
        from scripts.review_observation import diagnose
        self.reads()
        self.emit('- First finding', 'one')
        self.emit('- Second finding', 'two')
        state = diagnose(self.repo, self.work, 'blind-hunter')
        self.assertFalse(state['completion_ready'])
        self.assertEqual('NATIVE_REVIEW_SOURCE_AMBIGUOUS', state['source_selection_error'])
        chosen = self.session['review_output_history'][0]
        (self.repo / 'outputs/report.json').write_text(json.dumps({
            'source_sha256': chosen['sha256'], 'source_event_id': chosen['event_id']}))
        self.assertTrue(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])

    def test_changing_bound_reviewer_cannot_relabel_observed_output(self):
        from scripts.review_observation import diagnose, validate_source
        self.run['execution_binding']['reviewer'] = {'session_id': 'reviewer-one'}
        self.reads()
        self.emit('- Finding', 'one')
        record = self.session['review_output_history'][0]
        self.run['execution_binding']['reviewer']['session_id'] = 'reviewer-two'
        self.assertFalse(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])
        with self.assertRaises(ValueError):
            validate_source(self.repo, self.run, self.repo / record['path'])

    def test_legacy_digest_is_preserved_when_confirmation_starts_history(self):
        from scripts.review_observation import recover_message
        self.reads()
        legacy = '- Legacy observed finding'
        expected = hashlib.sha256(legacy.encode()).hexdigest()
        self.session['review_output_sha256'] = expected
        self.emit('Read all inputs.', 'ack')
        self.assertEqual(expected, self.session['review_output_history'][0]['message_sha256'])
        with self.assertRaisesRegex(ValueError, 'OUTPUT_TIMING_UNPROVEN'):
            recover_message(self.repo, self.work, 'blind-hunter', legacy)

    def test_repeated_write_cannot_recertify_tampered_snapshot_bytes(self):
        from scripts.review_observation import collect_written_artifact, diagnose
        self.reads()
        source = self.repo / 'outputs/findings.md'
        source.parent.mkdir()
        source.write_text('- Reviewer original finding')
        payload = {'tool_name': 'write', 'tool_input': {'path': 'outputs/findings.md', 'content': source.read_text()}}
        with patch('scripts.bmad_project.output_dirs', return_value=['outputs']):
            collect_written_artifact(self.repo, self.work, self.session, {**payload, 'event_id': 'first'})
            original = self.session['review_output_history'][0]
            (self.repo / original['path']).write_text('- Injected finding never emitted by reviewer')
            collect_written_artifact(self.repo, self.work, self.session, {**payload, 'event_id': 'repeat'})
        self.assertEqual(1, len(self.session['review_output_history']))
        self.assertFalse(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])
        self.assertEqual('NATIVE_REVIEW_COLLECTED_EVIDENCE_CHANGED', self.session.get('review_binding_error'))

    def test_report_event_pin_rejects_unqualified_and_unknown_events(self):
        from scripts import review_observation
        self.emit('- Finding', 'early')
        early = self.session['review_output_history'][0]
        self.reads()
        self.emit('- Finding', 'qualified')
        qualified = self.session['review_output_history'][-1]
        source = self.repo / qualified['path']
        for identity in (early['event_id'], 'another-ticket-event'):
            with self.assertRaisesRegex(ValueError, 'NATIVE_REVIEW_OUTPUT_EVENT_MISMATCH'):
                review_observation.validate_source_event(self.repo, self.run, source, {'source_event_id': identity})
        self.assertEqual(qualified['event_id'], review_observation.validate_source_event(
            self.repo, self.run, source, {'source_event_id': qualified['event_id']})['event_id'])

    def test_report_can_pin_older_qualified_event_with_identical_source_bytes(self):
        from scripts import review_observation
        self.reads()
        source = self.repo / 'outputs/findings.md'
        source.parent.mkdir()
        source.write_text('- Finding')
        payload = {'tool_name': 'write', 'tool_input': {'path': 'outputs/findings.md', 'content': source.read_text()}}
        with patch('scripts.bmad_project.output_dirs', return_value=['outputs']):
            review_observation.collect_written_artifact(self.repo, self.work, self.session, {**payload, 'event_id': 'one'})
            first = self.session['review_output_history'][0]
            review_observation.collect_written_artifact(self.repo, self.work, self.session, {**payload, 'event_id': 'two'})
        result = review_observation.validate_source_event(
            self.repo, self.run, self.repo / first['path'], {'source_event_id': first['event_id']})
        self.assertEqual(first['event_id'], result['event_id'])


    def test_context_corruption_rejects_explicit_source_as_well_as_readiness(self):
        from scripts.review_observation import diagnose, validate_source
        self.reads()
        self.emit('- Qualified finding', 'one')
        source = self.repo / self.session['review_output_history'][0]['path']
        with patch('scripts.review_packages.policy', side_effect=ValueError('NATIVE_REVIEW_CONTEXT_PACKAGE_CHANGED')):
            self.assertFalse(diagnose(self.repo, self.work, 'blind-hunter')['completion_ready'])
            with self.assertRaisesRegex(ValueError, 'CONTEXT_PACKAGE_CHANGED'):
                validate_source(self.repo, self.run, source)
