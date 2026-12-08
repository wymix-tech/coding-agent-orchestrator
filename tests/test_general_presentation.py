"""General output preservation and provider navigation, independent of review control."""
import unittest
from scripts.cli_output import summarize
from tests.repair_helpers import RepairCase


class GeneralPresentation(unittest.TestCase):
    def test_compact_preserves_nested_state_and_bounds_logs(self):
        state={'ready':False,'missing_fields':['language'],'conflicts':['stack'],'revision':'v1'}
        full={'ok':False,'context':state,'results':[{'status':'failed','exit_code':2,'context':state}],'stderr':'x'*9000}
        result=summarize(full)
        self.assertEqual(state,result['context'])
        self.assertEqual(full['results'],result['results'])
        self.assertEqual(4000,len(result['stderr']))
        self.assertTrue(result['stderr_truncated'])
        self.assertEqual(9000,len(full['stderr']))

    def test_other_providers_navigation_and_compact_context(self):
        for provider in ('openspec','speckit'):
            case=RepairCase();case.setUp()
            try:
                (case.repo/('openspec' if provider=='openspec' else '.specify')).mkdir(exist_ok=True)
                rc,out=case.run_cli('sdd','select','--provider',provider);self.assertEqual(0,rc,out)
                for profile in ('light','standard','comprehensive'):
                    if profile=='light':
                        wid=case.start()
                    else:
                        rc,out=case.run_cli('path','assess','--profile',profile,'--reason','Fixture scope');self.assertEqual(0,rc,out)
                    rc,out=case.run_cli('next','--compact-json');self.assertEqual(0,rc,out)
                    self.assertFalse(any('bmad-' in p for p in out['guidance']['read_before_action']))
                    self.assertNotIn('native_reviews',case.read_work(wid)['sdd'])
                rc,out=case.run_cli('project','context','diff','--compact-json');self.assertEqual(0,rc,out)
                self.assertIn('ready',out['context'])
                self.assertIn('revision',out['context'])
            finally:
                case.doCleanups()

