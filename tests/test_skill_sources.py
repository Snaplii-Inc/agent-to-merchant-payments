"""Each skill is written once per language, in skills/<skill>_<language>.md: the core. English
(en) is required; Chinese (cn) is built once someone writes it. Every agent has a short SKILL.md of
its own that tells it to read the core in the user's language and adds only what is particular to
that agent. scripts/build_skills.py puts the cores beside each SKILL.md, the same text in every
folder.

So: a built core is never edited by hand, a SKILL.md carries no skill text of its own, the core
stays short, and it sends the agent to `snaplii help` for the procedure it does not carry."""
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
# The cores built today: the English ones. No Chinese source is written yet.
ALL_OUTPUTS = sorted(output for (skill, language), outputs in build_skills.OUTPUTS.items()
                     if language == "en" for output in outputs)
SKILL_FILES = sorted((skill, f"{folder}/SKILL.md") for skill, folders in build_skills.FOLDERS.items()
                     for folder in folders)
# The core of the snaplii-cli skill, as agents get it.
CLI_SKILL = (ROOT / "clawhub-publish/snaplii-cli_en.md").read_text()
# What a SKILL.md may name of its own agent, by the folder it is in.
AGENT_WORDS = {"claude-plugin": ("Claude Code", "Claude in Chrome", "/plugin", "/mcp", "/chrome"),
               "cursor-plugin": ("Cursor",)}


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


def test_every_built_core_matches_its_source():
    result = run_build("--check")
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_skill_has_a_source_per_language_and_three_folders_it_is_installed_from():
    assert set(build_skills.OUTPUTS) == {(skill, language) for skill in SKILLS for language in ("en", "cn")}
    assert len(ALL_OUTPUTS) == len(set(ALL_OUTPUTS)) == 6
    # skills/ holds the two English sources and nothing else, until a Chinese one is written.
    assert sorted(path.name for path in (ROOT / "skills").iterdir()) == ["snaplii-autopilot_en.md", "snaplii-cli_en.md"]
    # A folder an agent installs holds its SKILL.md and the core, and no other skill text.
    for skill, folders in build_skills.FOLDERS.items():
        for folder in folders:
            assert sorted(path.name for path in (ROOT / folder).glob("*.md")) == ["SKILL.md", f"{skill}_en.md"], folder


@pytest.mark.parametrize("skill", SKILLS)
def test_every_agent_gets_the_same_core(skill):
    texts = {(ROOT / output).read_bytes() for output in build_skills.OUTPUTS[(skill, "en")]}
    assert len(texts) == 1, skill


@pytest.mark.parametrize("skill, relative", SKILL_FILES)
def test_an_agents_skill_file_leads_to_the_core_and_adds_only_its_own_lines(skill, relative):
    text = (ROOT / relative).read_text()
    english, chinese = f"{skill}_en.md", f"{skill}_cn.md"
    # The front matter is what makes an agent load the skill: the same description for every agent.
    assert text.startswith(f'---\nname: {skill}\ndescription: "{build_skills.description(skill)}"\n---\n'), relative
    body = text.split("\n---\n", 1)[1]
    first = next(line for line in body.splitlines() if line and not line.startswith("#"))
    # It sends a Chinese conversation to the Chinese core, any other to the English one, and to the
    # English one while no Chinese core is there.
    assert first.startswith("**Before you do anything with this skill, read it in the user's language, in a file "
                            f"beside this one: [{chinese}]({chinese}) when the user writes in Chinese, otherwise "
                            f"[{english}]({english}). If the Chinese file is not there, read the English one and "
                            "answer in Chinese.**"), relative
    assert (ROOT / relative).with_name(english).is_file()
    # It carries no skill text of its own: a few lines for its agent at most, and no command to run.
    assert len(text.splitlines()) <= 20, relative
    assert "```" not in text and "## Auth" not in text and "snaplii help" not in text
    assert "<!--" not in text
    # It names no agent but its own.
    for folder, words in AGENT_WORDS.items():
        if not relative.startswith(folder):
            for word in words:
                assert word not in body, (relative, word)


def test_the_standalone_skill_files_add_nothing_of_their_own():
    # ClawHub, Muse and any other agent read these: what they need is all in the core.
    for skill, relative in SKILL_FILES:
        if relative.startswith("clawhub-"):
            assert "\n## " not in (ROOT / relative).read_text(), relative


@pytest.mark.parametrize("output", ALL_OUTPUTS)
def test_a_hand_edit_to_a_built_core_is_caught_and_not_overwritten_by_the_check(checkout, output):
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
def test_one_change_to_a_source_reaches_every_agents_core(checkout, skill):
    source = checkout / "skills" / f"{skill}_en.md"
    source.write_text(source.read_text().replace("## Safety", "## Safety first").replace(
        "## Facts for every task", "## Facts that hold for every task"))
    assert run_build("--root", checkout).returncode == 0
    changed = [output for output in ALL_OUTPUTS if (checkout / output).read_text() != (ROOT / output).read_text()]
    assert sorted(changed) == sorted(build_skills.OUTPUTS[(skill, "en")])


