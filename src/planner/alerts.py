"""Decide which alerts a day needs. Delivering them is up to the caller."""

from dataclasses import dataclass

from .parser import Day, clock
from .store import Config


@dataclass
class Alert:
    at: int  # minutes since midnight
    kind: str  # before | start | end
    activity: str
    title: str
    body: str


def day_alerts(config: Config, day: Day) -> list[Alert]:
    """Alerts in time order. Done and skipped activities get none."""
    alerts = []
    pending = [a for a in day.active if a.status != "done"]
    warned = set()  # start times that get an early warning

    for a in pending:
        at = a.start - config.alert_before_minutes
        if config.alert_before_minutes and a.type != "flexible" and at >= 0:
            warned.add(a.start)
            alerts.append(Alert(at, "before", a.title,
                                f"{a.title} in {config.alert_before_minutes} min",
                                f"{clock(a.start)}-{clock(a.end)}"))
        if config.alert_start:
            alerts.append(Alert(a.start, "start", a.title, a.title, f"Until {clock(a.end)}"))

    for a in pending if config.alert_end else []:
        if a.end == 24 * 60 or any(b.start <= a.end < b.end for b in day.active):
            continue  # something else starts right away
        following = next((b.start for b in pending if b.start > a.end), None)
        if following in warned and following - a.end <= config.alert_before_minutes:
            continue  # the early warning already covers this short gap
        body = f"Free until {clock(following)}" if following else "Nothing else scheduled today"
        alerts.append(Alert(a.end, "end", a.title, f"{a.title} is over", body))

    return sorted(alerts, key=lambda x: x.at)
