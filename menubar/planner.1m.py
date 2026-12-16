#!/usr/bin/python3
# <swiftbar.title>Planner</swiftbar.title>
# <swiftbar.desc>Shows the current activity and alerts you about the next ones.</swiftbar.desc>
# <swiftbar.schedule>* * * * *</swiftbar.schedule>
# <swiftbar.refreshOnOpen>true</swiftbar.refreshOnOpen>
# <swiftbar.hideAbout>true</swiftbar.hideAbout>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideLastUpdated>true</swiftbar.hideLastUpdated>
# <swiftbar.hideDisablePlugin>true</swiftbar.hideDisablePlugin>
"""SwiftBar plugin: displays `day show --json` and delivers `day alerts --json`.

Standard library only, and compatible with the Python that ships with Apple's
command line tools. It never changes schedules. Scheduling and alert rules
belong in the planner package, not here.
"""

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

DAY = shutil.which("day") or str(Path.home() / ".local/bin/day")
GRACE = 2  # minutes; older alerts, missed while asleep, are dropped
MAX_TITLE = 16  # characters of an activity title in the menu bar
ICONS = {"planned": "○", "in_progress": "◐", "done": "●", "skipped": "×"}
NORMAL, MUTED, WARN = "black,white", "#777777,#999999", "#c0392b,#ff7b6b"


def minutes(clock):
    hours, mins = clock.split(":")
    return int(hours) * 60 + int(mins)


def duration(total):
    hours, rest = divmod(total, 60)
    return " ".join(p for p in (hours and f"{hours}h", rest and f"{rest}m") if p) or "0m"


def line(text, **params):
    """One SwiftBar line. '|' and a leading '-' have special meaning there."""
    text = text.replace("|", "¦").replace("\n", " ")
    if text.startswith("-"):
        text = "–" + text[1:]
    params = {"emojize": "false", "symbolize": "false", **params}
    return text + " | " + " ".join(f'{k}="{v}"' for k, v in params.items())


def short(title):
    """macOS hides menu bar items that don't fit, so keep titles short."""
    return title if len(title) <= MAX_TITLE else title[:MAX_TITLE - 1].rstrip(" -–:·,") + "…"


def headline(day, now):
    if not day["exists"]:
        return "No plan"
    live = [a for a in day["schedule"] if a["status"] not in ("done", "skipped")]
    for a in live:
        if minutes(a["start"]) <= now < minutes(a["end"]):
            return f"{short(a['title'])} · {duration(minutes(a['end']) - now)}"
    for a in live:
        if minutes(a["start"]) > now:
            return f"{short(a['title'])} in {duration(minutes(a['start']) - now)}"
    return "Free" if day["schedule"] or day["tasks"] else "Nothing planned"


def menu(day, now, date):
    rows = [line(headline(day, now)), "---",
            line(f"{date:%A}, {date:%B} {date.day}", color=NORMAL)]
    for a in day["schedule"]:
        start, end = minutes(a["start"]), minutes(a["end"])
        over = end <= now or a["status"] in ("done", "skipped")
        current = start <= now < end and not over
        rows.append(line(
            f"{a['start']}-{a['end']}  {ICONS[a['status']]}  {a['title']}",
            color=MUTED if over else NORMAL, font="Menlo-Bold" if current else "Menlo", size=12))
    if not day["exists"]:
        rows.append(line("No schedule for today", color=MUTED))
    if day["tasks"]:
        rows += ["---", line("Unscheduled", color=MUTED)]
        rows += [line(f"{ICONS[t['status']]}  {t['title']}", color=NORMAL) for t in day["tasks"]]
    if day["issues"]:
        rows.append("---")
        rows += [line(f"{i['level']}: {i['message']}", color=WARN) for i in day["issues"]]
    rows += ["---", line("Edit today", bash=DAY, param1="edit", terminal="true", refresh="true")]
    return rows


def due(alerts, sent, now):
    return [a for a in alerts if 0 <= now - minutes(a["at"]) < GRACE and a["id"] not in sent]


def deliver(alert):
    # SwiftBar silently ignores the file name here, despite its README. The
    # name it accepts is the part before the first dot.
    query = "&".join(f"{k}={quote(v, safe='')}" for k, v in
                     {"plugin": Path(__file__).name.split(".")[0], "title": alert["title"], "body": alert["body"]}.items())
    subprocess.run(["open", "-g", f"swiftbar://notify?{query}"], check=True)


def send_alerts(now, date):
    """Deliver due alerts once. Does nothing when run outside SwiftBar."""
    cache = os.environ.get("SWIFTBAR_PLUGIN_CACHE_PATH")
    if not cache:
        return
    record = Path(cache) / "sent.json"
    try:
        sent = json.loads(record.read_text())
    except (OSError, ValueError):
        sent = []
    sent = [i for i in sent if i.startswith(f"{date:%Y-%m-%d}/")]  # forget other days
    for alert in due(ask("alerts", "--json"), sent, now):
        deliver(alert)
        sent.append(alert["id"])
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(sent))


def ask(*args):
    """Run `day`. It exits with 1 for invalid schedules but still prints JSON."""
    result = subprocess.run([DAY, *args], capture_output=True, text=True, encoding="utf-8")
    if not result.stdout:
        raise RuntimeError(result.stderr.strip() or f"day exited with {result.returncode}")
    return json.loads(result.stdout)


def main():
    date = datetime.now()
    now = date.hour * 60 + date.minute
    try:
        rows = menu(ask("show", "--json"), now, date)
        send_alerts(now, date)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as e:
        rows = [line("Planner error"), "---", line(str(e), color=WARN)]
    print("\n".join(rows))


if __name__ == "__main__":
    main()
