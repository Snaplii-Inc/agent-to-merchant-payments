#!/usr/bin/env python3
"""Build every agent's SKILL.md from the one source of its skill.

A skill is written once, in skills/<skill>.md, and every agent gets the same file: the standalone
folder (ClawHub, Muse and any agent that reads SKILL.md) and the Claude Code and Cursor plugins.
This script writes those files; they are checked in, and never edited by hand.

    python3 scripts/build_skills.py            write the SKILL.md files
    python3 scripts/build_skills.py --check    change nothing; exit 1 if a file differs from its source

Two placeholders in a source are filled here: {{version}} (the CLI's version) and {{auth}} (the
sign-in section that snaplii.auth renders, which scripts/sync_muse_auth_docs.py also checks).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "snaplii-cli" / "src"))
from snaplii import auth  # noqa: E402

# Where agents install each skill from. Every file of a skill is the same text.
OUTPUTS = {
    "snaplii-cli": (
        "clawhub-publish/SKILL.md",
        "claude-plugin/skills/snaplii-cli/SKILL.md",
        "cursor-plugin/skills/snaplii-cli/SKILL.md",
    ),
    "snaplii-autopilot": (
        "clawhub-autopilot/SKILL.md",
        "claude-plugin/skills/snaplii-autopilot/SKILL.md",
        "cursor-plugin/skills/snaplii-autopilot/SKILL.md",
    ),
}
PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")


class SkillSourceError(ValueError):
    """A source that cannot be built: a placeholder this script has no value for."""


def cli_version(root: Path = ROOT) -> str:
    text = (root / "snaplii-cli" / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'^version = "([^"]+)"$', text, re.M).group(1)


def compose(source_text: str, *, version: str, source: str) -> str:
    """The skill as agents get it: the source with the version and the sign-in section filled in."""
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
