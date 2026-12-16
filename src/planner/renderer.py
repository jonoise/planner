"""Rich rendering of days and weeks."""

from collections import Counter
from datetime import date
from zlib import crc32

from rich.console import Console, Group
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from .parser import Day, Task, clock, duration
from .store import Config
from .validator import Issue

ICONS = {"planned": "○", "in_progress": "◐", "done": "●", "skipped": "×"}
PALETTE = ("cyan", "green", "magenta", "yellow", "blue", "red")
MAX_WIDTH = 88
WIDE = 72  # below this, details go under the title instead of beside it


def category_color(config: Config, category: str | None) -> str:
    if not category:
        return "white"
    fallback = PALETTE[crc32(category.encode()) % len(PALETTE)]
    return str(config.category_colors.get(category, fallback))


def render_day(console: Console, config: Config, day: Day, details: bool) -> None:
    width = min(console.width, MAX_WIDTH) - 2
    parts = [Text(f"{day.date:%A}, {day.date:%B} {day.date.day}, {day.date.year}", style="bold")]

    if day.active:
        parts += [_timeline(config, day, width), Text()]
    if day.schedule:
        parts.append(_schedule(config, day, details, width))
    else:
        parts += [Text(), Text("Nothing scheduled.", style="dim")]
    if day.tasks:
        parts += [Text(), Text("Unscheduled", style="bold")]
        parts.append(_table(config, day.tasks, details, width))
    parts += [Text("─" * width, style="dim"), _summary(day, width)]
    console.print(Padding(Group(*parts), (1, 1)), width=width + 2)


def _timeline(config: Config, day: Day, width: int) -> Text:
    """A bar from the first start to the last end, colored by category."""
    first, last = day.active[0].start, max(a.end for a in day.active)
    cells = max(width - 12, 1)
    bar = Text(f"{clock(first)} ", style="dim")
    for i in range(cells):
        minute = first + (i + 0.5) * (last - first) / cells
        current = next((a for a in day.active if a.start <= minute < a.end), None)
        if current:
            bar.append("━", style=f"not dim {category_color(config, current.category)}")
        else:
            bar.append("┄")
    return bar.append(f" {clock(last)}")


def _schedule(config: Config, day: Day, details: bool, width: int) -> Table:
    rows: list[Task | tuple[int, int]] = list(day.schedule)
    if config.show_gaps:
        rows += day.gaps()
    rows.sort(key=lambda r: r if isinstance(r, tuple) else (r.start, r.end))
    return _table(config, rows, details, width)


def _table(config: Config, rows: list, details: bool, width: int) -> Table:
    wide = width >= WIDE
    timed = any(isinstance(r, tuple) or r.start is not None for r in rows)
    table = Table.grid(padding=(0, 2, 0, 0), expand=True)
    if timed:
        table.add_column(no_wrap=True, width=11)
        table.add_column(no_wrap=True, justify="right", width=7)
    table.add_column(no_wrap=True, width=1)
    table.add_column(ratio=1, overflow="fold")
    if wide:
        table.add_column(justify="right", max_width=36)

    for row in rows:
        if isinstance(row, tuple):
            start, end = row
            cells = [f"{clock(start)}-{clock(end)}", duration(end - start), "", "free"]
            table.add_row(*cells, style="dim")
            continue
        meta = _meta(config, row)
        body = [Text(row.title, style="dim strike" if row.status == "skipped" else "bold")]
        if not wide and meta:
            body.append(meta)
        if details:
            if row.notes:
                body.append(Text(row.notes.strip(), style="italic dim"))
            body += [Text(f"- {s}", style="dim") for s in row.subtasks]
        cells = [
            Text(ICONS[row.status], style=category_color(config, row.category)),
            Group(*body),
        ]
        if timed:
            cells = [Text(f"{clock(row.start)}-{clock(row.end)}"),
                     Text(duration(row.minutes), style="dim"), *cells]
        table.add_row(*cells, *([meta] if wide else []))
    return table


def _meta(config: Config, task: Task) -> Text:
    parts = []
    if task.category:
        parts.append(Text(task.category, style=category_color(config, task.category)))
    if task.type:
        parts.append(Text(task.type, style="dim"))
    if task.priority:
        parts.append(Text(task.priority, style="bold red" if task.priority == "high" else "dim"))
    if task.status != "planned":
        parts.append(Text(task.status.replace("_", " "), style="dim"))
    if task.actual is not None:
        parts.append(Text(f"took {duration(task.actual)}", style="dim"))
    return Text(" · ", style="dim").join(parts)


