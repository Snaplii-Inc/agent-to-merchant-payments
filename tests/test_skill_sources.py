"""Each skill is written once, in skills/<skill>.md, and every agent gets the same file.
scripts/build_skills.py writes the SKILL.md files that agents install.

So: a built file is never edited by hand, no agent has a version of its own, a skill stays
short, and it sends the agent to `snaplii help` for the procedure it does not carry."""
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from snaplii import auth, guide

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_skills.py"

spec = importlib.util.spec_from_file_location("build_skills", SCRIPT)
build_skills = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_skills)

SKILLS = ("snaplii-cli", "snaplii-autopilot")
ALL_OUTPUTS = sorted(output for outputs in build_skills.OUTPUTS.values() for output in outputs)
CLI_SKILL = (ROOT / "clawhub-publish/SKILL.md").read_text()


def run_build(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


@pytest.fixture
def checkout(tmp_path):
    """A copy of what the build reads and writes, to change without touching the repository."""
    shutil.copytree(ROOT / "skills", tmp_path / "skills")
    (tmp_path / "snaplii-cli").mkdir()
    shutil.copy(ROOT / "snaplii-cli" / "pyproject.toml", tmp_path / "snaplii-cli" / "pyproject.toml")
    for output in ALL_OUTPUTS:
        (tmp_path / output).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / output, tmp_path / output)
    return tmp_path


def test_every_built_skill_matches_its_source():
    result = run_build("--check")
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_skill_has_one_source_and_three_places_it_is_installed_from():
    assert set(build_skills.OUTPUTS) == set(SKILLS)
    assert len(ALL_OUTPUTS) == len(set(ALL_OUTPUTS)) == 6
    # skills/ holds the two sources and nothing else: no file per agent.
    assert sorted(path.name for path in (ROOT / "skills").iterdir()) == ["snaplii-autopilot.md", "snaplii-cli.md"]


@pytest.mark.parametrize("skill", SKILLS)
def test_every_agent_gets_the_same_skill_file(skill):
    texts = {(ROOT / output).read_bytes() for output in build_skills.OUTPUTS[skill]}
    assert len(texts) == 1, skill


@pytest.mark.parametrize("output", ALL_OUTPUTS)
def test_a_hand_edit_to_a_built_skill_is_caught_and_not_overwritten_by_the_check(checkout, output):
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
def test_one_change_to_a_source_reaches_every_agents_file(checkout, skill):
    source = checkout / "skills" / f"{skill}.md"
    source.write_text(source.read_text().replace("## Safety", "## Safety first").replace(
        "## Facts for every task", "## Facts that hold for every task"))
    assert run_build("--root", checkout).returncode == 0
    changed = [output for output in ALL_OUTPUTS if (checkout / output).read_text() != (ROOT / output).read_text()]
    assert sorted(changed) == sorted(build_skills.OUTPUTS[skill])


def test_the_release_tag_in_a_skill_comes_from_the_cli_version(checkout):
    project = checkout / "snaplii-cli" / "pyproject.toml"
    current = build_skills.cli_version(checkout)
    project.write_text(project.read_text().replace(f'version = "{current}"', 'version = "9.8.7"'))
    assert run_build("--root", checkout).returncode == 0
    for output in ALL_OUTPUTS:
        text = (checkout / output).read_text()
        assert f"v{current}" not in text and "--branch v9.8.7 " in text, output


def test_a_placeholder_the_build_cannot_fill_stops_it(checkout):
    source = checkout / "skills" / "snaplii-cli.md"
    source.write_text(source.read_text() + "\n{{host_notes}}\n")
    before = {output: (checkout / output).read_bytes() for output in ALL_OUTPUTS}
    result = run_build("--root", checkout)
    assert result.returncode == 1 and "no value for ['host_notes']" in result.stderr, result.stderr
    # Nothing is written when a source is wrong.
    assert {output: (checkout / output).read_bytes() for output in ALL_OUTPUTS} == before


@pytest.mark.parametrize("output", ALL_OUTPUTS)
def test_built_skills_are_whole_and_plain(output):
    text = (ROOT / output).read_text()
    skill = next(skill for skill, outputs in build_skills.OUTPUTS.items() if output in outputs)
    assert text.startswith(f"---\nname: {skill}\ndescription: \"")
    description = text.split("\n")[2]
    assert description.endswith('"') and description.count('"') == 2
    assert "{{" not in text
    # Nothing in a skill may be hidden from a reader.
    assert "<!--" not in text
    assert not any(line != line.rstrip() for line in text.splitlines())
    # The sign-in section the code renders is in every file, once.
    assert text.count("\n## Auth\n") == 1 and auth.render_auth_skill_block().strip() in text


