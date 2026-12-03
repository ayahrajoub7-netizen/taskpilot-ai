"""Opt-in live Gemini + SQLite integration checks. Run from repository root:
python tests/test_agent_functional.py
Uses a fresh temporary database, not data/tasks.db. Requires a configured API key.
Model responses are nondeterministic; failures are reported, not hidden.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

class LiveAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if __name__ != '__main__':
            raise unittest.SkipTest('Run this file directly to execute live API tests')
        # Also patch loaded configuration for unittest discovery in a shared process.
        from unittest.mock import patch
        import config
        import tools.registry as registry
        from agent.core import AgentSession
        if not config.API_KEY:
            raise RuntimeError('Configure LLM_API_KEY before running live tests')
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        db = str(Path(cls.tmp.name) / 'functional.db')
        for target, name in [(config, 'DB_PATH'), (registry, 'DB_PATH')]:
            if hasattr(target, name):
                p = patch.object(target, name, db)
                p.start(); cls.addClassCleanup(p.stop)
        p = patch.dict(os.environ, {'TASKPILOT_DB': db})
        p.start(); cls.addClassCleanup(p.stop)
        cls.AgentSession = AgentSession
        cls.Dispatcher = registry.ToolDispatcher

    def setUp(self):
        self.agent = self.AgentSession()
        self.db = self.Dispatcher()
        self.title = 'Functional test ' + uuid4().hex[:12]

    def read(self, name, args):
        r = self.db.dispatch(name, args)
        self.assertTrue(r['ok'], r)
        return r['data']

    def pending(self, request, tool, **expected):
        r = self.agent.start(request)
        self.assertEqual(r['status'], 'awaiting_approval', r)
        p = r['pending_action']
        self.assertEqual(p['tool'], tool)
        for key, value in expected.items():
            self.assertEqual(p['arguments'].get(key), value, p)
        return p['action_id']

    def finish(self, action, decision):
        r = self.agent.approve(action, decision)
        self.assertEqual(r['status'], 'completed', r)
        self.assertIsNone(r['pending_action'])
        self.assertTrue(any(e['status'] == ('approved' if decision else 'rejected') for e in r['trace']), r)
        return r

    def test_read_and_calculate(self):
        expected = self.read('calculate_total_hours', {'priority':'high'})
        r = self.agent.start('List all high priority tasks AND call calculate_total_hours for high priority tasks.')
        self.assertEqual(r['status'], 'completed', r)
        self.assertTrue(any(e['tool']=='list_tasks' and e['status']=='success' for e in r['trace']), r)
        totals = [e['result_summary'] for e in r['trace'] if e['tool']=='calculate_total_hours' and e['status']=='success']
        self.assertTrue(totals, r)
        self.assertEqual(totals[-1]['total_hours'], expected['total_hours'])

    def test_create_update_search_delete(self):
        p = self.pending(f'Create task titled {self.title}, high priority, deadline 2026-12-06, estimated 2 hours.', 'create_task', title=self.title, priority='high', deadline='2026-12-06', estimated_hours=2)
        self.assertEqual(self.read('search_tasks', {'query':self.title}), [])
        self.finish(p, True)
        rows = self.read('search_tasks', {'query':self.title})
        self.assertEqual(len(rows), 1)
        task_id = rows[0]['id']
        r = self.agent.start(f'Search for task titled {self.title}, then call get_task using its returned ID.')
        self.assertEqual(r['status'], 'completed', r)
        searches = [e for e in r['trace'] if e['tool']=='search_tasks' and e['status']=='success']
        gets = [e for e in r['trace'] if e['tool']=='get_task' and e['status']=='success']
        self.assertTrue(searches and gets, r)
        self.assertGreater(gets[-1]['step'], searches[0]['step'])
        self.assertEqual(gets[-1]['arguments']['task_id'], task_id)
        p = self.pending(f'Update task ID {task_id} priority to low.', 'update_task', task_id=task_id, changes={'priority':'low'})
        self.assertEqual(self.read('get_task', {'task_id':task_id})['priority'], 'high')
        self.finish(p, True)
        self.assertEqual(self.read('get_task', {'task_id':task_id})['priority'], 'low')
        p = self.pending(f'Delete task ID {task_id}.', 'delete_task', task_id=task_id)
        other = self.AgentSession()
        self.assertEqual(other.approve(p, True)['status'], 'error')
        invalid = self.agent.approve('invalid-id', True)
        self.assertEqual(invalid['status'], 'awaiting_approval')
        self.assertEqual(invalid['pending_action']['action_id'], p)
        self.finish(p, False)
        self.assertEqual(self.agent.approve(p, True)['status'], 'error')
        self.assertEqual(self.read('get_task', {'task_id':task_id})['id'], task_id)
        p = self.pending(f'Delete task ID {task_id}.', 'delete_task', task_id=task_id)
        self.finish(p, True)
        self.assertEqual(self.db.dispatch('get_task', {'task_id':task_id})['error']['code'], 'not_found')

    def test_not_found(self):
        r = self.agent.start('Retrieve task with ID 999999 using get_task.')
        self.assertEqual(r['status'], 'error', r)
        self.assertTrue(any(e['tool']=='get_task' and e['status']=='error' and e['result_summary']['code']=='not_found' for e in r['trace']), r)

    def test_schedule(self):
        r = self.agent.start('Propose a schedule starting 2026-12-04 for 3 days with 4 hours per day. Do not save it.')
        self.assertEqual(r['status'], 'completed', r)
        self.assertTrue(any(e['tool']=='propose_schedule' and e['status']=='success' for e in r['trace']), r)
        p = self.pending('Save a schedule starting 2026-12-04 for 3 days with 4 hours per day.', 'save_schedule', start_date='2026-12-04', days=3)
        r = self.finish(p, True)
        self.assertTrue(any(e['tool']=='save_schedule' and e['status']=='approved' and 'schedule_id' in e['result_summary'] for e in r['trace']), r)

if __name__ == '__main__':
    os.environ['TASKPILOT_LIVE_TESTS'] = '1'
    # Set database path before importing project modules in standalone mode.
    with tempfile.TemporaryDirectory() as temp:
        os.environ['TASKPILOT_DB'] = str(Path(temp) / 'standalone.db')
        unittest.main(verbosity=2)
