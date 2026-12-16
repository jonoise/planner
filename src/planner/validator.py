"""Turn raw YAML data into a Day, collecting every problem along the way."""

from dataclasses import dataclass
from datetime import date

from .parser import Day, Task, clock, duration, parse_actual, parse_range

CHOICES = {
    "type": ("fixed", "flexible"),
    "status": ("planned", "in_progress", "done", "skipped"),
    "priority": ("low", "medium", "high"),
}
FIELDS = {"time", "title", "category", "notes", "subtasks", "actual", *CHOICES}


@dataclass
class Issue:
    message: str
    warning: bool = False


def build_day(data, expected: date | None, capacity_hours: float) -> tuple[Day, list[Issue]]:
    """Validate parsed YAML. `expected` is the file's date, or None for templates.

    Entries with errors are left out of the Day and always reported as issues.
    """
    issues: list[Issue] = []
    day = Day(expected)
    if data is None:
        return day, issues
    if not isinstance(data, dict):
        return day, [Issue("the file must contain 'date', 'schedule' and 'tasks' keys")]

    for key in data.keys() - {"date", "schedule", "tasks"}:
        issues.append(Issue(f"unknown top-level key '{key}'", warning=True))
    _check_date(data, expected, issues)

    for section in ("schedule", "tasks"):
        entries = data.get(section)
        if entries is None:
            continue
        if not isinstance(entries, list):
            issues.append(Issue(f"'{section}' must be a list"))
            continue
        for number, entry in enumerate(entries, 1):
            task = _build_task(entry, section, number, issues)
            if task:
                getattr(day, section).append(task)

    day.schedule.sort(key=lambda a: (a.start, a.end))
    issues += find_overlaps(day.active)
    if day.scheduled_minutes > capacity_hours * 60:
        issues.append(Issue(
            f"{duration(day.scheduled_minutes)} scheduled, "
            f"over the daily capacity of {capacity_hours:g}h", warning=True,
        ))
    return day, issues


def find_overlaps(activities: list[Task]) -> list[Issue]:
    """Report overlapping pairs. `activities` must be sorted by start time."""
    issues = []
    for i, a in enumerate(activities):
        for b in activities[i + 1:]:
            if b.start >= a.end:
                break
            issues.append(Issue(
                f"'{a.title}' ({clock(a.start)}-{clock(a.end)}) overlaps "
                f"'{b.title}' ({clock(b.start)}-{clock(b.end)})"
            ))
    return issues


def _check_date(data: dict, expected: date | None, issues: list[Issue]) -> None:
    value = data.get("date")
    if expected is None:
        if "date" in data:
            issues.append(Issue("templates must not have a 'date'"))
        return
    if value is None:
        issues.append(Issue("'date' is missing", warning=True))
    elif str(value) != expected.isoformat():
        issues.append(Issue(f"'date' is {value}, but the file is for {expected}"))


def _build_task(entry, section: str, number: int, issues: list[Issue]) -> Task | None:
    label = f"{section} #{number}"
    if not isinstance(entry, dict):
        issues.append(Issue(f"{label}: must have fields such as 'title'"))
        return None
    if isinstance(entry.get("title"), str):
        label += f" '{entry['title']}'"

    errors: list[str] = []
    values: dict = {}

    title = entry.get("title")
    if title is None:
        errors.append("missing required field 'title'")
    elif not isinstance(title, str) or not title.strip():
        errors.append("'title' must be non-empty text (quote it if it is a number)")
    values["title"] = title

    if section == "schedule":
        if entry.get("time") is None:
            errors.append("missing required field 'time'")
        else:
            try:
                values["start"], values["end"] = parse_range(entry["time"])
            except ValueError as e:
                errors.append(f"'time' {e}")
    elif "time" in entry:
        errors.append("has a 'time', so it belongs under 'schedule'")

    for name, allowed in CHOICES.items():
        value = entry.get(name)
        if value is None:
            continue
        if value not in allowed:
            errors.append(f"'{name}' must be one of {', '.join(allowed)}; got {value!r}")
        values[name] = value

    for name in ("category", "notes"):
        value = entry.get(name)
        if value is not None and not isinstance(value, str):
            errors.append(f"'{name}' must be text")
        values[name] = value

    subtasks = entry.get("subtasks")
    if subtasks is not None:
        if not isinstance(subtasks, list) or not all(isinstance(s, str) for s in subtasks):
            errors.append("'subtasks' must be a list of text items")
        values["subtasks"] = subtasks

    if entry.get("actual") is not None:
        try:
            values["actual"] = parse_actual(entry["actual"])
        except ValueError as e:
            errors.append(f"'actual' {e}")

    for name in entry.keys() - FIELDS:
        issues.append(Issue(f"{label}: unknown field '{name}'", warning=True))
    issues.extend(Issue(f"{label}: {e}") for e in errors)
    return None if errors else Task(**values)