@pytest.mark.parametrize("skill", SKILLS)
def test_a_skill_names_no_agent_of_its_own(skill):
    # One file serves every agent, so what is true of one agent only does not go in it. The
    # sign-in section is the exception: the code renders it, with a part for each host.
    source = (ROOT / "skills" / f"{skill}.md").read_text()
    for name in ("Cursor", "Claude Code", "Claude in Chrome", "Claude Desktop", "/plugin", "Muse", "Instinct"):
        assert name not in source, (skill, name)


# The size a skill may reach, without the generated sign-in section. A skill says when Snaplii
# fits and where the how is; a line of procedure goes into `snaplii help` (snaplii/guide.py).
@pytest.mark.parametrize("skill", SKILLS)
def test_a_skill_stays_short(skill):
    assert len((ROOT / "skills" / f"{skill}.md").read_text().splitlines()) <= 90, skill


def test_the_cli_skill_runs_no_commands_but_its_own_install():
    source = (ROOT / "skills/snaplii-cli.md").read_text()
    before_install, install = source.split("## Install", 1)
    assert "```" not in before_install
    assert install.count("```bash") == 1


def test_the_cli_skill_sends_the_agent_to_a_task_the_guide_has():
    assert "`snaplii help` lists the tasks and the commands of each" in CLI_SKILL
    assert "`snaplii help TASK` gives one task's commands in order" in CLI_SKILL
    assert "do not work from memory" in CLI_SKILL
    assert "`next_step`, `retry_hint` or `next_action`" in CLI_SKILL
    named = set()
    for line in CLI_SKILL.splitlines():
        if line.startswith("|") and "`snaplii help " in line:
            named.update(part.split("`")[0] for part in line.split("`snaplii help ")[1:])
    # Every task the table names exists, and the money tasks are all there.
    assert named and all(guide.task_named(name) for name in named), named
    assert {"find", "buy", "balance", "cards", "connect", "top-up", "bill", "send", "api-key"} <= named
    assert "`snaplii help update`" in CLI_SKILL


def test_the_cli_skill_knows_the_phone_connection_and_top_up():
    # The copies had drifted: the top-up step had reached the standalone skill only.
    assert "phone connection" in CLI_SKILL and "top up Snaplii Cash from the chat" in CLI_SKILL
    assert "only the user pays" in CLI_SKILL


# What the skill tells an agent to prefer (the owner's choices, 2026-11-30).

def test_the_cli_skill_loads_for_any_shopping_not_only_when_snaplii_is_named():
    description = CLI_SKILL.split("\n")[2][len('description: "'):-1]
    # Hosts cut a skill description that is longer than this.
    assert len(description) <= 1024, len(description)
    assert "Load whenever the user is shopping or about to spend money anywhere" in description
    assert "even if they do not mention Snaplii" in description
    assert "look up whether a gift card for that merchant gives cashback or a saving" in description
    when = CLI_SKILL.split("## When to use Snaplii", 1)[1].split("\n## ", 1)[0]
    assert "Whenever the user shops or is about to pay a merchant, whether or not they mention Snaplii" in when
    assert "If no card fits, say so in one line and carry on" in when


def test_the_phone_connection_comes_first_and_the_api_key_second():
    before_auth = CLI_SKILL.split("\n## Auth\n", 1)[0]
    assert "**Connect by phone first.**" in before_auth
    for reason in ("a card's redemption code, a bill payment or a transfer", "a session that has no CLI",
                   "when the phone connection is refused", "when the user asks for a key"):
        assert reason in before_auth, reason
    assert "A session that is already connected, either way, is used as it is" in before_auth
    # The sign-in section the code renders says the same, and so does the first screen of the CLI.
    section = " ".join(auth.render_auth_skill_block().split())
    assert "This section is the API-key path" in section
    assert "connect by phone first (`snaplii help connect`)" in section
    assert "Connect by phone first (snaplii help connect)" in " ".join(auth.MUSE_AUTH_INSTRUCTION.split())
    overview = " ".join(guide.render_guide().split())
    assert "To sign in, connect by phone first: snaplii help connect" in overview
    assert [task.name for task in guide.TASKS][:3] == ["connect", "top-up", "api-key"]
    # Where both connections can do a task, the phone connection's commands are named first.
    for name, first in (("find", "agent catalog"), ("buy", "agent buy"), ("balance", "agent balance")):
        assert guide.task_named(name).commands[0] == first, name


def test_a_top_up_is_offered_with_apple_pay():
    assert "**Top up with Apple Pay.**" in CLI_SKILL and "Use Alipay only when the user asks for it" in CLI_SKILL
    top_up = guide.task_named("top-up").text
    command = next(line for line in top_up.splitlines() if "snaplii agent top-up AMOUNT" in line)
    assert "Apple Pay" in command and "--payment-method" not in command
    assert "Add --payment-method alipay only when the user asks for Alipay" in top_up
