#!/usr/bin/env python3
"""Put the organisation rules from this template's AGENTS.md into repositories.

For each REPO, a repository root, replaces what is between the markers in
REPO/AGENTS.md, appends the block when the file has no markers, and creates the
file when it is missing. A marker counts only at the start of a line, outside
code fences. Text outside the markers is kept byte for byte. A file with CRLF
line endings gets the block in CRLF; everything else is written with LF.

Exit status: 0 done (or, with --check, nothing differs), 1 --check found a
difference, 2 a refusal or a failure.

Every repository is read before any is written, so a refusal writes none of them.
A write that fails leaves that repository's file as it was; the others are still
written, each named by an "updated:" line.
"""

import argparse
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

START = "<!-- org-rules:start -->"
END = "<!-- org-rules:end -->"
TEMPLATE = Path(__file__).resolve().parent.parent / "AGENTS.md"

# A list marker, and a fence's opening and closing run.
MARKER = re.compile(r"[ \t]*(?:[-+*]|\d{1,9}[.)])[ \t]+")
OPENING = re.compile(r" *(`{3,}(?=[^`]*$)|~{3,})")
CLOSING = re.compile(r" *(`{3,}|~{3,})")


class Refused(Exception):
    """A file or path this script will not touch."""


def read(path):
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise Refused(f"{path}: not UTF-8 (byte {error.start})") from error


def find_markers(lines, path):
    """Return the marker line indices, and whether the text ends inside a fence.

    The indices are None when the file has neither marker.
    """
    found = {START: [], END: []}
    fence = ""
    column = 0  # where the list item holding the fence starts its text
    items = []  # where each list item around the current line starts its text
    for i, line in enumerate(lines):
        text = line.rstrip()
        if i == 0:
            text = text.lstrip("\ufeff")
        expanded = text.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip(" "))
        if text:
            while items and indent < items[-1]:
                items.pop()
            if indent < column:
                fence = ""  # the list item ended, and its fence with it
        inside = items[-1] if items else 0
        if text in found:
            if fence:
                raise Refused(f"{path}: line {i + 1}: {text} is in a code fence")
            found[text].append(i)
        elif fence:
            closing = CLOSING.fullmatch(expanded)
            if closing and closing[1].startswith(fence) and indent <= column + 3:
                fence = ""
        elif indent <= inside + 3:  # any deeper is an indented code block
            start = 0
            marker = MARKER.match(expanded)
            while marker:  # one line can start several nested items
                start = marker.end()
                items.append(start)
                marker = MARKER.match(expanded, start)
            opening = OPENING.match(expanded, start)
            if opening:
                fence = opening[1]
                column = items[-1] if items else 0

    starts, ends = found[START], found[END]
    if not starts and not ends:
        return None, bool(fence)
    if len(starts) > 1:
        raise Refused(f"{path}: {START} is repeated")
    if len(ends) > 1:
        raise Refused(f"{path}: {END} is repeated")
    if not ends:
        raise Refused(f"{path}: {START} without {END}")
    if not starts:
        raise Refused(f"{path}: {END} without {START}")
    if ends[0] < starts[0]:
        raise Refused(f"{path}: {END} comes before {START}")
    return (starts[0], ends[0]), bool(fence)


def load_block(template):
    """The lines between the template's markers, without line endings."""
    lines = read(template).splitlines(keepends=True)
    markers, _ = find_markers(lines, template)
    if markers is None:
        raise Refused(f"{template}: no org-rules markers")
    start, end = markers
    return [line.rstrip("\r\n") for line in lines[start + 1 : end]]


def plan(repo, block):
    """Return repo's AGENTS.md path, its current text and the text it should have.

    The current text is None when the file does not exist.
    """
    if not repo.is_dir():
        raise Refused(f"{repo}: not a directory")
    if not (repo / ".git").exists():
        raise Refused(f"{repo}: not a repository root (no .git)")
    path = repo / "AGENTS.md"
    if path.is_symlink() and not path.exists():
        raise Refused(f"{path}: symlink to a missing file")
    old = read(path) if path.exists() else None

    eol = "\r\n" if old and "\r\n" in old else "\n"
    body = "".join(line + eol for line in block)
    wrapped = f"{START}{eol}{body}{END}{eol}"

    if old is None:
        docs = " and docs/" if (repo / "docs").is_dir() else ""
        header = (
            "# Repository instructions\n\n"
            f"kryptic-sh/{repo.resolve().name}: see README.md{docs}.\n\n"
        )
        return path, old, header + wrapped

    lines = old.splitlines(keepends=True)
    markers, open_fence = find_markers(lines, path)
    if markers is None:
        if open_fence:
            raise Refused(f"{path}: ends inside a code fence")
        if not old or old.endswith(eol * 2):
            gap = ""
        elif old.endswith("\n"):
            gap = eol
        else:
            gap = eol * 2
        return path, old, old + gap + wrapped

    start, end = markers
    new = "".join(lines[: start + 1]) + body + "".join(lines[end:])
    return path, old, new


def write(path, text):
    """Replace path's content in one step, through a symlink, keeping its mode."""
    target = path.resolve()
    if target.exists():
        mode = stat.S_IMODE(target.stat().st_mode)
    else:
        mask = os.umask(0)
        os.umask(mask)
        mode = 0o666 & ~mask
    handle, temporary = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}."
    )
    try:
        with open(handle, "wb") as file:
            file.write(text.encode("utf-8"))
        os.chmod(temporary, mode)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            # Windows will not delete a read-only file.
            os.chmod(temporary, stat.S_IREAD | stat.S_IWRITE)
            os.unlink(temporary)


def main(argv=None, template=TEMPLATE):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="write nothing; list the repositories that differ and exit 1",
    )
    parser.add_argument("repos", nargs="+", type=Path, metavar="REPO")
    args = parser.parse_args(argv)

    try:
        block = load_block(template)
    except (Refused, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    changes = []
    failed = False
    for repo in args.repos:
        try:
            path, old, new = plan(repo, block)
        except Refused as error:
            print(f"error: {error}", file=sys.stderr)
            failed = True
        except OSError as error:
            print(f"error: {repo}: {error}", file=sys.stderr)
            failed = True
        else:
            if old != new:
                changes.append((repo, path, new))

    if args.check:
        for repo, _, _ in changes:
            print(f"differs: {repo}")
        return 2 if failed else 1 if changes else 0
    if failed:
        return 2

    for repo, path, new in changes:
        try:
            write(path, new)
        except OSError as error:
            print(f"error: {repo}: {error}", file=sys.stderr)
            failed = True
        else:
            print(f"updated: {repo}")
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
