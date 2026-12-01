#!/usr/bin/env python3
"""Put the core of each skill beside every agent's SKILL.md.

A skill is written once, in skills/<skill>.md: the core. Each agent has a short SKILL.md of its
own (the standalone folder for ClawHub, Muse and any agent that reads SKILL.md; the Claude Code
plugin; the Cursor plugin), which tells the agent to read the core and adds only what is
particular to that agent. An agent installs its skill folder alone, so the core has to be in that
folder: this script writes it there as <skill>.md, the same text in every folder. Those copies are
checked in, and never edited by hand; the SKILL.md files are written by hand.

    python3 scripts/build_skills.py            write the core beside each SKILL.md
    python3 scripts/build_skills.py --check    change nothing; exit 1 if a copy differs from its source

Two placeholders in a source are filled here: {{version}} (the CLI's version) and {{auth}} (the
sign-in section that snaplii.auth renders, which scripts/sync_muse_auth_docs.py also checks). The
source's front matter stays in skills/: it holds the description every SKILL.md repeats.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "snaplii-cli" / "src"))
from snaplii import auth  # noqa: E402

# The folder each agent installs a skill from. It holds the agent's SKILL.md and the core.
FOLDERS = {
    "snaplii-cli": (
        "clawhub-publish",
        "claude-plugin/skills/snaplii-cli",
        "cursor-plugin/skills/snaplii-cli",
    ),
    "snaplii-autopilot": (
        "clawhub-autopilot",
        "claude-plugin/skills/snaplii-autopilot",
        "cursor-plugin/skills/snaplii-autopilot",
    ),
}
# The core as each folder holds it: <folder>/<skill>.md, the same text in every folder of a skill.
OUTPUTS = {skill: tuple(f"{folder}/{skill}.md" for folder in folders) for skill, folders in FOLDERS.items()}
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n+", re.S)
PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")


class SkillSourceError(ValueError):
    """A source that cannot be built: a placeholder this script has no value for."""


def cli_version(root: Path = ROOT) -> str:
    text = (root / "snaplii-cli" / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'^version = "([^"]+)"$', text, re.M).group(1)


def description(skill: str, root: Path = ROOT) -> str:
    """The skill's description, from its source's front matter: what every SKILL.md of it repeats."""
    text = (root / "skills" / f"{skill}.md").read_text(encoding="utf-8")
    return re.search(r'^description: "(.*)"$', FRONT_MATTER.match(text).group(1), re.M).group(1)


def compose(source_text: str, *, version: str, source: str) -> str:
    """The core as agents get it: the source without its front matter, with the version and the
    sign-in section filled in."""
    front_matter = FRONT_MATTER.match(source_text)
    if not front_matter:
        raise SkillSourceError(f"{source}: no front matter with the skill's name and description")
    source_text = source_text[front_matter.end():]
    values = {"version": version, "auth": auth.render_auth_skill_block().rstrip()}
    unknown = sorted(set(PLACEHOLDER.findall(source_text)) - set(values))
    if unknown:
        raise SkillSourceError(f"{source}: no value for {unknown}; this script fills only {sorted(values)}")
    text = PLACEHOLDER.sub(lambda found: values[found.group(1)], source_text)
    text = re.sub(r"[ \t]+$", "", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).rstrip("\n") + "\n"


def build(root: Path = ROOT) -> dict:
    """Every generated file's text, by its path relative to the repository root."""
    version, built = cli_version(root), {}
    for skill, outputs in OUTPUTS.items():
        source = f"skills/{skill}.md"
        text = compose((root / source).read_text(encoding="utf-8"), version=version, source=source)
        for output in outputs:
            built[output] = text
    return built


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="Change nothing; fail if a file differs")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root (default: this checkout)")
    args = parser.parse_args(argv)
    try:
        built = build(args.root)
    except (OSError, SkillSourceError) as problem:
        print(problem, file=sys.stderr)
        return 1
    stale = []
    for output, text in built.items():
        path = args.root / output
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            stale.append(output)
            if not args.check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
    if args.check and stale:
        print("\n".join(f"{output}: differs from its source in skills/. Edit the source, then run "
                        "python3 scripts/build_skills.py" for output in stale), file=sys.stderr)
        return 1
    print("Skill files match their sources." if args.check else f"Wrote {len(stale)} skill file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