def _summary(day: Day, width: int) -> Text:
    by_type = Counter()
    for a in day.active:
        by_type[a.type] += a.minutes
    parts = [("Scheduled", day.scheduled_minutes), ("Fixed", by_type["fixed"]),
             ("Flexible", by_type["flexible"])]
    if by_type[None]:
        parts.append(("Untyped", by_type[None]))
    parts.append(("Free", sum(end - start for start, end in day.gaps())))
    text, used = Text(), 0
    for name, minutes in parts:
        item = Text.assemble((f"{name} ", "dim"), duration(minutes))
        if used:  # wrap between items, never inside one
            fits = used + 3 + len(item) <= width
            text.append("   " if fits else "\n")
            used = used + 3 if fits else 0
        text.append_text(item)
        used += len(item)
    tracked = [a for a in day.active if a.actual is not None]
    if tracked:
        planned, actual = sum(a.minutes for a in tracked), sum(a.actual for a in tracked)
        text.append("\nTracked ", style="dim")
        text.append(f"{duration(actual)} actual vs {duration(planned)} planned")
    return text


def render_week(console: Console, config: Config, dates: list[date],
                days: list[tuple[Day, list[Issue]] | None], today: date) -> None:
    width = min(console.width, MAX_WIDTH) - 2
    table = Table.grid(padding=(0, 2, 0, 0))
    table.add_column(no_wrap=True)
    table.add_column(no_wrap=True)
    table.add_column(no_wrap=True, justify="right")
    table.add_column(overflow="fold")

    planned, tracked_planned, tracked_actual = Counter(), Counter(), Counter()
    for current, loaded in zip(dates, days):
        name = Text(f"{current:%a} {current.day:>2}", style="bold reverse" if current == today else "bold")
        if loaded is None:
            table.add_row(name, "", "", Text("no schedule", style="dim"))
            continue
        day, issues = loaded
        span = ""
        if day.active:
            span = f"{clock(day.active[0].start)}-{clock(max(a.end for a in day.active))}"
        done = sum(t.status == "done" for t in day.active)
        info = Text(f"{done}/{len(day.active)} done", style="dim")
        if day.tasks:
            info.append(f" · {len(day.tasks)} unscheduled")
        if errors := sum(not i.warning for i in issues):
            info.append(f" · {errors} error{'s' * (errors > 1)}", style="not dim bold red")
        table.add_row(name, span, duration(day.scheduled_minutes), info)
        for a in day.active:
            category = a.category or "uncategorized"
            planned[category] += a.minutes
            if a.actual is not None:
                tracked_planned[category] += a.minutes
                tracked_actual[category] += a.actual

    title = f"{dates[0]:%b} {dates[0].day} - {dates[-1]:%b} {dates[-1].day}, {dates[-1].year}"
    parts = [Text(title, style="bold"), Text(), table, Text("─" * width, style="dim")]
    if planned:
        totals = Table.grid(padding=(0, 2, 0, 0))
        for justify in ("left", "right", "left", "left"):
            totals.add_column(no_wrap=True, justify=justify)
        longest = max(planned.values())
        for category, minutes in planned.most_common():
            color = category_color(config, None if category == "uncategorized" else category)
            bar = Text("━" * max(1, round(20 * minutes / longest)), style=color)
            tracked = ""
            if category in tracked_planned:
                tracked = (f"{duration(tracked_actual[category])} actual vs "
                           f"{duration(tracked_planned[category])} planned")
            totals.add_row(Text(category), duration(minutes), bar, Text(tracked, style="dim"))
        parts.append(totals)
    parts.append(Text.assemble(("Scheduled ", "dim"), duration(sum(planned.values()))))
    console.print(Padding(Group(*parts), (1, 1)), width=width + 2)


def render_issues(console: Console, label: str, issues: list[Issue]) -> None:
    for issue in issues:
        kind, style = ("warning", "yellow") if issue.warning else ("error", "bold red")
        console.print(Text.assemble((kind, style), f" {label}: {issue.message}"), soft_wrap=True)
