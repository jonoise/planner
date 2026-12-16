"""Configuration, and reading and writing of schedule files."""

import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml
from rich.color import Color, ColorParseError

from .parser import Day, PlannerError, parse_yaml, read_text
from .validator import Issue, build_day

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass
class Config:
    schedule_dir: Path
    default_template: str = "default"
    editor: str | None = None
    week_start: str = "monday"
    daily_capacity_hours: float = 14
    details: bool = False
    show_gaps: bool = True
    alert_before_minutes: int = 5
    alert_start: bool = True
    alert_end: bool = True
    category_colors: dict[str, str] = field(default_factory=dict)

    def day_path(self, day: date) -> Path:
        return self.schedule_dir / f"{day:%Y}" / f"{day:%m}" / f"{day:%d}.yaml"

    def template_path(self, name: str) -> Path:
        return self.schedule_dir / "templates" / f"{name}.yaml"


def home() -> Path:
    """$PLANNER_HOME, or the project folder this package is installed from."""
    if custom := os.environ.get("PLANNER_HOME"):
        return Path(custom).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def load_config() -> Config:
    root = home()
    path = root / "config.yaml"
    raw = (parse_yaml(read_text(path)) if path.exists() else None) or {}

    def check(ok: bool, message: str) -> None:
        if not ok:
            raise PlannerError(f"{path}: {message}")

    check(isinstance(raw, dict), "must contain settings")
    display = raw.pop("display", None) or {}
    alerts = raw.pop("alerts", None) or {}
    check(isinstance(display, dict), "'display' must contain settings")
    check(isinstance(alerts, dict), "'alerts' must contain settings")
    grouped = {"details", "show_gaps", "category_colors",
               "alert_before_minutes", "alert_start", "alert_end"}
    unknown = [
        *(raw.keys() - (Config.__dataclass_fields__.keys() - grouped)),
        *(display.keys() - {"details", "show_gaps", "category_colors"}),
        *(alerts.keys() - {"before_minutes", "start", "end"}),
    ]
    check(not unknown, f"unknown or misplaced setting: {', '.join(map(str, unknown))}")

    merged = {**raw, **display, **{f"alert_{k}": v for k, v in alerts.items()}}
    settings = {k: v for k, v in merged.items() if v is not None}
    for name in ("schedule_dir", "default_template", "editor"):
        check(isinstance(settings.get(name, ""), str), f"'{name}' must be text")
    before = settings.get("alert_before_minutes", 5)
    check(type(before) is int and before >= 0, "'before_minutes' must be a whole number, 0 or more")
    for name in ("details", "show_gaps", "alert_start", "alert_end"):
        check(isinstance(settings.get(name, True), bool), f"'{name.removeprefix('alert_')}' must be true or false")
    capacity = settings.get("daily_capacity_hours", 14)
    check(type(capacity) in (int, float) and capacity > 0, "'daily_capacity_hours' must be a positive number")
    week_start = str(settings.get("week_start", "monday")).lower()
    check(week_start in WEEKDAYS, "'week_start' must be a weekday, such as monday")
    settings["week_start"] = week_start
    colors = settings.get("category_colors", {})
    check(isinstance(colors, dict), "'category_colors' must map categories to colors")
    for category, color in colors.items():
        try:
            Color.parse(str(color))
        except ColorParseError:
            check(False, f"unknown color '{color}' for category '{category}'")

    settings["schedule_dir"] = root / Path(settings.get("schedule_dir", "schedules")).expanduser()
    return Config(**settings)


def tilde(path: Path) -> str:
    """Shorten the home folder to ~, so the setting works on other machines."""
    return f"~/{path.relative_to(Path.home())}" if path.is_relative_to(Path.home()) else str(path)


