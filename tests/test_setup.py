import pytest
import yaml

from test_planner import CliRunner, app, home, run  # noqa: F401


@pytest.fixture
def machine(home, monkeypatch):  # noqa: F811
    """A computer with its own home folder and no agents installed."""
    user = home / "user"
    user.mkdir()
    monkeypatch.setenv("HOME", str(user))
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    return user


def config(home):  # noqa: F811
    return yaml.safe_load((home / "config.yaml").read_text())


def test_setup_from_scratch(home, machine):
    (machine / ".claude").mkdir()
    (home / "config.example.yaml").write_text("# Mine\nschedule_dir: schedules\nweek_start: sunday\n")
    result = run("setup", "--schedules", "~/my plans", "--yes")
    assert result.exit_code == 0, result.stderr
    assert config(home) == {"schedule_dir": "~/my plans", "week_start": "sunday"}
    assert "# Mine" in (home / "config.yaml").read_text()
    skill = (machine / ".claude/skills/planner/SKILL.md").read_text()
    assert f"{machine}/my plans/YYYY/MM/DD.yaml" in skill
    assert yaml.safe_load(skill.split("---")[1])["name"] == "planner"
    assert run("init").exit_code == 0 and run("today").exit_code == 0


def test_setup_accepts_the_repository_folder(home, machine):
    (machine / "repo" / "schedules").mkdir(parents=True)
    assert run("setup", "--schedules", str(machine / "repo"), "--yes").exit_code == 0
    assert config(home)["schedule_dir"] == "~/repo/schedules"


def test_setup_twice_keeps_config(home, machine):
    run("setup", "--schedules", "~/plans", "--yes")
    before = (home / "config.yaml").read_text()
    assert "already set" in run("setup", "--yes").stdout
    assert (home / "config.yaml").read_text() == before


def test_setup_declined_changes_nothing(home, machine):
    result = CliRunner().invoke(app, ["setup"], input="~/plans\nn\n")
    assert result.exit_code == 1
    assert not (home / "config.yaml").exists() and not (machine / "plans").exists()


def test_agent_only_writes_for_installed_agents(home, machine):
    (home / "schedules").mkdir()
    assert "No Claude Code or Codex found" in run("agent").stdout
    (machine / ".claude").mkdir()
    assert run("agent", "--yes").exit_code == 0
    assert not (machine / ".agents").exists()
    (machine / ".codex").mkdir()
    result = run("agent", "--yes")
    assert "Claude Code: up to date" in result.stdout
    assert (machine / ".agents/skills/planner/SKILL.md").exists()


def test_agent_asks_and_protects_other_skills(home, machine):
    (home / "schedules").mkdir()
    skill = machine / ".claude/skills/planner/SKILL.md"
    (machine / ".claude").mkdir()
    assert CliRunner().invoke(app, ["agent"], input="n\n").exit_code == 1
    assert not skill.exists()
    skill.parent.mkdir(parents=True)
    skill.write_text("my own skill")
    assert run("agent", "--yes").exit_code == 1
    assert skill.read_text() == "my own skill"


def test_agent_needs_setup(home, machine):
    result = run("agent")
    assert result.exit_code == 1 and "day setup" in result.stderr
    assert not any(machine.iterdir())
