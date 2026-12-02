"""Role 4: deterministic task tools and session-scoped approval dispatcher.

Only dispatch() is model-facing. resolve_approval() is trusted UI/agent code.
"""
import json
import math
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from time import monotonic

PRIORITIES = ('high', 'medium', 'low')
STATUSES = ('pending', 'in_progress', 'completed')
ROOT = Path(__file__).resolve().parents[1]
FIELDS = ('title', 'deadline', 'priority', 'estimated_hours', 'status')
APPROVAL_TTL_SECONDS = 15 * 60
MAX_SAFE_FLOAT_INTEGER = 2**53 - 1


def prop(kind, **kwargs):
    return {'type': kind, **kwargs}


TASK_FIELDS = {
    'title': prop('string', minLength=1, maxLength=200,
                  description='Task title with at least one non-whitespace character.'),
    'deadline': prop('string', format='date'),
    'priority': prop('string', enum=list(PRIORITIES)),
    'estimated_hours': prop('number', minimum=1/60, maximum=168,
                            description='Estimated hours in whole-minute increments, e.g. 1.25 for 75 minutes.'),
    'status': prop('string', enum=list(STATUSES)),
}
ID = prop('integer', minimum=1, maximum=2**63-1)
FILTERS = {'query': prop('string', maxLength=2000), 'priority': TASK_FIELDS['priority'],
           'status': TASK_FIELDS['status'], 'deadline_before': prop('string', format='date'),
           'deadline_after': prop('string', format='date')}
SCHEDULE = {'start_date': prop('string', format='date'),
            'daily_hours': prop('number', minimum=1/60, maximum=24,
                                description='Daily capacity in whole-minute increments. Default: 4 hours.'),
            'days': prop('integer', minimum=1, maximum=365)}


def spec(description, properties, required=(), approval=False):
    return {'description': description, 'parameters': {'type': 'object',
            'properties': properties, 'required': list(required),
            'additionalProperties': False}, 'requires_approval': approval}


TOOLS = {
    'list_tasks': spec('List or filter tasks; deadline bounds are inclusive.', FILTERS),
    'get_task': spec('Retrieve a task by ID.', {'task_id': ID}, ['task_id']),
    'search_tasks': spec('Search task titles or filter tasks.', FILTERS),
    'calculate_total_hours': spec('Sum estimated hours for matching tasks, including completed unless filtered.', FILTERS),
    'propose_schedule': spec('Allocate unfinished tasks by deadline and priority; report late and unallocated work.', SCHEDULE, ['start_date']),
    'create_task': spec('Create a task after human approval; status defaults to pending.', TASK_FIELDS, FIELDS[:-1], True),
    'update_task': spec('Update specified fields of a task after approval.', {'task_id': ID, 'changes': prop('object', properties=TASK_FIELDS, additionalProperties=False, minProperties=1)}, ['task_id', 'changes'], True),
    'delete_task': spec('Delete a task after human approval.', {'task_id': ID}, ['task_id'], True),
    'save_schedule': spec('Save the exact proposed schedule after human approval.', SCHEDULE, ['start_date'], True),
}


def get_tool_schemas():
    """Provider-neutral function definitions; approval metadata stays server-side."""
    return [{'name': name, 'description': item['description'], 'parameters': deepcopy(item['parameters'])}
            for name, item in TOOLS.items()]


class Invalid(ValueError):
    def __init__(self, message, code='invalid_input'):
        super().__init__(message)
        self.code = code


def ok(data):
    return {'ok': True, 'data': data, 'error': None}


def error(code, message):
    return {'ok': False, 'data': None, 'error': {'code': code, 'message': message}}


def validate_date(value):
    if not isinstance(value, str):
        raise Invalid('Date must be YYYY-MM-DD.')
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except ValueError:
        raise Invalid('Date must be a valid YYYY-MM-DD.') from None