def test_a_chinese_core_is_built_once_its_source_is_written(checkout):
    english = (checkout / "skills/snaplii-cli_en.md").read_text()
    (checkout / "skills/snaplii-cli_cn.md").write_text(english.replace("# Snaplii", "# Snaplii（中文）", 1))
    assert run_build("--root", checkout).returncode == 0
    for output in build_skills.OUTPUTS[("snaplii-cli", "cn")]:
        text = (checkout / output).read_text()
        assert text.startswith("# Snaplii（中文）") and "{{" not in text, output
    # Only the skill that has a Chinese source gets a Chinese core.
    assert not any((checkout / output).exists() for output in build_skills.OUTPUTS[("snaplii-autopilot", "cn")])
    assert run_build("--check", "--root", checkout).returncode == 0
    # A Chinese core whose source is gone is caught.
    (checkout / "skills/snaplii-cli_cn.md").unlink()
    result = run_build("--check", "--root", checkout)
    assert result.returncode == 1 and "clawhub-publish/snaplii-cli_cn.md: no source" in result.stderr, result.stderr


def test_a_core_left_from_before_the_language_names_is_caught(checkout):
    (checkout / "clawhub-publish/snaplii-cli.md").write_text("# Snaplii\n")
    result = run_build("--check", "--root", checkout)
    assert result.returncode == 1 and "clawhub-publish/snaplii-cli.md: no source" in result.stderr, result.stderr


def test_the_release_tag_in_a_skill_comes_from_the_cli_version(checkout):
    project = checkout / "snaplii-cli" / "pyproject.toml"
    current = build_skills.cli_version(checkout)
    project.write_text(project.read_text().replace(f'version = "{current}"', 'version = "9.8.7"'))
    assert run_build("--root", checkout).returncode == 0
    for output in ALL_OUTPUTS:
        text = (checkout / output).read_text()
        assert f"v{current}" not in text and "--branch v9.8.7 " in text, output


@pytest.mark.parametrize("skill", SKILLS)
def test_unreleased_skill_installation_follows_readme_without_substituting_an_old_tag(skill):
    source = (ROOT / "skills" / f"{skill}_en.md").read_text()
    readme = source.index("README.md#install-from-a-release")
    guard = source.index("for a published tag only")
    template = source.index("git clone --depth 1 --branch v{{version}}")
    assert readme < guard < template
    assert "unreleased candidate or the tag below does not exist" in source
    assert "follow the README's source instructions" in source
    assert "same pinned revision" in source and "Do not substitute an older release" in source
    assert "Updating the skill alone does not update the CLI or MCP server" in source
    assert "requires an installed runtime that contains this change" in source
    assert "a matching package version or an existing release tag does not prove it is included" in source


def test_a_placeholder_the_build_cannot_fill_stops_it(checkout):
    source = checkout / "skills" / "snaplii-cli_en.md"
    source.write_text(source.read_text() + "\n{{host_notes}}\n")
    before = {output: (checkout / output).read_bytes() for output in ALL_OUTPUTS}
    result = run_build("--root", checkout)
    assert result.returncode == 1 and "no value for ['host_notes']" in result.stderr, result.stderr
    # Nothing is written when a source is wrong.
    assert {output: (checkout / output).read_bytes() for output in ALL_OUTPUTS} == before


def test_a_source_without_front_matter_stops_the_build(checkout):
    source = checkout / "skills" / "snaplii-cli_en.md"
    source.write_text(source.read_text().split("\n---\n", 1)[1])
    result = run_build("--root", checkout)
    assert result.returncode == 1 and "no front matter" in result.stderr, result.stderr


@pytest.mark.parametrize("output", ALL_OUTPUTS)
def test_built_cores_are_whole_and_plain(output):
    text = (ROOT / output).read_text()
    # The front matter stays in skills/: beside a SKILL.md, the core is not a second skill.
    assert text.startswith("# Snaplii") and not text.startswith("---")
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
    source = (ROOT / "skills" / f"{skill}_en.md").read_text()
    for name in ("Cursor", "Claude Code", "Claude in Chrome", "Claude Desktop", "/plugin", "Muse", "Instinct"):
        assert name not in source, (skill, name)


# The size a skill may reach, without the generated sign-in section. A skill says when Snaplii
# fits and where the how is; a line of procedure goes into `snaplii help` (snaplii/guide.py).
@pytest.mark.parametrize("skill", SKILLS)
def test_a_skill_stays_short(skill):
    assert len((ROOT / "skills" / f"{skill}_en.md").read_text().splitlines()) <= 90, skill


