import importlib.util
import json
from datetime import datetime
from pathlib import Path

import pytest

from test_planner import DAY, day_text, entry, home, run, write  # noqa: F401

PLUGIN = Path(__file__).parents[1] / "menubar" / "planner.1m.py"


@pytest.fixture
def plugin():
    spec = importlib.util.spec_from_file_location("plugin", PLUGIN)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def alerts(*entries, home):
    write(home, day_text(*entries))
    return [(a["at"], a["kind"], a["title"]) for a in json.loads(run("alerts", DAY, "--json").stdout)]


def test_all_kinds(home):
    assert alerts(entry("09:00-10:00"), entry("11:00-12:00", "B", "    type: flexible\n"), home=home) == [
        ("08:55", "before", "A in 5 min"), ("09:00", "start", "A"), ("10:00", "end", "A is over"),
        ("11:00", "start", "B"), ("12:00", "end", "B is over")]


def test_no_end_alert_when_back_to_back_or_gap_is_covered(home):
    found = alerts(entry("09:00-10:00"), entry("10:00-11:00", "B"), entry("11:05-12:00", "C"), home=home)
    assert [t for t, kind, _ in found if kind == "end"] == ["12:00"]
    assert ("11:00", "before", "C in 5 min") in found


def test_done_and_skipped_are_silent(home):
    assert alerts(entry("09:00-10:00", extra="    status: done\n"),
                  entry("11:00-12:00", extra="    status: skipped\n"), home=home) == []


def test_midnight_edges(home):
    assert alerts(entry("00:00-01:00"), entry("23:00-24:00", "B"), home=home) == [
        ("00:00", "start", "A"), ("01:00", "end", "A is over"),
        ("22:55", "before", "B in 5 min"), ("23:00", "start", "B")]


def test_alert_settings(home):
    (home / "config.yaml").write_text("alerts: {before_minutes: 0, start: false}\n")
    assert alerts(entry("09:00-10:00"), home=home) == [("10:00", "end", "A is over")]
    for bad in ("{before_minutes: -1}", "{before_minutes: true}", "{end: 3}", "{middle: true}"):
        (home / "config.yaml").write_text(f"alerts: {bad}\n")
        assert run("alerts", DAY).exit_code == 1


def test_json_for_missing_and_broken_days(home):
    missing = run("show", DAY, "--json")
    assert missing.exit_code == 0 and json.loads(missing.stdout)["exists"] is False
    assert json.loads(run("alerts", DAY, "--json").stdout) == []
    write(home, day_text(entry("09:00-10:00"), entry("bad", "B")))
    broken = run("show", DAY, "--json")
    data = json.loads(broken.stdout)
    assert broken.exit_code == 1 and len(data["schedule"]) == 1
    assert data["issues"][0]["level"] == "error"


def shown(home, *entries, tasks=""):
    write(home, day_text(*entries) + tasks)
    return json.loads(run("show", DAY, "--json").stdout)


def test_headline(home, plugin):
    day = shown(home, entry("09:00-10:00"), entry("11:00-12:00", "B"))
    assert [plugin.headline(day, t) for t in (525, 540, 599, 600, 720)] == [
        "A in 15m", "A · 1h", "A · 1m", "B in 1h", "Free"]
    assert plugin.headline({**day, "exists": False}, 0) == "No plan"


def test_long_titles_are_shortened_only_in_the_menu_bar(home, plugin):
    day = shown(home, entry("09:00-10:30", "Work Session - Review the report"))
    assert plugin.headline(day, 540) == "Work Session… · 1h 30m"
    assert "Work Session - Review the report" in "".join(plugin.menu(day, 540, datetime(2026, 12, 16))[1:])


def test_menu_escapes_titles(home, plugin):
    day = shown(home, entry("09:00-10:00", "'a | bash=rm'"), tasks="tasks:\n  - title: '--- x'\n")
    rows = plugin.menu(day, 0, datetime(2026, 12, 16))
    assert all(r == "---" or r.count("|") == 1 for r in rows)
    assert rows.count("---") == 3


def test_alerts_are_sent_once_and_never_late(plugin, tmp_path, monkeypatch):
    items = [{"id": f"{DAY}/start/{at}/x", "at": at, "title": "x", "body": ""} for at in ("09:00", "10:00")]
    delivered = []
    monkeypatch.setattr(plugin, "ask", lambda *a: items)
    monkeypatch.setattr(plugin, "deliver", lambda a: delivered.append(a["at"]))
    date = datetime(2026, 12, 16)
    monkeypatch.delenv("SWIFTBAR_PLUGIN_CACHE_PATH", raising=False)
    plugin.send_alerts(540, date)
    assert delivered == []  # not running inside SwiftBar
    monkeypatch.setenv("SWIFTBAR_PLUGIN_CACHE_PATH", str(tmp_path / "cache"))
    for now in (539, 540, 541, 603, 604):
        plugin.send_alerts(now, date)
    assert delivered == ["09:00"]