def set_schedule_dir(folder: Path) -> Path:
    """Save the schedule folder in config.yaml, keeping the rest of the file."""
    path = home() / "config.yaml"
    example = home() / "config.example.yaml"
    source = path if path.exists() else example
    text = read_text(source) if source.exists() else ""
    if source == example:
        text = text.replace(" Copy this file to config.yaml to change it.", "")

    setting = yaml.safe_dump({"schedule_dir": tilde(folder)}, allow_unicode=True, width=10**6).strip()
    updated, count = re.subn(r"^schedule_dir:.*$", lambda _: setting, text, flags=re.MULTILINE)
    if not count:
        updated = f"{setting}\n{text}"
    expected = {**(parse_yaml(text) or {}), "schedule_dir": tilde(folder)}
    if parse_yaml(updated) != expected:
        raise PlannerError(f"cannot safely update {path}; set schedule_dir by hand")
    path.write_text(updated, encoding="utf-8")
    return path


def load_day(config: Config, day: date) -> tuple[Day, list[Issue]] | None:
    """Read and validate one day, or return None if it has no file."""
    path = config.day_path(day)
    return load_file(config, path, day) if path.exists() else None


def load_file(config: Config, path: Path, day: date | None) -> tuple[Day, list[Issue]]:
    try:
        data = parse_yaml(read_text(path))
    except PlannerError as e:
        return Day(day), [Issue(str(e))]
    return build_day(data, day, config.daily_capacity_hours)


def create_day(config: Config, day: date, template: str | None = None) -> bool:
    """Create a day from a template. Returns False if it already exists."""
    path = config.day_path(day)
    if path.exists():
        return False
    source = config.template_path(template or config.default_template)
    if not source.exists():
        if template:
            raise PlannerError(f"no such template: {source}")
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("schedule: []\n", encoding="utf-8")

    # Copy the text, not the parsed data, so template comments survive.
    text = f"date: {day}\n\n{read_text(source)}"
    errors = [i.message for i in _check(config, text, day) if not i.warning]
    if errors:
        raise PlannerError(f"template {source} is invalid: {errors[0]}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def add_entry(config: Config, day: date, section: str, entry: dict) -> None:
    """Append an entry to a section, leaving the rest of the file untouched."""
    path = config.day_path(day)
    text = read_text(path)
    errors = [i.message for i in _check(config, text, day) if not i.warning]
    if errors:
        raise PlannerError(f"{path} has errors, fix them first: {errors[0]}")

    expected = parse_yaml(text) or {}
    expected[section] = [*(expected.get(section) or []), entry]
    updated = _insert(text, section, entry)
    try:
        intact = parse_yaml(updated) == expected
    except PlannerError:
        intact = False
    if not intact:
        raise PlannerError(f"cannot safely add to '{section}' in {path}; use `day edit`")

    errors = [i.message for i in _check(config, updated, day) if not i.warning]
    if errors:
        raise PlannerError(f"not added: {errors[0]}")
    path.write_text(updated, encoding="utf-8")


def _check(config: Config, text: str, day: date) -> list[Issue]:
    return build_day(parse_yaml(text), day, config.daily_capacity_hours)[1]


def _insert(text: str, section: str, entry: dict) -> str:
    """Insert an entry as text, because dumping the YAML would lose comments."""
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    pairs = root.value if root else []
    key, value = next(((k, v) for k, v in pairs if k.value == section), (None, None))
    lines = text.splitlines()
    indent = 2

    if key is None:
        lines += ["", f"{section}:"]
        at = len(lines)
    elif not value.value:  # `tasks:` or `tasks: []`
        at = key.start_mark.line + 1
        lines[at - 1] = lines[at - 1].replace("[]", "", 1).rstrip()
    else:
        indent = value.start_mark.column
        last = value
        while not isinstance(last, yaml.ScalarNode) and last.value:
            last = last.value[-1]
            if isinstance(last, tuple):
                last = last[1]
        at = last.end_mark.line + (last.end_mark.column > 0)

    body = yaml.safe_dump(entry, sort_keys=False, allow_unicode=True, width=10**6).splitlines()
    block = [" " * indent + ("- " if i == 0 else "  ") + line for i, line in enumerate(body)]
    # Keep the blank line between entries if the section already uses one.
    if key is not None and value.value and len(value.value) > 1:
        if not lines[value.value[-1].start_mark.line - 1].strip():
            block.insert(0, "")
    return "\n".join(lines[:at] + block + lines[at:]) + "\n"
