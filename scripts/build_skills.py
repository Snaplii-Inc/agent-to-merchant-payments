#!/usr/bin/env python3
"""Build each agent's SKILL.md from the one source of its skill.

A skill is written once, in skills/<skill>/core.md. What one agent needs said differently sits in
skills/<skill>/hosts/<host>.md, as named pieces that fill the core's {{slots}}. This script writes
the files agents install; they are checked in, and never edited by hand.

    python3 scripts/build_skills.py            write the SKILL.md files
    python3 scripts/build_skills.py --check    change nothing; exit 1 if a file differs from its source

A host file is a list of pieces, each under a line `=== name ===`. Two more placeholders are filled
here, in the core or in a piece: {{version}} (the CLI's version) and {{auth}} (the sign-in section
that snaplii.auth renders, which scripts/sync_muse_auth_docs.py also checks).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "snaplii-cli" / "src"))
from snaplii import auth  # noqa: E402

# Where each agent installs a skill from: (skill, host) -> the generated file.
OUTPUTS = {
    ("snaplii-cli", "standalone"): "clawhub-publish/SKILL.md",
    ("snaplii-cli", "claude-code"): "claude-plugin/skills/snaplii-cli/SKILL.md",
    ("snaplii-cli", "cursor"): "cursor-plugin/skills/snaplii-cli/SKILL.md",
    ("snaplii-autopilot", "standalone"): "clawhub-autopilot/SKILL.md",
    ("snaplii-autopilot", "claude-code"): "claude-plugin/skills/snaplii-autopilot/SKILL.md",
    ("snaplii-autopilot", "cursor"): "cursor-plugin/skills/snaplii-autopilot/SKILL.md",
}
PIECE_HEADING = re.compile(r"^=== ([a-z_]+) ===$")
PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")


class SkillSourceError(ValueError):
    """A core or host file that cannot be built: a missing, unknown or misplaced piece."""


def cli_version(root: Path = ROOT) -> str:
    text = (root / "snaplii-cli" / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'^version = "([^"]+)"$', text, re.M).group(1)


def host_pieces(text: str, source: str) -> dict:
    """The named pieces of a host file. A piece keeps its inner blank lines and loses the outer ones;
    one that starts with a space keeps it, to continue the sentence it is placed in."""
    pieces, name, lines = {}, None, []

    def close():
        if name is not None:
            pieces[name] = "\n".join(lines).strip("\n").rstrip()

    for line in text.splitlines():
        heading = PIECE_HEADING.match(line)
        if heading:
            close()
            name, lines = heading.group(1), []
            if name in pieces:
                raise SkillSourceError(f"{source}: the piece '{name}' is given twice")
        elif name is None:
            if line.strip():
                raise SkillSourceError(f"{source}: text before the first '=== name ===' line")
        else:
            lines.append(line)
    close()
    return pieces


def compose(core: str, pieces: dict, *, version: str, source: str) -> str:
    """The core with this host's pieces in its slots, then the version and the sign-in section."""
    slots = set(PLACEHOLDER.findall(core)) - {"version", "auth"}
    if slots != set(pieces):
        missing, unknown = sorted(slots - set(pieces)), sorted(set(pieces) - slots)
        raise SkillSourceError(f"{source}: pieces missing {missing}, pieces the core has no slot for {unknown}")
    description = pieces.get("description", "")
    if '"' in description or "\n" in description:
        raise SkillSourceError(f"{source}: the description is one line without double quotes")
    text = PLACEHOLDER.sub(lambda found: pieces.get(found.group(1), found.group(0)), core)
    text = text.replace("{{version}}", version).replace("{{auth}}", auth.render_auth_skill_block().rstrip())
    left = PLACEHOLDER.findall(text)
    if left:
        raise SkillSourceError(f"{source}: no value for {sorted(set(left))}")
    # An empty piece leaves its line empty: no trailing spaces, and one blank line between blocks.
    text = re.sub(r"[ \t]+$", "", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).rstrip("\n") + "\n"


def build(root: Path = ROOT) -> dict:
    """Every generated file's text, by its path relative to the repository root."""
    version, built = cli_version(root), {}
    for (skill, host), output in OUTPUTS.items():
        folder = root / "skills" / skill
        host_file = folder / "hosts" / f"{host}.md"
        source = str(host_file.relative_to(root))
        core = (folder / "core.md").read_text(encoding="utf-8")
        built[output] = compose(core, host_pieces(host_file.read_text(encoding="utf-8"), source),
                                version=version, source=source)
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