def validate(value, schema, name='arguments'):
    kind = schema['type']
    if kind == 'object':
        if not isinstance(value, dict):
            raise Invalid(f'{name} must be an object.')
        props = schema.get('properties', {})
        if set(value) - set(props) or set(schema.get('required', [])) - set(value):
            raise Invalid(f'{name} contains unknown or missing fields.')
        if len(value) < schema.get('minProperties', 0):
            raise Invalid(f'{name} cannot be empty.')
        return {k: validate(v, props[k], k) for k, v in value.items()}
    if kind == 'string':
        if not isinstance(value, str):
            raise Invalid(f'{name} must be a string.')
        try:
            value.encode('utf-8')
        except UnicodeEncodeError:
            raise Invalid(f'{name} contains invalid Unicode.') from None
        if '\x00' in value:
            raise Invalid(f'{name} contains a null character.')
        if not schema.get('minLength', 0) <= len(value) <= schema.get('maxLength', math.inf):
            raise Invalid(f'{name} has an invalid length.')
        if schema.get('format') == 'date':
            validate_date(value)
        if name in ('title', 'query'):
            value = value.strip()
            if len(value) < schema.get('minLength', 0):
                raise Invalid(f'{name} cannot be blank.')
    elif kind in ('integer', 'number'):
        if type(value) not in (int, float):
            raise Invalid(f'{name} must be numeric.')
        if not schema['minimum'] <= value <= schema['maximum']:
            raise Invalid(f'{name} is outside the allowed range.')
        if kind == 'integer':
            if type(value) is float and (not value.is_integer() or abs(value) > MAX_SAFE_FLOAT_INTEGER):
                raise Invalid(f'{name} must be an exact integer.')
            value = int(value)
        else:
            minutes = round(value * 60)
            if not math.isclose(value * 60, minutes, rel_tol=0, abs_tol=1e-6):
                raise Invalid(f'{name} must correspond to whole minutes (e.g. 1.5 hours).')
            value = minutes / 60
    if 'enum' in schema and value not in schema['enum']:
        raise Invalid(f'{name} must be one of {schema["enum"]}.')
    return value


