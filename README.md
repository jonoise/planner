# planner

A minimal daily planner for the terminal. You write one YAML file per day, and `day` renders and checks it. The files are the only source of truth: no database, no server, no sync.

## Install

Requires [uv](https://docs.astral.sh/uv/). From this folder:

```bash
uv tool install --editable .
```

This puts `day` on your PATH, in its own isolated environment. If you move this folder, run the command again with `--force`.

To keep your schedules somewhere else, such as a notes folder, copy the example configuration and set `schedule_dir` in it:

```bash
cp config.example.yaml config.yaml
```

Without a `config.yaml`, schedules go in `schedules/` in this folder. Git ignores both, so your plans are never part of the code repository. Set `PLANNER_HOME` to read `config.yaml` from a different folder.

## Commands

| Command | What it does |
| --- | --- |
| `day today`, `day tomorrow` | Show the schedule. `-d` adds notes and subtasks. |
| `day show [DATE]` | Show any date. |
| `day week [DATE]` | Overview of the week containing a date, with totals per category. |
| `day edit [DATE]` | Open the file in your editor, then validate it. |
| `day add "Read for 30 minutes"` | Add an unscheduled task to today. |
| `day add "Read" --time 20:00-20:30 --date tomorrow` | Add a scheduled, flexible activity. Refuses overlaps. |
| `day alerts [DATE]` | List the day's alerts, as delivered by the menu bar app. |
| `day validate [DATE]...` | Check days (default: today). `--all` checks every day and template. |
| `day init [DATE]` | Create a day from a template. Never overwrites. `--template NAME` picks another template. |

`DATE` is `today`, `tomorrow`, `yesterday` or `YYYY-MM-DD`. `add` also takes `--category` and `--priority`. `add` and `edit` create the day from the default template if it doesn't exist.

`show` and `alerts` take `--json`, for use by other programs. Invalid entries are left out of the JSON and reported in the `issues` of `show`.

Problems are printed to stderr. The exit status is 1 if there are errors, and 0 if there are only warnings.

## File format

Days are stored in `YYYY/MM/DD.yaml` inside the schedule folder:

```yaml
date: 2026-12-16

schedule:
  - time: "10:30-12:00"
    title: Calculus
    category: learning
    type: flexible
    status: done
    priority: high
    notes: Fractions and algebra exercises
    subtasks:
      - Exercises 1 to 10
    actual: "1h 45m"

tasks:
  - title: Read for 30 minutes
```

`schedule` holds activities with a time. `tasks` holds unscheduled ones. Both are optional. `date` must match the file name.

| Field | Required | Values |
| --- | --- | --- |
| `time` | in `schedule` only | `"HH:MM-HH:MM"`, 24-hour, quoted. Not allowed in `tasks`. |
| `title` | yes | Text |
| `category` | no | Any text |
| `type` | no | `fixed` or `flexible` |
| `status` | no | `planned` (default), `in_progress`, `done`, `skipped` |
| `priority` | no | `low`, `medium`, `high` |
| `notes` | no | Text |
| `subtasks` | no | List of text items |
| `actual` | no | Duration (`"1h 30m"`, `"45m"`) or range (`"10:30-12:15"`) |

### Rules

- **Errors:** invalid YAML, duplicate keys, missing required fields, invalid values, an end time that isn't after the start, overlaps, or a `date` that doesn't match the file name.
- **Warnings:** unknown fields, a missing `date`, or more scheduled hours than `daily_capacity_hours`.
- **Midnight:** activities cannot cross it. End one at `24:00` and start another at `00:00` the next day.
- **Skipped activities** stay visible but free their time: they don't count toward totals, overlaps or gaps.
- **Free time** is counted between the first and last activities, not before or after them.

## Menu bar app and alerts

On macOS, [SwiftBar](https://github.com/swiftbar/SwiftBar) can show the current activity in the menu bar, with the day's schedule in a dropdown, and send notifications:

```bash
brew install --cask swiftbar
ln -s "$PWD/menubar/planner.1m.py" "YOUR_SWIFTBAR_PLUGIN_FOLDER/"
```

SwiftBar asks for its plugin folder the first time it opens. Allow its notifications when macOS asks. Its script needs `/usr/bin/python3`, which comes with Apple's command line tools (`xcode-select --install`).

It refreshes every minute and never changes your schedule. Alerts come:

- **Before:** 5 minutes ahead, except for `flexible` activities.
- **At the start** of every activity.
- **At the end,** when free time follows. This one is left out if the next activity's early warning already covers the gap.

The menu bar shows `Calculus · 35m` during an activity (time left) and `Lunch in 15m` when you're free. Long titles are shortened, because macOS hides items that don't fit.

A Focus mode silences alerts unless SwiftBar is one of its allowed apps.

Done and skipped activities get no alerts. Alerts missed while the Mac sleeps are dropped. Change the timing under `alerts` in `config.yaml`, and check the result with `day alerts`.

The alert rules are in `src/planner/alerts.py`. The script in `menubar/` only displays and delivers, so another device or notification service can use the same JSON.

## Templates and configuration

Templates are in `templates/` inside the schedule folder. They use the same format without `date`, and their comments are copied too. Edit `default.yaml` to change your recurring activities; existing days are not affected.

Settings go in `config.yaml`. [config.example.yaml](config.example.yaml) describes each one.

## History

Schedules are plain files, so you can keep their folder in its own Git repository. `day` never commits for you:

```bash
git diff                                # what changed
git add -A && git commit -m "Plan Wednesday"
git log -p schedules/2026/12/16.yaml    # history of a day
git restore schedules/2026/12/16.yaml   # discard uncommitted changes
```

## Development

```bash
uv run pytest
```

AI agents should read [AGENTS.md](AGENTS.md).
