"""The `day` command."""

import functools
import json
import os
import shlex
import subprocess
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console

from .agent import outdated, skill_paths, skill_text
from .alerts import day_alerts
from .parser import Day, PlannerError, Task, clock, parse_range
from .renderer import render_day, render_issues, render_week
from .store import (
    WEEKDAYS, Config, add_entry, create_day, load_config, load_day, load_file, set_schedule_dir, tilde,
)

app = typer.Typer(
    help="Plan your day in YAML, see it in the terminal.",
    no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False,
)
out = Console(highlight=False)
err = Console(stderr=True, highlight=False)


def parse_date(value: str) -> date:
    offsets = {"yesterday": -1, "today": 0, "tomorrow": 1}
    if value.lower() in offsets:
        return date.today() + timedelta(days=offsets[value.lower()])
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise typer.BadParameter("use today, tomorrow, yesterday or YYYY-MM-DD") from None


DateArg = Annotated[date, typer.Argument(
    parser=parse_date, metavar="[DATE]", help="today, tomorrow, yesterday or YYYY-MM-DD")]
Details = Annotated[bool, typer.Option("--details", "-d", help="Show notes and subtasks.")]

Yes = Annotated[bool, typer.Option("--yes", "-y", help="Don't ask for confirmation.")]
AsJson = Annotated[bool, typer.Option("--json", help="Print JSON for other programs.")]


def command(function):
    """Register a command that reports planner errors without a traceback."""
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except (PlannerError, OSError) as e:
            err.print(f"error: {e}", style="red", markup=False, soft_wrap=True)
            raise typer.Exit(1) from None
    return app.command()(wrapper)


def _show(day: date, details: bool) -> None:
    config = load_config()
    loaded = load_day(config, day)
    if loaded is None:
        out.print(f"No schedule for {day:%A}, {day}. Create it with: day init {day}")
        return
    schedule, issues = loaded
    render_day(out, config, schedule, details or config.details)
    _report(str(day), issues)


def _report(label: str, issues: list) -> None:
    """Print issues to stderr, and exit with 1 if any is an error."""
    render_issues(err, label, issues)
    if any(not i.warning for i in issues):
        raise typer.Exit(1)


@command
def today(details: Details = False):
    """Show today's schedule."""
    _show(date.today(), details)


@command
def tomorrow(details: Details = False):
    """Show tomorrow's schedule."""
    _show(date.today() + timedelta(days=1), details)


@command
def show(day: DateArg = "today", details: Details = False, as_json: AsJson = False):
    """Show the schedule for any date."""
    if as_json:
        _show_json(day)
    else:
        _show(day, details)


def _show_json(day: date) -> None:
    config = load_config()
    loaded = load_day(config, day)
    schedule, issues = loaded or (Day(day), [])
    print(json.dumps({
        "date": str(day),
        "exists": loaded is not None,
        "schedule": [_task_dict(t) for t in schedule.schedule],
        "tasks": [_task_dict(t) for t in schedule.tasks],
        "gaps": [{"start": clock(s), "end": clock(e), "minutes": e - s} for s, e in schedule.gaps()],
        "scheduled_minutes": schedule.scheduled_minutes,
        "issues": [{"level": "warning" if i.warning else "error", "message": i.message}
                   for i in issues],
    }, ensure_ascii=False, indent=2))
    _report(str(day), issues)


def _task_dict(task: Task) -> dict:
    times = {}
    if task.start is not None:
        times = {"start": clock(task.start), "end": clock(task.end), "minutes": task.minutes}
    return {**times, "title": task.title, "category": task.category, "type": task.type,
            "status": task.status, "priority": task.priority, "notes": task.notes,
            "subtasks": task.subtasks or [], "actual_minutes": task.actual}


@command
def alerts(day: DateArg = "today", as_json: AsJson = False):
    """List a day's alerts. The menu bar app delivers them."""
    config = load_config()
    loaded = load_day(config, day)
    schedule, issues = loaded or (Day(day), [])
    found = day_alerts(config, schedule)
    if as_json:
        print(json.dumps([
            {"id": f"{day}/{a.kind}/{clock(a.at)}/{a.activity}", "at": clock(a.at),
             "kind": a.kind, "title": a.title, "body": a.body} for a in found
        ], ensure_ascii=False, indent=2))
    else:
        for a in found:
            out.print(f"{clock(a.at)}  {a.title} ({a.body})", markup=False, soft_wrap=True)
        if not found:
            out.print(f"No alerts for {day}.")
    _report(str(day), issues)


@command
def week(day: DateArg = "today"):
    """Show an overview of the week containing a date."""
    config = load_config()
    start = day - timedelta(days=(day.weekday() - WEEKDAYS.index(config.week_start)) % 7)
    dates = [start + timedelta(days=i) for i in range(7)]
    render_week(out, config, dates, [load_day(config, d) for d in dates], date.today())


