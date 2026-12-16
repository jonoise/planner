# planner

A minimal daily planner for the terminal. You write one YAML file per day, and `day` renders and checks it. The files are the only source of truth: no database, no server, no sync.

## Setup

Follow these steps on a new computer. Steps 1 to 3 are all you need for the `day` command.

**1. Install the requirements.** You need Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). uv downloads a suitable Python if you don't have one. On macOS with [Homebrew](https://brew.sh):

```bash
brew install git uv
```

**2. Get the code and install `day`.** Put it anywhere you like; `~/dev/planner` is an example.

```bash
git clone https://github.com/jonoise/planner.git ~/dev/planner
cd ~/dev/planner
uv tool install --editable .
```

If your shell can't find `day`, run `uv tool update-shell` and open a new terminal. Keep this folder, because `day` runs from it. If you move it, run the install command again with `--force`, then `day agent`.

**3. Choose where your schedules live.** If you already have a schedules repository, clone it first:

```bash
git clone SCHEDULES_REPO_URL ~/plans    # skip this if you're starting fresh
day setup
```

`day setup` asks for the schedule folder, creates it if needed, saves it in `config.yaml`, and offers to tell your [coding agents](#coding-agents) about the planner. Install Claude Code or Codex before this step, or run `day agent` later. Running `day setup` again is safe. To skip the questions, use `day setup --schedules FOLDER --yes`.

**4. Restore your settings (optional).** `config.yaml` is personal, so Git ignores it and a new computer starts with the defaults. Copy over your old file before step 3, or edit the new one.

**5. Add the menu bar app (optional, macOS).** See [Menu bar app and alerts](#menu-bar-app-and-alerts).

**6. Check that it works.**

```bash
day init              # create today from your template, if it doesn't exist
day validate --all
day today
```

To update later, run `git pull` in the code folder. If the dependencies changed, also run `uv tool install --editable . --force`.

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
| `day setup` | Set up this computer. |
| `day agent` | Tell the coding agents on this computer about the planner. |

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

On macOS, [SwiftBar](https://github.com/swiftbar/SwiftBar) can show the current activity in the menu bar, with the day's schedule in a dropdown, and send notifications. The script needs `/usr/bin/python3`, which comes with Apple's command line tools (`xcode-select --install`).

From the code folder:

```bash
brew install --cask swiftbar
PLUGINS="$HOME/Library/Application Support/SwiftBar/Plugins"
mkdir -p "$PLUGINS"
ln -s "$PWD/menubar/planner.1m.py" "$PLUGINS/"
defaults write com.ameba.SwiftBar PluginDirectory -string "$PLUGINS"
open -a SwiftBar
```

If you already use SwiftBar, skip `defaults write` and link the script into your existing plugin folder instead. Then:

1. Allow SwiftBar's notifications. macOS asks when the first alert is sent.
2. Turn on launch at login in SwiftBar's preferences.
3. Add SwiftBar to the allowed apps of each Focus mode you use (System Settings → Focus). Otherwise, Focus silences the alerts.

If the menu bar item is missing, there may be no room for it: macOS hides items that don't fit.

It refreshes every minute and never changes your schedule. Alerts come:

- **Before:** 5 minutes ahead, except for `flexible` activities.
- **At the start** of every activity.
- **At the end,** when free time follows. This one is left out if the next activity's early warning already covers the gap.

The menu bar shows `Calculus · 35m` during an activity (time left) and `Lunch in 15m` when you're free. Long titles are shortened to fit.

Done and skipped activities get no alerts. Alerts missed while the Mac sleeps are dropped. Change the timing under `alerts` in `config.yaml`, and check the result with `day alerts`.

The alert rules are in `src/planner/alerts.py`. The script in `menubar/` only displays and delivers, so another device or notification service can use the same JSON.

## Coding agents

`day agent` writes a small skill with the location of your schedules and the main rules, so you can ask an agent to "plan my day" from any folder. It points to [AGENTS.md](AGENTS.md) for the full schema and rules. It shows the text and asks before writing, and only writes for agents it finds:

- **Claude Code:** `~/.claude/skills/planner/`, or the same folder under `CLAUDE_CONFIG_DIR`
- **Codex:** `~/.agents/skills/planner/`

Run it again if you move the code or the schedules. For any other agent, `day agent --print` prints the instructions.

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
