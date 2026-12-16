"""Data model, and reading of YAML, time ranges and durations."""

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

TIME_RANGE = re.compile(r"([0-9]{2}):([0-9]{2})-([0-9]{2}):([0-9]{2})")
DURATION = re.compile(r"(?=[0-9])(?:([0-9]+)h)? ?(?:([0-9]+)m)?")


class PlannerError(Exception):
    """A problem to report to the user without a traceback."""


@dataclass
class Task:
    title: str
    start: int | None = None  # minutes since midnight; None when unscheduled
    end: int | None = None
    category: str | None = None
    type: str | None = None
    status: str = "planned"
    priority: str | None = None
    notes: str | None = None
    subtasks: list[str] = field(default_factory=list)
    actual: int | None = None  # minutes

    @property
    def minutes(self) -> int:
        return self.end - self.start if self.start is not None else 0


@dataclass
class Day:
    date: date | None
    schedule: list[Task] = field(default_factory=list)
    tasks: list[Task] = field(default_factory=list)

    @property
    def active(self) -> list[Task]:
        """Scheduled activities that take up time: everything not skipped."""
        return [a for a in self.schedule if a.status != "skipped"]

    @property
    def scheduled_minutes(self) -> int:
        return sum(a.minutes for a in self.active)

    def gaps(self) -> list[tuple[int, int]]:
        """Free time between the first and last active activities."""
        gaps, cursor = [], None
        for a in self.active:
            if cursor is not None and a.start > cursor:
                gaps.append((cursor, a.start))
            cursor = a.end if cursor is None else max(cursor, a.end)
        return gaps


class _Loader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys instead of dropping the first."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            if key.value in seen and isinstance(key, yaml.ScalarNode):
                raise yaml.constructor.ConstructorError(
                    None, None, f"duplicate key '{key.value}'", key.start_mark
                )
            if isinstance(key, yaml.ScalarNode):
                seen.add(key.value)
        return super().construct_mapping(node, deep)


def parse_yaml(text: str):
    try:
        return yaml.load(text, Loader=_Loader)
    except yaml.MarkedYAMLError as e:
        where = f"line {e.problem_mark.line + 1}: " if e.problem_mark else ""
        raise PlannerError(f"invalid YAML: {where}{e.problem}") from e
    except (yaml.YAMLError, ValueError) as e:
        raise PlannerError(f"invalid YAML: {e}") from e


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise PlannerError(f"cannot read {path}: {e}") from e


def parse_range(value) -> tuple[int, int]:
    """'09:00-10:30' -> (540, 630). 24:00 is allowed as an end time."""
    match = TIME_RANGE.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError(f"must look like \"09:00-10:30\", got {value!r}")
    h1, m1, h2, m2 = map(int, match.groups())
    start, end = h1 * 60 + m1, h2 * 60 + m2
    if h1 > 23 or m1 > 59 or m2 > 59 or end > 24 * 60:
        raise ValueError(f"{value!r} is not a valid 24-hour time range")
    if end <= start:
        raise ValueError(
            f"{value!r} must end after it starts (split activities at midnight)"
        )
    return start, end


def parse_actual(value) -> int:
    """A time range or a duration such as '1h 30m', '2h' or '45m' -> minutes."""
    if isinstance(value, str):
        if match := DURATION.fullmatch(value):
            return int(match[1] or 0) * 60 + int(match[2] or 0)
        if TIME_RANGE.fullmatch(value):
            start, end = parse_range(value)
            return end - start
    raise ValueError(
        f'must be a duration ("1h 30m") or a range ("09:00-10:30"), got {value!r}'
    )


def clock(minutes: int) -> str:
    return f"{minutes // 60:02}:{minutes % 60:02}"


def duration(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return " ".join(p for p in (hours and f"{hours}h", rest and f"{rest}m") if p) or "0m"
