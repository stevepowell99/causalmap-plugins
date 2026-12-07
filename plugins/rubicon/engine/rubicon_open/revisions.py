"""What `revisions.md` holds, read in one place: a revision is one top-level bullet, a line starting `- ` at the left
margin. An indented line under it (a sub-bullet, a continued sentence) is part of that revision, never another one,
so the count in the report's annex, the file name's `-revision-n` and the carbon estimate all agree with the list."""
from __future__ import annotations


def entries(text: str) -> list[str]:
    """Each revision of a run, in order, as the text of its top-level bullet followed by the indented lines under it."""
    out: list[str] = []
    for line in (text or "").splitlines():
        if line.startswith("- "):
            out.append(line[2:].strip())
        elif out and line[:1] in (" ", "\t") and line.strip():
            out[-1] += " " + line.strip().removeprefix("- ")
    return out


def count(text: str) -> int:
    return len(entries(text))
