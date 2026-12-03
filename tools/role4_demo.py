"""Isolated deterministic tool walkthrough; does not simulate an LLM."""
import json
import tempfile
from pathlib import Path
from tools.registry import ToolDispatcher


def main():
    with tempfile.TemporaryDirectory() as directory:
        tools = ToolDispatcher(Path(directory) / 'demo.db')
        def show(label, result):
            print(label, json.dumps(result, indent=2))
            return result
        show('High-priority tasks:', tools.dispatch('list_tasks', {'priority':'high'}))
        show('Pending hours:', tools.dispatch('calculate_total_hours', {'status':'pending'}))
        show('Two-day plan:', tools.dispatch('propose_schedule', {'start_date':'2026-12-03','daily_hours':3,'days':2}))
        request = show('Propose deletion:', tools.dispatch('delete_task', {'task_id':1}))
        show('Demo decision: reject', tools.resolve_approval(request['data']['pending_action']['action_id'], False))
        show('Task still exists:', tools.dispatch('get_task', {'task_id':1}))
        request = show('Propose update:', tools.dispatch('update_task', {'task_id':1,'changes':{'status':'completed'}}))
        show('Demo decision: approve', tools.resolve_approval(request['data']['pending_action']['action_id'], True))
        show('Invalid deadline:', tools.dispatch('propose_schedule', {'start_date':'2026-02-30'}))


if __name__ == '__main__':
    main()
