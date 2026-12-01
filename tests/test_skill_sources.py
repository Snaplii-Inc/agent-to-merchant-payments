"""Each skill is written once, in skills/<skill>/core.md, with a few lines per agent in
skills/<skill>/hosts/. scripts/build_skills.py writes the SKILL.md files that agents install.

So: a generated file is never edited by hand, a skill stays short, and it sends the agent to
`snaplii help` for the procedure it no longer carries."""
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from snaplii import guide

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_skills.py"

spec = importlib.util.spec_from_file_location("build_skills", SCRIPT)
build_skills = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_skills)

SKILLS = ("snaplii-cli", "snaplii-autopilot")
HOSTS = ("standalone", "claude-code", "cursor")
CLI_OUTPUTS = [output for (skill, _), output in build_skills.OUTPUTS.items() if skill == "snaplii-cli"]


def run_build(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


@pytest.fixture
def checkout(tmp_path):
    """A copy of what the build reads and writes, to change without touching the repository."""
    shutil.copytree(ROOT / "skills", tmp_path / "skills")
    (tmp_path / "snaplii-cli").mkdir()
    shutil.copy(ROOT / "snaplii-cli" / "pyproject.toml", tmp_path / "snaplii-cli" / "pyproject.toml")
    for output in build_skills.OUTPUTS.values():
        (tmp_path / output).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / output, tmp_path / output)
    return tmp_path


def test_every_generated_skill_matches_its_source():
    result = run_build("--check")
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_skill_and_host_has_one_output():
    assert set(build_skills.OUTPUTS) == {(skill, host) for skill in SKILLS for host in HOSTS}
    assert len(set(build_skills.OUTPUTS.values())) == len(build_skills.OUTPUTS)
    for skill in SKILLS:
        sources = {path.stem for path in (ROOT / "skills" / skill / "hosts").glob("*.md")}
        assert sources == set(HOSTS), skill
    # The hand-kept twins of the standalone files are gone: one place to edit.
    assert not (ROOT / "skills" / "snaplii-cli.md").exists()
    assert not (ROOT / "skills" / "snaplii-autopilot.md").exists()


@pytest.mark.parametrize("output", sorted(build_skills.OUTPUTS.values()))
def test_a_hand_edit_to_a_generated_skill_is_caught_and_not_overwritten_by_the_check(checkout, output):
    path = checkout / output
    edited = path.read_text().replace("Snaplii", "Snaplee", 1)
    path.write_text(edited)
    result = run_build("--check", "--root", checkout)
    assert result.returncode == 1
    assert output in result.stderr and "Edit the source" in result.stderr
    assert path.read_text() == edited
    # Building again takes the file back to its source.
    assert run_build("--root", checkout).returncode == 0
    assert path.read_text() == (ROOT / output).read_text()


@pytest.mark.parametrize("skill", SKILLS)
def test_one_change_to_a_core_reaches_every_agents_file(checkout, skill):
    core = checkout / "skills" / skill / "core.md"
    core.write_text(core.read_text().replace("## Safety", "## Safety first").replace("## Facts for every task",
                                                                                 "## Facts that hold for every task"))
    assert run_build("--root", checkout).returncode == 0
    changed = [output for (built_skill, _), output in build_skills.OUTPUTS.items()
               if (checkout / output).read_text() != (ROOT / output).read_text()]
    assert sorted(changed) == sorted(output for (built_skill, _), output in build_skills.OUTPUTS.items()
                                     if built_skill == skill)


def test_the_release_tag_in_a_skill_comes_from_the_cli_version(checkout):
    project = checkout / "snaplii-cli" / "pyproject.toml"
    current = build_skills.cli_version(checkout)
    project.write_text(project.read_text().replace(f'version = "{current}"', 'version = "9.8.7"'))
    assert run_build("--root", checkout).returncode == 0
    for output in build_skills.OUTPUTS.values():
        text = (checkout / output).read_text()
        assert f"v{current}" not in text, output
    assert "--branch v9.8.7 " in (checkout / "clawhub-publish/SKILL.md").read_text()


@pytest.mark.parametrize("broken, message", [
    ("=== description ===\nA skill.\n", "pieces missing"),
    ("{original}\n=== extra_piece ===\nText.\n", "no slot for ['extra_piece']"),
    ("{original}\n=== connect ===\nTwice.\n", "given twice"),
    ("Text before any piece.\n{original}", "text before the first"),
])
def test_a_host_file_that_does_not_fit_the_core_stops_the_build(checkout, broken, message):
    host = checkout / "skills" / "snaplii-cli" / "hosts" / "cursor.md"
    host.write_text(broken.replace("{original}", host.read_text()))
    before = {output: (checkout / output).read_bytes() for output in build_skills.OUTPUTS.values()}
    result = run_build("--root", checkout)
    assert result.returncode == 1 and message in result.stderr, result.stderr
    # Nothing is written when any source is wrong.
    assert {output: (checkout / output).read_bytes() for output in build_skills.OUTPUTS.values()} == before


