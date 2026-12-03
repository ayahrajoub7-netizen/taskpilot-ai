import json
import random
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tools import registry
from tools.registry import ToolDispatcher, TOOLS, get_tool_schemas


class ToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'tasks.db'
        self.d = ToolDispatcher(self.path)

    def call(self, name, args=None):
        result = self.d.dispatch(name, args)
        self.assertTrue(result['ok'], result)
        self.assertIsNone(result['error'])
        return result['data']

    def pending(self, name, args):
        result = self.call(name, args)
        self.assertEqual(result['status'], 'awaiting_approval')
        return result['pending_action']

    def approve(self, action):
        result = self.d.resolve_approval(action['action_id'], True)
        self.assertTrue(result['ok'], result)
        return result['data']['result']

    def create_args(self):
        return dict(title='New assignment', deadline='2026-12-06', priority='high', estimated_hours=1.5)

    def test_schemas_and_write_flags(self):
        self.assertEqual(set(TOOLS), {s['name'] for s in get_tool_schemas()})
        self.assertEqual({n for n,s in TOOLS.items() if s['requires_approval']}, {'create_task','update_task','delete_task','save_schedule'})
        self.assertNotIn('resolve_approval', TOOLS)

    def test_seed_persistence(self):
        self.assertEqual(len(self.call('list_tasks')), 6)
        self.assertEqual(len(ToolDispatcher(self.path).dispatch('list_tasks')['data']), 6)
        self.assertEqual(self.call('get_task', {'task_id':1})['estimated_hours'], 2)

    def test_filters(self):
        results = self.call('search_tasks', {'query':'PRESENTATION','priority':'medium','deadline_before':'2026-12-05'})
        self.assertEqual([r['id'] for r in results], [2])
        self.assertEqual([r['id'] for r in self.call('list_tasks', {'deadline_after':'2026-12-06'})], [5,6])
        self.assertEqual(len(self.call('list_tasks', {'status':'completed'})), 1)

    def test_total(self):
        self.assertEqual(self.call('calculate_total_hours'), {'total_hours':10.0,'total_minutes':600,'task_count':6})
        self.assertEqual(self.call('calculate_total_hours', {'priority':'high'})['total_minutes'], 240)

    def test_sql_injection_literal(self):
        self.assertEqual(self.call('search_tasks', {'query':"' OR 1=1; DROP TABLE tasks; --"}), [])
        self.assertEqual(len(self.call('list_tasks')), 6)

    def test_create_approval(self):
        a = self.pending('create_task', self.create_args())
        self.assertEqual(len(self.call('list_tasks')), 6)
        task = self.approve(a)
        self.assertEqual(task['status'], 'pending')
        self.assertEqual(self.call('get_task', {'task_id':task['id']}), task)
        self.assertFalse(self.d.resolve_approval(a['action_id'], True)['ok'])

    def test_reject_create(self):
        a = self.pending('create_task', self.create_args())
        self.assertEqual(self.d.resolve_approval(a['action_id'], False)['data']['status'],'rejected')
        self.assertEqual(len(self.call('list_tasks')), 6)
        self.assertFalse(self.d.resolve_approval(a['action_id'], True)['ok'])

    def test_update_bound_arguments(self):
        changes = {'title':'Approved title'}
        a = self.pending('update_task', {'task_id':1,'changes':changes})
        changes['title'] = 'Mutated'
        a['arguments']['changes']['title'] = 'Tampered'
        self.assertEqual(self.call('get_task', {'task_id':1})['title'],'Review lecture notes')
        self.assertEqual(self.approve(a)['title'],'Approved title')

    def test_stale_update(self):
        a = self.pending('update_task', {'task_id':1,'changes':{'status':'completed'}})
        self.approve(self.pending('update_task', {'task_id':1,'changes':{'title':'Changed'}}))
        self.assertEqual(self.d.resolve_approval(a['action_id'], True)['error']['code'],'stale_approval')

    def test_delete_approval_and_no_reseed(self):
        a = self.pending('delete_task', {'task_id':1})
        self.assertEqual(self.call('get_task', {'task_id':1})['id'], 1)
        self.approve(a)
        self.assertFalse(self.d.dispatch('get_task', {'task_id':1})['ok'])
        self.assertEqual(len(ToolDispatcher(self.path).dispatch('list_tasks')['data']), 5)

    def test_reject_delete(self):
        a = self.pending('delete_task', {'task_id':2})
        self.d.resolve_approval(a['action_id'], False)
        self.assertEqual(self.call('get_task', {'task_id':2})['id'],2)

    def test_cross_session_approval(self):
        a = self.pending('delete_task', {'task_id':1})
        self.assertFalse(ToolDispatcher(self.path).resolve_approval(a['action_id'], True)['ok'])
        self.assertEqual(len(self.call('list_tasks')),6)
        self.approve(a)

    def test_bypass_attempt(self):
        self.assertFalse(self.d.dispatch('delete_task', {'task_id':1,'approved':True})['ok'])
        self.assertFalse(self.d.dispatch('resolve_approval', {})['ok'])
        self.assertEqual(len(self.call('list_tasks')),6)

    def test_schedule_capacity_and_lateness(self):
        plan = self.call('propose_schedule', {'start_date':'2026-12-04','daily_hours':2,'days':2})
        self.assertEqual(plan['scheduled_minutes'], 240)
        self.assertEqual(plan['late_task_ids'], [1,3])
        self.assertEqual(plan['schedule'][0]['entries'][0]['task_id'], 3)
        self.assertTrue(all(day['total_minutes'] <= 120 for day in plan['schedule']))
        self.assertEqual(sum(r['remaining_minutes'] for r in plan['unallocated']),330)
        self.assertNotIn(4, [e['task_id'] for day in plan['schedule'] for e in day['entries']])

    def test_save_schedule_approval(self):
        args = {'start_date':'2026-12-03','days':3}
        plan = self.call('propose_schedule', args)
        a = self.pending('save_schedule', args)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM schedules').fetchone()[0], 0)
        result = self.approve(a)
        self.assertEqual({k:v for k,v in result.items() if k != 'schedule_id'}, plan)
        with closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute('SELECT id, payload FROM schedules').fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], result['schedule_id'])
        self.assertEqual(json.loads(rows[0][1]), plan)

    def test_reject_save_schedule(self):
        a = self.pending('save_schedule', {'start_date':'2026-12-03'})
        self.d.resolve_approval(a['action_id'], False)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM schedules').fetchone()[0], 0)

    def test_stale_schedule(self):
        a = self.pending('save_schedule', {'start_date':'2026-12-03'})
        self.approve(self.pending('create_task', self.create_args()))
        self.assertEqual(self.d.resolve_approval(a['action_id'], True)['error']['code'],'stale_approval')

    def test_invalid_input(self):
        for name,args in [('create_task', {**self.create_args(),'title':' '}), ('create_task', {**self.create_args(),'estimated_hours':True}), ('create_task', {**self.create_args(),'deadline':'2026-02-30'}), ('create_task', {**self.create_args(),'estimated_hours':float('nan')}), ('get_task', {'task_id':False}), ('update_task', {'task_id':1,'changes':{'id':2}}), ('update_task', {'task_id':1,'changes':{}}), ('propose_schedule', {'start_date':'9999-12-31'}), ('list_tasks', {'deadline_after':'2026-12-05','deadline_before':'2026-12-04'})]:
            with self.subTest(name=name,args=args):
                self.assertEqual(self.d.dispatch(name,args)['error']['code'], 'invalid_input')
        self.assertEqual(self.d.dispatch('get_task', {'task_id':999})['error']['code'], 'not_found')
        self.assertEqual(self.d.dispatch('bogus')['error']['code'], 'unknown_tool')

    def test_empty_database(self):
        d = ToolDispatcher(Path(self.tmp.name)/'empty.db', seed=False)
        self.assertEqual(d.dispatch('list_tasks')['data'], [])
        self.assertEqual(d.dispatch('calculate_total_hours')['data']['total_minutes'], 0)
        self.assertEqual(d.dispatch('propose_schedule', {'start_date':'2026-12-02'})['data']['scheduled_minutes'], 0)


    def test_malformed_unicode_and_null(self):
        for text in ('\ud800', 'bad\x00text'):
            for name, args in [('search_tasks', {'query': text}),
                               ('create_task', {**self.create_args(), 'title': text}),
                               ('update_task', {'task_id':1, 'changes':{'title':text}})]:
                with self.subTest(name=name, text=repr(text)):
                    self.assertEqual(self.d.dispatch(name, args)['error']['code'], 'invalid_input')
        self.assertEqual(len(self.call('list_tasks')), 6)

    def test_unicode_search(self):
        task = self.approve(self.pending('create_task', {**self.create_args(), 'title':'Çalışma Straße'}))
        self.assertEqual([r['id'] for r in self.call('search_tasks', {'query':'çalışma STRASSE'})], [task['id']])

    def test_schema_copy(self):
        schemas = get_tool_schemas()
        create = next(s for s in schemas if s['name'] == 'create_task')
        create['parameters']['required'].clear()
        create['parameters']['properties']['priority']['enum'].append('urgent')
        self.assertFalse(self.d.dispatch('create_task', {})['ok'])
        self.assertFalse(self.d.dispatch('create_task', {**self.create_args(), 'priority':'urgent'})['ok'])

    def test_all_update_fields_and_rejection(self):
        before = self.call('get_task', {'task_id':1})
        changes = {'title':'Updated', 'deadline':'2026-12-07', 'priority':'low', 'estimated_hours':2.25, 'status':'completed'}
        a = self.pending('update_task', {'task_id':1,'changes':changes})
        self.assertTrue(self.d.resolve_approval(a['action_id'], False)['ok'])
        self.assertEqual(self.call('get_task', {'task_id':1}), before)
        a = self.pending('update_task', {'task_id':1,'changes':changes})
        result = self.approve(a)
        self.assertEqual(result, {'id':1, **changes})
        self.assertEqual(ToolDispatcher(self.path).dispatch('get_task', {'task_id':1})['data'], result)

    def test_concurrent_replay(self):
        a = self.pending('create_task', self.create_args())
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.d.resolve_approval(a['action_id'], True), range(8)))
        self.assertEqual(sum(r['ok'] for r in results), 1)
        self.assertEqual(len(self.call('list_tasks')), 7)

    def test_concurrent_conflicting_approvals(self):
        d2 = ToolDispatcher(self.path)
        a = self.pending('update_task', {'task_id':1,'changes':{'title':'First'}})
        b = d2.dispatch('update_task', {'task_id':1,'changes':{'title':'Second'}})['data']['pending_action']
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(d.resolve_approval, token['action_id'], True) for d,token in ((self.d,a),(d2,b))]
            results = [f.result() for f in results]
        self.assertEqual(sum(r['ok'] for r in results), 1)
        self.assertEqual(next(r for r in results if not r['ok'])['error']['code'], 'stale_approval')

    def test_schedule_invariants_randomized(self):
        rng = random.Random(42)
        d = ToolDispatcher(Path(self.tmp.name)/'random.db', seed=False)
        for i in range(24):
            args = dict(title=f'Task {i}', deadline=f'2026-12-{rng.randint(1,20):02d}', priority=rng.choice(['high','medium','low']), estimated_hours=rng.randint(1,480)/60, status=rng.choice(['pending','in_progress','completed']))
            a = d.dispatch('create_task', args)['data']['pending_action']
            self.assertTrue(d.resolve_approval(a['action_id'], True)['ok'])
        tasks = {r['id']:r for r in d.dispatch('list_tasks')['data'] if r['status'] != 'completed'}
        for _ in range(60):
            cap = rng.randint(1,600)
            days = rng.randint(1,15)
            args = dict(start_date=f'2026-12-{rng.randint(1,20):02d}', daily_hours=cap/60, days=days)
            result = d.dispatch('propose_schedule', args)
            self.assertTrue(result['ok'], result)
            plan = result['data']
            accounted = {i:0 for i in tasks}
            late = set()
            for day in plan['schedule']:
                self.assertEqual(day['total_minutes'], sum(e['minutes'] for e in day['entries']))
                self.assertLessEqual(day['total_minutes'], cap)
                for e in day['entries']:
                    self.assertGreater(e['minutes'], 0)
                    accounted[e['task_id']] += e['minutes']
                    self.assertEqual(e['late'], day['date'] > tasks[e['task_id']]['deadline'])
                    if e['late']: late.add(e['task_id'])
            self.assertEqual(plan['late_task_ids'], sorted(late))
            self.assertEqual(plan['scheduled_minutes'], sum(accounted.values()))
            for e in plan['unallocated']:
                accounted[e['task_id']] += e['remaining_minutes']
            self.assertEqual(accounted, {i:round(t['estimated_hours']*60) for i,t in tasks.items()})

    def test_failed_write_rolls_back_and_consumes_approval(self):
        a = self.pending('create_task', self.create_args())
        original_insert = self.d.database.insert
        def insert_then_fail(conn, args):
            original_insert(conn, args)
            raise sqlite3.OperationalError('simulated failure after INSERT')
        with patch.object(self.d.database, 'insert', side_effect=insert_then_fail):
            self.assertEqual(self.d.resolve_approval(a['action_id'], True)['error']['code'], 'database_error')
        self.assertEqual(len(self.call('list_tasks')), 6)
        self.assertEqual(self.d.resolve_approval(a['action_id'], True)['error']['code'], 'invalid_approval')

    def test_startup_error_envelope(self):
        with patch.object(registry, '_default', None), patch.dict('os.environ', {'TASKPILOT_DB': str(self.path / 'bad.db')}):
            self.assertEqual(registry.dispatch_tool('list_tasks')['error']['code'], 'database_error')

    def test_json_integer_forms(self):
        self.assertEqual(self.call('get_task', {'task_id': 1.0})['id'], 1)
        self.assertEqual(self.call('propose_schedule', {
            'start_date': '2026-12-03', 'days': 2.0,
        })['days'], 2)
        for number in (1.5, float('inf'), float(2**53)):
            with self.subTest(number=number):
                self.assertEqual(self.d.dispatch('get_task', {'task_id': number})['error']['code'],
                                 'invalid_input')

    def test_schema_string_bounds_and_formats(self):
        for name, args in (
            ('search_tasks', {'query': 'x' * 2000 + ' '}),
            ('create_task', {**self.create_args(), 'title': 'x' * 200 + ' '}),
            ('create_task', {**self.create_args(), 'deadline': ' 2026-12-06 '}),
            ('list_tasks', {'priority': ' high '}),
        ):
            with self.subTest(tool=name, fields=list(args)):
                self.assertEqual(self.d.dispatch(name, args)['error']['code'], 'invalid_input')

    def test_approval_expires_without_a_data_change(self):
        with patch.object(registry, 'monotonic', return_value=100):
            expired = self.pending('delete_task', {'task_id': 1})
        with patch.object(registry, 'monotonic', return_value=999):
            valid = self.pending('update_task', {'task_id': 2, 'changes': {'status': 'completed'}})
        with patch.object(registry, 'monotonic', return_value=1000):
            self.assertEqual(self.d.resolve_approval(expired['action_id'], True)['error']['code'],
                             'invalid_approval')
            self.assertEqual(self.approve(valid)['status'], 'completed')
        self.assertEqual(self.call('get_task', {'task_id': 1})['status'], 'pending')

    def test_resolution_without_a_session_does_not_initialize_storage(self):
        unopened = self.path.parent / 'unopened.db'
        with patch.object(registry, '_default', None), patch.dict('os.environ', {'TASKPILOT_DB': str(unopened)}):
            self.assertEqual(registry.resolve_tool_approval('missing', False)['error']['code'],
                             'invalid_approval')
            self.assertFalse(unopened.exists())

    def test_reads_and_previews_during_an_uncommitted_write(self):
        other = sqlite3.connect(self.path)
        self.addCleanup(other.close)
        other.execute('BEGIN IMMEDIATE')
        other.execute('UPDATE tasks SET status=? WHERE id=?', ('completed', 1))
        connect = sqlite3.connect
        with patch.object(registry.sqlite3, 'connect', side_effect=lambda path, **_: connect(path, timeout=0)):
            self.assertEqual(self.call('get_task', {'task_id': 1})['status'], 'pending')
            draft = self.call('delete_task', {'task_id': 1})
            self.assertEqual(draft['preview']['status'], 'pending')
            self.assertTrue(self.d.resolve_approval(draft['pending_action']['action_id'], False)['ok'])
        other.rollback()
        self.assertEqual(self.call('get_task', {'task_id': 1})['status'], 'pending')

    def test_default_dispatcher_rejects_empty_database_path(self):
        with patch.object(registry, '_default', None), patch.dict('os.environ', {'TASKPILOT_DB': ''}):
            result = registry.dispatch_tool('list_tasks')
            self.assertEqual(result['error']['code'], 'database_error')
            self.assertIsNone(registry._default)

    def test_empty_and_malformed_seed_files(self):
        root = self.path.parent
        (root / 'data').mkdir()
        seed_file = root / 'data/sample_tasks.json'
        database = root / 'new.db'
        with patch.object(registry, 'ROOT', root), patch.object(registry, '_default', None), \
                patch.dict('os.environ', {'TASKPILOT_DB': str(database)}):
            for raw in ('{}', '[{}]', '[null]', '{'):
                with self.subTest(seed=raw):
                    seed_file.write_text(raw, encoding='utf-8')
                    result = registry.dispatch_tool('list_tasks')
                    self.assertFalse(result['ok'])
                    self.assertEqual(result['error']['code'], 'database_error')
                    self.assertIsNone(registry._default)
            seed_file.write_text('[]', encoding='utf-8')
            self.assertEqual(registry.dispatch_tool('list_tasks')['data'], [])

    def test_seed_load_is_atomic_and_can_retry_after_duplicate_id(self):
        root = self.path.parent
        (root / 'data').mkdir()
        seed_file = root / 'data/sample_tasks.json'
        task = {'id': 1, **self.create_args()}
        database = root / 'new.db'
        with patch.object(registry, 'ROOT', root):
            seed_file.write_text(json.dumps([task, task]), encoding='utf-8')
            with self.assertRaises(sqlite3.IntegrityError):
                ToolDispatcher(database)
            with closing(sqlite3.connect(database)) as conn:
                self.assertEqual(conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [])
            seed_file.write_text(json.dumps([task]), encoding='utf-8')
            self.assertEqual(ToolDispatcher(database).dispatch('list_tasks')['data'], [{**task, 'status': 'pending'}])

    def test_sqlite_statement_failure_rolls_back_an_approved_update(self):
        # A trigger writes a diagnostic row and fails within the same SQLite transaction.
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript("""
                CREATE TABLE journal (task_id INTEGER);
                CREATE TRIGGER fail_task_update AFTER UPDATE ON tasks BEGIN
                    INSERT INTO journal VALUES (NEW.id);
                    SELECT RAISE(FAIL, 'test trigger');
                END;
            """)
        before = self.call('get_task', {'task_id': 1})
        draft = self.pending('update_task', {'task_id': 1, 'changes': {'status': 'completed'}})
        reply = self.d.resolve_approval(draft['action_id'], True)
        self.assertEqual(reply['error']['code'], 'database_error')
        self.assertEqual(self.call('get_task', {'task_id': 1}), before)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM journal').fetchone()[0], 0)

    def test_schemas_and_workflow_results_are_json_serializable(self):
        def round_trip(value):
            return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))

        schemas = get_tool_schemas()
        self.assertEqual(round_trip(schemas), schemas)
        task = self.approve(self.pending('create_task', {**self.create_args(), 'title': 'Lab étude'}))
        plan = self.call('propose_schedule', {'start_date': '2026-12-03', 'daily_hours': 3})
        self.assertEqual(round_trip(plan), plan)
        self.assertEqual(round_trip(self.call('search_tasks', {'query': 'ÉTUDE'})), [task])
        total = self.call('calculate_total_hours', {'query': 'ÉTUDE'})
        self.assertEqual(round_trip(total), {'total_hours': 1.5, 'total_minutes': 90, 'task_count': 1})
        other = ToolDispatcher(self.path)
        self.assertEqual(other.dispatch('get_task', {'task_id': task['id']})['data'], task)
        self.approve(self.pending('delete_task', {'task_id': task['id']}))
        missing = other.dispatch('get_task', {'task_id': task['id']})
        self.assertEqual(round_trip(missing)['error']['code'], 'not_found')


if __name__ == '__main__':
    unittest.main()