def test_the_cli_skill_runs_no_commands_but_its_own_install():
    source = (ROOT / "skills/snaplii-cli_en.md").read_text()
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
    description = build_skills.description("snaplii-cli")
    assert '"' not in description
    # Hosts cut a skill description that is longer than this.
    assert len(description) <= 1024, len(description)
    assert "Load whenever the user is shopping or about to spend money anywhere" in description
    assert "even if they do not mention Snaplii" in description
    assert "look up whether a gift card for that merchant gives cashback or a saving" in description
    when = CLI_SKILL.split("## When to use Snaplii", 1)[1].split("\n## ", 1)[0]
    assert "Whenever the user shops or is about to pay a merchant, whether or not they mention Snaplii" in when
    assert "If no card fits, say so in one line and carry on" in when


def test_the_phone_connection_comes_first_and_the_api_key_is_deprecated():
    # The owner's choice, 2026-12-03: the API key stays only for what the phone connection cannot do.
    # Since 2026-12-04 the phone connection pays bills and sends money, so neither needs a key.
    before_auth = CLI_SKILL.split("\n## Auth\n", 1)[0]
    assert "**Connect by phone first.**" in before_auth and "**API-key sign-in is deprecated.**" in before_auth
    for reason in ("only for what the phone connection cannot do: a card bought outside the phone connection",
                   "a session that has no phone connection",
                   "when the user asks for a key"):
        assert reason in before_auth, reason
    assert "pays Canadian bills and sends money to a phone number" in before_auth
    assert "bill payments and transfers all count toward the agent's daily limit" in before_auth
    # A key that is already set up is no longer a reason to use it.
    assert "is used as it is" not in before_auth and "phone connection is refused" not in before_auth
    assert "An API-key session is used only for those, even when it is already set up" in before_auth
    assert "lists the cards it bought and gets their codes" in before_auth
    assert "| To connect with an API key (deprecated), or to log out | `snaplii help api-key` |" in CLI_SKILL
    # The sign-in section the code renders says the same, and so does the first screen of the CLI.
    section = " ".join(auth.render_auth_skill_block().split())
    assert "This section is the API-key path, which is deprecated" in section
    assert "connect by phone first (`snaplii help connect`)" in section
    assert "An API-key session that is already set up is used only for those" in section
    assert "task needs an API key (a card bought outside the phone connection)" in section
    assert "Connect by phone first (snaplii help connect)" in " ".join(auth.MUSE_AUTH_INSTRUCTION.split())
    overview = " ".join(guide.render_guide().split())
    assert "To sign in, connect by phone: snaplii help connect" in overview
    assert ("API-key sign-in is deprecated: use it only for cards bought outside the phone connection, or when "
            "the user asks for a key") in overview
    # No text gives a bill payment or a transfer as a reason for a key any more.
    for text in (before_auth, section, overview, " ".join(guide.task_named("api-key").text.split())):
        for reason in ("a bill payment, a transfer", "bill pay, transfers"):
            assert reason not in text, reason
    api_key = guide.task_named("api-key")
    assert api_key.title == "API key (deprecated)"
    assert "A key already set up is no reason to use it for anything else" in " ".join(api_key.text.split())
    for name in ("find", "buy"):
        assert "With an API key (deprecated)" in guide.task_named(name).text, name
    assert [task.name for task in guide.TASKS][:3] == ["connect", "top-up", "api-key"]
    # Where both connections can do a task, the phone connection's commands are named first.
    for name, first in (("find", "agent catalog"), ("buy", "agent buy"), ("balance", "agent balance"),
                        ("cards", "agent orders"), ("bill", "agent billpay payees"),
                        ("send", "agent transfer create")):
        assert guide.task_named(name).commands[0] == first, name


def test_a_top_up_names_every_payment_method_with_the_default_first():
    # A generic request already sent a default link: explain that link and proactively offer
    # separately requested alternatives, without overriding an explicit choice or a later status.
    paying = CLI_SKILL.split("**Paying for a top-up.**", 1)[1].split("\n\n", 1)[0]
    assert "general top-up request successfully sends a default payment link" in paying
    assert "in the user's language" in paying
    assert "this link supports Apple Pay or Google Pay" in paying
    assert "a separate link for Alipay or USDC/USDT" in paying
    assert "even if they did not ask about payment methods" in paying
    assert "Do not imply those alternatives are on the default link" in paying
    assert "If the user specified a method, use it and describe that link" in paying
    assert "do not ask them to choose again" in paying
    assert "Status checks follow the actual status and `next_step`" in paying
    assert "do not repeat a payment invitation after the user has paid" in paying
    assert "do not promise that a failed or unavailable method will work" in paying
    assert "| To know how they can pay for a top-up | `snaplii help top-up` |" in CLI_SKILL
    top_up = guide.task_named("top-up").text
    flat = " ".join(top_up.split())
    assert ("Methods: Apple Pay or Google Pay (default), Alipay (--payment-method alipay), or USDC/USDT "
            "(--payment-method stablecoin; takes minutes)") in flat
    assert "even if methods were not asked about" in flat
    command = next(line for line in top_up.splitlines() if "snaplii agent top-up AMOUNT" in line)
    assert "Apple Pay" in command and "--payment-method" not in command
    for text in (CLI_SKILL, top_up):
        assert "only when the user asks" not in text and "Alipay only" not in text
