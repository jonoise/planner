# Instructions for agents

This is a file-based daily planner. Read and edit the YAML files directly. `day` renders and validates them.

## Rules

1. Never delete an activity or task without the user's explicit confirmation.
2. Never set `status: done`, or fill in `actual`, unless the user says so.
3. Never move, shorten or lengthen a `type: fixed` activity unless the user asks for that specific change. Treat activities with no `type` as fixed.
4. Run `day validate DATE` after every edit, for every day you touched. Fix all errors, and tell the user about warnings.
5. Keep the user's comments, field order and formatting. Make targeted edits instead of rewriting the file.
6. Don't commit unless asked.

## Where things are

- `schedules/YYYY/MM/DD.yaml`: one file per day, with zero-padded names
- `schedules/templates/NAME.yaml`: templates, in the same format without `date`
- `config.yaml`, in the code folder: settings. `schedule_dir` says where `schedules/` is.
- `day init DATE` prints the full path of that day's file. It creates the file if it doesn't exist.

## Schema

```yaml
date: 2026-12-16              # must match the file name
schedule:                     # activities with a time
  - time: "10:30-12:00"       # required, quoted, 24-hour HH:MM-HH:MM
    title: Calculus           # required
    category: learning        # any text; reuse existing categories
    type: flexible            # fixed | flexible
    status: planned           # planned | in_progress | done | skipped
    priority: high            # low | medium | high
    notes: Fractions          # text
    subtasks: [Exercise 1]    # list of text items
    actual: "1h 45m"          # duration, or a range such as "10:30-12:15"
tasks:                        # unscheduled; same fields, but no time
  - title: Read for 30 minutes
```

Only `time` and `title` are required. Don't invent fields. Quote text that contains `: ` or ` #`. Activities can't cross midnight: end at `24:00` and continue the next day.

## Conventions

- `fixed`: happens at that time. `flexible`: you may move it within the day when asked to plan or rearrange.
- `planned`: not started. `in_progress`: started. `done`: the user confirmed it. `skipped`: won't happen in this slot; it stays in the file and its time becomes free.
- `priority`: when there isn't room for everything, place `high` first. No priority means normal.

## Before adding anything

- Read the day first. If a similar title is already in `schedule` or `tasks`, update it or ask; don't add a second one. Validation does not detect duplicates.
- Check that the slot is free. Ranges that only touch (`09:00-10:00`, `10:00-11:00`) don't overlap.

## Common jobs

**Plan a day.** Run `day init DATE`, which copies the default template and never overwrites. Use `--template NAME` for another one. Then place flexible activities and `tasks` in the free slots.

**Schedule a task.** Move its entry from `tasks` to `schedule` and add `time`.

**Rearrange.** Change only the `time` of flexible activities. If they can't all fit, ask the user what to drop.

**Move unfinished work to another day.** Do this when the user asks:
1. Run `day init NEW_DATE` if that day doesn't exist.
2. Check the new day for the same activity, which may have come from the template.
3. Copy the entry there with `status: planned` and no `actual`.
4. Set the original to `status: skipped` and add a note such as `Moved to 2026-12-17`. Don't delete it.
5. Validate both days.

**Summarize a week.** `day week DATE` shows scheduled time per category. Skipped activities and unscheduled tasks are not counted.

**Read a day as data.** `day show DATE --json` prints the parsed schedule, and `day alerts DATE --json` its alerts. To change anything, edit the YAML.

**Compare planned and actual time.** `day show DATE` and `day week DATE` compare them for activities that have `actual`. Activities without it are unknown, not zero.
