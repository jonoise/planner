import subprocess
from datetime import date, timedelta

import pytest
import yaml
from typer.testing import CliRunner

from planner.cli import app
from planner.parser import parse_actual, parse_range

DAY = "2026-12-16"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("PLANNER_HOME", str(tmp_path))
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.delenv("EDITOR", raising=False)
    return tmp_path


def run(*args):
    return CliRunner().invoke(app, list(args))


def write(home, text, day=DAY):
    path = home / "schedules" / (day.replace("-", "/") + ".yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def entry(time, title="A", extra=""):
    return f'  - time: "{time}"\n    title: {title}\n{extra}'


def day_text(*entries):
    return f"date: {DAY}\nschedule:\n" + "".join(entries)


def test_parse_range():
    assert parse_range("09:00-10:30") == (540, 630)
    assert parse_range("22:00-24:00") == (1320, 1440)


@pytest.mark.parametrize("bad", [
    "9:00-10:00", "09:00 - 10:00", "09:60-10:00", "25:00-26:00", "10:00-10:00",
    "22:00-02:00", "23:00-24:01", "09:00", "09:00-10:00\n", 540, None])
def test_parse_range_rejects(bad):
    with pytest.raises(ValueError):
        parse_range(bad)


def test_parse_actual():
    assert [parse_actual(v) for v in ("1h 30m", "1h30m", "2h", "45m", "09:00-10:15")] == [90, 90, 120, 45, 75]
    for bad in ("", "soon", "90", 90, "h"):
        with pytest.raises(ValueError):
            parse_actual(bad)


@pytest.mark.parametrize("text, message", [
    ("schedule: [", "invalid YAML"),
    ("date: 2026-13-45", "invalid YAML"),
    ("just text", "must contain"),
    (day_text('  - time: "09:00-10:00"\n'), "missing required field 'title'"),
    (day_text("  - title: A\n"), "missing required field 'time'"),
    (day_text(entry("10:00-09:00")), "must end after it starts"),
    (day_text(entry("09:00-10:00"), entry("09:30-11:00", "B")), "overlaps"),
    (day_text(entry("09:00-12:00"), entry("09:30-10:00", "B"), entry("11:00-11:30", "C")), "overlaps 'C'"),
    (day_text(entry("09:00-10:00", extra="    status: finished\n")), "'status' must be one of"),
    (day_text(entry("09:00-10:00", extra="    status: [done]\n")), "'status' must be one of"),
    (day_text(entry("09:00-10:00")) + "schedule: []\n", "duplicate key 'schedule'"),
    ("date: 2026-12-17\n", "but the file is for 2026-12-16"),
    (f'date: {DAY}\ntasks:\n  - title: A\n    time: "09:00-10:00"\n', "belongs under 'schedule'"),
])
def test_validate_errors(home, text, message):
    write(home, text)
    result = run("validate", DAY)
    assert result.exit_code == 1
    assert message in result.stderr
    assert run("show", DAY).exit_code == 1


@pytest.mark.parametrize("text, message", [
    (day_text(entry("06:00-23:00")), "over the daily capacity"),
    (day_text(entry("09:00-10:00", extra="    priorty: high\n")), "unknown field 'priorty'"),
])
def test_validate_warnings(home, text, message):
    write(home, text)
    result = run("validate", DAY)
    assert result.exit_code == 0
    assert message in result.stderr


@pytest.mark.parametrize("text", ["", f"date: {DAY}\n", f"date: {DAY}\nschedule: []\n"])
def test_empty_schedule(home, text):
    write(home, text)
    assert run("validate", DAY).exit_code == 0
    assert "Nothing scheduled" in run("show", DAY).stdout


def test_missing_day(home):
    result = run("show", DAY)
    assert result.exit_code == 0 and f"day init {DAY}" in result.stdout
    assert run("validate", DAY).exit_code == 1
    assert run("week", DAY).exit_code == 0
    assert run("show", "16/12/2026").exit_code == 2


def test_show(home):
    write(home, day_text(
        entry("11:00-12:00", "'[bold]Later'", "    notes: A note\n    actual: 1h 15m\n"),
        entry("09:00-10:00", "Earlier", "    type: fixed\n"),
        entry("09:30-10:30", "Dropped", "    status: skipped\n")))
    result = run("show", DAY)
    assert result.exit_code == 0  # skipped activities do not overlap
    assert result.stdout.index("Earlier") < result.stdout.index("[bold]Later")
    assert "10:00-11:00" in result.stdout and "Scheduled 2h " in result.stdout
    assert "1h 15m actual vs 1h planned" in result.stdout
    assert "A note" not in result.stdout
    assert "A note" in run("show", DAY, "--details").stdout


def test_init_copies_template_and_never_overwrites(home):
    template = home / "schedules" / "templates" / "default.yaml"
    template.parent.mkdir(parents=True)
    template.write_text("# keep me\nschedule:\n" + entry("09:00-10:00", "Workout"))
    assert run("init", DAY).exit_code == 0
    path = home / "schedules/2026/12/16.yaml"
    assert "# keep me" in path.read_text()
    path.write_text("mine")
    assert "Already exists" in run("init", DAY).stdout
    assert path.read_text() == "mine"
    assert run("init", "--template", "nope", "2026-12-17").exit_code == 1


def test_init_from_nothing(home):
    assert run("init").exit_code == 0
    assert run("today").exit_code == 0
    assert run("validate", "--all").exit_code == 0


@pytest.mark.parametrize("body", [
    "", "tasks:\n", "tasks: []\n", "tasks: []  # inbox\n", "tasks:\n  - title: Old\n",
    "tasks:\n- title: Old\n", "tasks:\n  - title: Old\n    subtasks:\n      - x\n\n# end\n",
    "tasks:\n  - title: Old\n    notes: |\n      long\n      text\n\nschedule: []\n",
    "tasks:\n  - title: Old\n\nschedule: # later\n" + entry("09:00-10:00")])
def test_add_preserves_file(home, body):
    original = f"# my day\ndate: {DAY}\n{body}"
    path = write(home, original)
    before = yaml.safe_load(original)
    result = run("add", "Read: 30 minutes #now", "--date", DAY)
    assert result.exit_code == 0, result.stderr
    after = yaml.safe_load(path.read_text())
    assert after["tasks"] == [*(before.get("tasks") or []),
                              {"title": "Read: 30 minutes #now", "status": "planned"}]
    assert after.get("schedule") == before.get("schedule")
    for comment in ("# my day", "# end", "# inbox", "# later"):
        assert (comment in original) == (comment in path.read_text())


def test_add_refuses_rather_than_damage(home):
    for text in ("tasks: [{title: Old}]\n", "tasks: [\n"):
        path = write(home, text)
        assert run("add", "New", "--date", DAY).exit_code == 1
        assert path.read_text() == text


def test_add_with_time(home):
    path = write(home, day_text(entry("09:00-10:00")))
    assert run("add", "B", "--date", DAY, "--time", "10:00-11:00").exit_code == 0
    assert yaml.safe_load(path.read_text())["schedule"][1]["time"] == "10:00-11:00"
    text = path.read_text()
    clash = run("add", "C", "--date", DAY, "--time", "10:30-11:30")
    assert clash.exit_code == 1 and "overlaps" in clash.stderr
    assert run("add", "C", "--date", DAY, "--time", "late").exit_code == 1
    assert path.read_text() == text


def test_edit_uses_editor_and_validates(home, monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda args: calls.append(args) or subprocess.CompletedProcess(args, 0))
    tomorrow = date.today() + timedelta(days=1)
    path = str(home / "schedules" / f"{tomorrow:%Y/%m/%d}.yaml")
    assert run("edit", "tomorrow").exit_code == 0
    monkeypatch.setenv("EDITOR", "code --wait")
    run("edit", "tomorrow")
    (home / "config.yaml").write_text("editor: nano\n")
    run("edit", "tomorrow")
    assert calls == [["vim", path], ["code", "--wait", path], ["nano", path]]


def test_week_start(home):
    (home / "config.yaml").write_text("week_start: sunday\n")
    assert "Dec 13 - Dec 19" in run("week", DAY).stdout


@pytest.mark.parametrize("config", [
    "week_start: someday", "colour: red", "display: {category_colors: {a: nope}}",
    "daily_capacity_hours: lots", "details: true", "schedule_dir: 3", "- a"])
def test_bad_config(home, config):
    (home / "config.yaml").write_text(config)
    result = run("today")
    assert result.exit_code == 1 and result.stderr.startswith("error:")