@command
def edit(day: DateArg = "today"):
    """Open a day in your editor, creating it from the template if needed."""
    config = load_config()
    create_day(config, day)
    editor = config.editor or os.environ.get("EDITOR") or "vim"
    result = subprocess.run([*shlex.split(editor), str(config.day_path(day))])
    if result.returncode:
        raise PlannerError(f"{editor} exited with status {result.returncode}")
    _report(str(day), load_day(config, day)[1])


@command
def add(
    title: str,
    day: Annotated[date, typer.Option(
        "--date", parser=parse_date, metavar="DATE", help="Day to add it to.")] = "today",
    time: Annotated[Optional[str], typer.Option(
        help="Schedule it, for example 14:00-15:30.")] = None,
    category: Annotated[Optional[str], typer.Option()] = None,
    priority: Annotated[Optional[str], typer.Option(help="low, medium or high.")] = None,
):
    """Add a task. Without --time it goes to the unscheduled list."""
    if time:
        try:
            parse_range(time)
        except ValueError as e:
            raise PlannerError(f"--time {e}") from None
    config = load_config()
    fields = {"time": time, "title": title, "category": category,
              "type": "flexible" if time else None, "status": "planned", "priority": priority}
    entry = {k: v for k, v in fields.items() if v is not None}
    create_day(config, day)
    add_entry(config, day, "schedule" if time else "tasks", entry)
    out.print(f"Added to {day}: {title}", markup=False)


@command
def validate(
    days: Annotated[Optional[list[date]], typer.Argument(
        parser=parse_date, metavar="[DATE]...", help="Days to check (default: today).")] = None,
    all_files: Annotated[bool, typer.Option("--all", help="Check every day and template.")] = False,
):
    """Check schedules for errors. Exits with 1 if there are any."""
    config = load_config()
    if all_files:
        targets = _all_files(config)
    else:
        targets = [(str(d), config.day_path(d), d) for d in days or [date.today()]]
    issues_found = []
    for label, path, day in targets:
        if not path.exists():
            raise PlannerError(f"no schedule for {label} ({path})")
        issues = load_file(config, path, day)[1]
        render_issues(err, label, issues)
        issues_found += issues
        if not issues:
            out.print(f"ok {label}", markup=False)
    if any(not i.warning for i in issues_found):
        raise typer.Exit(1)


def _all_files(config: Config) -> list:
    root = config.schedule_dir
    targets = []
    for path in sorted(root.rglob("*.yaml")):
        label = str(path.relative_to(root))
        if path.parent == root / "templates":
            targets.append((label, path, None))
            continue
        try:
            day = date.fromisoformat("-".join(path.relative_to(root).with_suffix("").parts))
        except ValueError:
            raise PlannerError(f"{path} is not named YYYY/MM/DD.yaml") from None
        targets.append((label, path, day))
    return targets


@command
def init(
    day: DateArg = "today",
    template: Annotated[Optional[str], typer.Option(help="Template name.")] = None,
):
    """Create a day from a template. Never overwrites an existing day."""
    config = load_config()
    created = create_day(config, day, template)
    out.print(f"{'Created' if created else 'Already exists:'} {config.day_path(day)}",
              markup=False, soft_wrap=True)


@command
def setup(
    schedules: Annotated[Optional[Path], typer.Option(help="Folder with your schedules.")] = None,
    yes: Yes = False,
):
    """Set up this computer: choose the schedule folder, then run `day agent`."""
    current = load_config().schedule_dir
    if schedules is None:
        schedules = current if yes else Path(
            typer.prompt("Schedule folder", default=tilde(current)))
    folder = schedules.expanduser().resolve()
    if (folder / "schedules").is_dir():  # given the repository instead of the folder in it
        folder /= "schedules"
    if not folder.is_dir():
        if not yes:
            typer.confirm(f"{folder} does not exist. Create it?", abort=True)
        folder.mkdir(parents=True)

    if folder == current.resolve():
        _say(f"Schedules: {folder} (already set)")
    else:
        saved = set_schedule_dir(folder)
        _say(f"Schedules: {folder} (saved in {saved})")
    _install_skill(yes)


@command
def agent(
    yes: Yes = False,
    show_text: Annotated[bool, typer.Option("--print", help="Only print the instructions.")] = False,
):
    """Tell the coding agents on this computer about the planner."""
    if show_text:
        print(skill_text(load_config()), end="")
    else:
        _install_skill(yes)


def _install_skill(yes: bool) -> None:
    config = load_config()
    if not config.schedule_dir.is_dir():
        raise PlannerError(f"no schedule folder at {config.schedule_dir}; run `day setup` first")
    text, paths = skill_text(config), skill_paths()
    if not paths:
        _say("No Claude Code or Codex found. For other agents, use: day agent --print")
        return
    stale = outdated(paths, text)
    for name in paths.keys() - stale.keys():
        _say(f"{name}: up to date ({paths[name]})")
    if not stale:
        return
    if not yes:
        _say(f"\n{text}")
        for name, path in stale.items():
            _say(f"{name}: {path}")
        typer.confirm("Write this skill?", default=True, abort=True)
    for name, path in stale.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        _say(f"{name}: wrote {path}")


def _say(text: str) -> None:
    out.print(text, markup=False, soft_wrap=True)
