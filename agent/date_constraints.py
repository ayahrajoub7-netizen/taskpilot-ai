"""Deterministic calendar limits for scheduling requests in English."""
import re
from datetime import date, timedelta

WEEKDAYS = 'monday tuesday wednesday thursday friday saturday sunday'.split()
DATE_PATTERN = r'(?:today|tomorrow|(?:this\s+|next\s+)?(?:' + '|'.join(WEEKDAYS) + r')|\d{4}-\d{2}-\d{2})'


def resolve_date(value, today):
    value = value.lower().strip()
    if value == 'today':
        return today
    if value == 'tomorrow':
        return today + timedelta(days=1)
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return date.fromisoformat(value)
    weekday = value.split()[-1]
    delta = (WEEKDAYS.index(weekday) - today.weekday()) % 7
    if value.startswith('next ') and delta == 0:
        delta = 7
    return today + timedelta(days=delta)


def extract_deadline(request, today):
    matches = re.finditer(r'\b(before|by|through|until|no later than)\s+(' + DATE_PATTERN + r')\b', request, re.I)
    limits = []
    for match in matches:
        end = resolve_date(match.group(2), today)
        if match.group(1).lower() == 'before':
            end -= timedelta(days=1)
        limits.append(end)
    return min(limits) if limits else None


def constrain_schedule(arguments, deadline, today):
    """Restrict an inclusive date window; never extend a requested duration."""
    args = dict(arguments)
    if deadline is None:
        return args
    start = date.fromisoformat(args.get('start_date', today.isoformat()))
    if start < today:
        raise ValueError('The schedule cannot start in the past.')
    available_days = (deadline - start).days + 1
    if available_days < 1:
        raise ValueError('No working days remain before the requested deadline.')
    requested_days = args.get('days', available_days)
    if isinstance(requested_days, bool) or not isinstance(requested_days, (int, float)) or not float(requested_days).is_integer() or requested_days < 1:
        raise ValueError('Invalid schedule duration.')
    args['start_date'] = start.isoformat()
    args['days'] = min(int(requested_days), available_days, 365)
    return args


def schedule_notice(data, deadline=None):
    if not isinstance(data, dict):
        return ''
    if 'schedule' not in data:
        return ''
    rows = data['schedule']
    if not rows:
        return ''
    start = date.fromisoformat(data['start_date'])
    end = start + timedelta(days=int(data['days']) - 1)
    message = (f'Calendar-verified schedule: {start:%A, %Y-%m-%d} through '
               f'{end:%A, %Y-%m-%d} ({data["days"]} days).')
    if deadline is not None:
        message += f' Latest permitted day: {deadline:%A, %Y-%m-%d}.'
    remaining = data.get('unallocated') or []
    if remaining:
        message += (' The workload does not fit within this schedule. '
                    f'{len(remaining)} task allocation(s) remain unfinished. '
                    'The schedule has not been extended.')
    return message

def format_schedule(data, deadline=None):
    from datetime import date

    lines = ["## Proposed schedule", ""]

    daily_hours = data["daily_hours"]

    lines.append(
        f"Daily working capacity: {daily_hours:g} hours."
    )

    for day in data.get("schedule", []):
        actual_date = date.fromisoformat(day["date"])

        lines.append("")
        lines.append(
            f"### {actual_date:%A, %Y-%m-%d}"
        )

        for entry in day.get("entries", []):
            late = " (Late)" if entry.get("late") else ""

            lines.append(
                f"- {entry['title']}: "
                f"{entry['minutes']} minutes{late}"
            )

        lines.append(
            f"Total: {day['total_minutes']} minutes."
        )

    lines.append("")
    lines.append(
        f"Total scheduled time: "
        f"{data['scheduled_minutes']} minutes."
    )

    remaining = data.get("unallocated", [])

    if remaining:
        remaining_minutes = sum(
            task["remaining_minutes"]
            for task in remaining
        )

        lines.append("")
        lines.append("### Unfinished workload")

        for task in remaining:
            lines.append(
                f"- {task['title']}: "
                f"{task['remaining_minutes']} minutes remaining."
            )

        lines.append("")
        lines.append(
            f"The workload cannot fit within the requested "
            f"timeframe. {remaining_minutes} minutes remain. "
            f"The schedule has not been extended."
        )
    else:
        lines.append("All scheduled workload fits.")

    if data.get("late_task_ids"):
        lines.append(
            "Warning: Some tasks exceed their original deadlines."
        )

    if deadline is not None:
        lines.append(
            f"Latest permitted day: {deadline:%A, %Y-%m-%d}."
        )

    return "\n".join(lines)