class TaskDatabase:
    """File-backed SQLite. Schema/seed setup is administrative, not a model tool."""
    def __init__(self, db_path=None, *, seed=True):
        self.path = str(db_path if db_path is not None else os.getenv('TASKPILOT_DB', str(ROOT / 'data/tasks.db')))
        if not self.path or self.path == ':memory:':
            raise ValueError('Use a temporary file for isolated tests.')
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                deadline TEXT NOT NULL, priority TEXT NOT NULL CHECK(priority IN ('high','medium','low')),
                estimated_minutes INTEGER NOT NULL CHECK(estimated_minutes BETWEEN 1 AND 10080),
                status TEXT NOT NULL CHECK(status IN ('pending','in_progress','completed')),
                revision INTEGER NOT NULL DEFAULT 1)''')
            conn.execute('CREATE INDEX IF NOT EXISTS task_filters ON tasks(status, priority, deadline)')
            conn.execute('CREATE TABLE IF NOT EXISTS schedules (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL)')
            conn.execute('CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            if not conn.execute("SELECT 1 FROM metadata WHERE key='initialized'").fetchone():
                if seed and not conn.execute('SELECT 1 FROM tasks LIMIT 1').fetchone():
                    rows = json.loads((ROOT / 'data/sample_tasks.json').read_text(encoding='utf-8'))
                    if not isinstance(rows, list):
                        raise Invalid('Sample tasks must be a JSON array.')
                    for row in rows:
                        if not isinstance(row, dict) or 'id' not in row:
                            raise Invalid('Each sample task must be an object with an id.')
                        task_id = validate(row['id'], ID, 'id')
                        args = validate({k: v for k, v in row.items() if k != 'id'},
                                        TOOLS['create_task']['parameters'])
                        self.insert(conn, args, task_id)
                conn.execute("INSERT INTO metadata VALUES ('initialized','1')")

    @contextmanager
    def transaction(self, *, write=True):
        conn = sqlite3.connect(self.path, timeout=5)
        try:
            conn.row_factory = sqlite3.Row
            conn.create_function('casefold', 1, str.casefold, deterministic=True)
            if not write:
                conn.execute('PRAGMA query_only = ON')
            conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def public(row):
        return {'id': row['id'], 'title': row['title'], 'deadline': row['deadline'],
                'priority': row['priority'], 'estimated_hours': row['estimated_minutes']/60,
                'status': row['status']}

    @staticmethod
    def fetch(conn, task_id):
        row = conn.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        if row is None:
            raise Invalid(f'Task {task_id} not found.', 'not_found')
        return row

    @staticmethod
    def insert(conn, args, task_id=None):
        cursor = conn.execute('INSERT INTO tasks(id,title,deadline,priority,estimated_minutes,status) VALUES(?,?,?,?,?,?)',
                              (task_id, args['title'], args['deadline'], args['priority'], round(args['estimated_hours']*60), args.get('status','pending')))
        return TaskDatabase.public(TaskDatabase.fetch(conn, cursor.lastrowid))

    @staticmethod
    def rows(conn, args):
        if args.get('deadline_after', '') > args.get('deadline_before', '9999-12-31'):
            raise Invalid('deadline_after cannot exceed deadline_before.')
        clauses, params = [], []
        for key, column, op in [('priority','priority','='), ('status','status','='), ('deadline_before','deadline','<='), ('deadline_after','deadline','>=')]:
            if key in args:
                clauses.append(f'{column} {op} ?')
                params.append(args[key])
        if 'query' in args:
            clauses.append('instr(casefold(title), casefold(?)) > 0')
            params.append(args['query'])
        sql = 'SELECT * FROM tasks' + (' WHERE ' + ' AND '.join(clauses) if clauses else '')
        sql += " ORDER BY deadline, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, id"
        return conn.execute(sql, params).fetchall()

    @staticmethod
    def schedule(conn, args):
        start = validate_date(args['start_date'])
        days = args.get('days', 7)
        cap = round(args.get('daily_hours', 4)*60)
        try:
            start + timedelta(days=days-1)
        except OverflowError:
            raise Invalid('Schedule exceeds supported date range.') from None
        rows = [r for r in TaskDatabase.rows(conn, {}) if r['status'] != 'completed']
        slots = [{'date': (start+timedelta(days=i)).isoformat(), 'entries': [], 'total_minutes': 0} for i in range(days)]
        index, unallocated, late = 0, [], set()
        for row in rows:
            remaining = row['estimated_minutes']
            while remaining and index < days:
                slot = slots[index]
                minutes = min(remaining, cap-slot['total_minutes'])
                overdue = slot['date'] > row['deadline']
                if overdue:
                    late.add(row['id'])
                slot['entries'].append({'task_id': row['id'], 'title': row['title'], 'minutes': minutes, 'late': overdue})
                slot['total_minutes'] += minutes
                remaining -= minutes
                if slot['total_minutes'] == cap:
                    index += 1
            if remaining:
                unallocated.append({'task_id': row['id'], 'title': row['title'], 'remaining_minutes': remaining})
        return {'start_date': start.isoformat(), 'days': days, 'daily_hours': cap/60,
                'schedule': slots, 'scheduled_minutes': sum(s['total_minutes'] for s in slots),
                'unallocated': unallocated, 'late_task_ids': sorted(late)}


class ToolDispatcher:
    """Create one instance per UI session. Do not expose resolve_approval to the LLM."""
    def __init__(self, db_path=None, *, seed=True):
        self.database = TaskDatabase(db_path, seed=seed)
        self._pending = {}
        self._lock = threading.RLock()

    def dispatch(self, name, arguments=None):
        try:
            if not isinstance(name, str) or name not in TOOLS:
                raise Invalid('Unknown tool.', 'unknown_tool')
            spec = TOOLS[name]
            args = validate({} if arguments is None else arguments, spec['parameters'])
            if spec['requires_approval']:
                return self._request_approval(name, args)
            with self.database.transaction(write=False) as conn:
                if name == 'get_task':
                    return ok(self.database.public(self.database.fetch(conn, args['task_id'])))
                if name == 'propose_schedule':
                    return ok(self.database.schedule(conn, args))
                rows = self.database.rows(conn, args)
                if name == 'calculate_total_hours':
                    minutes = sum(row['estimated_minutes'] for row in rows)
                    return ok({'total_hours': minutes/60, 'total_minutes': minutes, 'task_count': len(rows)})
                return ok([self.database.public(row) for row in rows])
        except Invalid as exc:
            return error(exc.code, str(exc))
        except sqlite3.Error:
            return error('database_error', 'Database operation failed; no task change was committed.')

    def _request_approval(self, name, args):
        with self._lock:
            snapshot = preview = None
            if name != 'create_task':
                with self.database.transaction(write=False) as conn:
                    if name == 'save_schedule':
                        snapshot = preview = self.database.schedule(conn, args)
                    else:
                        row = self.database.fetch(conn, args['task_id'])
                        snapshot = row['revision']
                        preview = self.database.public(row)
            now = monotonic()
            self._pending = {key: request for key, request in self._pending.items() if request[2] > now}
            action_id = uuid.uuid4().hex
            action = {'action_id': action_id, 'tool': name, 'arguments': args}
            self._pending[action_id] = (deepcopy(action), snapshot, now + APPROVAL_TTL_SECONDS)
            return ok({'status': 'awaiting_approval', 'pending_action': action, 'preview': deepcopy(preview)})

    def resolve_approval(self, action_id, approved):
        """Trusted caller only. Decision consumes a single session-bound token."""
        if not isinstance(action_id, str) or type(approved) is not bool:
            return error('invalid_input', 'Provide an action ID and a boolean approval decision.')
        with self._lock:
            pending = self._pending.pop(action_id, None)
            if pending is None or pending[2] <= monotonic():
                return error('invalid_approval', 'Unknown, expired, consumed or out-of-session action ID.')
            if not approved:
                return ok({'status': 'rejected', 'action_id': action_id})
            action, snapshot, _ = pending
            name, args = action['tool'], action['arguments']
            try:
                with self.database.transaction() as conn:
                    if name == 'create_task':
                        result = self.database.insert(conn, args)
                    elif name == 'save_schedule':
                        if self.database.schedule(conn, args) != snapshot:
                            raise Invalid('Schedule changed; request a new approval.', 'stale_approval')
                        cursor = conn.execute('INSERT INTO schedules(payload) VALUES(?)', (json.dumps(snapshot),))
                        result = {'schedule_id': cursor.lastrowid, **snapshot}
                    else:
                        row = conn.execute('SELECT * FROM tasks WHERE id=?', (args['task_id'],)).fetchone()
                        if row is None or row['revision'] != snapshot:
                            raise Invalid('Task changed; request a new approval.', 'stale_approval')
                        if name == 'delete_task':
                            conn.execute('DELETE FROM tasks WHERE id=?', (args['task_id'],))
                            result = {'deleted_task_id': args['task_id']}
                        else:
                            changes = dict(args['changes'])
                            if 'estimated_hours' in changes:
                                changes['estimated_minutes'] = round(changes.pop('estimated_hours')*60)
                            assignments = ', '.join(f'{key}=?' for key in changes)
                            conn.execute(f'UPDATE tasks SET {assignments}, revision=revision+1 WHERE id=?', (*changes.values(), args['task_id']))
                            result = self.database.public(self.database.fetch(conn, args['task_id']))
                    return ok({'status': 'completed', 'action_id': action_id, 'result': result})
            except Invalid as exc:
                return error(exc.code, str(exc))
            except sqlite3.Error:
                return error('database_error', 'Database write failed; request a new approval.')


# Convenience API for single-session CLI use. Multi-session UI must instantiate
# ToolDispatcher per session and retain it across approval/resume callbacks.
_default = None
_default_lock = threading.Lock()


def _default_dispatcher():
    global _default
    with _default_lock:
        if _default is None:
            _default = ToolDispatcher()
        return _default


def dispatch_tool(name, arguments=None):
    try:
        return _default_dispatcher().dispatch(name, arguments)
    except (sqlite3.Error, OSError, ValueError):
        return error('database_error', 'Database initialization failed; check the local configuration.')


def resolve_tool_approval(action_id, approved):
    with _default_lock:
        dispatcher = _default
    if dispatcher is None:
        return error('invalid_approval', 'No active tool session.')
    return dispatcher.resolve_approval(action_id, approved)