def test_a_description_that_would_break_the_front_matter_is_refused():
    core = '---\nname: x\ndescription: "{{description}}"\n---\n'
    with pytest.raises(build_skills.SkillSourceError, match="one line without double quotes"):
        build_skills.compose(core, {"description": 'Say "hi"'}, version="1.0.0", source="hosts/x.md")


@pytest.mark.parametrize("output", sorted(build_skills.OUTPUTS.values()))
def test_generated_skills_are_whole_and_plain(output):
    text = (ROOT / output).read_text()
    skill = next(skill for (skill, _), path in build_skills.OUTPUTS.items() if path == output)
    assert text.startswith(f"---\nname: {skill}\ndescription: \"")
    assert "{{" not in text and "===" not in text
    # Nothing in a skill may be hidden from a reader.
    assert "<!--" not in text
    assert not any(line != line.rstrip() for line in text.splitlines())


# The size a skill may reach. A skill says when Snaplii fits and where the how is; when a line of
# procedure is needed, it goes into `snaplii help` (snaplii/guide.py), not here.
@pytest.mark.parametrize("relative, most_lines", [
    ("skills/snaplii-cli/core.md", 90),
    ("skills/snaplii-autopilot/core.md", 90),
    ("claude-plugin/skills/snaplii-cli/SKILL.md", 120),
    ("cursor-plugin/skills/snaplii-cli/SKILL.md", 120),
    ("claude-plugin/skills/snaplii-autopilot/SKILL.md", 120),
    ("cursor-plugin/skills/snaplii-autopilot/SKILL.md", 120),
])
def test_a_skill_stays_short(relative, most_lines):
    assert len((ROOT / relative).read_text().splitlines()) <= most_lines, relative


def test_the_cli_skill_core_runs_no_commands_but_its_own_install():
    core = (ROOT / "skills/snaplii-cli/core.md").read_text()
    before_install, install = core.split("## Install", 1)
    assert "```" not in before_install
    assert install.count("```bash") == 1


@pytest.mark.parametrize("output", CLI_OUTPUTS)
def test_the_cli_skill_sends_the_agent_to_a_task_the_guide_has(output):
    text = (ROOT / output).read_text()
    assert "`snaplii help` lists the tasks and the commands of each" in text
    assert "`snaplii help TASK` gives one task's commands in order" in text
    assert "do not work from memory" in text
    assert "`next_step`, `retry_hint` or `next_action`" in text
    named = set()
    for line in text.splitlines():
        if line.startswith("|") and "`snaplii help " in line:
            named.update(part.split("`")[0] for part in line.split("`snaplii help ")[1:])
    # Every task the table names exists, and the money tasks are all there.
    assert named and all(guide.task_named(name) for name in named), named
    assert {"find", "buy", "balance", "cards", "connect", "top-up", "bill", "send", "api-key"} <= named
    assert "`snaplii help update`" in text


@pytest.mark.parametrize("output", CLI_OUTPUTS)
def test_every_agents_cli_skill_knows_the_phone_connection_and_top_up(output):
    # The copies had drifted: the top-up step had reached the standalone skill only.
    text = (ROOT / output).read_text()
    assert "phone connection" in text and "top up Snaplii Cash from the chat" in text
    assert "only the user pays" in text


def test_agent_tuning_stays_in_its_own_agents_file():
    claude = (ROOT / "claude-plugin/skills/snaplii-cli/SKILL.md").read_text()
    cursor = (ROOT / "cursor-plugin/skills/snaplii-cli/SKILL.md").read_text()
    standalone = (ROOT / "clawhub-publish/SKILL.md").read_text()
    assert "Cursor" not in claude and "Cursor" not in standalone
    assert "Claude Code" not in cursor and "/plugin configure" not in cursor
    assert "--host claude-code --cli-only" in claude and "--host cursor --cli-only" in cursor
    # Only the standalone skill carries the sign-in section the code renders (Muse, Instinct).
    assert standalone.count("\n## Auth\n") == 1 and "\n## Auth\n" not in claude and "\n## Auth\n" not in cursor
    for core in ("skills/snaplii-cli/core.md", "skills/snaplii-autopilot/core.md"):
        shared = (ROOT / core).read_text()
        assert "Cursor" not in shared and "Claude Code" not in shared and "Muse" not in shared, core
